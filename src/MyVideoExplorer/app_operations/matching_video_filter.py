from __future__ import annotations

from collections.abc import Sequence
from typing import Any, Protocol

from MyVideoExplorer.db.query_cancellation import QueryCancellation
from MyVideoExplorer.utils.filtering.filter_criteria_value import FilterCriterion


class MatchingVideoFilter(Protocol):
    def matching_videos(
        self,
        filters: Sequence[FilterCriterion],
        sort_option: str = "default",
        cancellation: QueryCancellation | None = None,
    ) -> list[dict[str, Any]]: ...
