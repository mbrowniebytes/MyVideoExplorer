from __future__ import annotations

import gc
import threading
import weakref

from MyVideoExplorer.db.db_migrations import DbMigrations
from MyVideoExplorer.db.db_tags import DbTags


def _clear_registries() -> None:
    with DbTags._tag_update_locks_guard:
        DbTags._tag_update_locks.clear()
    with DbMigrations._migration_locks_guard:
        DbMigrations._migration_locks.clear()


def test_tag_update_lock_registry_should_discard_entries_for_collected_locks(
    tmp_path,
) -> None:
    _clear_registries()
    from MyVideoExplorer.utils.filesystem.file_util import FileUtils

    path_utils = FileUtils()
    db_path = tmp_path / "tag_catalog.db"
    store = DbTags.__new__(DbTags)
    store.path_utils = path_utils
    store.db_path = db_path

    first_lock = store._get_tag_update_lock()
    key = path_utils.path_identity(path_utils.resolve_path(str(db_path)))
    with DbTags._tag_update_locks_guard:
        reference = DbTags._tag_update_locks[key]
    assert reference() is first_lock

    # Registry stays correct while the lock is alive: same lock returned.
    assert store._get_tag_update_lock() is first_lock

    # Once no outside references remain, the finalize callback drops the entry.
    del first_lock
    gc.collect()
    with DbTags._tag_update_locks_guard:
        assert key not in DbTags._tag_update_locks

    # And a fresh lock is issued afterwards.
    assert isinstance(store._get_tag_update_lock(), type(threading.RLock()))


def test_migration_lock_registry_should_discard_entries_for_collected_locks() -> None:
    _clear_registries()

    resolved = "C:/virtual/tag_catalog.db"
    first_lock = DbMigrations._get_migration_lock(resolved)
    assert isinstance(first_lock, type(threading.Lock()))

    del first_lock
    gc.collect()
    with DbMigrations._migration_locks_guard:
        assert resolved not in DbMigrations._migration_locks

    fresh = DbMigrations._get_migration_lock(resolved)
    assert isinstance(fresh, type(threading.Lock()))
    # Concurrent accesses share one lock while it is referenced.
    held = DbMigrations._get_migration_lock(resolved)
    assert held is fresh
    assert isinstance(weakref.ref(held)(), type(threading.Lock()))
