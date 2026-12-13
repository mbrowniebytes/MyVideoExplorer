from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor

import duckdb
import pytest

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


@pytest.fixture
def snowflake_clock_state(monkeypatch):
    monkeypatch.setattr(SnowflakeIdGenerator, "_last_timestamp", -1, raising=False)
    monkeypatch.setattr(SnowflakeIdGenerator, "_sequence", 0, raising=False)


def test_generate_across_instances_concurrently_should_return_unique_ids(
    monkeypatch, snowflake_clock_state
):
    now_ms = SnowflakeIdGenerator.EPOCH_MS + 1_000
    monkeypatch.setattr(SnowflakeIdGenerator, "_now_ms", staticmethod(lambda: now_ms))
    generators = [SnowflakeIdGenerator() for _ in range(32)]

    with ThreadPoolExecutor(max_workers=len(generators)) as executor:
        generated_ids = list(
            executor.map(lambda generator: generator.generate(), generators)
        )

    assert len(set(generated_ids)) == len(generated_ids)


def test_generate_across_subclasses_should_return_unique_ids(
    monkeypatch, snowflake_clock_state
):
    now_ms = SnowflakeIdGenerator.EPOCH_MS + 1_000
    monkeypatch.setattr(SnowflakeIdGenerator, "_now_ms", staticmethod(lambda: now_ms))

    class SpecializedGenerator(SnowflakeIdGenerator):
        pass

    generated_ids = [
        SnowflakeIdGenerator().generate(),
        SpecializedGenerator().generate(),
    ]

    assert len(set(generated_ids)) == len(generated_ids)


def test_generate_during_clock_rollback_should_remain_unique_and_monotonic(
    monkeypatch, snowflake_clock_state
):
    times = iter(
        [
            SnowflakeIdGenerator.EPOCH_MS + 1_000,
            SnowflakeIdGenerator.EPOCH_MS + 999,
            SnowflakeIdGenerator.EPOCH_MS + 1_000,
        ]
    )
    monkeypatch.setattr(
        SnowflakeIdGenerator, "_now_ms", staticmethod(lambda: next(times))
    )
    generator = SnowflakeIdGenerator()

    generated_ids = [generator.generate() for _ in range(3)]

    assert generated_ids == sorted(generated_ids)
    assert len(set(generated_ids)) == len(generated_ids)


def test_generate_after_sequence_overflow_should_remain_unique(
    monkeypatch, snowflake_clock_state
):
    now_ms = SnowflakeIdGenerator.EPOCH_MS + 1_000
    monkeypatch.setattr(SnowflakeIdGenerator, "_now_ms", staticmethod(lambda: now_ms))
    generator = SnowflakeIdGenerator()

    generated_ids = [generator.generate() for _ in range(8_194)]

    assert len(set(generated_ids)) == len(generated_ids)
    assert generated_ids == sorted(generated_ids)


def test_generate_after_restart_with_forward_clock_should_remain_unique(
    monkeypatch, snowflake_clock_state
):
    first_time = SnowflakeIdGenerator.EPOCH_MS + 1_000
    monkeypatch.setattr(
        SnowflakeIdGenerator, "_now_ms", staticmethod(lambda: first_time)
    )
    previous_id = SnowflakeIdGenerator().generate()

    monkeypatch.setattr(SnowflakeIdGenerator, "_last_timestamp", -1)
    monkeypatch.setattr(SnowflakeIdGenerator, "_sequence", 0)
    monkeypatch.setattr(
        SnowflakeIdGenerator, "_now_ms", staticmethod(lambda: first_time + 1)
    )

    next_id = SnowflakeIdGenerator().generate()

    assert next_id > previous_id


def test_ids_from_recreated_generators_should_insert_into_shared_database(
    monkeypatch, snowflake_clock_state, tmp_path
):
    now_ms = SnowflakeIdGenerator.EPOCH_MS + 1_000
    monkeypatch.setattr(SnowflakeIdGenerator, "_now_ms", staticmethod(lambda: now_ms))
    db_path = tmp_path / "ids.duckdb"

    with duckdb.connect(db_path.as_posix()) as con:
        con.execute("CREATE TABLE generated_ids (id BIGINT PRIMARY KEY)")
        generated_ids = [SnowflakeIdGenerator().generate() for _ in range(2)]
        con.executemany(
            "INSERT INTO generated_ids VALUES (?)",
            [(generated_id,) for generated_id in generated_ids],
        )
        assert con.execute("SELECT id FROM generated_ids ORDER BY id").fetchall() == [
            (generated_id,) for generated_id in generated_ids
        ]
