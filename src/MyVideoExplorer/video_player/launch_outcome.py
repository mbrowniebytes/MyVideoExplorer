from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class LaunchOutcome:
    """Reports process creation separately from evidence of actual playback."""

    started: bool
    error: str | None = None
    return_code: int | None = None

    @property
    def successful(self) -> bool:
        return self.started and self.error is None and self.return_code in (None, 0)
