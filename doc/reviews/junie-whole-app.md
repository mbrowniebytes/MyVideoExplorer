# Whole-Application Maintainability Review

Coverage: partial
Implementation status: `doc/reviews/junie-implementation.md`

## Coverage accounting

- Live source inventory: 22 immediate feature packages and 171 Python files under `src/MyVideoExplorer/`; 114 Python files under `test/`. The test-tree count includes support directories and root fixtures, not only feature test modules.
- Current reports: 23 total under `doc/reviews/folders/` (22 package reports plus `entry-points.md`). All 22 package reports are complete: `app/`, `app_loading/`, `app_operations/`, `compare/`, `db/`, `file_list/`, `folder_filter/`, `folder_list/`, `folder_nav/`, `image_list/`, `lang/`, `media_info/`, `media_info_section/`, `media_info_side/`, `media_info_tabs/`, `media_nav_search/`, `settings/`, `tag_cloud/`, `theme/`, `utils/`, `video_player/`, and `widgets/`. The entry-points report is also complete.
- No package report is draft; package coverage is complete at the documented bounded scopes, while runtime/test omissions remain listed per report.
- Test mapping is directory-matched except `media_info_tabs/` → `test/media_tabs/`. The full package/test map is in `doc/reviews/junie-implementation.md`.
- Integration samples include `main.py`/`__main__.py`/`app_main.py`, composition and app signal wiring, application operations, filter/database workers, settings imports, navigation/media search, metadata/tags, comparison, playback, theme refresh, and shared utilities. Package reports identify which tests were only read and which parts remain sampled.
- Current validation: the earlier fake-worker reproduction used the configured Python 3.15 interpreter, exited `0`, and printed `STALE_RESULT_APPLIED_AFTER_CLEAR`; its temporary script was removed. This continuation ran `git diff --check -- 'doc/reviews/folders/db.md' 'doc/reviews/folders/compare.md' 'doc/reviews/folders/settings.md' 'doc/reviews/folders/folder_filter.md' 'doc/reviews/folders/folder_list.md' 'doc/reviews/folders/image_list.md' 'doc/reviews/folders/media_info.md' 'doc/reviews/folders/media_info_side.md' 'doc/reviews/folders/media_nav_search.md' 'doc/reviews/folders/tag_cloud.md' 'doc/reviews/folders/theme.md' 'doc/reviews/folders/utils.md' 'doc/reviews/folders/video_player.md' 'doc/reviews/folders/widgets.md' 'doc/reviews/junie-implementation.md' 'doc/reviews/junie-whole-app.md'`, which exited `0`. No pytest suite, Ruff/format, `ty`, CI, release build, or app/desktop run was performed.
- Coverage remains partial because the whole test suite, GUI/platform behavior, actual external playback, and representative performance were not validated, despite complete package-report coverage.

## Cross-app findings

### [confirmed] [P2] Invalidate image scans when selection state is cleared
- Evidence: `src/MyVideoExplorer/image_list/image_list.py:193-236,243-264,309-323`; `src/MyVideoExplorer/image_list/image_scan_worker.py:28-47`.
- Related folder reports: `image_list.md`, `file_list.md`, `media_info.md`.
- Observation and why it crosses boundaries: Clear/invalid-folder paths reset the image view without changing `_image_scan_generation` or cancelling the active scan. The captured completion callback still matches the current generation. The fake-worker reproduction confirmed that a completed old scan restored `stale.jpg` into both image state and selected preview after `set_selected_image("")`.
- Suggested improvement and trade-offs: Centralize invalidation for every clear/reset/replace path, increment the generation before resetting state, and request cancellation where supported. Generation invalidation must remain the correctness guard because cancellation may not interrupt an active filesystem enumeration.
- Affected callers and regression risks: File selection, empty/missing folders, invalid image paths, preview/NFO state, and forced refresh. Preserve valid-folder selection restoration and retained-worker shutdown.
- Focused validation: Add delayed-worker tests for clear, invalid/empty folder, and replacement by a new valid scan; no pytest case was run here.

### [confirmed] [P2] Reject unsupported filter criteria consistently across database and filesystem modes
- Evidence: `src/MyVideoExplorer/folder_filter/folder_filter_engine.py:93-99,108-174`; `src/MyVideoExplorer/db/db_filter.py:115-123,228-288`; `src/MyVideoExplorer/settings/export_schemas.py:20-28,38-43`.
- Related folder reports: `folder_filter.md`, `db.md`, `settings.md`.
- Observation and why it crosses boundaries: The filesystem engine excludes an unrecognized criterion because no match branch succeeds. The database builder drops unknown or malformed conditions; when none remain, it produces the same no-`WHERE` query as intentional empty criteria. A stale/imported criterion can therefore yield no folders in one mode and all rows in the other. The editor widgets also accept the custom-value envelope but substitute their default quantity/date when type-specific parsing fails, so opening and saving malformed imported criteria can silently change the stored rule.
- Suggested improvement and trade-offs: Validate criteria before backend selection and before rendering editable controls; preserve invalid values as an explicit error and prevent save rather than silently broadening, emptying, or rewriting the filter. Keep a deliberate compatibility policy for newer exports and intentionally empty filters.
- Affected callers and regression risks: Saved-filter import/edit/copy, `FolderFilters`, database previews, and DB-enabled/disabled transitions. Avoid changing valid legacy custom criteria.
- Focused validation: Add cross-backend tests for unknown-only, malformed-only, mixed, and intentionally empty criteria, plus malformed custom date/quantity editor round trips; existing tests cover valid custom values but not these error paths, and no tests were run here.

### [confirmed] [P2] Report recursive video-discovery errors accurately on Python 3.15
- Evidence: `src/MyVideoExplorer/video_player/video_finder.py:56-87`; `test/video_player/test_video_player.py:49-66`; [Python `Path.rglob()` documentation](https://docs.python.org/3/library/pathlib.html#pathlib.Path.rglob).
- Related folder reports: `video_player.md`, `utils.md`.
- Observation and why it crosses boundaries: The finder expects `Path.rglob()` to raise `OSError` so it can return a partial result, but Python 3.13+ suppresses filesystem-scanning `OSError`s in `rglob()`. An inaccessible subtree can therefore be skipped while discovery reports complete, allowing an incomplete playlist to launch. The test monkeypatches `rglob()` to raise and does not model this runtime behavior.
- Suggested improvement and trade-offs: Use an explicit directory walker that returns per-subtree errors, while preserving cancellation, deduplication, ordering, and the current policy of not launching partial playlists.
- Affected callers and regression risks: Recursive enqueue across folders, overlapping roots, and OS permission behavior.
- Focused validation: Add an unreadable nested-directory integration test where supported and retain unit coverage for partial/error/cancel outcomes. No tests were run here.

### [confirmed] [P2] Derive logging caller paths from the actual source package
- Evidence: `src/MyVideoExplorer/utils/logging/log_util.py:41-44,106-151`; `test/utils/logging/test_log_util.py:27-95`.
- Related folder reports: `utils.md`, `app.md`, `entry-points.md`.
- Observation and why it crosses boundaries: `LogUtil` skips the old path `MyVideoExplorer/utils/log_util.py`, not the current `utils/logging/log_util.py`, so its own stack frame can be selected as the caller. Its source prefix is also constructed as `<cwd>/MyVideoExplorer/` rather than `<cwd>/src/MyVideoExplorer/` for the normal source-tree launch. Current logging tests do not assert caller attribution.
- Suggested improvement and trade-offs: Exclude the logger by its resolved module file and derive the package root from the module location or explicit packaging configuration; preserve sensible behavior for packaged builds and external frames.
- Affected callers and regression risks: Every `LogUtil` diagnostic, including scan, database, startup, and playback failures.
- Focused validation: Log through a known app helper and assert reported source path/line under source and packaged path policies; no tests were run here.

### [confirmed] [P2] Create a fresh `SignalPayload.timestamp` per payload
- Evidence: `src/MyVideoExplorer/app/app_signals_model.py:15-27,29-36`; `test/app/test_app_container_startup.py:314-319`.
- Related folder reports: `app.md`, `app_operations.md`.
- Observation and why it crosses boundaries: The dataclass factory stores the bound result of `dt.datetime.now(dt.UTC).astimezone` when the class is defined, so payloads reuse the same captured datetime. The inspected construction test does not assert freshness; a prior read-only reproduction recorded equal timestamps 20 ms apart, and the current source still has the same expression.
- Suggested improvement and trade-offs: Use a callable that invokes `now()` at instance creation and add a freshness/injected-clock test; signal routing itself is unaffected.
- Affected callers and regression risks: Debug serialization and any consumers that infer event order from payload timestamps.
- Focused validation: Verify distinct construction times and UTC-aware values; no pytest case was run here.

### [confirmed] [P2] Remove the GUI-thread wait from initial comparison-page loading
- Evidence: `src/MyVideoExplorer/compare/compare_model.py:88-111,683-726`; `src/MyVideoExplorer/compare/compare_tab.py:338-363`.
- Related folder reports: `compare.md`, `app_operations.md`.
- Observation and why it crosses boundaries: Page/count queries now run in `ComparePageWorker` with generations and cancellation, resolving the older synchronous-I/O recommendation. However, initial model construction still calls `worker.wait(5000)` from the tab's completion callback, which can block the GUI for up to five seconds.
- Suggested improvement and trade-offs: Make initial loading asynchronous and represent pending/initial-error states; preserve stale-result suppression and query-error presentation.
- Affected callers and regression risks: Comparison completion, initial table display, pagination, and close-before-result lifecycle.
- Focused validation: Use a delayed initial worker and a GUI heartbeat test, including initial failure and close; no tests were run here.

### [confirmed] [P2] Refresh cached tag counts after scan-driven media changes
- Evidence: `src/MyVideoExplorer/db/db_tags.py:261-303`; `src/MyVideoExplorer/db/db_scan.py:194-215`; `src/MyVideoExplorer/db/db_query.py:6-25,31`; `test/db/test_db_scan.py:94-111`; `test/tag_cloud/test_db_tags.py:143-183`.
- Related folder reports: `db.md`, `tag_cloud.md`, `media_nav_search.md`.
- Observation and why it crosses boundaries: The shared `DbTags` instance caches cross-library tag counts, but successful media scans can remove rows (and their user tags) without invalidating that cache. Tag-cloud, search, and filter-picker views can therefore refresh from outdated counts after a scan even though the DuckDB scan transaction committed.
- Suggested improvement and trade-offs: Invalidate counts after successful scan commits or make the cache revision-aware; add a regression test that primes the cache, removes a tagged media row through a scan, and then checks refreshed counts. Do not discard existing tags for surviving rows.
- Affected callers and regression risks: Tag cloud, media navigation/search, filter pickers, and scan completion/error/cancellation handling. Invalidation must follow commit, not a rolled-back scan.
- Focused validation: The scan deletion and cache invalidation paths were inspected; existing tests cover them separately but no integration test combines them, and no runtime reproduction was run.

### [confirmed] [P2] Reset image model state when a scan fails
- Evidence: `src/MyVideoExplorer/image_list/image_list.py:259-296`; `src/MyVideoExplorer/image_list/image_list_view.py:158-162`; `test/image_list/test_image_list.py` (no scan-failure case).
- Related folder reports: `image_list.md`, `media_info.md`.
- Observation and why it crosses boundaries: The current-generation failure handler changes the preview/title/NFO view to an empty state but leaves `ImageList.images`, `selected_image_index`, and `selected_image_path` unchanged. The keyboard/wheel navigation path still reads that retained model, so after a new folder scan fails it can select and display an image from the previous folder while the view indicates no image.
- Suggested improvement and trade-offs: Reset the image model in the current-generation failure path and show a distinct localized failure/retry state; keep stale-generation failures ignored so they cannot erase a newer successful scan.
- Affected callers and regression risks: Folder selection, preview navigation, selected-image signals, and NFO presentation. Preserve the existing empty-success behavior for folders with no images.
- Focused validation: Source tracing confirms the state/view mismatch; the image-list tests contain no worker-failure assertion and no reproduction was run here.

### [confirmed] [P2] Surface rejected and failed tag-import writes
- Evidence: `src/MyVideoExplorer/settings/settings_tags.py:163-190,213-228`; `src/MyVideoExplorer/settings/settings_import.py:58-64`; `src/MyVideoExplorer/db/db_tags.py:61-104`; `test/settings/test_settings_tags.py` (12 cases, none for import).
- Related folder reports: `settings.md`, `tag_cloud.md`.
- Observation and why it crosses boundaries: The tag-settings callback applies imported entries through `DbTags`, but ignores rejected Boolean results and does not capture write exceptions; the parsing worker emits completion independently and the tab unconditionally shows a success dialog. Invalid/rejected entries or a later write failure can therefore leave a partial catalog while the settings UI reports a successful import.
- Suggested improvement and trade-offs: Define partial-success behavior, collect per-tag outcomes, and show applied/failed totals; only report full success after the UI-side application step confirms completion. All-or-nothing behavior would require staging or compensation.
- Affected callers and regression risks: Tag import, catalog/color updates, in-memory state synchronization, and tag-cloud refresh. Preserve case-insensitive merge and update semantics.
- Focused validation: Source and test inventory confirm the unchecked returns and missing import coverage; no import reproduction or tests were run.

### [confirmed] [P2] Apply saved collapse defaults to the metadata side panel
- Evidence: `src/MyVideoExplorer/app/app_container.py:155-164`; `src/MyVideoExplorer/media_info_side/media_info_side_view.py:41-79`; `src/MyVideoExplorer/media_info_side/media_info_side_content_widget.py:237-243`; `src/MyVideoExplorer/settings/settings_state.py:88-90,238-241`; `test/media_info_side/test_media_info_side_view.py` (no application wiring/defaults case).
- Related folder reports: `media_info_side.md`, `settings.md`, `app.md`.
- Observation and why it crosses boundaries: The settings state persists both collapse-default preferences, and the side content applies them only when its optional `settings_state` dependency is supplied. `AppContainer` passes the same state object as `tag_state` but omits `settings_state`, so production side panels always start expanded even when the saved preferences request collapsed columns.
- Suggested improvement and trade-offs: Pass the existing settings state through the named constructor argument and add a container-level regression test with both defaults enabled; preserve expanded behavior for standalone construction without settings.
- Affected callers and regression risks: App composition, settings persistence, initial side-panel layout, and accessible collapse controls. Avoid emitting user-toggle signals while applying persisted defaults.
- Focused validation: Source and test-tree searches found no compensating caller or integration assertion; no runtime reproduction or tests were run.

### [confirmed] [P2] Keep post-commit tag snapshot failures from aborting assignment
- Evidence: `src/MyVideoExplorer/tag_cloud/tag_cloud_media.py:375-399,416-443`; `test/tag_cloud/test_tag_cloud_media.py:81-107`.
- Related folder reports: `tag_cloud.md`, `db.md`, `settings.md`.
- Observation and why it crosses boundaries: `TagCloudMedia` can complete a catalog mutation and then fail to refresh its in-memory snapshot. It reports the whole operation as failed and returns `False`, so the create-and-assign caller skips assignment even though the catalog row was committed. The existing rejected-write test only covers a store operation that itself returns `False`.
- Suggested improvement and trade-offs: Track mutation success separately from view-refresh success; preserve the committed write, report the stale-snapshot condition distinctly, and schedule reconciliation rather than prompting a duplicate mutation. Add failure injection after a successful catalog write.
- Affected callers and regression risks: Tag creation/assignment and catalog refresh. Keep actual write failures distinct and do not roll back a journaled cross-database commit after a read-only refresh error.
- Focused validation: Source order and the pre-commit rejection test were inspected; no post-commit read-failure test or runtime reproduction was run.

### [confirmed] [P2] Validate persisted font sizes before theme application
- Evidence: `src/MyVideoExplorer/settings/settings_state.py:134-146,432-442`; `src/MyVideoExplorer/settings/settings_ui_tab.py:68-75,286-303`; `src/MyVideoExplorer/theme/models.py:7-17`; `src/MyVideoExplorer/theme/style/style_label.py:18-58`; `test/theme/test_theme_load.py:34-39,147-163`.
- Related folder reports: `theme.md`, `settings.md`, `app.md`.
- Observation and why it crosses boundaries: The settings UI only permits interactive font sizes from 15 through 25, but `SettingsState` assigns raw persisted JSON values directly to `APP_THEME.font_size`, and `ThemeConfig` has no runtime validation. A non-integer can reach Qt font/style arithmetic and an out-of-range integer still applies even though the UI combo cannot represent it; current startup coverage uses a valid value (`23`).
- Suggested improvement and trade-offs: Validate the value's type and supported range at the settings-load boundary (or through a validated `ThemeConfig` setter), fall back to the documented default, and keep the settings combo synchronized. Test strings, `None`, and values below/above the range.
- Affected callers and regression risks: App startup, settings UI initialization, font refresh, and persisted UI configuration. Preserve valid 15–25 values and relative font-role behavior.
- Focused validation: The raw load path, interactive guard, style arithmetic, and valid startup test were inspected; no invalid-config reproduction or tests were run.

### [hypothesis] [P2] Avoid cold tag-count aggregation during UI construction
- Evidence: `src/MyVideoExplorer/app/app_container.py:130-135`; `src/MyVideoExplorer/folder_list/folder_list.py:70-74`; `src/MyVideoExplorer/media_nav_search/media_nav_search_widget.py:125-151,166-170`; `src/MyVideoExplorer/db/db_tags.py:270-303`.
- Related folder reports: `media_nav_search.md`, `folder_list.md`, `db.md`, `tag_cloud.md`.
- Observation and why it crosses boundaries: App composition constructs `FolderList`, whose search widget immediately requests tag counts while building its options dialog. On a cold cache, `DbTags.get_tag_counts()` iterates every configured media database, checks migrations, scans and groups `media_file.user_tags`, and materializes all counts before the search UI finishes construction. The duration depends on catalog size and was not measured.
- Suggested improvement and trade-offs: Benchmark first-window construction with representative libraries; if the aggregation is perceptible, defer it until tag styling is needed or use a background/cache snapshot while leaving search controls usable.
- Affected callers and regression risks: Startup composition, search options/chips, tag picker, and cache invalidation after scans or tag edits. Preserve a safe fallback font size and reject stale count results.
- Focused validation: Constructor order and uncached database aggregation were traced; no startup timing, large-catalog fixture, or GUI heartbeat test was run.

### [confirmed] [P2] Record successful ffprobe scans even when no video stream row exists
- Evidence: `src/MyVideoExplorer/utils/media/ffprobe_worker.py:99-115,154-168`; `src/MyVideoExplorer/db/db_query.py:63`; `src/MyVideoExplorer/utils/media/ffprobe_util.py:180-269`; `test/utils/media/test_ffprobe_worker.py:279-294`; `test/utils/media/test_ffprobe_stats.py:31-47`.
- Related folder reports: `utils.md`, `db.md`, `settings.md`.
- Observation and why it crosses boundaries: The “scan new only” worker identifies completed probes from `media_file_video` IDs. Successful empty-stream results and audio-only metadata do not create a video row, so those media files remain eligible and are probed on every later new-only run. The worker tests accept `streams: []` as success but every test sets `scan_new_only=False`.
- Suggested improvement and trade-offs: Persist successful probe completion independently of stream rows, including valid empty-stream results; continue retrying failed or cancelled probes. Add a two-pass new-only test for audio-only and empty-stream results.
- Affected callers and regression risks: FFprobe “scan new only”, metadata scan progress, media edits, and settings. Invalidate scan completion when the media file changes, and retain transactional stream replacement.
- Focused validation: Candidate selection, video-only ID lookup, empty-stream persistence, and worker test configurations were inspected; no new-only regression test or runtime reproduction was run.

### [confirmed] [P2] Route player launch failures to visible application feedback
- Evidence: `src/MyVideoExplorer/video_player/video_player.py:31-35,81-121`; `src/MyVideoExplorer/app/app_signal_wiring.py:162-169`; `src/MyVideoExplorer/app/app_interaction_handler.py:233-240`; `test/video_player/test_video_player.py:321-347`.
- Related folder reports: `video_player.md`, `app.md`, `entry-points.md`.
- Observation and why it crosses boundaries: `VideoPlayer` emits `video_launch_failed` for discovery, empty-result, exception, and process-launch failures, but application signal wiring only subscribes to `video_launch_started` for play-history recording. A source-wide search found no failure-signal subscriber, leaving the user with no visible explanation or retry guidance while the issue is only logged.
- Suggested improvement and trade-offs: Connect launch failures to a deliberate UI status/error route, preserving distinct empty-folder, inaccessible-path, and process-start outcomes; avoid modal noise for expected empty results.
- Affected callers and regression risks: Default/configured playback, recursive playlist discovery, app signal wiring, and shutdown. Suppress late messages during shutdown and retain the existing failure logs.
- Focused validation: Signal emission and app wiring were inspected; player tests assert emission but no app-level UI route, and no UI test or runtime reproduction was run.

## Deduplicated folder findings

- **Error-state contracts:** `file_list.md` records filesystem errors collapsed into empty listings; `folder_filter.md` records callback exceptions logged without using the visible failure route; `image_list.md` records failure state/data mismatches; `video_player.md` records flat/recursive scan errors losing status and launch failures with no app subscriber; `compare.md` records import failures logged without user-facing feedback; `settings.md` records tag imports reporting success despite rejected/failed writes; and `tag_cloud.md` records post-commit catalog refresh failures being confused with mutation failures. Preserve empty-success, partial, cancelled, failed, and stale-snapshot outcomes as distinct states.
- **Worker/performance questions:** `compare.md` records synchronous database-copy responsiveness and title-matching cost as unmeasured; `settings.md` records synchronous filter-import writes and export snapshot queries; `tag_cloud.md` records cross-database catalog work; `media_info.md` records NFO parsing; `media_info_side.md` records history/tag persistence; `media_nav_search.md` records eager result materialization and cold tag-count aggregation during UI construction; `utils.md` records a full-table ffprobe statistics aggregate after every successful file. `image_list.md` records synchronous image/NFO completion work and non-cooperative scan cancellation. These remain hypotheses pending representative measurements. `db.md` records unmeasured migration/large-catalog behavior. `folder_list.md` records obsolete accessibility workers and synchronous media-root checks as unmeasured latency risks.
- **Database durability:** `db.md` confirms that direct migration callers can alter existing databases without a pre-migration recovery snapshot; migration transactions cover failed execution, but successful incorrect transformations have no independent backup path.
- **Type and API boundaries:** `app.md`, `app_operations.md`, `media_nav_search.md`, and `tag_cloud.md` identify narrow opportunities to replace `Any`/untyped callbacks with stable protocols or result contracts. `theme.md` confirms persisted font sizes bypass the interactive range guard; validate at the load boundary. `folder_nav.md` and `video_player.md` identify inactive or ambiguous signals; `widgets.md` records simple-table schema validation and two control-state synchronization risks.
- **Localization and component ownership:** `lang.md`, `folder_list.md`, `media_info_section.md`, `media_info.md`, `media_info_side.md`, `media_nav_search.md`, `tag_cloud.md`, and `widgets.md` record English literals outside the language catalog. `media_info_side.md` and `media_nav_search.md` also record private component-boundary coupling; `theme.md`, `tag_cloud.md`, and `video_player.md` identify other private/class/module boundaries that conflict with repository guidance. Treat these as focused options, not automatic extraction requirements.
- **Utility/test hygiene:** `utils.md` identifies duplicated media-database filename sanitization, a passing no-op `test_elide_text`, a `.ttf`/`.otf` loader-contract mismatch, and product-policy questions for ASCII-only paths and portrait-resolution labels. It also confirms that ffprobe new-only scans lack completion records for successful results without video rows. `settings.md` records the helper-substitution recommendation as resolved.

## Positive maintainability observations

- Composition and lifecycle have clear owners: `AppContainer` builds dependencies/widgets, `AppBuilder` constructs layout, `AppStateHandler` initializes state, and app shutdown aggregates independent cleanup failures.
- App operations, filter/scan workers, image discovery, FFprobe, and whole-comparison work generally separate background tasks from Qt result dispatch and use cancellation or generation guards.
- DuckDB filter values are parameterized; saved-filter refresh rechecks definitions/manual snapshots before committing, migration steps and scan writes are transactional, and `DbTags` journals cross-database catalog mutations for recovery.
- Shared utilities provide atomic JSON replacement, path identity/containment helpers, NFO stat caching with defensive copies, and validated FFprobe result persistence.
- Focused tests cover many meaningful lifecycle, error, signal, and data-preservation boundaries. Their presence is evidence of existing safeguards, not proof that the full suite passes in this pass.

## Historical reconciliation and policy-dependent hypotheses

- The old comparison recommendation that page/count SQL ran on the GUI thread is resolved by `ComparePageWorker`; the initial `wait(5000)` is a separate current finding.
- The older suggestion to delegate media-database identity to `FileUtils.path_identity()` is implemented. Its lexical/no-`resolve()` contract and settings delegation are tested; the link-path case is not a real filesystem symlink, and no new identity defect was established.
- `FileUtil.validate_path()` explicitly rejects non-ASCII path characters, and tag-name validation also restricts names to ASCII. Whether either is a product defect depends on Unicode support requirements; do not change these policies without deciding compatibility and normalization expectations.
- `media_nav_search.md` records a UI year list that switches from annual values to decade values at 1950, although search treats each selection as an exact year. The current test locks in that list; confirm whether this is an intentional historical-year product policy.
- `media_nav_search.md` also notes that the options popup captures theme-specific radio styles at construction and has no refresh hook; verify runtime theme changes with an already-created popup.
- Historical Ruff/format, `ty`, full-suite, and package-suite results in prior trackers/syntheses are not current validation. Copilot documents remain unmodified suggestion/history inputs.

## Omitted integration areas

- All package reports have current status; listed source/test paths were selected or sampled rather than exhaustively audited. See each report and `doc/reviews/junie-implementation.md` for exact omissions.
- No full pytest run, current lint/format/type check, CI, PyInstaller build, desktop smoke test, actual external-player launch, or cross-platform Windows/macOS/Linux validation was performed.
- Large library/database performance (including comparison matching/copying, startup tag aggregation, and repeated ffprobe statistics), image decoding/scaling, slow/network filesystems, tag-catalog mutation latency, NFO parsing latency, and high-DPI/accessibility behavior remain unmeasured.
- No actual symlink filesystem test was run for path identity. The fake-worker image reproduction validates the completion callback path but does not replace an end-to-end Qt-thread integration test.

## Conclusion

Coverage is partial despite complete package-report coverage: all 22 packages and entry points have current reports, but whole-suite, GUI/platform, actual playback, and performance validation remain open. The highest-value confirmed actions are invalidating cleared image scans, resetting image model state on scan failure, and refreshing stale tag-count caches; surfacing rejected tag-import writes and post-commit tag refresh failures; applying saved metadata-side collapse defaults; validating persisted theme font sizes; validating and preserving malformed filter criteria; recording successful ffprobe scans without video rows; routing player launch failures to visible feedback; preserving recursive discovery errors on Python 3.15; fixing logger caller attribution; making payload timestamps fresh; and removing the initial comparison-page wait. The database report also recommends a recoverable snapshot before applying pending migrations. Keep performance and Unicode-policy recommendations conditional on product requirements or measurements. No application source or test files were changed. No application tests, lint/type check, GUI/build validation, or full quality gate was run; this continuation's documentation check is recorded above.
