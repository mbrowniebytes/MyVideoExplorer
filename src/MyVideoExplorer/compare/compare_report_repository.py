from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import duckdb

from MyVideoExplorer.compare.compare_result_schema import COMPARE_RESULT_PROJECTION


class CompareReportRepository:
    """Read ordered comparison rows behind a database boundary."""

    def __init__(self, compare_db_path: Path) -> None:
        self._compare_db_path = compare_db_path

    def iter_batches(self, batch_size: int) -> Iterator[list[tuple]]:
        """Yield report rows in batches while the read connection is active."""
        connection = duckdb.connect(str(self._compare_db_path), read_only=True)
        try:
            cursor = connection.execute(
                f"SELECT {COMPARE_RESULT_PROJECTION} FROM compare_results "
                "ORDER BY status ASC, row_id ASC"
            )
            while True:
                rows = cursor.fetchmany(batch_size)
                if not rows:
                    break
                yield rows
        finally:
            connection.close()
