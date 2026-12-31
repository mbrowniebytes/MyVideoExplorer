from __future__ import annotations

from enum import Enum


class SignalFlow(Enum):
    USER_INPUT = "user_input"
    CONTROLLER_OUTPUT = "controller_output"
    COMPONENT_INTERACTION = "component_interaction"
