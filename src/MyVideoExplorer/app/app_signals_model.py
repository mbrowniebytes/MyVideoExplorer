from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from MyVideoExplorer.utils.filtering.filter_criteria_value import FilterCriterion


class SignalFlow(Enum):
    USER_INPUT = "user_input"
    CONTROLLER_OUTPUT = "controller_output"
    COMPONENT_INTERACTION = "component_interaction"


@dataclass
class FilterSavePayload:
    """Payload for filter save/copy signals shared by dialog and consumers."""

    name: str
    filters: list[FilterCriterion]
    sort_option: str
    manual_items: list[dict[str, Any]]
    group_id: int | None = None
    is_visible: bool = True


@dataclass
class SignalPayload:
    """
    A standard wrapper for all signal data, including metadata for
    debugging, logging, and traceability.
    """

    data: Any
    sender: str
    name: str = ""
    description: str = ""
    flow: SignalFlow = SignalFlow.CONTROLLER_OUTPUT
    timestamp: dt.datetime = field(
        default_factory=lambda: dt.datetime.now(dt.UTC).astimezone()
    )

    def to_debug_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "sender": self.sender,
            "description": self.description,
            "flow": self.flow.value,
            "timestamp": self.timestamp.isoformat(timespec="milliseconds"),
            "data": self.data,
        }
