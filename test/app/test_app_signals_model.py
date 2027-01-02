from __future__ import annotations

from MyVideoExplorer.app.signal_payload import SignalPayload


def test_signal_payload_timestamp_should_be_timezone_aware():
    payload = SignalPayload(data=None, sender="test")

    assert payload.timestamp.tzinfo is not None
