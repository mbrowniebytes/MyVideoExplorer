# Copilot Maintainability Review Checklist

Status: complete

## Whole-app review checkpoint

- Review plan:
  1. Reconcile source/test inventory and direct coverage with the current
     checkout; keep the synthesis partial unless every feature folder has a
     current completed report.
  2. Target entry, lifecycle, composition, signal, operation, database,
     settings, media navigation, metadata, comparison, player, theme, and
     shared utility boundaries.
  3. Verify only evidence-backed findings against current source and tests;
     record package-level coverage and independent cross-app risks.
  4. Update `doc/reviews/copilot-whole-app.md` with coverage accounting,
     findings, omitted areas, and a highest-value next action.
  5. Preserve this tracker as the sole unresolved checklist. Do not implement
     application code or run `git add` / `git commit`.
- Active review work: `[X]` reconstructed a current partial whole-app synthesis
  and reconcile the 21 feature/package folders against direct source and test
  evidence.
- Current quality gate checkpoint: `.venv` Ruff lint passed, Ruff formatting
  passed, `.venv` ty check passed, and the headless pytest suite passed.
- Coverage is partial. The current source inventory contains 21 immediate
  feature folders, 159 production Python files, and 107 test Python files.
- A full test run is now verified: `ci.ps1 test` passed 959 tests. Focused
  follow-up suites also passed for image discovery, logging, settings, tags,
  media search, and theme/style changes. No test failure is a finding in this
  continuation checkpoint.
- Repeated inline icon/progress styles were consolidated into the theme style
  modules; the remaining Settings UI theme-color/preset controls remain a
  separate UX design decision, not an implemented application finding.
- Image and poster discovery are now worker-backed for both folder and item
  selection, with stale-generation and close-time cancellation.
- Development-mode logging now emits to one reused stdout stream handler,
  while production configuration does not add a console handler. `ci.ps1 test`
  dispatch was corrected to support its documented `test` mode.
- This pass directly reviewed application entry/lifecycle, composition,
  controller/state, signal registry, query worker/dispatcher, saved-filter
  refresh/import, database filtering, filter preview, recursive video
  discovery, shared path utilities, and app-controller tests.
- The first query-worker cancellation item was implemented and verified in a
  follow-up pass: cancellation now propagates through search and playlist
  operations, interrupts active DuckDB connections, and uses a safe wait
  fallback after the shutdown grace timeout. Focused app, utility, database
  filter, and media-search tests passed; the full `test/app` suite passed.
  `ruff` and `ty check` passed for the changed code.
- The active DuckDB interrupt was verified against a long-running range query.
  The first integration probe used an invalid range-column name and failed
  before query execution; the corrected probe confirmed an
  `duckdb.InterruptException` and prompt thread termination.
- Startup and cleanup exception safety is implemented and verified:
  application/container/state-handler shutdown is idempotent, partial
  construction and pre-container logger cleanup are handled, and cleanup or
  logging failures do not replace the original startup exception. The focused
  app and startup-failure suite passed (68 tests); `ty check`, Ruff, formatting,
  and `git diff --check` passed.
- Remaining test-suite coverage and full-file review remain incomplete.
- No `doc/reviews/folders/` reports exist in the checkout. Historical Lumo
  documents were used for navigation and comparison, not as revalidation.
- Preserve all unrelated worktree changes. Never run `git add` or `git commit`.

## Unresolved review work

No unresolved implementation items remain in the canonical Copilot checklist.

## Completed work

- [x] [P3] Normalize module and path conventions across remaining drift.
  Added `from __future__ import annotations` to every production Python module
  that omitted it. Updated `same_media_database_path()` to delegate to
  `FileUtils.path_identity()` instead of `resolve()` plus `os.path.normcase`.
  Added a shared identity compatibility test.
  Evidence: `src/MyVideoExplorer/`,
  `src/MyVideoExplorer/settings/settings_media_db.py`,
  `test/settings/test_media_db_name.py`.
  Validation: no production module remains without the future import; focused
  media database/path suite passed; Ruff, formatting, and ty pass.

- [x] [P2] Replace repeated unbounded operation payloads and name saved-filter
  persistence shapes. Added immutable `SearchOperationResult` and
  `PlaylistOperationResult` dataclasses and removed tuple casting from the
  app-operation coordinator. Added named `SavedFilterRecord` and
  `ManualFilterItem` aliases at the filter catalog boundary; legacy JSON
  dictionaries remain accepted at persistence/import adapters.
  Evidence: `src/MyVideoExplorer/app_operations/app_operation_result.py`,
  `src/MyVideoExplorer/app_operations/app_operation_coordinator.py`,
  `src/MyVideoExplorer/db/models/saved_filter.py`,
  `src/MyVideoExplorer/db/db_filters.py`,
  `test/app_operations/test_app_operation_coordinator.py`.
  Validation: operation, database-filter, filter-import, and folder-filter
  suites passed; ty and Ruff pass.

- [x] [P2] Workerize `CompareTableModel._load_page()` and protect paged DuckDB
  reads from stale or close-time results. Added `ComparePageWorker` for count
  and page queries, request-ID stale-result suppression, DuckDB connection
  interruption, and model/tab close cancellation. Added initial synchronous
  loading compatibility and a page-loaded signal for pagination updates.
  Evidence: `src/MyVideoExplorer/compare/compare_worker.py`,
  `src/MyVideoExplorer/compare/compare_model.py`,
  `src/MyVideoExplorer/compare/compare_tab.py`,
  `test/compare/test_compare_model.py`,
  `test/compare/test_compare_tab.py`.
  Validation: compare model/tab suites pass; added stale supersession and
  shutdown coverage. Ruff and `ty check` pass.

- [x] [P2] Consolidate repeated inline icon/progress styles.
  Added shared transparent-icon, colored-close-icon, and transparent-progress
  QSS helpers in `theme/style/`. Replaced repeated tag/search/delete/button
  literals and the Settings Filters bulk progress literal. Dynamic tag colors
  remain parameters; Settings UI theme-color/preset controls require a separate
  UX confirmation pass before implementation.
  Evidence: `src/MyVideoExplorer/theme/style/style_button.py`,
  `src/MyVideoExplorer/theme/style/style_progress_bar.py`,
  `src/MyVideoExplorer/theme/theme.py`,
  `src/MyVideoExplorer/tag_cloud/tag_cloud_widget.py`,
  `src/MyVideoExplorer/tag_cloud/tag_picker_dialog.py`,
  `src/MyVideoExplorer/folder_list/media_nav_search_widget.py`,
  `src/MyVideoExplorer/settings/settings_filter_tab.py`.
  Validation: settings, tag, media-navigation, and theme suites passed
  (174 tests). Ruff, `ty check`, formatting, and `git diff --check` passed.

- [x] [P2] Route item and folder image discovery through the shared worker.
  `ImageList._load_folder_images()` and `update_image_from_folder()` now share
  `_start_image_scan()`. Direct synchronous `get_images_from_folder()` callers
  are eliminated from UI code; the remaining call is confined to the
  `ImageScanWorker`.
  Evidence: `src/MyVideoExplorer/image_list/image_list.py`,
  `src/MyVideoExplorer/image_list/image_scan_worker.py`.
  Validation: image-list, image-preview, and image-view suites passed
  (47 tests). Ruff, `ty check`, formatting, and `git diff --check` passed.

- [x] [P2] Worker-wrap image/poster discovery.
  Folder image discovery now runs through `ImageScanWorker` rather than
  synchronously in `ImageList.update_image_from_folder`. Requests carry a
  generation number and cooperative cancellation event, preventing stale folder
  results from replacing newer UI state. Close-time cancellation is available
  through `close_image_scans`.
  Evidence: `src/MyVideoExplorer/image_list/image_scan_worker.py`,
  `src/MyVideoExplorer/image_list/image_list.py`.
  Validation: image-list, image-preview, and image-view suites passed
  (46 tests). Ruff, `ty check`, formatting, and `git diff --check` passed.

- [x] [P3] Consolidate the duplicate genre vocabulary and assess path helpers.
  The shared presentation genres now live in `utils/media_constants.py` and are
  reused by settings and folder filtering. `FileUtils` remains in
  `utils/file_util.py`: existing path identity/containment responsibilities are
  cohesive and already covered across Windows/POSIX, symlink, and filesystem
  callers, so splitting a compatibility module was not justified.
  Evidence: `src/MyVideoExplorer/utils/media_constants.py`,
  `src/MyVideoExplorer/settings/settings_filter_tab.py`,
  `src/MyVideoExplorer/folder_filter/folder_filter.py`,
  `src/MyVideoExplorer/utils/file_util.py`,
  `test/utils/test_file_util.py`.
  Validation: utility, folder-filter, and settings-filter suites passed
  (121 tests). Shared genre and Windows/POSIX path identity coverage passed.
  Ruff, `ty check`, formatting, and `git diff --check` passed.

- [x] [P3] Replace duplicated filter contracts with a stable focused type.
  Added `FilterValue` and read-only `FilterCriterion` mapping contracts in the
  filter-criteria utility. Database filter/query, saved-filter persistence,
  folder-filter collection/matching, and app playlist assembly now consume the
  shared focused contract while preserving legacy dictionary and serialized
  representations. A broad player-config dataclass migration was not forced
  because current persistence/UI use is dict-shaped and would exceed this
  specific boundary fix.
  Evidence: `src/MyVideoExplorer/utils/filter_criteria_value.py`,
  `src/MyVideoExplorer/db/db_filter.py`,
  `src/MyVideoExplorer/db/db_filters.py`,
  `src/MyVideoExplorer/folder_filter/folder_filter_table.py`,
  `src/MyVideoExplorer/folder_filter/folder_filter_filter.py`.
  Validation: database, filter, and player-settings suites passed (116 tests).
  Ruff, `ty check`, formatting, and `git diff --check` passed.

- [x] [P2] Remove proven deep peer-widget reach-through and narrow controller
  contracts.
  `MediaInfoSideView.tag_clicked` now owns the child tag-cloud signal boundary,
  so `AppContainer` no longer reaches through nested widgets. Folder
  re-selection state no longer uses a Qt widget property; `AppController`
  performs selection deduplication. `set_root_folders` now accepts only
  `Iterable[str] | None`, and trivial current-folder/file exception wrappers
  were removed.
  Evidence: `src/MyVideoExplorer/media_info_side/media_info_side_view.py`,
  `src/MyVideoExplorer/app/app_container.py`,
  `src/MyVideoExplorer/app/app_controller.py`.
  Validation: app-controller, container-filtered-selection, and media-side-view
  suites passed (65 tests). Added tag-signal forwarding and reselection
  deduplication coverage. Ruff, `ty check`, formatting, and `git diff --check`
  passed.

- [x] [P2] Add a public `SettingsState` batch-update/notification API and remove
  private notification-state toggling from filter import.
  `SettingsState.batch_filter_updates()` now owns batch notification state and
  emits `settings_changed` once on context exit if at least one filter mutation
  succeeded. Filter import uses the public context manager instead of private
  fields, and save, delete, visibility, and group mutations participate in the
  shared batch lifecycle.
  Evidence: `src/MyVideoExplorer/settings/settings_state.py`,
  `src/MyVideoExplorer/settings/settings_filter_tab.py`.
  Validation: settings filter-tab and settings suites passed (52 tests).
  Added coverage for one batched notification and the filter-import context
  integration. Ruff, `ty check`, formatting, and `git diff --check` passed.

- [x] [P2] Centralize filter-value encoding and introduce focused criterion types.
  The existing `custom|operator|value` representation remains unchanged, with
  shared encode/decode and normalized quantity/last-played criterion types in
  `filter_criteria_value.py`. `DbFilter`, in-memory filter matching, media
  search-to-filter conversion, and both playback filter widgets now use the
  shared contract.
  Evidence: `src/MyVideoExplorer/utils/filter_criteria_value.py`,
  `src/MyVideoExplorer/db/db_filter.py`,
  `src/MyVideoExplorer/folder_filter/folder_filter_filter.py`,
  `src/MyVideoExplorer/folder_filter/filter_qty_played_widget.py`,
  `src/MyVideoExplorer/folder_filter/filter_last_played_widget.py`,
  `src/MyVideoExplorer/folder_list/media_nav_search.py`.
  Validation: database, folder-filter, and media-navigation suites passed
  (137 tests). Added round-trip and malformed-value coverage for custom,
  quantity, and last-played values. Ruff, `ty check`, formatting, and
  `git diff --check` passed.

- [x] [P2] Replace filter-refresh fixed sleeps with an explicit connection
  lifecycle.
  `FilterRefreshWorker` no longer pauses with `time.sleep(0.05)` between
  saved-filter refreshes. `DbFilters.refresh_filter` already reads and writes
  filter state through separate `with self._connect() as con` lifetimes, so
  sequential worker operations are independent of wall-clock timing.
  Evidence: `src/MyVideoExplorer/settings/filter_refresh_worker.py`,
  `src/MyVideoExplorer/db/db_filters.py:845-927`.
  Validation: settings refresh and database refresh suites passed (45 tests),
  including failed and cancelled worker sequences and database refresh behavior.
  Ruff, `ty check`, formatting, and `git diff --check` passed.

- [x] [P2] Return explicit complete/partial/error/cancelled status for
  recursive playlist discovery.
  `RecursiveDiscoveryResult` now reports traversal completion, partial
  collection, traversal error, and cancellation. Recursive folder aggregation
  preserves the status across overlapping folders, and partial/error results
  emit a launch failure without invoking the player. Cancellation remains
  distinct and produces no failure or launch signal.
  Evidence: `src/MyVideoExplorer/video_player/video_finder.py`,
  `src/MyVideoExplorer/video_player/video_player.py`.
  Validation: focused video-player tests passed after Ruff formatting and
  `ty check`; added coverage verifies a traversal error after one video
  is collected and verifies partial discovery does not launch the player.

- [x] [P1] Make search/playlist query cancellation safe during shutdown.
  Cancellation propagates through database work, interrupts active DuckDB
  queries, and uses a safe wait fallback during shutdown. Focused tests and a
  live DuckDB interruption probe passed.
- [x] [P1] Make startup and cleanup exception-safe and idempotent.
  Partial construction, startup logging, shutdown actions, and error
  preservation are covered by focused failure-injection tests.
- [x] [P2] Measure and worker-wrap UI-facing database filter reads at scale.
  `DbFilterWorker` now runs dialog previews and database-backed folder filtering
  and sorting off the GUI thread. Query cancellation interrupts DuckDB work;
  request IDs suppress stale results; failures remain visible in the preview
  or folder-filter error signal. `DbFilter.filter` checks cancellation while
  querying and processing rows.

  Read-only benchmark results (warm medians): the configured checkout contains
  45 media rows across four databases; `matching_videos` took 79.70 ms for all
  rows and 73.10 ms for a genre filter, while folder filtering took 61.41 ms
  and 70.59 ms respectively. Synthetic single-database runs took 33/36 ms at
  1,000 rows, 158/193 ms at 10,000 rows, and 762/1,045 ms at 50,000 rows for
  all-match video/folder queries. A selective 50,000-row year query took
  150 ms. This showed repeated filter reads becoming UI-blocking at scale.

  Saved-filter persistence was measured separately on an isolated export of
  the current catalog (6 filters, 10 manual rows): the first save took
  131.11 ms including the daily backup; subsequent saves had a 55.78 ms median.
  The write/state-update path remains synchronous because the repeated
  persistence latency was not demonstrated to be comparable to the large-read
  case; it is recorded as a remaining measurement question, not as workerized
  behavior.

  Validation: `pytest test/db test/folder_filter
  test/settings/test_settings_filter_tab.py test/app -q` passed; Ruff,
  formatting, `ty check`, and `git diff --check` passed. Tests cover background
  execution, cancellation, stale requests, query failures, manual ordering,
  and editor retry after preview failure.

## Continuation rules

- This file is the sole Copilot checklist for unresolved review work.
- Mark completed items `[x]` and move them into `Completed work` only after
  implementation and relevant verification.
- Record any useful resolution in `doc/reviews/copilot-whole-app.md` or a
  future per-folder report, not by retaining completed history here.
- Update coverage and next targets after each review batch.
- Keep `doc/reviews/copilot-whole-app.md` partial until the current source and
  test coverage has been reconciled across all inventoried feature folders.
- Do not implement application code as part of a review pass unless the user
  later explicitly requests continuation and implementation.

## Next inspection targets

1. Create or reconcile `doc/reviews/folders/` coverage for the remaining
   21 feature folders before claiming whole-app folder completeness.
2. Continue only the next explicitly queued feature item in `todo.txt`; do not
   combine it with separate maintainability findings.
3. Reconcile remaining settings UI theme controls, media compare/report behavior,
   DuckDB/package updates, export/import migration, and test-quality suggestions
   only in their own bounded passes.
