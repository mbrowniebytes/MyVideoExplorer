from __future__ import annotations

import threading

from MyVideoExplorer.db.filters.db_filter_worker import DbFilterWorker


def test_filter_worker_runs_operation_off_the_gui_thread(qtbot):
    gui_thread_id = threading.get_ident()
    worker = DbFilterWorker(
        3,
        lambda _cancellation: threading.get_ident(),
    )

    with qtbot.waitSignal(worker.completed) as result:
        worker.start()

    assert result.args[0] == 3
    assert result.args[1] != gui_thread_id


def test_filter_worker_cancelled_before_completion_should_discard_result(qtbot):
    operation_started = threading.Event()
    allow_operation_to_return = threading.Event()
    results: list[object] = []
    worker = DbFilterWorker(
        4,
        lambda _cancellation: (
            operation_started.set(),
            allow_operation_to_return.wait(2),
            "stale",
        )[-1],
    )
    worker.completed.connect(lambda *_args: results.append("completed"))
    worker.start()

    assert operation_started.wait(1)
    worker.cancel()
    allow_operation_to_return.set()
    assert worker.wait(1000)
    assert results == []
