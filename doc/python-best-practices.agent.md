# Python 3.15 / PySide6 6.12 Practices

> **CRITICAL RULE**: NEVER run `git add` or `git commit`.

Apply these rules to MyVideoExplorer; for architecture and commands, see
`doc/quick-context.agent.md`.

## Project configuration

- Ruff targets Python `py315`, uses 88-character formatting, and follows
  `pyproject.toml`.

## Structure and imports

- Use one primary class per snake-case module; classes are `PascalCase`.
- Start modules with `from __future__ import annotations`; 
- keep imports at the top, grouped by standard library, third party, and local modules. 
- No conditional imports or `__init__.py` files.
- Do not add backward compatible imports, just use direct new imports

## Types

- Fully annotate function arguments and returns; prefer built-in generics and
  `X | None`.
- Use protocols or narrow domain types when they clarify boundaries. Fix model
  or narrowing issues instead of silencing ty with casts or `Any`.
- Use `ExceptionGroup` only to preserve multiple independent cleanup/startup
  failures.

## Qt and threading

- Widgets own their UI state; coordinate across them through app signals,
  `AppController`, or constructor callbacks.
- Keep background coordination in `app_operations/` and DB execution in its
  domain service/worker. Keep scans, queries, FFprobe, media processing, and
  substantial I/O off the GUI thread.
- Workers report progress/results/errors; dispatch UI changes on the Qt thread,
  suppress stale results, and support cancellation. Stop workers before
  releasing resources and clean up partial initialization.
- Use Qt parents for ownership. Fully annotate signals/callbacks; don't treat
  mutable UI state as thread-safe.

## Files and paths

- Prefer `pathlib.Path`; use `FileUtils` for shared normalization and
  `FileUtil.get_resource_path()` for bundled resources.
- Format filesystem, database, settings, and UI paths with `/` on every OS.
  Use `casefold()` only for intentionally case-insensitive path comparisons.
- Ensure resource lookup works in source runs and PyInstaller builds.

## DuckDB and data

- Keep SQL in DB-domain modules; parameterize values with `?` placeholders and
  never interpolate user or file data into SQL.
- Keep migrations in `src/MyVideoExplorer/db/db_migrations.py`. Check both
  runtime DB code and migrations before changing schema/catalog assumptions.
- Prefer domain repository methods; share SQL helpers only for identical
  behavior used by multiple callers.

## Errors and logging

- Use `LogUtil` for application behavior; reserve the emergency logger for
  logging failures and top-level startup handling.
- Catch specific exceptions when handling differs; don't suppress failures with
  broad catches. At lifecycle boundaries, preserve independent cleanup errors
  and traceback context.

## Tests

- Mirror `src/` under `test/`; use behavior-based names:
  `test_{functionality}_{condition}_should_{expected_result}`.
- Test pure logic without the full app; use `qtbot` for widgets/signals and
  temporary databases for integration tests.
- When changed, cover cancellation, stale-result suppression, shutdown, and
  GUI-thread dispatch.

## Quality and verification

Use the verification commands in `doc/quick-context.agent.md` and
`.github/workflows/ci.yaml` for the project checks.
