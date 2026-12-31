from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from MyVideoExplorer.utils.filtering.filter_criteria_value import FilterCriterion


@dataclass
class FilterSavePayload:
    """Payload for filter save/copy signals shared by dialog and consumers."""

    name: str
    filters: list[FilterCriterion]
    sort_option: str
    manual_items: list[dict[str, Any]]
    group_id: int | None = None
    is_visible: bool = True
