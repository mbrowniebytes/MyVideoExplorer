from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Literal

from MyVideoExplorer.utils.filtering.filter_comparison_operator import (
    ComparisonOperator,
)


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
