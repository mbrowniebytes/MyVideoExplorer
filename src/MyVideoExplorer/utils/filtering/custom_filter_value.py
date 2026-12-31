from __future__ import annotations

from dataclasses import dataclass

from MyVideoExplorer.utils.filtering.filter_comparison_operator import (
    ComparisonOperator,
)


@dataclass(frozen=True)
class CustomFilterValue:
    """Parsed representation of the backward-compatible custom|op|value format."""

    operator: ComparisonOperator
    value: str
