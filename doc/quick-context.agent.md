# AI Context: MyVideoExplorer

> **CRITICAL RULE**: NEVER run `git add` or `git commit`.

## Commands

Python 3.15 · PySide6 6.12 · DuckDB · pytest/pytest-qt · Ruff · ty

- Activate: `source .venv/Scripts/activate` or `.\.venv\Scripts\Activate.ps1`
- Run: `python -m MyVideoExplorer`
- Test: `pytest` (headless: `$env:QT_QPA_PLATFORM='offscreen'; pytest`)
- Check: `ruff check .`; `ruff format --check .`; `ty check`
- CI: `.\ci.ps1` (or `bash ci.sh`)

## Architecture

- Entry: `__main__.py` → `main.py` → `app/app_main.py`; `AppContainer` composes dependencies, and `AppBuilder` / `AppStateHandler` build and initialize `App`.
- `AppSignals` / `SignalRegistry`, `AppController`, `AppSignalWiring`, and `AppInteractionHandler` coordinate features. Keep widgets self-contained; don't manipulate peer widgets directly.
- UI: left folder navigation/filtering; right `media_info_tabs` workspace for media (`file_list`, `image_list`), metadata (`media_info*`, `tag_cloud`), and settings.
- `app_operations/` sequences searches/playlists and manages workers, cancellation, stale results, and GUI-thread dispatch. Offload blocking work and stop/cancel workers on close.
- `db/` contains DuckDB schemas, migrations, repositories, scanners, filters, and workers. Filter, tag, and media databases are runtime data. Saved filters and cached per-folder counts live in `filter_catalog.db`; manual filters also store ordered video identities/relative paths. Scans flag stale manual entries; **Refresh filter** reconciles them.
- `db/filters/` groups saved-filter APIs and collaborators: `DbFilters` is the facade for groups, manual ordering, export snapshots, and refresh; `DbFilter` retains query/matching entry points and delegates SQL construction to `FilterQueryBuilder`.

## Package map

- `app/`, `app_loading/`: lifecycle, composition, state, startup.
- `compare/`: comparison models, services, worker, schema, tab.
- `reports/`: CSV compare-report export (`write_media_compare_report` atomic via temp file + replace, batched `fetchmany`) and `MediaCompareReportWorker` (`QThread`) to generate it off the GUI thread.
- `file_list/`, `image_list/`: table and poster/thumbnail views.
- `folder_filter/`, `folder_list/`, `folder_nav/`: folder filtering and navigation.
- `media_info/`, `media_info_section/`, `media_info_side/`, `media_info_tabs/`: metadata workspace.
- `media_nav_search/`: navigation search criteria, chips, options, widget.
- `settings/`: shared preferences infrastructure, with `filters/` and `media/` feature packages; `tag_cloud/`, `theme/`, and `video_player/` own tags, styling, and playback.
- `lang/`, `utils/`, `widgets/`: localization, helpers, reusable Qt components.
- Tests mirror `src/` under `test/`; place integration tests near the relevant package.

## Conventions

- One primary class per snake-case module; don't create `__init__.py` files.
- Intentional exception: `LangEn` centralizes feature-grouped English strings because English is the only supported language; preserve its nested `LangEn.ui.<feature>` attribute contract.
- Start Python modules with `from __future__ import annotations`; use complete built-in type hints and follow Ruff/ty.
- Use `pathlib.Path`; format application, filesystem, UI, and DB paths with `/` on every OS.
- Parameterize DuckDB queries and keep SQL in DB-domain modules. Use `FileUtil.get_resource_path()` for bundled assets and migration/default resources.
- Test names: `test_{functionality}_{condition}_should_{expected_result}`. Use concise Google-style docstrings focused on purpose/why.

References: `doc/python-best-practices.agent.md`, `doc/maintainability-review.agent.md`, `doc/development.md`.
