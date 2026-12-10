from __future__ import annotations

import time

from MyVideoExplorer.db.db_snowflake_id import SnowflakeIdGenerator


class TestSnowflakeIdGenerator:
    def test_generate_returns_positive_int(self) -> None:
        gen = SnowflakeIdGenerator()
        id_ = gen.generate()
        assert isinstance(id_, int)
        assert id_ > 0

    def test_generate_produces_unique_ids(self) -> None:
        gen = SnowflakeIdGenerator()
        ids = {gen.generate() for _ in range(1000)}
        assert len(ids) == 1000

    def test_generate_is_time_ordered(self) -> None:
        gen = SnowflakeIdGenerator()
        ids: list[int] = []
        for _ in range(50):
            ids.append(gen.generate())
            time.sleep(0.001)
        for i in range(1, len(ids)):
            assert ids[i] > ids[i - 1], (
                f"ID at index {i} ({ids[i]}) should be greater than {ids[i - 1]}"
            )

    def test_rapid_generation_produces_unique_ids(self) -> None:
        gen = SnowflakeIdGenerator()
        ids = [gen.generate() for _ in range(8192)]
        assert len(set(ids)) == 8192

    def test_sequence_bits_are_used(self) -> None:
        gen = SnowflakeIdGenerator()
        id1 = gen.generate()
        id2 = gen.generate()
        # Within the same millisecond, sequence should increment
        assert id2 > id1
        diff = id2 - id1
        assert diff == 1, f"Expected diff of 1 for same-ms IDs, got {diff}"

    def test_different_generators_may_collide(self) -> None:
        gen1 = SnowflakeIdGenerator()
        gen2 = SnowflakeIdGenerator()
        ids = set()
        for _ in range(100):
            ids.add(gen1.generate())
            ids.add(gen2.generate())
        # Two independent generators can collide since they share the same
        # worker_id and epoch — this is expected for a single-instance app.
        # The important property is that a single generator produces unique IDs.
        assert len(ids) >= 100

    def test_id_fits_in_64_bit_signed_int(self) -> None:
        gen = SnowflakeIdGenerator()
        max_int64 = 2**63 - 1
        id_ = gen.generate()
        assert id_ <= max_int64

    def test_epoch_constant(self) -> None:
        assert SnowflakeIdGenerator.EPOCH_MS == 1704067200000

    def test_worker_id_is_zero(self) -> None:
        assert SnowflakeIdGenerator.WORKER_ID == 0
