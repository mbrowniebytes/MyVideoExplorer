from __future__ import annotations

import threading
import time


class SnowflakeIdGenerator:
    """Generate 64-bit snowflake IDs that are unique, positive, and time-ordered.

    ID layout (64-bit signed, always positive in practice):
        [1 sign bit][41 bits epoch_ms][10 bits worker_id][13 bits per-ms sequence]

    - Epoch: 2024-01-01T00:00:00Z (1704067200000 ms)
    - Worker ID: fixed 0 (one writing process per DuckDB database)
    - Per-ms sequence: 13-bit counter (0–8191 per millisecond)
    - Lock and sequence are shared across generator instances in this process.
    - A logical timestamp handles clock rollback and sequence overflow.

    Cross-process writers are unsupported; the worker ID and generator state are
    process-local. Across restarts, uniqueness assumes the system clock does not
    move backward to a millisecond that already produced IDs.
    """

    EPOCH_MS: int = 1704067200000  # 2024-01-01T00:00:00Z
    WORKER_ID: int = 0

    _SEQUENCE_BITS: int = 13
    _WORKER_BITS: int = 10
    _TIMESTAMP_BITS: int = 41

    _SEQUENCE_MASK: int = (1 << _SEQUENCE_BITS) - 1  # 8191

    _state_lock = threading.Lock()
    _last_timestamp = -1
    _sequence = 0

    def generate(self) -> int:
        """Generate a new unique snowflake ID."""
        generator = SnowflakeIdGenerator
        with generator._state_lock:
            now_ms = self._now_ms()
            timestamp = max(0, now_ms - generator.EPOCH_MS, generator._last_timestamp)

            if timestamp == generator._last_timestamp:
                if generator._sequence == generator._SEQUENCE_MASK:
                    timestamp += 1
                    generator._sequence = 0
                else:
                    generator._sequence += 1
            else:
                generator._sequence = 0

            generator._last_timestamp = timestamp
            return (
                (timestamp << (generator._SEQUENCE_BITS + generator._WORKER_BITS))
                | (generator.WORKER_ID << generator._SEQUENCE_BITS)
                | generator._sequence
            )

    @staticmethod
    def _now_ms() -> int:
        return int(time.time() * 1000)
