from __future__ import annotations

from dataclasses import dataclass

from MyVideoExplorer.utils.filtering.filter_comparison_operator import (
    ComparisonOperator,
)


@dataclass(frozen=True)
class QtyFilterCriterion:
    """Normalized quantity comparison."""

    operator: ComparisonOperator
    value: int
