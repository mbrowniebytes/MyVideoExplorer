"""Shared DuckDB transaction contextmanager.

Replaces the repeated connect/begin/commit/rollback/close boilerplate across
`db_filters.py`, `db_tags.py`, `db_play_history.py` and friends. Modeled on
`db_scan.py:_run_in_transaction`.
"""

from __future__ import annotations

import logging
from collections.abc import Generator
from contextlib import contextmanager

import duckdb

logger = logging.getLogger(__name__)


@contextmanager
def transaction(
    con: duckdb.DuckDBPyConnection, *, db_name: str = "database"
) -> Generator[duckdb.DuckDBPyConnection]:
    """Run a transaction block on an existing connection.

    Commits on success; rolls back, logs, and re-raises on any exception.
    Connection ownership stays with the caller (this does not close `con`).
    """
    con.begin()
    try:
        yield con
        con.commit()
    except Exception:
        con.rollback()
        logger.exception("DuckDB transaction failed for %s", db_name)
        raise
