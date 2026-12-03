from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from typing import Any, Literal, cast

TAG_FILTER_VALUE_VERSION = 1
TAG_MATCH_ANY_SUBSTRING = "any_substring"
TAG_MATCH_ALL_EXACT = "all_exact"

ComparisonOperator = Literal["=", "!=", ">", ">=", "<", "<="]
COMPARISON_OPERATORS: frozenset[str] = frozenset({"=", "!=", ">", ">=", "<", "<="})

FilterValue = str | int | list[str] | tuple[str, ...] | set[str] | dict[str, Any]

FilterCriterion = Mapping[str, FilterValue]


@dataclass(frozen=True)
class CustomFilterValue:
    """Parsed representation of the backward-compatible custom|op|value format."""

    operator: ComparisonOperator
    value: str


@dataclass(frozen=True)
class QtyFilterCriterion:
    """Normalized quantity comparison."""

    operator: ComparisonOperator
    value: int


@dataclass(frozen=True)
class LastPlayedFilterCriterion:
    """Normalized last-played comparison or preset."""

    preset: (
        Literal[
            "never",
            "yesterday",
            "last_week",
            "last_month",
            "last_year",
        ]
        | None
    ) = None
    operator: ComparisonOperator | None = None
    value: date | None = None


def encode_custom_filter_value(operator: str, value: str | int) -> str:
    """Encode a custom comparison without changing the persisted string format."""
    if operator not in COMPARISON_OPERATORS:
        return ""
    text = str(value).strip()
    if not text:
        return ""
    return f"custom|{operator}|{text}"


def decode_custom_filter_value(value: Any) -> CustomFilterValue | None:
    """Decode a custom|operator|value string, or return None if malformed."""
    if not isinstance(value, str) or not value.startswith("custom|"):
        return None
    parts = value.split("|", 2)
    if len(parts) != 3:
        return None
    operator = parts[1]
    raw_value = parts[2].strip()
    if operator not in COMPARISON_OPERATORS or not raw_value:
        return None
    return CustomFilterValue(
        operator=cast(ComparisonOperator, operator),
        value=raw_value,
    )


def parse_qty_filter_value(value: Any) -> QtyFilterCriterion | None:
    """Normalize legacy quantity preset/custom values."""
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip()
    custom = decode_custom_filter_value(text)
    if custom is not None:
        try:
            return QtyFilterCriterion(custom.operator, int(custom.value))
        except ValueError:
            return None
    if text.startswith("<"):
        try:
            return QtyFilterCriterion("<", int(text[1:].strip()))
        except ValueError:
            return None
    if text.startswith(">"):
        try:
            return QtyFilterCriterion(">", int(text[1:].strip()))
        except ValueError:
            return None
    try:
        return QtyFilterCriterion("=", int(text))
    except ValueError:
        return None


def parse_last_played_filter_value(value: Any) -> LastPlayedFilterCriterion | None:
    """Normalize legacy last-played preset/custom values."""
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip()
    if text in {"never", "yesterday", "last_week", "last_month", "last_year"}:
        return LastPlayedFilterCriterion(
            preset=cast(
                Literal[
                    "never",
                    "yesterday",
                    "last_week",
                    "last_month",
                    "last_year",
                ],
                text,
            )
        )
    custom = decode_custom_filter_value(text)
    if custom is None:
        return None
    try:
        target = date.fromisoformat(custom.value)
    except ValueError:
        return None
    return LastPlayedFilterCriterion(
        operator=custom.operator,
        value=target,
    )


def encode_tag_filter_value(
    tags: list[str], match: str = TAG_MATCH_ANY_SUBSTRING
) -> dict[str, Any]:
    """Return the versioned representation used to persist selected tags."""
    value: dict[str, Any] = {
        "version": TAG_FILTER_VALUE_VERSION,
        "tags": [str(tag).strip() for tag in tags if str(tag).strip()],
    }
    if match != TAG_MATCH_ANY_SUBSTRING:
        value["match"] = match
    return value


def decode_tag_filter_value(value: Any) -> list[str]:
    """Decode current tag values and legacy comma-separated strings."""
    if isinstance(value, dict):
        if value.get("version") != TAG_FILTER_VALUE_VERSION:
            return []
        value = value.get("tags", [])
    elif isinstance(value, str):
        value = value.split(",")

    if not isinstance(value, (list, tuple)):
        return []
    return [str(tag).strip() for tag in value if str(tag).strip()]


def tag_filter_requires_all_exact(value: Any) -> bool:
    """Return whether a structured tag criterion opts into exact all-tag matching."""
    return (
        isinstance(value, dict)
        and value.get("version") == TAG_FILTER_VALUE_VERSION
        and value.get("match") == TAG_MATCH_ALL_EXACT
    )
