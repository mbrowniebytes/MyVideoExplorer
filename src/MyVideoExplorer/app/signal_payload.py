from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from typing import Any

from MyVideoExplorer.app.signal_flow import SignalFlow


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
