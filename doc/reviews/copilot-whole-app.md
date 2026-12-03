# Whole-App Maintainability Review

Coverage: partial
Review records: `doc/reviews/folders/`
Implementation status: `doc/reviews/copilot-implementation.md`

## Coverage accounting

- Source feature inventory: 21 immediate folders under
  `src/MyVideoExplorer/`: `app`, `app_loading`, `compare`, `db`, `file_list`,
  `folder_filter`, `folder_list`, `folder_nav`, `image_list`, `lang`,
  `media_info`, `media_info_section`, `media_info_side`, `media_info_tabs`,
  `media_nav_search`, `settings`, `tag_cloud`, `theme`, `utils`,
  `video_player`, and `widgets`.
- Direct source inventory: 159 production Python files and 107 test Python
  files were identified. This is a size/count snapshot, not full-file coverage.
- Current-pass direct reads: application entry/lifecycle and composition,
  signal/controller state, query workers, saved-filter refresh/import paths,
  database filter construction, filter preview, recursive video discovery,
  shared path utilities, image/poster discovery, development logging, and
  repeated theme/style helpers.
- Validation update: the full `ci.ps1 test` suite passed 959 tests. Focused
  follow-up suites passed for image discovery, logging, settings, tags,
  media navigation, and theme/style changes.
- Historical inputs: `doc/reviews/lumo-whole-app.md` and
  `doc/reviews/lumo-implementation.md` were inspected. They are useful for
  navigation but do not establish new findings in this pass.
- Folder reports: no `doc/reviews/folders/` directory or folder reports exist
  in the current checkout. Historical statements about 21 completed folder
  reports cannot be reconciled, and this review does not claim folder coverage
  as complete.
- Tests: no test suite was run during this documentation-review pass. Source
  test bodies are referenced only for specific evidence, and unrun test cases
  should not be described as verification.
- Omitted: a full file-by-file audit, representative timing measurements,
  desktop smoke testing, and exhaustive test-suite results.

## Cross-app findings

### [x] [P1] Make search/playlist query cancellation safe during shutdown

- Evidence: `src/MyVideoExplorer/app/app_query_worker.py:21-34`;
  `src/MyVideoExplorer/app/app_container.py:650-668`.
- Status: Resolved in the current implementation pass. App query workers now
  pass `QueryCancellation` into search and playlist database operations,
  register active DuckDB connections for `interrupt()`, and check cancellation
  while processing results. Shutdown waits for a grace period, logs a failure
  to stop promptly, then waits for safe completion instead of abandoning a
  live `QThread`.
- Observation: `AppQueryWorker` checks interruption before and after calling
  the operation; the operation-level cancellation contract now covers active
  DuckDB execution and cooperative result processing.
- Why it crosses boundaries: searches, filtered playlists, database calls,
  worker cleanup, and application shutdown share this lifecycle. A slow query
  can keep shutdown waiting or allow shutdown to race with UI state changes.
- Follow-up: The shutdown timeout is a grace period, not a hard process-exit
  deadline. If DuckDB or another future operation cannot stop, the safe
  fallback intentionally waits rather than destroying a running thread. Keep
  this policy explicit if query backends or resource ownership change.
- Regression risk: stale search results, partial playlists, hangs during quit,
  DuckDB resource conflicts, or lost app-state writes.
- Validation: focused query worker, shutdown, DuckDB filter, and media search
  tests passed; `test/app` passed. A live long-running DuckDB query was manually
  interrupted and its worker thread exited. A shutdown-timeout unit test
  verifies the grace-timeout then safe-wait fallback.

### [x] [P1] Startup and event-loop cleanup is not exception-safe

- Evidence: `src/MyVideoExplorer/app/app_main.py:68-132`;
  `src/MyVideoExplorer/app/app.py:33-36`;
  `src/MyVideoExplorer/app/app_state_handler.py:52-96`.
- Status: Resolved in the current implementation pass. App, container, and
  state-handler close operations are idempotent and attempt all owned cleanup
  actions. Partial container initialization, failures before container
  construction, startup logger cleanup, splash cleanup, and window-update
  restoration are handled. Startup/reporting and cleanup failures preserve the
  original startup exception, with cleanup errors attached as notes and a
  fallback logger used when configured logging fails.
- Original observation: normal cleanup followed event-loop return, while
  construction, initialization, icon loading, splash lifecycle, and event-loop
  failures used separate exception paths. Cleanup was not uniformly placed in
  a `finally` structure and broad construction catches did not preserve error
  context beyond logging.
- Why it crosses boundaries: app construction, logging, settings, workers,
  database handles, and UI close lifecycle are coupled.
- Original suggestion: introduce one small lifecycle/cleanup owner or a
  context-managed startup sequence. Make cleanup idempotent, preserve the
  original exception, and ensure a traceback reaches the configured logger.
- Regression risk: leaks, orphan workers, incomplete state persistence,
  misleading startup errors, or cleanup exceptions masking the original fault.
- Validation: failure injection covered container and app construction, build,
  initialize, event-loop execution, cleanup, and configured logging. The
  focused app/startup suite passed (68 tests); `ty check`, Ruff, formatting,
  and `git diff --check` passed. Tests verify idempotent/continued cleanup and
  preservation of the original startup exception.

### [x] [P2] Large-library filter reads blocked the UI

- Evidence: `src/MyVideoExplorer/media_nav_search/filter_criteria_dialog.py:
  576-681`; `src/MyVideoExplorer/folder_filter/folder_filter.py:
  562-630,812-965`; `src/MyVideoExplorer/db/db_filter.py:428-550`;
  `src/MyVideoExplorer/db/db_filter_worker.py:15-64`.
- Observation: dialog previews and database-backed folder filtering/sorting
  executed query and result processing on the GUI thread. In read-only
  synthetic measurements, all-match video/folder queries rose from 33/36 ms
  at 1,000 rows to 158/193 ms at 10,000 rows and 762/1,045 ms at 50,000 rows.
  A selective 50,000-row year query took 150 ms. The configured checkout's
  four databases contain only 45 rows and measured 61-80 ms, so they do not
  provide a useful scale baseline.
- Status: Resolved for filter reads. Dialog previews and database-backed
  folder filtering/sorting now run through `DbFilterWorker`; cancellation
  interrupts active DuckDB queries, request IDs discard stale results, and
  query errors remain visible. Manual ordering is still applied to current
  results, and failed preview results continue to block manual saves until a
  successful retry.
- Saved-filter persistence was benchmarked separately using an isolated
  read-only export of the local catalog (6 filters, 10 manual rows): first save
  took 131.11 ms including its daily backup; subsequent saves had a 55.78 ms
  median. That write/state-update path remains synchronous and was not moved
  into the query worker; production-scale write latency remains unverified.
- Regression risk: stale previews, lost manual ordering, cancellation leaving
  active connections, or database failures being hidden.
- Validation: `pytest test/db test/folder_filter
  test/settings/test_settings_filter_tab.py test/app -q` passed. Focused
  coverage includes worker-thread execution, cancellation, stale requests,
  database failures, manual ordering, and preview retry. Ruff, formatting,
  `ty check`, and `git diff --check` passed.

### [x] [P2] Recursive playlist discovery loses traversal-error status

- Evidence: `src/MyVideoExplorer/video_player/video_finder.py`;
  `src/MyVideoExplorer/video_player/video_player.py`.
- Status: Resolved. Recursive discovery now returns a
  `RecursiveDiscoveryResult` with complete, partial, error, and cancelled
  statuses. Aggregated multi-folder discovery preserves partial/error status,
  and the launch scheduler refuses to launch partial or error results while
  cancellation remains silent.
- Regression risk: partial playlists may no longer launch after a traversal
  error; this is the safer explicit policy, but consumers must handle the
  `video_launch_failed` signal.
- Validation: focused video-player tests passed (19 tests), including partial
  traversal after one video and no launch for partial discovery. Ruff,
  formatting, `ty check`, and `git diff --check` passed.

### [x] [P2] Filter refresh uses timing instead of an explicit connection lifecycle

- Evidence: `src/MyVideoExplorer/settings/filter_refresh_worker.py`;
  `src/MyVideoExplorer/db/db_filters.py:845-927`.
- Status: Resolved. The 50 ms timing assumption was removed from
  `FilterRefreshWorker`. `DbFilters.refresh_filter` owns both read and write
  DuckDB connections through context lifetimes, releasing them before the next
  worker operation instead of assuming a fixed delay is sufficient.
- Regression risk: refresh timing is faster and no longer waits an arbitrary
  50 ms, while cancellation and per-filter failures continue to prevent or
  report the same operations.
- Validation: settings refresh and database refresh suites passed (45 tests),
  including failed and cancelled worker sequences. Ruff, formatting,
  `ty check`, and `git diff --check` passed.

### [x] [P2] Proven peer-widget reach-through and controller contract coupling

- Evidence: `src/MyVideoExplorer/media_info_side/media_info_side_view.py`;
  `src/MyVideoExplorer/app/app_container.py`;
  `src/MyVideoExplorer/app/app_controller.py`.
- Status: Resolved for the demonstrated boundaries. `MediaInfoSideView`
  re-exposes the media tag click signal; `AppContainer` no longer traverses
  nested tag widgets. Folder re-selection is deduplicated by `AppController`
  rather than stored on a Qt widget property, and root-folder inputs are
  narrowed to iterable path collections.
- Validation: app-controller, container-filtered-selection, and media-side-view
  suites passed (65 tests). Ruff, formatting, `ty check`, and
  `git diff --check` passed.

## Targeted maintainability findings

### [x] [P2] Filter criteria are encoded and parsed across producer/consumer modules

- Evidence: `src/MyVideoExplorer/utils/filter_criteria_value.py`;
  `src/MyVideoExplorer/db/db_filter.py`;
  `src/MyVideoExplorer/folder_filter/folder_filter_filter.py`;
  `src/MyVideoExplorer/folder_list/media_nav_search.py`.
- Status: Resolved for custom, quantity, and last-played comparisons.
  Shared encoding preserves the legacy `custom|operator|value` format; shared
  parsing normalizes preset/custom values and rejects malformed operators or
  values. Database predicates, in-memory filtering, media search, and widget
  restoration now consume the same contract.
- Validation: database, folder-filter, and media-navigation suites passed
  (137 tests), with round-trip and malformed-value coverage. Ruff,
  formatting, `ty check`, and `git diff --check` passed.

### [x] [P2] Settings state notification bypasses encapsulation

- Evidence: `src/MyVideoExplorer/settings/settings_state.py`;
  `src/MyVideoExplorer/settings/settings_filter_tab.py`.
- Status: Resolved. `SettingsState.batch_filter_updates()` now provides the
  public batch lifecycle. Filter import no longer toggles private notification
  state; successful mutations are coalesced and emit one settings-changed
  notification on context exit.
- Validation: settings filter-tab and settings suites passed (52 tests),
  including batch notification and partial import coverage. Ruff, formatting,
  `ty check`, and `git diff --check` passed.

### [x] [P3] Filter contracts are concentrated behind a focused mapping type

- Evidence: `src/MyVideoExplorer/utils/filter_criteria_value.py`;
  `src/MyVideoExplorer/db/db_filter.py`;
  `src/MyVideoExplorer/db/db_filters.py`;
  `src/MyVideoExplorer/folder_filter/folder_filter_table.py`;
  `src/MyVideoExplorer/folder_filter/folder_filter_filter.py`.
- Status: Resolved for filter boundaries. Stable `FilterValue` and read-only
  `FilterCriterion` mappings now describe the filter contract across UI,
  database, persistence, and playlist assembly. Legacy dict shapes and
  serialized JSON remain compatible. Player configuration remains dict-backed;
  a dataclass migration is deferred rather than mixed into an unrelated
  compatibility change.
- Validation: database, filter, and player-settings suites passed (116 tests).
  Ruff, formatting, `ty check`, and `git diff --check` passed.

### [x] [P3] Duplicate presentation/configuration vocabularies may drift

- Evidence: `src/MyVideoExplorer/utils/media_constants.py`;
  `src/MyVideoExplorer/settings/settings_filter_tab.py`;
  `src/MyVideoExplorer/folder_filter/folder_filter.py`;
  `src/MyVideoExplorer/utils/file_util.py`.
- Status: Resolved for the duplicated genre vocabulary. Settings and folder
  filtering now share `DEFAULT_GENRES`. `FileUtils` remains intact because its
  normalization and identity responsibilities are cohesive and already covered
  by direct Windows/POSIX and filesystem caller tests; a split would add
  compatibility cost without a demonstrated boundary benefit.
- Validation: utility, folder-filter, and settings-filter suites passed
  (121 tests). Ruff, formatting, `ty check`, and `git diff --check` passed.

## Positive maintainability observations

- Entry flow is clear: `main.py` delegates to `app_main.run()`, the container
  owns construction, and `App.build()` stays separate from DI construction.
- Feature folders largely follow one-class-per-file and snake_case naming.
- Shared path helpers use POSIX normalization and host-aware identity.
- Worker modules exist for database, filtering, scanning, import/export, and
  media metadata work, providing a usable direction for further extraction.
- Focused test modules mirror many source feature areas.

## Deduplicated conclusions

- The strongest cross-app risk is lifecycle/cleanup: database operations,
  workers, startup, and shutdown need a deterministic ownership contract.
- The strongest maintainability drift risks are filter encoding/type contracts
  and settings/state encapsulation.
- Line-count alone is not sufficient to split `AppContainer`,
  `SettingsFilterTab`, or `FilterCriteriaDialog`; split by independently owned
  lifecycle or workflow responsibility.

## Conclusion

This pass directly sampled high-risk integration boundaries but did not
perform a full-file or full-test audit and did not measure UI latency.
Coverage is partial. The next action should be bounded by the existing
database-worker lifecycle and startup-cleanup concerns, then filter-contract
typing and encapsulation. Create and reconcile per-folder reports before
claiming complete whole-app coverage.
