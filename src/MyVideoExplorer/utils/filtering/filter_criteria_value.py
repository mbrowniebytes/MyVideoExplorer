from __future__ import annotations

from collections.abc import Mapping, Sequence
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

SUPPORTED_FILTER_TYPES = frozenset(
    {
        "media",
        "file",
        "folder",
        "last played",
        "tag",
        "qty played",
        "nfo",
        "actor",
        "director",
        "genre",
        "title",
        "year",
    }
)


class FilterCriteriaValidationError(ValueError):
    """Raised when saved or active filter criteria cannot be interpreted safely."""


def sql_operator(operator: Any) -> ComparisonOperator:
    """Coerce a decoded operator to the allowlist before SQL interpolation.

    Decoders normally reject unknown operators, but this boundary guard makes
    it impossible for a forged or legacy-persisted value to reach SQL text.
    Raises FilterCriteriaValidationError for anything outside the allowlist.
    """
    if operator in COMPARISON_OPERATORS:
        return cast(ComparisonOperator, operator)
    raise FilterCriteriaValidationError(
        f"Unsupported comparison operator: {operator!r}"
    )


def validate_filter_criteria(filters: Sequence[FilterCriterion]) -> None:
    """Reject criteria that either backend would otherwise ignore or misread."""
    for index, criterion in enumerate(filters, start=1):
        if not isinstance(criterion, Mapping):
            raise FilterCriteriaValidationError(f"Criterion {index} must be an object.")
        filter_name = criterion.get("filter")
        if not isinstance(filter_name, str) or not filter_name.strip():
            raise FilterCriteriaValidationError(
                f"Criterion {index} has no filter type."
            )
        filter_type = filter_name.strip().casefold()
        if filter_type not in SUPPORTED_FILTER_TYPES:
            raise FilterCriteriaValidationError(
                f"Criterion {index} uses unsupported filter type '{filter_name}'."
            )

        value = criterion.get("value")
        if value is None:
            raise FilterCriteriaValidationError(
                f"Criterion {index} ({filter_name}) has no value."
            )
        if filter_type == "tag":
            _validate_tag_value(index, value)
        elif filter_type in {"year", "qty played", "last played"}:
            _validate_typed_values(index, filter_type, value)
        else:
            _validate_text_values(index, filter_name, value)


def _validate_tag_value(index: int, value: Any) -> None:
    if isinstance(value, dict):
        if type(value.get("version")) is not int or value.get("version") != 1:
            raise FilterCriteriaValidationError(
                f"Criterion {index} (tag) has an unsupported value version."
            )
        if value.get("match", TAG_MATCH_ANY_SUBSTRING) not in {
            TAG_MATCH_ANY_SUBSTRING,
            TAG_MATCH_ALL_EXACT,
        }:
            raise FilterCriteriaValidationError(
                f"Criterion {index} (tag) has an unsupported match mode."
            )
        raw_tags = value.get("tags")
        if not isinstance(raw_tags, (list, tuple, set)):
            raise FilterCriteriaValidationError(
                f"Criterion {index} (tag) must contain a list of tag names."
            )
        tags = list(raw_tags)
    elif isinstance(value, str):
        tags = decode_tag_filter_value(value)
    elif isinstance(value, (list, tuple, set)):
        tags = list(value)
    else:
        raise FilterCriteriaValidationError(
            f"Criterion {index} (tag) has an invalid value."
        )
    if not tags or any(not isinstance(tag, str) or not tag.strip() for tag in tags):
        raise FilterCriteriaValidationError(
            f"Criterion {index} (tag) must contain non-empty tag names."
        )


def _validate_typed_values(index: int, filter_type: str, value: Any) -> None:
    values = list(value) if isinstance(value, (list, tuple, set)) else [value]
    if not values:
        raise FilterCriteriaValidationError(
            f"Criterion {index} ({filter_type}) has no values."
        )
    for item in values:
        if isinstance(item, bool) or not isinstance(item, (str, int)):
            raise FilterCriteriaValidationError(
                f"Criterion {index} ({filter_type}) has an invalid value."
            )
        text = str(item).strip()
        if filter_type == "year":
            parts = [part.strip() for part in text.replace(";", ",").split(",")]
            valid = all(_is_valid_year(part) for part in parts)
        elif filter_type == "qty played":
            valid = parse_qty_filter_value(text) is not None
        else:
            valid = parse_last_played_filter_value(text) is not None
        if not valid:
            raise FilterCriteriaValidationError(
                f"Criterion {index} ({filter_type}) has invalid value '{text}'."
            )


def _is_valid_year(value: str) -> bool:
    custom = decode_custom_filter_value(value)
    try:
        int(custom.value if custom is not None else value)
    except ValueError:
        return False
    return True


def _validate_text_values(index: int, filter_name: str, value: Any) -> None:
    values = list(value) if isinstance(value, (list, tuple, set)) else [value]
    if not values or any(
        not isinstance(item, str) or not item.strip() for item in values
    ):
        raise FilterCriteriaValidationError(
            f"Criterion {index} ({filter_name}) must contain non-empty text values."
        )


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

    if not isinstance(value, (list, tuple, set)):
        return []
    return [str(tag).strip() for tag in value if str(tag).strip()]


def tag_filter_requires_all_exact(value: Any) -> bool:
    """Return whether a structured tag criterion opts into exact all-tag matching."""
    return (
        isinstance(value, dict)
        and value.get("version") == TAG_FILTER_VALUE_VERSION
        and value.get("match") == TAG_MATCH_ALL_EXACT
    )
