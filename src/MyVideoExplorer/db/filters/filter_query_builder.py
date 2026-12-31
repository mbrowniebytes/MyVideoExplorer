from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta
from typing import Any

from MyVideoExplorer.utils.filtering.filter_criteria_value import (
    FilterCriterion,
    decode_custom_filter_value,
    decode_tag_filter_value,
    parse_last_played_filter_value,
    parse_qty_filter_value,
    sql_operator,
    tag_filter_requires_all_exact,
    validate_filter_criteria,
)


class FilterQueryBuilder:
    """Build parameterized DuckDB queries from filter criteria."""

    @staticmethod
    def _build_last_played_condition(
        value: str,
    ) -> tuple[str, list[Any]] | None:
        """Build a SQL condition for last_played date filtering.

        Supports preset keys (never, yesterday, last_week, last_month, last_year)
        and custom format: custom|<op>|<date>.
        """
        if not value:
            return None

        today = datetime.now(UTC).date()

        criterion = parse_last_played_filter_value(value)
        if criterion is None:
            return None

        if criterion.preset == "never":
            return "last_played IS NULL", []
        if criterion.preset == "yesterday":
            y = today - timedelta(days=1)
            return "last_played = ?", [y]
        if criterion.preset == "last_week":
            start = today - timedelta(days=7)
            return "last_played >= ? AND last_played <= ?", [start, today]
        if criterion.preset == "last_month":
            first_of_this = today.replace(day=1)
            last_of_prev = first_of_this - timedelta(days=1)
            first_of_prev = last_of_prev.replace(day=1)
            return "last_played >= ? AND last_played <= ?", [
                first_of_prev,
                last_of_prev,
            ]
        if criterion.preset == "last_year":
            prev_year = today.year - 1
            start = date(prev_year, 1, 1)
            end = date(prev_year, 12, 31)
            return "last_played >= ? AND last_played <= ?", [start, end]
        if criterion.operator is not None and criterion.value is not None:
            return f"last_played {sql_operator(criterion.operator)} ?", [
                criterion.value
            ]
        return None

    @staticmethod
    def _build_qty_played_condition(
        value: str,
    ) -> tuple[str, list[Any]] | None:
        """Build a SQL condition for qty_played filtering.

        Supports preset keys (0, 1, 2, 3, 5, <12, <50, <100, >100)
        and custom format: custom|<op>|<number>.
        """
        if not value:
            return None

        criterion = parse_qty_filter_value(value)
        if criterion is None:
            return None
        return (
            f"coalesce(qty_played, 0) {sql_operator(criterion.operator)} ?",
            [criterion.value],
        )

    def build_query(
        self,
        filters: Sequence[FilterCriterion],
        *,
        include_video_fields: bool = False,
    ) -> tuple[str, list[Any]]:
        """Construct a parameterized DuckDB SQL query from filter table criteria."""
        validate_filter_criteria(filters)
        grouped: dict[str, list[Any]] = defaultdict(list)
        for filter_item in filters:
            filter_type = str(filter_item.get("filter", "")).strip().casefold()
            filter_value = filter_item.get("value")
            if filter_value is None or filter_type in {"", "media"}:
                continue
            grouped[filter_type].append(filter_value)

        where_groups: list[str] = []
        parameters: list[Any] = []

        for filter_type, values in grouped.items():
            type_conditions: list[str] = []
            tag_filter_groups: list[str] = []

            for value in values:
                sub_values: list[str] = []
                if filter_type == "tag":
                    sub_values = decode_tag_filter_value(value)
                elif isinstance(value, (list, tuple, set)):
                    sub_values = [
                        str(item).strip() for item in value if str(item).strip()
                    ]
                elif isinstance(value, str) and ("," in value or ";" in value):
                    sub_values = [
                        part.strip()
                        for part in value.replace(";", ",").split(",")
                        if part.strip()
                    ]
                else:
                    text_value = str(value).strip()
                    if text_value:
                        sub_values = [text_value]

                sub_values = [
                    item for item in sub_values if item.casefold() != "- select tag -"
                ]

                if not sub_values and filter_type != "year":
                    continue

                if filter_type == "folder":
                    for item in sub_values:
                        type_conditions.append(
                            "contains(lower(list_extract(string_split("
                            "replace(file_path, chr(92), '/'), '/'), -2)), ?)"
                        )
                        parameters.append(item.casefold())

                elif filter_type == "file":
                    for item in sub_values:
                        type_conditions.append(
                            "contains(lower(list_extract(string_split("
                            "replace(file_path, chr(92), '/'), '/'), -1)), ?)"
                        )
                        parameters.append(item.casefold())

                elif filter_type == "title":
                    for item in sub_values:
                        type_conditions.append(
                            "contains(lower(coalesce(title, '')), ?)"
                        )
                        parameters.append(item.casefold())

                elif filter_type == "genre":
                    for item in sub_values:
                        type_conditions.append(
                            "EXISTS (SELECT 1 FROM unnest(coalesce(genres, [])) AS g(val) "
                            "WHERE lower(g.val) = ? OR contains(lower(g.val), ?))"
                        )
                        parameters.append(item.casefold())
                        parameters.append(item.casefold())

                elif filter_type == "tag":
                    tag_conditions: list[str] = []
                    exact_match = tag_filter_requires_all_exact(value)
                    for item in sub_values:
                        if exact_match:
                            tag_conditions.append(
                                "EXISTS (SELECT 1 FROM unnest("
                                "list_concat(coalesce(tags, []), coalesce(user_tags, []))"
                                ") AS t(val) WHERE lower(t.val) = ?)"
                            )
                            parameters.append(item.casefold())
                        else:
                            tag_conditions.append(
                                "EXISTS (SELECT 1 FROM unnest("
                                "list_concat(coalesce(tags, []), coalesce(user_tags, []))"
                                ") AS t(val) WHERE lower(t.val) = ? OR contains(lower(t.val), ?))"
                            )
                            parameters.append(item.casefold())
                            parameters.append(item.casefold())
                    if exact_match and tag_conditions:
                        tag_filter_groups.append(f"({' AND '.join(tag_conditions)})")
                    else:
                        tag_filter_groups.extend(tag_conditions)

                elif filter_type == "actor":
                    for item in sub_values:
                        type_conditions.append(
                            "EXISTS (SELECT 1 FROM unnest(coalesce(actors, [])) AS a(val) "
                            "WHERE contains(lower(a.val), ?))"
                        )
                        parameters.append(item.casefold())

                elif filter_type == "director":
                    for item in sub_values:
                        type_conditions.append(
                            "EXISTS (SELECT 1 FROM unnest(coalesce(directors, [])) AS d(val) "
                            "WHERE contains(lower(d.val), ?))"
                        )
                        parameters.append(item.casefold())

                elif filter_type == "year":
                    for item in sub_values or ([value] if value is not None else []):
                        try:
                            text = str(item).strip()
                            custom = decode_custom_filter_value(text)
                            if custom is not None:
                                operator = custom.operator
                                year_value = int(custom.value)
                            elif "," not in text:
                                operator, year_value = "=", int(text)
                            else:
                                continue
                            type_conditions.append(f"year {sql_operator(operator)} ?")
                            parameters.append(year_value)
                        except ValueError:
                            continue

                elif filter_type == "nfo":
                    for item in sub_values:
                        type_conditions.append(
                            "("
                            "contains(lower(coalesce(title, '')), ?) OR "
                            "contains(lower(coalesce(plot, '')), ?) OR "
                            "EXISTS (SELECT 1 FROM unnest(coalesce(genres, [])) AS g(val) WHERE contains(lower(g.val), ?)) OR "
                            "EXISTS (SELECT 1 FROM unnest(coalesce(actors, [])) AS a(val) WHERE contains(lower(a.val), ?)) OR "
                            "EXISTS (SELECT 1 FROM unnest(coalesce(directors, [])) AS d(val) WHERE contains(lower(d.val), ?)) OR "
                            "EXISTS (SELECT 1 FROM unnest(list_concat(coalesce(tags, []), coalesce(user_tags, []))) AS t(val) WHERE contains(lower(t.val), ?))"
                            ")"
                        )
                        parameters.extend([item.casefold()] * 6)

                elif filter_type == "last played":
                    for item in sub_values or ([value] if value is not None else []):
                        condition = self._build_last_played_condition(str(item))
                        if condition is not None:
                            condition_sql, condition_params = condition
                            type_conditions.append(condition_sql)
                            parameters.extend(condition_params)

                elif filter_type == "qty played":
                    for item in sub_values or ([value] if value is not None else []):
                        condition = self._build_qty_played_condition(str(item))
                        if condition is not None:
                            condition_sql, condition_params = condition
                            type_conditions.append(condition_sql)
                            parameters.extend(condition_params)

            if filter_type == "tag" and tag_filter_groups:
                where_groups.append(f"({' OR '.join(tag_filter_groups)})")
            elif type_conditions:
                where_groups.append(f"({' OR '.join(type_conditions)})")

        base_sql = (
            "SELECT id, file_path, title, last_played, qty_played FROM media_file"
            if include_video_fields
            else "SELECT file_path FROM media_file"
        )
        if where_groups:
            sql = f"{base_sql} WHERE {' AND '.join(where_groups)}"
        else:
            sql = base_sql

        return sql, parameters
