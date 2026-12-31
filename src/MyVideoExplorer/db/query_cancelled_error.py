from __future__ import annotations


class QueryCancelledError(Exception):
    """Raised when a query operation observes a cancellation request."""
