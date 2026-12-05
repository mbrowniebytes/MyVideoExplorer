# Junie Whole-App Maintainability Review Checkpoint

Status: complete — synthesis delivered with partial coverage

## Current inventory and review scope

- Current live search inventory: 169 Python files under `src/MyVideoExplorer/`, across 22 immediate feature packages plus package entry points. The package inventory is listed below; the live tree takes precedence over historical file totals.
- Mirrored test packages were inventoried by directory, with relevant test modules selected for direct reading/execution. Counts in historical Copilot records are inconsistent, so this checkpoint does not reuse an old test count.
- Relevant root/build inputs sampled: `pyproject.toml`, `main.spec`, `ci.ps1`, and `ci.sh`; startup flow sampled from `main.py`, `__main__.py`, and `app/app_main.py`.
- Historical Copilot review and tracker remain unchanged. The older tracker reports 21 folders/159 source files and the earlier synthesis reports 21 folders/167 files; both are historical snapshots, not current coverage evidence.
- No Junie tracker, folder reports, or synthesis existed when this review began.

### Live source-package inventory

1. `app/`
2. `app_loading/`
3. `app_operations/`
4. `compare/`
5. `db/`
6. `file_list/`
7. `folder_filter/`
8. `folder_list/`
9. `folder_nav/`
10. `image_list/`
11. `lang/`
12. `media_info/`
13. `media_info_section/`
14. `media_info_side/`
15. `media_info_tabs/`
16. `media_nav_search/`
17. `settings/`
18. `tag_cloud/`
19. `theme/`
20. `utils/`
21. `video_player/`
22. `widgets/`

## Step checkpoints

### Step 1 — Review application lifecycle and data foundations — complete

| Area | Coverage state | Evidence report | Scope note |
|---|---|---|---|
| Root entry points/build configuration | Draft | `doc/reviews/folders/entry-points.md` | Entry flow and selected build/test configuration sampled; release build not run. |
| `app/` | Draft | `doc/reviews/folders/app.md` | Startup/composition, lifecycle, and signal boundary sampled; remaining modules/tests inventoried only. |
| `app_loading/` | Draft | `doc/reviews/folders/app_loading.md` | Both source modules and startup/lifecycle paths sampled; not every mirrored test read. |
| `app_operations/` | Complete | `doc/reviews/folders/app_operations.md` | All three source modules and the sole mirrored coordinator test read. |
| `db/` | Draft | `doc/reviews/folders/db.md` | Filtering, query cancellation, saved-filter storage/refresh, import, and selected tests sampled; other DB modules inventoried only. |
| `settings/` | Draft | `doc/reviews/folders/settings.md` | Settings state, media DB rename boundary, and filter import/export evidence sampled; remaining modules/tests inventoried only. |

### Step 1 validation

- Focused tests executed with the configured project interpreter and `QT_QPA_PLATFORM=offscreen`: `test/app/test_app_container_startup.py`, `test/app/test_app_lifecycle.py`, `test/app_loading/test_app_loading_lifecycle.py`, `test/app_loading/test_app_loading_startup.py`, `test/app_operations/test_app_operation_coordinator.py`, `test/db/test_db_filters_refresh.py`, `test/db/test_db_filters_concurrent.py`, `test/db/test_query_cancellation.py`, `test/db/test_db_filter.py`, and `test/settings/test_media_db_name.py`.
- Result: the focused suite exited `0`; an explicit collection check confirmed 82 tests. The configured quiet pytest options suppressed the execution summary, so the count comes from collection, not progress dots.
- Additional focused check: `test/db/test_db_filter_worker.py` passed (2 tests) with an explicit pytest summary.
- Static check: configured-interpreter `ty check` exited `0` with `All checks passed!`.
- Read-only signal timestamp reproduction: two `SignalPayload` instances created 20 ms apart reported the same timestamp; no source or test files were changed.
- No application source or tests were changed.

### Step 2 — Review user-facing and shared packages — complete

Coverage limitations carried into synthesis: `compare/`, `folder_filter/`, and `utils/` remain draft because their larger sources were sampled. All three have documented scope, tests, findings, and explicit omissions; the whole-app synthesis must be marked partial and list these limitations.

- Completed package report: `file_list/` (`doc/reviews/folders/file_list.md`), covering both source modules and its mirrored test module.
- Complete package report: `folder_list/` (`doc/reviews/folders/folder_list.md`); all five source modules and six mirrored test modules were reviewed, and the complete suite passed (56 tests). A focused lifecycle review found that stale accessibility results are suppressed, but obsolete checks continue running in the global thread pool.
- Complete package report: `folder_nav/` (`doc/reviews/folders/folder_nav.md`); its source module and sole mirrored test module were reviewed, and the complete suite passed (12 tests). The report records generation/debounce protections and two inactive signal connections.
- Complete package report: `image_list/` (`doc/reviews/folders/image_list.md`); all six source modules and four mirrored test modules were reviewed, and the complete suite passed (51 tests). A controlled offscreen reproduction confirmed that an old image scan can restore results after selection is cleared.
- Draft package report: `folder_filter/` (`doc/reviews/folders/folder_filter.md`); the complete mirrored test directory passed (80 tests), and the sampled `DbFilterWorker` caller lifecycle showed stale-result and failure handling.
- Draft package report: `compare/` (`doc/reviews/folders/compare.md`); the complete mirrored test directory passed (94 tests), and the historical synchronous paging finding was confirmed in the current model.
- Complete package report: `media_nav_search/` (`doc/reviews/folders/media_nav_search.md`); all five source modules, its sole mirrored test module, and the caller flow were reviewed, and the complete mirrored test directory passed (51 tests). Large-library performance remains unmeasured.
- Complete package report: `lang/` (`doc/reviews/folders/lang.md`); both source modules and its sole mirrored test module were reviewed, and the complete mirrored test directory passed (4 tests). The catalog is intentionally English-only.
- Complete package report: `theme/` (`doc/reviews/folders/theme.md`); all 14 source modules and both mirrored test modules were reviewed, and the complete suite passed (15 tests). Visual contrast and cross-platform rendering remain unverified.
- Draft package report: `utils/` (`doc/reviews/folders/utils.md`); the complete mirrored test directory passed (77 tests). A read-only check confirmed that ASCII-only path validation rejects Unicode media roots; larger utility modules remain sampled.
- Complete package report: `widgets/` (`doc/reviews/folders/widgets.md`); all 14 source modules and 12 mirrored test modules were reviewed, and the complete suite passed (51 tests). A low-severity parallel-column-schema contract recommendation is recorded.
- Complete package report: `video_player/` (`doc/reviews/folders/video_player.md`); all three source modules and both mirrored test modules were reviewed, and the complete suite passed (46 tests). A low-severity event-name/semantics recommendation is recorded; actual external playback remains unverified.
- Complete package report: `tag_cloud/` (`doc/reviews/folders/tag_cloud.md`); all six source modules and six mirrored test modules were reviewed, and the complete suite passed (70 tests). The explicit ASCII-only name policy is recorded for product-requirement confirmation.
- Complete package report: `media_info/` (`doc/reviews/folders/media_info.md`); all five source modules and four mirrored tests were reviewed. The grouped metadata-view suite passed (84 tests); an explicit NFO data-contract recommendation is recorded.
- Complete package report: `media_info_section/` (`doc/reviews/folders/media_info_section.md`); all five source modules and its sole mirrored test were reviewed. The grouped metadata-view suite passed (84 tests); no additional package-specific finding was confirmed.
- Complete package report: `media_info_side/` (`doc/reviews/folders/media_info_side.md`); all four source modules and its sole mirrored test were reviewed. The grouped metadata-view suite passed (84 tests); a presentation/persistence separation recommendation is recorded.
- Complete package report: `media_info_tabs/` (`doc/reviews/folders/media_info_tabs.md`); both source modules were reviewed, with its test documented under `test/media_tabs/`. The grouped metadata-view suite passed (84 tests), including tab identity and lifecycle cases.

### Step 3 — Synthesize prioritized whole-app findings — complete (partial coverage)

`junie-whole-app.md` reconciles current package reports, prioritizes evidence-backed recommendations, rechecks historical findings, and honestly marks coverage partial because seven package reports and the entry-point report remain drafts.

### Step 3 validation

- Reconciled the 22-package source inventory with the tracker and package reports; verified the draft-package list and kept the synthesis explicitly partial.
- Rechecked historical findings: comparison paging remains synchronous; cancellation, startup cleanup, filter workerization/refresh, and playlist-status changes are present; the proposed media-path-helper substitution is not supported because symlink identity semantics differ.
- Focused metadata-view tests passed (84 tests); all other focused suite results and the configured-interpreter `ty check` are recorded in the tracker and synthesis. No full pytest suite or release build was run.
- Path-scoped `git diff --check` passed for the Junie tracker. The repository-wide check reported pre-existing trailing whitespace in `doc/development.md` and `doc/reviews/copilot-whole-app.md`; neither file was changed for this review.
- No application source or tests were changed. Existing staged application changes were left untouched.

## Verified observations and historical reconciliation

- Startup and partial-initialization cleanup are explicit in `app/app_main.py` and `app/app_container.py`; current tests cover logger cleanup, hook restoration, resource closure, and preserved startup exceptions.
- `SignalPayload.timestamp` is a confirmed current defect: its default factory captures a class-definition-time datetime. Two instances created 20 ms apart had identical timestamps; a search across `test/app/` found no timestamp references or freshness assertion. The finding is recorded in `doc/reviews/folders/app.md`.
- `AppOperationCoordinator` already handles cancellation, stale results, worker shutdown, and post-shutdown requests; its existing test covers superseded search, invalidation, failures, and shutdown. Treat these historical lifecycle concerns as implemented, not missing coverage.
- `DbFilterWorker` executes work outside the GUI thread, cancels and interrupts queries, and discards cancelled results; its two tests verify worker-thread execution and stale-result suppression. The `folder_filter/` caller now has a cross-boundary recheck: it snapshots inputs, cancels superseded work, rejects stale/invalid results, and waits for active DB work at shutdown (`folder_filter.py:823-879,948-982`); the full mirrored package suite passed (80 tests).
- Saved-filter refresh preserves manual ordering, reconciles missing/matched media, detects concurrent edits/renames/deletes, and has focused regression tests. Import/export schemas and compatibility behavior also have dedicated tests.
- The historical suggestion to substitute `FileUtils.path_identity()` for `settings_media_db.same_media_database_path()` is not adopted as written: the former deliberately avoids resolving symlinks, while the latter uses host `resolve()`/`normcase()` semantics. Changing that helper would change identity behavior; any narrower consolidation requires separate evidence.
- A current, cross-boundary maintainability opportunity is verified: application signal payloads, settings/media records, saved-filter records, and operation results use `Any`, `dict[str, Any]`, `object`, dynamic dispatch, or casts. Reports discuss this as a type-contract improvement, not a demonstrated runtime defect; final synthesis should deduplicate related symptoms.
- Historical comparison paging on the GUI thread is confirmed in the current `CompareTableModel`: construction, pagination, sorting, and filter/search actions issue count/page reads synchronously on the caller thread. The full mirrored comparison suite passed (94 tests), but it does not assert worker-thread page reads or stale-page suppression; see `doc/reviews/folders/compare.md`.

## Exact next inspection targets

1. Reconcile all 22 current packages with their evidence reports and tracker entries; verify references for high-priority findings.
2. Recheck historical findings and deduplicate cross-package recommendations, preserving confirmed/resolved/hypothesis distinctions.
3. Create and validate a partial `junie-whole-app.md`, listing the draft package limitations and verification evidence.
