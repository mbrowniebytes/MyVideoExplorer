from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from types import MappingProxyType
from typing import Any

from MyVideoExplorer.utils.filtering.filter_criteria_value import (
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
COMPARISON_OPERATORS: Mapping[str, str] = MappingProxyType(
    {
        "=": "=",
        "!=": "!=",
        ">": ">",
        ">=": ">=",
        "<": "<",
        "<=": "<=",
    }
)
QTY_OPERATORS = COMPARISON_OPERATORS
DATE_OPERATORS = COMPARISON_OPERATORS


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
