from __future__ import annotations

import logging


class DevelopmentConsoleHandler(logging.StreamHandler):
    """Stream handler marker used to reuse development console logging."""

    _mve_console_handler = True
