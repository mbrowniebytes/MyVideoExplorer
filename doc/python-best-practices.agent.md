# Python 3.15 and PySide6 6.12 Development Practices

> **CRITICAL RULE**: NEVER run `git add` or `git commit`.

Use these rules for MyVideoExplorer. When they conflict with generic examples,
follow the project conventions below and `doc/quick-context.agent.md`.

## Project configuration

- Runtime: Python `3.15`; GUI: PySide6 `6.12`; database: DuckDB.
- Source is under `src/MyVideoExplorer/`; tests mirror it under `test/`.
- Ruff uses Python target `py315`, 88-character formatting, and the rules in
  `pyproject.toml`.
- Type checking uses ty; pytest uses pytest-qt and `QT_QPA_PLATFORM=offscreen`
  for headless Qt tests.

## Structure and imports

- Use a dedicated snake-case module for each primary class.
- Class names use `PascalCase`; functions, methods, constants, and module names
  use the repository's existing convention.
- Start Python modules with `from __future__ import annotations`.
- Do not create __init__.py files.
- Imports belong at the top, in standard-library, third-party, and local
  `MyVideoExplorer.*` groups.
- Do not add inline or conditional imports for optional code paths.

```python
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QWidget

from MyVideoExplorer.app.app_signals import AppSignals
from MyVideoExplorer.utils.filesystem.file_util import FileUtils
```

## Types

- Annotate public and private function arguments and return values completely.
- Prefer built-in generics: `list[str]`, `dict[str, object]`,
  `tuple[int, ...]`, and `set[Path]`.
- Use `X | None`, not `Optional[X]`.
- Prefer protocols or narrow domain types where they clarify boundaries.
- Do not add casts or `Any` to silence ty; fix the actual model or narrowing
  issue.
- Use `ExceptionGroup` only where multiple independent cleanup or startup
  failures need to be preserved.

## Qt and threading

- Keep widgets responsible for their own UI state.
- Communicate across widgets through `AppSignals` / `SignalRegistry`,
  `AppController`, or explicit constructor callbacks.
- Put background coordination in `app_operations/`; keep DB execution in its
  DB-domain service or worker.
- Never run directory scans, DuckDB queries, FFprobe, image/video processing,
  or substantial file I/O on the Qt GUI thread.
- Let a worker emit progress and result/error signals; dispatch application
  changes onto the Qt thread, suppress stale results, and define cancellation.
- Use Qt parents for widgets and layouts where ownership should follow the
  window/widget hierarchy.
- Shutdown/cancel operation and scan workers before application resource
  release. Preserve partial initialization cleanup.
- Qt signals and callbacks should use complete annotations and should not expose
  mutable UI state as if it were thread-safe.

## Files and paths

- Prefer `pathlib.Path` over `os.path`.
- Use `FileUtils` and `FileUtil.get_resource_path()` for shared normalization
  and packaged resources.
- Keep filesystem, database, settings, and UI path values POSIX-normalized:
  use `Path.as_posix()` and forward `/` separators, including on Windows.
- Use `casefold()` only for comparisons that intentionally ignore path case.
- Make resource lookup work in source runs and PyInstaller builds.

## DuckDB and data

- Put SQL parameter values in a parameter sequence and use `?` placeholders.
- Never interpolate user, folder, filter, tag, or file values into SQL text.
- Keep migrations under `src/MyVideoExplorer/db/migrations/`.
- Prefer concise domain repository methods over shared SQL helper abstraction
  unless multiple callers share the exact behavior.
- Runtime databases and migrations may differ: inspect the DB module and migration
  before changing schema or catalog assumptions.

## Errors and logging

- Log through `LogUtil` for application behavior; use the startup emergency
  logger only for logging failures or top-level startup handling.
- Catch a specific exception when behavior differs. Do not use broad catches
  merely to suppress failures.
- At lifecycle boundaries, aggregate independent cleanup failures and add notes
  where the original traceback would otherwise be lost.

## Tests

- Use pytest, pytest-qt, pytest-asyncio, and `tmp_path`.
- Mirror source paths under `test/`, for example
  `src/MyVideoExplorer/db/db_filter.py` and
  `test/db/test_db_filter.py`.
- Prefer behavior-based names:
  `test_{functionality}_{condition}_should_{expected_result}`.
- Use `qtbot` for widgets and signal behavior; use an offscreen platform for
  headless runs.
- Unit-test pure logic without constructing the full application. Integration
  tests may use temporary databases and the pytest-qt application fixture.
- Tests must verify cancellation, stale-result suppression, shutdown, and
  GUI-thread result dispatch when those behaviors changed.

## Quality and verification

```text
ruff check --fix
ruff format
ty check
pytest
.\ci.ps1
```

Use `ruff format --check` and `pytest` under headless CI:

```text
$env:QT_QPA_PLATFORM = "offscreen"
pytest
```

CI also runs the lint, type, and test checks in
`.github/workflows/ci.yaml`.
