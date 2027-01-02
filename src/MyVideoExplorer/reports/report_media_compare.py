from __future__ import annotations

import csv
import tempfile
import unicodedata
from collections.abc import Callable
from pathlib import Path
from typing import IO

import duckdb

from MyVideoExplorer.compare.compare_format import (
    COMPARE_COLUMNS,
    expand_to_display_rows,
)
from MyVideoExplorer.compare.compare_result_schema import COMPARE_RESULT_PROJECTION

_REPORT_BATCH_SIZE = 500
REPORT_EXPORT_CANCELLED = "Media comparison report export was cancelled"


class ReportExportCancelled(Exception):
    """Raised when a report export is interrupted before publication."""


def write_media_compare_report(
    compare_db_path: Path | str,
    destination_path: Path | str,
    *,
    cancel_requested: Callable[[], bool] | None = None,
) -> Path:
    """Write comparison rows to CSV with formula-leading text apostrophe-prefixed.

    The apostrophe is part of the exported field; stored and displayed titles
    remain unchanged.
    """
    database_path = Path(compare_db_path)
    output_path = Path(destination_path)
    temporary_path: Path | None = None
    _raise_if_cancelled(cancel_requested)
    connection = duckdb.connect(str(database_path), read_only=True)
    try:
        cursor = connection.execute(
            f"SELECT {COMPARE_RESULT_PROJECTION} FROM compare_results "
            "ORDER BY status ASC, row_id ASC"
        )
        _raise_if_cancelled(cancel_requested)
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            newline="",
            dir=output_path.parent,
            prefix=f".{output_path.name}.",
            suffix=".tmp",
            delete=False,
        ) as report_file:
            temporary_path = Path(report_file.name)
            _write_csv(cursor, report_file.file, cancel_requested)
        if temporary_path is None:
            raise RuntimeError("The temporary report file was not created")
        _raise_if_cancelled(cancel_requested)
        temporary_path.replace(output_path)
        temporary_path = None
        return output_path
    finally:
        connection.close()
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)


def _write_csv(
    cursor: duckdb.DuckDBPyConnection,
    report_file: IO[str],
    cancel_requested: Callable[[], bool] | None = None,
) -> None:
    writer = csv.writer(report_file)
    writer.writerow([column["title"] for column in COMPARE_COLUMNS])
    row_offset = 0
    while True:
        _raise_if_cancelled(cancel_requested)
        rows = cursor.fetchmany(_REPORT_BATCH_SIZE)
        if not rows:
            break
        display_rows = expand_to_display_rows(rows, row_offset)
        writer.writerows(
            tuple(_spreadsheet_safe_cell(value) for value in row)
            for row in display_rows
        )
        row_offset += len(rows)


def _spreadsheet_safe_cell(value: object) -> object:
    if not isinstance(value, str):
        return value
    for character in value:
        if character.isspace() or unicodedata.category(character) in {"Cc", "Cf"}:
            continue
        return f"'{value}" if character in "=+-@" else value
    return value


def _raise_if_cancelled(
    cancel_requested: Callable[[], bool] | None,
) -> None:
    if cancel_requested is not None and cancel_requested():
        raise ReportExportCancelled(REPORT_EXPORT_CANCELLED)
