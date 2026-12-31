from __future__ import annotations

from threading import Event, Thread
from unittest.mock import MagicMock

import pytest

from MyVideoExplorer.db.query_cancellation import QueryCancellation
from MyVideoExplorer.db.query_cancelled_error import QueryCancelledError


def test_cancel_interrupts_registered_query_connections():
    cancellation = QueryCancellation()
    connection = MagicMock()

    with cancellation.register_connection(connection):
        cancellation.cancel()

    connection.interrupt.assert_called_once_with()
    assert cancellation.cancelled


def test_register_after_cancel_raises_without_registering_connection():
    cancellation = QueryCancellation()
    cancellation.cancel()
    connection = MagicMock()

    with pytest.raises(QueryCancelledError):
        with cancellation.register_connection(connection):
            pytest.fail("Cancelled query connection should not be used")

    connection.interrupt.assert_not_called()


def test_cancel_interrupts_a_connection_while_operation_is_active():
    cancellation = QueryCancellation()
    interrupt_called = Event()
    connection = MagicMock()
    connection.interrupt.side_effect = interrupt_called.set
    operation_started = Event()

    def operation() -> None:
        with cancellation.register_connection(connection):
            operation_started.set()
            interrupt_called.wait(1)

    thread = Thread(target=operation)
    thread.start()
    assert operation_started.wait(1)

    cancellation.cancel()
    thread.join(timeout=1)

    assert interrupt_called.is_set()
    assert not thread.is_alive()
