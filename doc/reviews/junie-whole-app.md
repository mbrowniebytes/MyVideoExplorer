# Whole-Application Maintainability Review

Coverage: partial — package reports exist for the current 22-package source inventory, but seven package reports and the entry-point report remain drafts. No application source or tests were changed.

## Coverage and validation

- The live inventory in `junie-implementation.md` lists 22 immediate packages under `src/MyVideoExplorer/`. Reports in `doc/reviews/folders/` record each package’s evidence, tests, and limits. Complete reports cover 15 packages; `app/`, `app_loading/`, `db/`, `settings/`, `compare/`, `folder_filter/`, and `utils/` remain draft. The root `entry-points.md` report is also draft.
- Draft coverage limits are substantive: selected app composition/state modules and tests were omitted; some loading tests were inventoried but not read; most DB repositories/scanners/backups/migrations and settings UI/import/export code were not audited; large comparison, folder-filter, and utility modules were sampled rather than read line by line.
- Focused offscreen Qt suites passed as recorded in the package reports, including `compare` (94), `folder_filter` (80), `utils` (77), `tag_cloud` (70), `widgets` (51), `video_player` (46), `theme` (15), `folder_list` (56), `folder_nav` (12), `image_list` (51), `media_nav_search` (51), `lang` (4), and the combined metadata-view group (84 tests). `file_list` passed 12 tests.
- The selected Step 1 core/app/database/settings test command exited successfully; collection reported 82 tests, but quiet pytest configuration suppressed its execution summary. The separate `../../test/db/test_db_filter_worker.py` run passed 2 tests. The configured-interpreter `ty check` passed.
- No full `pytest` run, current `ruff`/format check, PyInstaller release build, desktop smoke test, supported-platform matrix, or large-library benchmark was performed. Image decoding latency and external-player behavior remain unverified.

## Prioritized recommendations

### P2 — Correct stale image results after selection is cleared

- Evidence: `src/MyVideoExplorer/image_list/image_list.py:65-69,201-205,215-233,238-245,259-269,285-288`; `src/MyVideoExplorer/image_list/image_scan_worker.py:28-47`.
- Observation and impact: Clearing or invalidating the selection resets the view without advancing the scan generation or cancelling the old worker. A controlled offscreen reproduction showed that the completed scan restored `old.jpg` after `refresh(None)` had cleared the list; stale metadata can therefore reappear for no current selection.
- Recommendation: Centralize scan invalidation for every clear/replace transition, advance the generation before resetting state, and retain cooperative cancellation plus close-time worker ownership.
- Risk / effort: High user-visible correctness risk when navigation overlaps a slow scan; small-to-medium implementation effort.
- Tests and gaps: Existing tests separately cover successful scans and empty/missing states but not the overlap. Add a blocked-worker Qt test that clears selection, releases the worker, and verifies no stale preview or metadata is published.

### P2 — Permit valid Unicode media paths

- Evidence: `src/MyVideoExplorer/utils/filesystem/file_util.py:38-74`; `src/MyVideoExplorer/settings/settings_state.py:735-745`; `src/MyVideoExplorer/settings/settings_media_tab.py:854-861`.
- Observation and impact: `validate_path()` requires printable ASCII. `SettingsState.validate_media_configs()` invokes it before directory validation, and `_save_media_settings()` refuses to save on validation errors. A read-only check confirmed that a valid-looking CJK path is rejected; this is a confirmed compatibility restriction, although the intended product policy should be checked.
- Recommendation: Validate empty paths and control characters without disallowing Unicode; keep normalization/identity rules separate. Add a real Unicode-named temporary-directory round trip through settings, scanning, and database path handling.
- Risk / effort: Medium compatibility risk for users with non-ASCII library locations; small implementation effort, with cross-platform validation needed.
- Tests and gaps: Existing path tests cover ASCII and control-character cases, and settings tests cover ASCII roots; no Unicode acceptance test exists. The utility suite’s 77 tests pass under the current restriction.

### P2 — Fix the signal-payload timestamp factory

- Evidence: `src/MyVideoExplorer/app/app_signals_model.py:13-25,27-34`; `src/MyVideoExplorer/app/app_signals.py:62-76`.
- Observation and impact: `default_factory=dt.datetime.now(dt.UTC).astimezone` evaluates `now()` when the class is defined and retains the bound conversion method. A read-only runtime check created two payloads 20 ms apart and observed the same timestamp; debug chronology is misleading even though signal delivery is unaffected.
- Recommendation: Use a factory that calls `dt.datetime.now(dt.UTC).astimezone()` for each payload and add a freshness or injected-clock test.
- Risk / effort: Low-to-medium diagnostic correctness risk; small implementation effort.
- Tests and gaps: A search of `../../test/app` found no timestamp assertion. `ty check` passes but cannot detect this runtime factory behavior.

### P2 — Move comparison page/count queries off the GUI thread

- Evidence: `src/MyVideoExplorer/compare/compare_model.py:87-106,119-182,233-240,649-677`; synchronous setters are called from `src/MyVideoExplorer/compare/compare_tab.py:378-399`.
- Observation and impact: Model initialization and paging, filtering, search, missing-result, and sorting changes call `_load_page()` inline. It opens DuckDB, runs count/page queries, fetches and expands rows, and emits model notifications before returning. The full comparison/materialization job is worker-backed, but table-page reads are not; larger databases or slow storage may freeze the UI. No current scale benchmark or freeze reproduction was performed.
- Recommendation: Load count/page data in a dedicated worker or query service, return an immutable page result, and apply model notifications on the GUI thread with generation/cancellation checks and existing error-state behavior.
- Risk / effort: Medium-to-high responsiveness risk as result sets grow; large effort because worker lifetime, ordering, cancellation, and close behavior must be added.
- Tests and gaps: The 94-test comparison suite covers pagination, sorting/filtering, connection cleanup, and generation-worker lifecycle, but not off-thread page execution or stale page suppression. Add worker-thread, stale-result, cancellation, query-error, and close-time tests.

### P2 — Make persisted and asynchronous data contracts explicit at stable boundaries

- Evidence: `src/MyVideoExplorer/app/app_signals_model.py:13-35`; `src/MyVideoExplorer/app_operations/app_operation_worker.py:10-21,34-44`; `src/MyVideoExplorer/app_operations/app_operation_coordinator.py:103-110,229-244`; `src/MyVideoExplorer/db/db_filters.py:45-48,77-81,561-586,869-887`; `src/MyVideoExplorer/settings/settings_state.py:89-95,563-597`; `src/MyVideoExplorer/utils/media/nfo_parse_util.py:59-61`; `src/MyVideoExplorer/media_info/media_info_view.py:115-126`.
- Observation and impact: Generic signal data, operation results, saved-filter/settings records, and parsed NFO structures still cross important boundaries as `Any`, `object`, `dict[str, Any]`, or casts. This is a static-contract/change-safety concern, not evidence that current records are corrupt. Existing focused contracts such as `FilterCriterion` and typed export schemas are useful precedents; this does not justify replacing every dictionary.
- Recommendation: Incrementally define `TypedDict` or immutable result records for stable boundaries, validate Qt `object` payloads in adapters, and confine legacy JSON/DuckDB conversion to persistence edges. Preserve the existing `FilterCriterion` and compatibility adapters.
- Risk / effort: Medium change-safety risk across producers and consumers; medium-to-large effort, best staged by one boundary at a time.
- Tests and gaps: Existing coordinator, import/export, saved-filter concurrency, parser, and view tests cover behavior and compatibility, but no common malformed-result or parser/view schema contract is asserted. Add round-trip, malformed-input, and boundary tests with each migration and run `ty check`.

### P2 — Stop obsolete folder-accessibility work and isolate filter orchestration

- Evidence: `src/MyVideoExplorer/folder_list/folder_list_view.py:23-27,66-79,141-164,205-253`; `src/MyVideoExplorer/folder_list/folder_accessibility_check.py:14-34`; `src/MyVideoExplorer/folder_filter/folder_filter.py:56-269,823-996`.
- Observation and impact: Folder accessibility generations suppress stale styling but do not stop obsolete `QRunnable` checks; slow/network paths can consume shared thread-pool capacity after refresh. Separately, `FolderFilters` combines widget construction, saved-filter selection, both DB and filesystem request lifecycles, stale-result checks, sorting, and callbacks. No incorrect folder styling or filtering result was demonstrated.
- Recommendation: Add cooperative cancellation or latest-request coalescing for accessibility checks while retaining the generation guard. Gradually extract folder-filter request creation/cancellation/result validation behind a small coordinator rather than splitting solely by class size.
- Risk / effort: Medium resource-efficiency and change-safety risk under rapid refresh or network paths; medium-to-large effort for lifecycle ownership and extraction.
- Tests and gaps: The 56-test folder-list suite proves stale results are ignored but does not assert obsolete checks stop. The 80-test folder-filter suite covers cancellation, stale results, DB errors, and nested folders; preserve it and add cancellation/coordinator contract tests.

### P2 — Confirm the intended Unicode policy for tags and named filters

- Evidence: `src/MyVideoExplorer/tag_cloud/tag_util.py:8-34,61-63`; `src/MyVideoExplorer/tag_cloud/tag_cloud_widget.py:330-360`.
- Observation and impact: The shared name regex accepts only ASCII letters, limiting tags, saved-filter names, and media-folder labels to a narrow character set. Unlike the path case, the code documents this policy, so a defect depends on whether multilingual user-defined names are a product requirement.
- Recommendation: Confirm the product requirement; if multilingual names are expected, use Unicode-aware validation and define normalization/case-folding behavior while preserving separator/control-character rejection.
- Risk / effort: Medium feature-accessibility risk if international names are expected; small-to-medium effort with catalog compatibility considerations.
- Tests and gaps: The 70-test tag suite covers ASCII punctuation and forbidden characters but no accented/CJK acceptance or normalization. Add those tests only after the requirement is confirmed.

### P2 — Separate persistence coordination from the metadata side-panel widget

- Evidence: `src/MyVideoExplorer/media_info_side/media_info_side_view.py:180-206,247-360,362-467`; `src/MyVideoExplorer/media_info_side/media_info_side_content_widget.py:86-95`.
- Observation and impact: The Qt side view renders state while directly reading/writing play history and tags, mapping database exceptions to UI statuses, disabling edits, and emitting shared tag-count invalidation. The calls are synchronous, but no visible latency was measured; the confirmed concern is presentation/persistence coupling.
- Recommendation: Move repository operations and typed result/error mapping behind a controller or small service, leaving the view to emit user intent and render the response. Preserve selection clearing, failure disabling, and tag-count notification behavior.
- Risk / effort: Medium change-safety risk; medium effort and requires preserving event order.
- Tests and gaps: The 84-test grouped metadata suite covers media changes and history/tag failures with mocks; repository suites cover storage separately. Add service-level tests and retain view integration regressions during extraction.

### P3 — Preserve filesystem errors in file-list empty states

- Evidence: `src/MyVideoExplorer/utils/filesystem/file_util.py:220-239`; `src/MyVideoExplorer/file_list/file_list.py:110-131`.
- Observation and impact: `list_directory()` maps invalid paths and `os.scandir()` errors to an empty list, which `FileList` displays like a valid folder with zero companion files. This is a conditional diagnostic issue; no failure was reproduced.
- Recommendation: Return a structured listing result distinguishing empty, missing, and unreadable directories, and surface a concise error state.
- Risk / effort: Low-to-medium diagnosability risk; small-to-medium effort at the utility/UI contract.
- Tests and gaps: Existing file-list tests cover real empty folders but mock `FileUtil`; add a deterministic enumeration-`OSError` test.

### P3 — Clarify inactive and potentially misleading event contracts

- Evidence: `src/MyVideoExplorer/folder_nav/folder_nav.py:18-29,32-148`; `src/MyVideoExplorer/app/app_signal_wiring.py:76-79,232-238`; `src/MyVideoExplorer/video_player/video_player.py:105-114`; `src/MyVideoExplorer/video_player/video_launcher.py:26-36,353-407`.
- Observation and impact: `FolderNav` declares and wires two signals that no method emits, and its test intentionally asserts they remain inactive. `VideoPlayer.video_played` is emitted when the OS starts a process, not when playback is confirmed; there is no in-repository subscriber. These are confusing API semantics, not demonstrated user-visible failures.
- Recommendation: Remove/document the dormant navigation events based on external compatibility needs, and deprecate or rename `video_played` to match process-launch semantics unless playback telemetry becomes available.
- Risk / effort: Low internal risk and low effort, with an external compatibility check before removing public signals.
- Tests and gaps: The 12-test navigation suite enshrines signal inactivity; the 46-test player suite covers process start/failure but cannot verify playback. Update tests only to the chosen explicit contract.

### P3 — Validate simple-table column metadata as one schema

- Evidence: `src/MyVideoExplorer/widgets/simple_table/simple_table_model.py:15-21,30-45,58-70,123-133`; `src/MyVideoExplorer/widgets/simple_table/simple_table_widget.py:21-27,81-100`.
- Observation and impact: Headers, row keys, and resize modes are separate lists and can be changed independently. A mismatch could fail at the model/view boundary; no current caller failure was demonstrated.
- Recommendation: Use a per-column descriptor or validate matching lengths at construction and update time.
- Risk / effort: Low change-safety risk; small for validation or medium for an API migration.
- Tests and gaps: The 51-test widget suite covers aligned columns, row updates, sorting, and persistent indexes, but not mismatched schemas; add constructor/update contract tests.

### P3 — Remove the deferred theme-hook import cycle

- Evidence: `src/MyVideoExplorer/theme/manager.py:136-144`; `src/MyVideoExplorer/theme/themable_mixin.py:6-9,12-29`; `src/MyVideoExplorer/theme/theme.py:7-19`.
- Observation and impact: `ThemeManager` imports `ThemableMixin` inside recursive traversal while the mixin/facade import manager helpers, hiding a dependency cycle at runtime. No import or refresh failure was observed.
- Recommendation: Use a small hook protocol or registration boundary in a dependency-neutral module, keeping imports at module scope.
- Risk / effort: Low architectural risk; medium effort if a new registration boundary affects theme traversal.
- Tests and gaps: The 15-test theme suite covers recursion, nested contexts, single visits, and cleanup/retry after hook errors; no cycle-specific test exists.

### P3 — Replace a passing no-op string test

- Evidence: `test/utils/text/test_str_util.py:25-27`; `src/MyVideoExplorer/utils/text/str_util.py:12-71`.
- Observation and impact: `test_elide_text()` contains only `pass`, while `StrUtil` has no corresponding method. It currently provides no regression protection.
- Recommendation: Remove the stale test or replace it with meaningful assertions for existing string helpers; add an elision API only if a current caller requires it.
- Risk / effort: Low risk; trivial effort.
- Tests and gaps: The 77-test utility suite passes, but the placeholder asserts nothing; `is_empty_value()` and `pretty_label()` also lack direct test assertions in the sampled text tests.

## Conditional performance hypotheses

- Selected-image decoding and smooth scaling are synchronous in `image_preview_widget.py:51-69,96-117`. Profile representative large/local/network images before adding a worker; no latency was measured, and worker ownership/thread-affinity costs are real.
- Saved-filter persistence remains synchronous. Historical measurements in `doc/reviews/copilot-implementation.md:203-217` were performed on an isolated export and do not establish current user-visible write latency; keep this as a measurement question, not a confirmed defect.
- Theme contrast/accessibility, packaged-resource behavior, desktop startup/resize, external-player launch, and non-Windows filesystem behavior were not validated in this review.

## Historical reconciliation and positive evidence

- The former path-helper suggestion to replace `same_media_database_path()` with `FileUtils.path_identity()` is not supported as stated: the settings helper resolves paths using host rules, whereas `FileUtil.path_identity()` deliberately does not resolve symlinks. Do not consolidate without a behavior decision and symlink/case tests (`folders/settings.md`).
- Prior app-operation cancellation, DuckDB interrupt/close safety, startup/partial-cleanup exception safety, `DbFilterWorker` previews and folder filtering, filter-value normalization, saved-filter refresh concurrency/manual ordering, recursive playlist status, and image discovery workerization are present in current code and covered by tests. They are not missing-work findings. The separately reproduced clear-selection image-scan race remains.
- Comparison generation is already worker-backed and handles progress/error/close ownership; the remaining recommendation is specifically the synchronous page/count query path.
- Utility path containment and Windows/POSIX identity helpers, atomic JSON replacement, parameterized read-only media search, cache invalidation, cross-database tag journaling, validated/escaped NFO links, Qt worker cancellation, and widget persistent-index handling have focused positive coverage in the package reports.
- The English-only language loader is an explicit current scope, not a defect. The current font assets contain no `.otf` files, so the sampled `.ttf`-only scan did not produce an actionable issue.

## Conclusion

Coverage is partial, not complete. Address the reproduced stale-image publication, Unicode media-path restriction, and timestamp factory first; then prioritize comparison page-worker lifecycle and incremental typed boundaries. Keep the remaining architectural and performance recommendations proportional to measured impact, and finish the draft package reviews and omitted release/platform checks before claiming full-app coverage.
