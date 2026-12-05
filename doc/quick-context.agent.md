# AI Context: MyVideoExplorer

> **CRITICAL RULE**: NEVER run `git add` or `git commit`.

## Quick reference

- Stack: Python 3.15, PySide6 6.12, DuckDB, pytest/pytest-qt, Ruff, ty.
- Run: `python -m MyVideoExplorer`
- Test: `pytest`
- Headless test: `$env:QT_QPA_PLATFORM='offscreen'; pytest`
- Lint/format: `ruff check .` then `ruff format --check .`
- Type check: `ty check`
- Local CI: `.\ci.ps1` or `bash ci.sh`

## Startup and composition

1. `src/MyVideoExplorer/__main__.py` delegates to `main.py`.
2. `main.py` exposes the thin `main()` launcher used by both module execution
   and the `myvideoexplorer` console script.
3. `app/app_main.py` creates `QApplication`, logging/settings, splash UI,
   `AppContainer`, and `App`; it runs the PySide6 asyncio event loop.
4. `app/app_container.py` is the composition root. It creates services, widgets,
   signal wiring, interaction handling, and operation workers.
5. `app/app.py` delegates UI construction and state initialization to
   `AppBuilder` and `AppStateHandler`.

Cross-feature communication uses `AppSignals` / `SignalRegistry`,
`AppController`, `AppSignalWiring`, and `AppInteractionHandler`. Keep widgets
self-contained and do not have them directly manipulate peers.

## Source layout

- `app/`: lifecycle, composition, state, controller, signals, and app wiring.
- `app_loading/`: startup splash and loading controller.
- `app_operations/`: app-level search/playlist sequencing, worker lifecycle,
  cancellation, stale-result suppression, and GUI-thread result dispatch.
- `db/`: DuckDB schemas, migrations, repositories, scanners, filters, and
  database workers. Filter catalog, tag catalog, and media databases are
  runtime data.
- `file_list/`, `image_list/`: table and poster/thumbnail media views.
- `folder_filter/`, `folder_list/`, `folder_nav/`: filter logic, folders, and
  navigation.
- `media_info/`, `media_info_section/`, `media_info_side/`,
  `media_info_tabs/`: metadata and right-side tabbed workspace.
- `media_nav_search/`: media navigation search criteria, chips, options, and
  widget.
- `compare/`: comparison models, services, worker, schema, and comparison tab.
- `tag_cloud/`: tag browsing, generation, and filtering.
- `video_player/`: Qt player integration and lifecycle.
- `settings/`: persisted settings, defaults, models, and dialogs.
- `theme/`: palettes, styles, icons, and application styling.
- `lang/`: localized text definitions.
- `utils/`: focused filesystem, filtering, logging, media, serialization, text,
  and UI helpers.
- `widgets/`: reusable Qt components.

Tests mirror the source under `test/`. Root integration tests and feature tests
belong beside the corresponding source package.

## Implementation rules

- Use dedicated snake-case modules and one primary class per file.
- Put `from __future__ import annotations` first in Python modules.
- Do not create __init__.py files.
- Use complete built-in type annotations and follow Ruff/ty.
- Use `pathlib.Path`; normalize application, filesystem, UI, and database paths
  with `/` separators, including on Windows.
- Offload scans, DB work, FFprobe, image processing, and other blocking work.
  Dispatch results back to the Qt GUI thread and stop/cancel workers on close.
- Use parameterized DuckDB queries. Keep SQL in DB-domain modules.
- Use `FileUtil.get_resource_path()` for bundled assets and migration/default
  resources.
- Test names: `test_{functionality}_{condition}_should_{expected_result}`.
- Write concise Google-style docstrings that explain purpose and why.

References: `doc/python-best-practices.agent.md`,
`doc/maintainability-review.agent.md`, `doc/development.md`.
