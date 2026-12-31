from __future__ import annotations

import logging
from typing import Any


class CustomFormatter(logging.Formatter):
    """Custom formatter to match the previous structlog-based format."""

    def __init__(self, log_util: Any) -> None:
        super().__init__(datefmt="%Y-%m-%d %H:%M:%S")
        self.log_util = log_util

    def format(self, record: logging.LogRecord) -> str:
        record.asctime = self.formatTime(record, self.datefmt)
        level = record.levelname.upper()
        message = record.getMessage()

        caller = getattr(record, "caller", "n/a")
        extra_info = getattr(record, "extra_info", {})

        extra = f" - {extra_info}" if extra_info else ""
        formatted_message = (
            f"{record.asctime} - {level:<7} - {message} [{caller}]{extra}"
        )

        if record.exc_info:
            if not record.exc_text:
                record.exc_text = self.formatException(record.exc_info)
            if record.exc_text:
                formatted_message = f"{formatted_message}\n{record.exc_text}"
        if record.stack_info:
            formatted_message = (
                f"{formatted_message}\n{self.formatStack(record.stack_info)}"
            )

        return formatted_message
