from __future__ import annotations

from typing import Any

TAG_FILTER_VALUE_VERSION = 1
TAG_MATCH_ANY_SUBSTRING = "any_substring"
TAG_MATCH_ALL_EXACT = "all_exact"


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
