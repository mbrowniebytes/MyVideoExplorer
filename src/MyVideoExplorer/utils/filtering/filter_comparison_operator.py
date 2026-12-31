from __future__ import annotations

from typing import Literal

ComparisonOperator = Literal["=", "!=", ">", ">=", "<", "<="]
COMPARISON_OPERATORS: frozenset[str] = frozenset({"=", "!=", ">", ">=", "<", "<="})
