from __future__ import annotations

import time

from MyVideoExplorer.app.app_signals_model import SignalPayload


def test_signal_payload_timestamp_should_be_fresh_and_timezone_aware():
    first = SignalPayload(data=None, sender="test")
    time.sleep(0.001)
    second = SignalPayload(data=None, sender="test")

    assert first.timestamp.tzinfo is not None
    assert second.timestamp.tzinfo is not None
    assert second.timestamp > first.timestamp
