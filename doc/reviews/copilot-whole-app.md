# Whole-App Maintainability Review

Coverage: partial
Implementation status: `doc/reviews/copilot-implementation.md`

## Coverage accounting

- Source inventory: 167 production Python files across 21 immediate source
  packages under `src/MyVideoExplorer/`.
- Test inventory: 114 test Python files under `test/`, with most feature
  packages mirrored by source.
- Direct integration reads: entry/lifecycle, composition, controller/state,
  signal registry and payload model, signal wiring, app-operation workers,
  database filtering/search, settings state, compare paging, media navigation,
  image discovery, video playback, theme modules, and shared path utilities.
- Direct test reads/sampling: app lifecycle and operations, compare model,
  database filters/workers, settings, media search, image discovery, and test
  fixtures.
- Current quality gates: `.venv` Ruff lint passed; Ruff format check passed;
  ty check passed; headless pytest passed.
- Historical inputs: existing Copilot implementation and synthesis files were
  used for navigation and resolution history, not as evidence for new findings.
- Per-folder reports: 0 folder reports exist under `doc/reviews/folders/`.
- Omitted: full file-by-file review of every 167-file package, desktop smoke
  testing, and complete test-body coverage audit.

## Cross-app findings

### [X] [P2] Comparison result paging performs DuckDB I/O on the Qt GUI thread

- Evidence: `src/MyVideoExplorer/compare/compare_model.py:649-671`
- Related folder reports: no completed per-folder report exists.
- Observation and why it crosses boundaries: `_load_page()` opens a DuckDB
  connection, executes count/page queries, and fetches rows in the table model
  constructor or during paging, sorting, filtering, and search actions. The
  separate `CompareWorker` previously handled whole-database comparison but not
  these subsequent model reads. This item is now resolved by the
  `ComparePageWorker`; count/page I/O executes outside the Qt GUI thread with
  stale-request and close-time cancellation.
- Suggested improvement and trade-offs: Move page/count loading behind a small
  comparison paging worker or `CompareWorker`-family dispatcher. Return an
  immutable row/count payload, use generation/request checks to suppress stale
  pages, and preserve visible query errors. This improves responsiveness but
  adds worker ownership, cancellation, and result-order tests.
- Affected callers and regression risks: `compare_tab.py`, table sorting,
  filtering, search, pagination, and close-time shutdown. Risk is stale or
  out-of-order pages replacing the currently visible query.
- Focused validation: Extend compare-model/tab tests with worker-thread
  execution, stale-page suppression, cancellation, query failures, and close
  lifecycle coverage.

### [X] [P2] Repeated broad data contracts weaken cross-feature type safety

- Evidence: `src/MyVideoExplorer/settings/settings_state.py:48-87`,
  `src/MyVideoExplorer/db/db_filters.py:31-44`,
  `src/MyVideoExplorer/app_operations/app_operation_coordinator.py:105-172`,
  `src/MyVideoExplorer/app/app_signals_model.py:14-29`
- Related folder reports: no completed per-folder report exists.
- Observation and why it crosses boundaries: Settings, saved filters,
  operation results, and signal payloads use `dict[str, Any]`, `Any`, or generic
  payload data. Several boundaries preserve compatibility but ty cannot verify
  required fields or value types across settings, persistence, UI, and workers.
  This item is resolved for app-operation payloads and saved-filter catalog
  naming; legacy settings and Qt payload dictionaries remain adaptation
  boundaries.
- Suggested improvement and trade-offs: Add a few focused typed contracts:
  settings/saved-filter records, search/playlist results, and signal payload
  values. Keep JSON and legacy adapters at the persistence/Qt edges rather than
  spreading casts through feature code. Migration will add adapter code but will
  reduce producer/consumer drift.
- Affected callers and regression risks: settings tabs, saved-filter
  persistence, media search, playlist assembly, and signal consumers. Regressions
  would most likely appear as missing keys or changed serialized value types.
- Focused validation: Add malformed-legacy and round-trip tests for every
  migrated contract, and make ty detect missing/invalid fields at producers and
  consumers.

### [X] [P2] App-operation result dispatch relies on `object` plus casts

- Evidence:
  `src/MyVideoExplorer/app_operations/app_operation_coordinator.py:237-243`,
  `src/MyVideoExplorer/app_operations/app_operation_dispatcher.py:29-40`
- Related folder reports: no completed per-folder report exists.
- Observation and why it crosses boundaries: Qt result signals carry `object`;
  the coordinator casts search and playlist payloads back to tuple aliases after
  dispatch. This is an effective runtime bridge, but the request-specific result
  shape is not constrained by the dispatcher.
- Suggested improvement and trade-offs: Use explicit immutable search/playlist
  result dataclasses or a generic bounded result protocol with typed handlers.
  Preserve request ID and cancellation outside the payload contract. Adapter
  code may be needed for Qt signals.
- Affected callers and regression risks: stale-result suppression, search
  invalidation, playlist assembly, error callbacks, and worker shutdown.
- Focused validation: Add wrong-type payload or invariant tests plus stale,
  shutdown, search, and playlist coverage.

### [X] [P3] Module convention and media-path identity drift remain

- Evidence: `src/MyVideoExplorer/main.py`,
  `src/MyVideoExplorer/app/app_signals.py`,
  `src/MyVideoExplorer/settings/settings_media_db.py:7-11`,
  `src/MyVideoExplorer/utils/filesystem/file_util.py:62-132`
- Related folder reports: no completed per-folder report exists.
- Observation and why it crosses boundaries: The review inventory found 37
  production modules without the project-required
  `from __future__ import annotations`. `same_media_database_path()` also
  reimplemented path resolution and case normalization instead of delegating to
  `FileUtils.path_identity()`. This item is resolved across the production
  source inventory and the media database helper.
- Suggested improvement and trade-offs: Adopt the project convention in touched
  modules and route media database identity through the shared path helper.
  These are low-cost consistency fixes, but they should be applied in bounded
  batches to avoid noisy unrelated diffs.
- Affected callers and regression risks: entry and composition modules,
  database rename/validation, Windows/POSIX path cases, symlinks, and missing
  destination files.
- Focused validation: Ruff/ty on touched files plus path identity tests across
  Windows/POSIX, case differences, symlinks, and missing files.

## Deduplicated folder findings

- `compare/`: comparison paging is the clearest remaining UI-facing synchronous
  DuckDB boundary observed in this pass. This is now resolved by
  `ComparePageWorker`.
- `settings/` and `db/`: settings/filter persistence and operation assembly share
  broad dictionary shapes and casts; stable operation and saved-filter aliases
  are now named, while legacy settings payloads remain compatibility boundaries.
- `app_operations/`: the operation lifecycle and cancellation implementation are
  cohesive, and search/playlist payloads now use immutable result dataclasses.
- `utils/filesystem/`: shared path identity is established and covered; the
  media database helper now delegates to the shared implementation.
- `app/`, `app_loading/`, `folder_filter/`, `media_nav_search/`, `image_list/`,
  `video_player/`, `theme/`, and selected `db/` and `utils/` boundaries show
  evidence of workerization, cancellation, stale-result suppression, or close
  lifecycle handling.

## Positive maintainability observations

- Startup/composition and shutdown boundaries are explicit: entry delegates to
  `app_main.run()`, `AppContainer` owns construction, `AppBuilder` owns layout,
  and `AppStateHandler` owns startup state.
- App search, filter reads, image discovery, FFprobe, database scans, and media
  comparison distinguish worker work from UI callbacks.
- Worker cancellation and stale-request mechanisms are present across app
  operations, filters, images, and database paths.
- Shared path, filter criterion, genre, theme style, and test fixture utilities
  reduce repeated logic in several feature areas.
- The current 977-test class suite behavior, plus Ruff, formatting, and ty,
  passed in the headless review pass.

## Omitted integration areas

- Full file-by-file review of every inventoried feature package.
- Desktop smoke testing of window resize, external players, splash lifecycle,
  file dialogs, and OS-specific launching.
- Complete test-body audit, representative database scaling benchmarks, and
  large-scale comparison paging benchmark.
- Per-folder report reconciliation: no completed folder reports exist, so folder
  findings in this synthesis are direct samples only, not 21-folder reports.

## Conclusion

Coverage is partial: 21 feature packages and 167 source files are inventoried,
but no per-folder reports exist and the full source/test bodies were not
reviewed. The resolved implementation priorities are comparison paging
workerization, named operation/filter contracts, and module/path convention
cleanup.

The highest-value future work is creating completed per-folder reports for the
unreconciled 21-package inventory, followed by direct desktop smoke and
test-body coverage. The repository currently has a clean Ruff, formatting, ty,
and headless test result, so remaining whole-app review work is coverage depth
rather than observed quality-tool failures.
