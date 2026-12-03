from __future__ import annotations

from collections.abc import Iterator
from contextlib import nullcontext
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

import duckdb

from MyVideoExplorer.db.query_cancellation import QueryCancellation
from MyVideoExplorer.folder_list.folder_hierarchy import (
    build_folder_rows,
    merge_folder_rows,
)
from MyVideoExplorer.utils.file_util import FileUtils
from MyVideoExplorer.utils.file_util_model import FileUtilModel
from MyVideoExplorer.utils.filter_criteria_value import (
    TAG_MATCH_ALL_EXACT,
    encode_custom_filter_value,
    encode_tag_filter_value,
)

TEXT_SEARCH_FIELDS = frozenset(
    {"folder_name", "file_name", "movie_name", "director", "actor"}
)
NAME_SEARCH_FIELDS = frozenset({"folder_name", "file_name", "movie_name"})
PERSON_SEARCH_FIELDS = frozenset({"director", "actor"})
ALL_SEARCH_FIELDS = {"tags", "year", "qty_played", "last_played"}
QTY_OPERATORS = {
    "=": "=",
    "!=": "!=",
    ">": ">",
    ">=": ">=",
    "<": "<",
    "<=": "<=",
}
DATE_OPERATORS = QTY_OPERATORS

_TEXT_EXPRESSIONS = {
    "folder_name": "lower(list_extract(string_split(file_path, '/'), -2))",
    "file_name": "lower(list_extract(string_split(file_path, '/'), -1))",
    "movie_name": "lower(coalesce(title, ''))",
    "director": "lower(array_to_string(coalesce(directors, []), ' '))",
    "actor": "lower(array_to_string(coalesce(actors, []), ' '))",
    "year": "lower(coalesce(CAST(year AS VARCHAR), ''))",
    "tags": "lower(array_to_string(list_concat(coalesce(tags, []), coalesce(user_tags, [])), ' '))",
}


@dataclass(frozen=True)
class MediaNavSearchCriteria:
    query: str
    fields: frozenset[str] = frozenset()
    tags: tuple[str, ...] = ()
    name_field: str = "movie_name"
    secondary_field: str | None = None
    secondary_query: str = ""
    year: int | None = None
    year_operator: str = "="
    qty_operator: str | None = None
    qty_value: int | None = None
    date_operator: str | None = None
    date_start: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "query", self.query.strip())
        object.__setattr__(self, "secondary_query", self.secondary_query.strip())
        normalized_tags = []
        seen_tags: set[str] = set()
        for value in self.tags:
            tag = str(value).strip()
            tag_key = tag.casefold()
            if tag and tag_key not in seen_tags:
                normalized_tags.append(tag)
                seen_tags.add(tag_key)
        object.__setattr__(self, "tags", tuple(normalized_tags))

        unknown_fields = self.fields - ALL_SEARCH_FIELDS
        if unknown_fields:
            raise ValueError(f"Unknown media search fields: {sorted(unknown_fields)}")
        if self.name_field not in NAME_SEARCH_FIELDS:
            raise ValueError(f"Unknown name search field: {self.name_field}")
        if (
            self.secondary_field is not None
            and self.secondary_field not in PERSON_SEARCH_FIELDS
        ):
            raise ValueError(f"Unknown secondary search field: {self.secondary_field}")
        if "year" in self.fields and (
            self.year_operator not in QTY_OPERATORS or self.year is None
        ):
            raise ValueError("Choose a valid Year operator and value.")
        if "qty_played" in self.fields and (
            self.qty_operator not in QTY_OPERATORS
            or self.qty_value is None
            or self.qty_value < 0
        ):
            raise ValueError("Choose a valid Qty Played operator and value.")
        if "last_played" in self.fields:
            if self.date_operator not in DATE_OPERATORS or not self.date_start:
                raise ValueError("Choose a valid Date Last Played operator and date.")
            try:
                parsed_date = date.fromisoformat(self.date_start)
            except ValueError as error:
                raise ValueError("Enter a valid Date Last Played value.") from error
            object.__setattr__(self, "date_start", parsed_date.isoformat())

    @property
    def has_criteria(self) -> bool:
        return bool(
            self.query.strip()
            or (self.secondary_field and self.secondary_query.strip())
            or ("year" in self.fields and self.year is not None)
            or ("tags" in self.fields and self.tags)
            or ("qty_played" in self.fields and self.qty_value is not None)
            or ("last_played" in self.fields and self.date_start)
        )


class MediaNavSearch:
    """Search configured media databases and return matching parent folders."""

    def __init__(
        self, settings_state: Any, path_utils: FileUtils | None = None
    ) -> None:
        self.settings_state = settings_state
        self.path_utils = path_utils or FileUtils()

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

            with duckdb.connect(
                self.path_utils.normalize_path(db_path), read_only=True
            ) as connection:
                connection_scope = (
                    cancellation.register_connection(connection)
                    if cancellation is not None
                    else nullcontext()
                )
                with connection_scope:
                    rows = connection.execute(sql, parameters).fetchall()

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
            if criteria.qty_operator not in QTY_OPERATORS or criteria.qty_value is None:
                raise ValueError("Choose a valid Qty Played operator and value.")
            if criteria.qty_value < 0:
                raise ValueError("Qty Played must not be negative.")
            where.append(
                f"coalesce(qty_played, 0) {QTY_OPERATORS[criteria.qty_operator]} ?"
            )
            parameters.append(criteria.qty_value)

        if "last_played" in criteria.fields:
            if criteria.date_operator not in DATE_OPERATORS or not criteria.date_start:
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


def media_nav_search_criteria_as_filters(
    criteria: MediaNavSearchCriteria,
) -> list[dict[str, Any]]:
    """Convert one criteria snapshot into equivalent saved-filter criteria."""
    filters: list[dict[str, Any]] = []
    name_filter = {
        "movie_name": "Title",
        "folder_name": "Folder",
        "file_name": "File",
    }[criteria.name_field]
    if criteria.query:
        filters.append({"filter": name_filter, "value": criteria.query})

    if criteria.secondary_field and criteria.secondary_query:
        filters.append(
            {
                "filter": criteria.secondary_field.title(),
                "value": criteria.secondary_query,
            }
        )

    if "year" in criteria.fields and criteria.year is not None:
        filters.append(
            {
                "filter": "Year",
                "value": encode_custom_filter_value(
                    criteria.year_operator,
                    criteria.year,
                ),
            }
        )

    if "tags" in criteria.fields and criteria.tags:
        filters.append(
            {
                "filter": "Tag",
                "value": encode_tag_filter_value(
                    list(criteria.tags), match=TAG_MATCH_ALL_EXACT
                ),
            }
        )

    if (
        "qty_played" in criteria.fields
        and criteria.qty_operator is not None
        and criteria.qty_value is not None
    ):
        filters.append(
            {
                "filter": "Qty Played",
                "value": encode_custom_filter_value(
                    criteria.qty_operator,
                    criteria.qty_value,
                ),
            }
        )

    if (
        "last_played" in criteria.fields
        and criteria.date_operator is not None
        and criteria.date_start
    ):
        filters.append(
            {
                "filter": "Last Played",
                "value": encode_custom_filter_value(
                    criteria.date_operator,
                    criteria.date_start,
                ),
            }
        )
    return filters
