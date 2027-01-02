from __future__ import annotations

from collections.abc import Iterator
from contextlib import nullcontext
from datetime import date
from pathlib import Path
from typing import Any

from MyVideoExplorer.db.media_database_service import MediaDatabaseService
from MyVideoExplorer.db.query_cancellation import QueryCancellation
from MyVideoExplorer.media_nav_search.media_nav_search_criteria import (
    DATE_OPERATORS,
    QTY_OPERATORS,
    MediaNavSearchCriteria,
)
from MyVideoExplorer.media_nav_search.media_nav_search_settings_protocol import (
    MediaNavSearchSettingsProtocol,
)
from MyVideoExplorer.utils.filesystem.file_util import FileUtils
from MyVideoExplorer.utils.filesystem.file_util_model import FileUtilModel
from MyVideoExplorer.utils.filesystem.folder_hierarchy import (
    build_folder_rows,
    merge_folder_rows,
)

_TEXT_EXPRESSIONS = {
    "folder_name": "lower(list_extract(string_split(file_path, '/'), -2))",
    "file_name": "lower(list_extract(string_split(file_path, '/'), -1))",
    "movie_name": "lower(coalesce(title, ''))",
    "director": "lower(array_to_string(coalesce(directors, []), ' '))",
    "actor": "lower(array_to_string(coalesce(actors, []), ' '))",
    "year": "lower(coalesce(CAST(year AS VARCHAR), ''))",
    "tags": "lower(array_to_string(list_concat(coalesce(tags, []), coalesce(user_tags, [])), ' '))",
}
_QUERY_FETCH_BATCH_SIZE = 512


class MediaNavSearch:
    """Search configured media databases and return matching parent folders."""

    def __init__(
        self,
        settings_state: MediaNavSearchSettingsProtocol,
        path_utils: FileUtils | None = None,
        db_service: MediaDatabaseService | None = None,
    ) -> None:
        self.settings_state = settings_state
        self.path_utils = path_utils or FileUtils()
        self.db_service = db_service or MediaDatabaseService(self.path_utils)

    def search(
        self,
        criteria: MediaNavSearchCriteria,
        cancellation: QueryCancellation | None = None,
    ) -> list[FileUtilModel]:
        folder_items: list[FileUtilModel] = []
        folders_by_root: dict[str, dict[str, FileUtilModel]] = {}

        for media_root, file_path in self._iter_matching_files(criteria, cancellation):
            normalized_root = self.path_utils.path_identity(media_root)
            folders_by_path = folders_by_root.setdefault(normalized_root, {})
            merge_folder_rows(
                folder_items,
                folders_by_path,
                build_folder_rows(file_path, media_root),
            )

        if cancellation is not None:
            cancellation.raise_if_cancelled()
        return sorted(
            folder_items,
            key=lambda item: (
                item.full_path.casefold(),
                item.full_path,
            ),
        )

    def matching_file_paths(
        self,
        criteria: MediaNavSearchCriteria,
        cancellation: QueryCancellation | None = None,
    ) -> set[str]:
        """Return normalized media paths matching the visible search criteria."""
        return {
            self.path_utils.normalize_path(file_path)
            for _, file_path in self._iter_matching_files(criteria, cancellation)
        }

    def _iter_matching_files(
        self,
        criteria: MediaNavSearchCriteria,
        cancellation: QueryCancellation | None = None,
    ) -> Iterator[tuple[str, str]]:
        if cancellation is not None:
            cancellation.raise_if_cancelled()
        if not self.settings_state.db_enabled():
            raise RuntimeError(
                "Media database search requires an enabled, configured media database."
            )

        sql, parameters = self._build_query(criteria)
        media_configs = list(self.settings_state.media_configs or [])
        if not media_configs:
            raise RuntimeError("Media database search has no configured media roots.")

        visited_databases: set[tuple[str, str]] = set()
        for config in media_configs:
            if cancellation is not None:
                cancellation.raise_if_cancelled()
            media_root = str(config.get("path", "")).strip()
            if not media_root:
                raise RuntimeError("A configured media database has no media root.")
            db_path = self.settings_state.get_db_path(config)
            if (
                not db_path
                or not Path(self.path_utils.normalize_path(db_path)).is_file()
            ):
                raise RuntimeError(
                    f"Media database for '{media_root}' is unavailable: {db_path or '(no path)'}"
                )
            normalized_db = self.path_utils.path_identity(
                self.path_utils.resolve_path(db_path)
            )
            normalized_root = self.path_utils.path_identity(media_root)
            database_root = (normalized_db, normalized_root)
            if database_root in visited_databases:
                continue
            visited_databases.add(database_root)

            with self.db_service.connect(db_path) as connection:
                connection_scope = (
                    cancellation.register_connection(connection)
                    if cancellation is not None
                    else nullcontext()
                )
                with connection_scope:
                    cursor = connection.execute(sql, parameters)
                    while True:
                        if cancellation is not None:
                            cancellation.raise_if_cancelled()
                        rows = cursor.fetchmany(_QUERY_FETCH_BATCH_SIZE)
                        if not rows:
                            break
                        for (file_path,) in rows:
                            if cancellation is not None:
                                cancellation.raise_if_cancelled()
                            if file_path:
                                yield media_root, str(file_path)

    @staticmethod
    def _build_query(criteria: MediaNavSearchCriteria) -> tuple[str, list[Any]]:
        where: list[str] = []
        parameters: list[Any] = []
        query = criteria.query.strip().casefold()

        if query:
            where.append(f"contains({_TEXT_EXPRESSIONS[criteria.name_field]}, ?)")
            parameters.append(query)

        secondary_query = criteria.secondary_query.strip().casefold()
        if criteria.secondary_field and secondary_query:
            where.append(f"contains({_TEXT_EXPRESSIONS[criteria.secondary_field]}, ?)")
            parameters.append(secondary_query)

        if "year" in criteria.fields and criteria.year is not None:
            where.append(f"year {QTY_OPERATORS[criteria.year_operator]} ?")
            parameters.append(criteria.year)

        selected_tags = criteria.tags if "tags" in criteria.fields else ()
        for tag in dict.fromkeys(tag.strip() for tag in selected_tags if tag.strip()):
            where.append(
                "EXISTS (SELECT 1 FROM unnest("
                "list_concat(coalesce(tags, []), coalesce(user_tags, []))"
                ") AS item(tag) WHERE lower(item.tag) = ?)"
            )
            parameters.append(tag.casefold())

        if "qty_played" in criteria.fields:
            if (
                criteria.qty_operator is None
                or criteria.qty_operator not in QTY_OPERATORS
                or criteria.qty_value is None
            ):
                raise ValueError("Choose a valid Qty Played operator and value.")
            if criteria.qty_value < 0:
                raise ValueError("Qty Played must not be negative.")
            where.append(
                f"coalesce(qty_played, 0) {QTY_OPERATORS[criteria.qty_operator]} ?"
            )
            parameters.append(criteria.qty_value)

        if "last_played" in criteria.fields:
            if (
                criteria.date_operator is None
                or criteria.date_operator not in DATE_OPERATORS
                or not criteria.date_start
            ):
                raise ValueError("Choose a valid Date Last Played operator and date.")
            try:
                date_start = date.fromisoformat(criteria.date_start)
            except ValueError as error:
                raise ValueError("Enter a valid Date Last Played value.") from error
            where.append(f"last_played {DATE_OPERATORS[criteria.date_operator]} ?")
            parameters.append(date_start)

        sql = "SELECT file_path FROM media_file"
        if where:
            sql += " WHERE " + " AND ".join(where)
        return sql + " ORDER BY lower(file_path)", parameters
