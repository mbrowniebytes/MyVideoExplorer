from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import duckdb

from MyVideoExplorer.compare.compare_result_schema import COMPARE_RESULT_PROJECTION


@dataclass(frozen=True)
class ComparePageRequest:
    """Page and filter criteria for a comparison result query."""

    status_filters: tuple[str, ...]
    search_query: str
    show_missing: bool
    sort_key: str | None
    ascending: bool
    limit: int
    offset: int


class ComparePageRepository:
    """Load comparison pages and own SQL at the DB boundary."""

    def __init__(self, compare_db_path: Path) -> None:
        self._compare_db_path = compare_db_path
        self._connection: duckdb.DuckDBPyConnection | None = None

    def cancel(self) -> None:
        """Interrupt an active comparison page query."""
        connection = self._connection
        if connection is None:
            return
        try:
            connection.interrupt()
        except Exception:  # noqa: BLE001 - best-effort interrupt on cancel
            pass

    def load_page(
        self,
        request: ComparePageRequest,
        is_cancelled: Callable[[], bool] | None = None,
    ) -> tuple[int, list[tuple]]:
        """Load the matching count and one ordered result page."""
        base_query, params = self._build_query(request)
        count_query = f"SELECT COUNT(*) FROM ({base_query})"
        page_params = params + [request.limit, request.offset]
        page_query = base_query + " LIMIT ? OFFSET ?"

        connection = duckdb.connect(str(self._compare_db_path))
        self._connection = connection
        try:
            count_row = connection.execute(count_query, params).fetchone()
            total_count = int(count_row[0]) if count_row else 0
            if is_cancelled is not None and is_cancelled():
                return 0, []
            rows = connection.execute(page_query, page_params).fetchall()
            return total_count, rows
        finally:
            self._connection = None
            connection.close()

    def _build_query(self, request: ComparePageRequest) -> tuple[str, list[Any]]:
        query = f"SELECT {COMPARE_RESULT_PROJECTION} FROM compare_results WHERE TRUE"
        params: list[Any] = []

        if not request.show_missing:
            query += " AND status != 'missing'"

        if request.status_filters:
            placeholders = ", ".join("?" for _ in request.status_filters)
            query += f" AND status IN ({placeholders})"
            params.extend(request.status_filters)

        if request.search_query:
            search_param = f"%{request.search_query}%"
            query += (
                " AND ("
                " local_title ILIKE ?"
                " OR compare_title ILIKE ?"
                " OR local_codec ILIKE ?"
                " OR compare_codec ILIKE ?"
                " OR status ILIKE ?"
                " OR local_file_path ILIKE ?"
                " OR compare_file_path ILIKE ?"
                " OR COALESCE(ROUND(CAST(local_file_size AS DOUBLE) / 1073741824, 2) || ' GB', '') ILIKE ?"
                " OR COALESCE(ROUND(CAST(compare_file_size AS DOUBLE) / 1073741824, 2) || ' GB', '') ILIKE ?"
                " OR COALESCE(ROUND(CAST(local_bitrate AS DOUBLE) / 1000000, 1) || ' Mbps', '') ILIKE ?"
                " OR COALESCE(ROUND(CAST(compare_bitrate AS DOUBLE) / 1000000, 1) || ' Mbps', '') ILIKE ?"
                " OR COALESCE(CAST(local_width AS VARCHAR) || 'x' || CAST(local_height AS VARCHAR), '') ILIKE ?"
                " OR COALESCE(CAST(compare_width AS VARCHAR) || 'x' || CAST(compare_height AS VARCHAR), '') ILIKE ?"
                " OR COALESCE(CAST(local_audio_channels AS VARCHAR) || ' @ ' || ROUND(CAST(local_audio_bitrate AS DOUBLE) / 1000000, 1) || 'Mbps', '') ILIKE ?"
                " OR COALESCE(CAST(compare_audio_channels AS VARCHAR) || ' @ ' || ROUND(CAST(compare_audio_bitrate AS DOUBLE) / 1000000, 1) || 'Mbps', '') ILIKE ?"
                ")"
            )
            params.extend([search_param] * 15)

        db_col = self._sort_key_to_db_col(request.sort_key)
        if db_col:
            direction = "ASC" if request.ascending else "DESC"
            query += f" ORDER BY {db_col} {direction}"
        else:
            query += " ORDER BY match_score DESC"
        return query, params

    @staticmethod
    def _sort_key_to_db_col(key: str | None) -> str:
        mapping = {
            "row_number": "row_id",
            "title": "local_title",
            "match_score": "match_score",
            "status": "status",
            "resolution": "local_width",
            "codec": "local_codec",
            "bitrate": "local_bitrate",
            "audio": "local_audio_channels",
            "has_subtitles": "local_has_subtitles",
            "file_size": "local_file_size",
        }
        return mapping.get(key or "", "")
