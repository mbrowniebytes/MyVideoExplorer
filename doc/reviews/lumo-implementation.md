# Implementation Checklist — Whole-App Review Fixes

> Tasks from `doc/reviews/lumo-whole-app.md`. Work one task at a time; mark
> progress and resume later. Each task ends with a project-defined check.
>
> Legend: `[ ]` todo · `[~]` in progress · `[x]` done · `[x]` w/ `SKIPPED:`
> note if intentionally deferred.
>
> After every task: run `ruff check --fix && ruff format`, `ty check`, and
> `pytest` (headless: `$env:QT_QPA_PLATFORM='offscreen'; pytest`).
> **NEVER** `git add` / `git commit` — leave staging to the maintainer.
>
> Notes column conventions: record what changed, what was skipped, and where
> follow-ups live (file:line) so a future session can resume cold.

---

## Phase 1 — Slim down `AppContainer` (Priority 1)

### [ ] 1.1 Extract window placement into `app/window_placement.py`
- Move `DEFAULT_WINDOW_SIZE`, `MIN_WINDOW_SIZE`, `_parse_window_size`,
  `_apply_window_size`, `_apply_window_position`, `resize_window` out of
  `AppContainer`.
- New `WindowPlacement` service (constructor takes settings model + log_util);
  container calls it, keeps only delegation lines.
- Wire existing signal connections to the new service.
- Verify: app launches with saved size/position unchanged; maximized and
  centered presets behave as before.
- Notes:

### [ ] 1.2 Extract playlist building from `AppContainer`
- Move `_build_filtered_playlist_paths` (pure logic) to its own module
  (suggest `app/playlist_builder.py` or `folder_filter/playlist_builder.py`).
- Move `_enqueue_filtered_playlist` request assembly (filter collection,
  folder_order snapshot, request-id bookkeeping) into the extraction or the
  query dispatcher — container keeps only the signal hookup.
- Add unit tests for folder ranking + search-intersection behavior
  (see task 8.3).
- Notes:

### [ ] 1.3 Finish query-worker extraction into `AppQueryDispatcher`
- Move `_query_workers`, `_query_shutdown`, `_latest_search_request_id`,
  `_latest_playlist_request_id`, `_cancel_query_workers`,
  `_invalidate_search_queries`, `_invalidate_playlist_queries`,
  `_start_query_worker` ownership from `AppContainer` into
  `AppQueryDispatcher` (or `AppQueryWorker` registry behind it).
- Container keeps only dispatcher construction + `aboutToQuit` wiring.
- Verify: rapid successive searches don't leak workers; app quits cleanly.
- Notes:

### [ ] 1.4 Drop or repurpose `AppContainer._connect`
- If dropped: call `signal.connect(slot)` directly everywhere.
- If kept: give it a real job (e.g. debug-logging of connections behind a
  log-level flag) and document it in `doc/quick-context.agent.md`.
- Notes:

## Phase 2 — Decoupling fixes (Priority 2)

### [ ] 2.1 Re-expose `tag_clicked` from `MediaInfoSideView`
- `MediaInfoSideView` declares its own `tag_clicked` signal, connected
  internally to `side_content_widget.tag_cloud_widget.tag_clicked`.
- Container connects to `self.media_info_side_view.tag_clicked`.
- Notes:

### [ ] 2.2 Move `last_selected_folder` out of the widget into `AppState`
- Remove `folder_list_view.setProperty("last_selected_folder", ...)`
  usage in `_on_folder_selected`.
- Use `AppState.prior_folder` / `current_folder` comparison in
  `AppController.set_current_folder` (it already has `force=`) so the
  controller is the single source of dedup truth.
- Verify: re-selecting the same folder doesn't trigger redundant refreshes;
  switching folders refreshes once.
- Notes:

### [ ] 2.3 Audit remaining peer-widget reach-throughs
- Grep for `\w+\.\w+\.\w+_widget\.` chains in `app/` (3+ hops) and resolve
  each by re-exposing a signal/method on the owning component.
- Known suspects: anything reaching into `media_info_side_view` internals,
  `folder_list.media_nav_search.*` direct calls, `folder_nav_filters.*` deep
  attributes (`filter_table`, `db_filter`) accessed in
  `_enqueue_filtered_playlist`.
- Notes:

## Phase 3 — Signal registry hardening (Priority 3)

### [ ] 3.1 Make signal names type-safe
- Replace bare-string `emit_payload(signal_name, ...)` calls in
  `AppController` with references derived from the `Signal` attributes
  (constants, enum, or class-attribute iteration).
- Goal: renaming a signal breaks at type-check time, not at runtime.
- Decide approach first (constant per signal is the least invasive) and note
  it here before implementing.
- Notes:

### [ ] 3.2 METADATA completeness: warn at runtime, test at CI
- `SignalRegistry`: log a warning once when a signal has no `METADATA`
  entry; remove silent `cast` fallbacks.
- Add test: every public `Signal` attribute on `SignalRegistry` has a
  `METADATA` entry (and vice versa).
- Notes:

### [ ] 3.3 Introduce payload typing (incremental)
- Change `SignalPayload.data: Any` → `data: object`; fix resulting `ty` noise
  where payload types are actually used.
- Optionally add `TypedDict` payload shapes for the hottest signals
  (`selected_folder_changed`, `file_changed`) — start with 1–2, not all.
- Notes:

## Phase 4 — Filter-value contract (Priority 4)

### [ ] 4.1 Centralize filter-value encodings in `utils/filter_criteria_value.py`
- Move knowledge of `"custom|<op>|<value>"`, `"never"`, `"last_week"`,
  `"<12"`, `">100"` etc. into one module.
- `db/db_filter.py` condition-builders consume the parsed form;
  `folder_filter/filter_qty_played_widget.py`,
  `filter_last_played_widget.py`, genre combo produce via the same module.
- Preserve exact stored values (backward compat with saved filters in
  `db/filter_catalog.db`) — do not change serialized format in this task.
- Notes:

### [ ] 4.2 Split condition-builders into `db/filter_conditions.py`
- Move `_build_last_played_condition`, `_build_qty_played_condition` (+ tag/
  genre condition builders if separable) out of `DbFilter`.
- `DbFilter.build_query` composes from the new module.
- Notes:

### [ ] 4.3 Round-trip tests for filter values
- Every widget-emittable value parses; every parsed value maps to a SQL
  condition; unknown/garbage values degrade to `None` (documented behavior).
- Include the custom-op set `{"=", "!=", ">", ">=", "<", "<="}` as a fixture.
- Notes:

## Phase 5 — Typing cleanup (Priority 5)

### [ ] 5.1 Replace `Any` dependency injections
- `DbFilter.__init__(settings_state: Any, ...)` → concrete settings model
  type. Sweep other `Any`-typed constructor params in `db/`, `settings/`,
  `app/` similarly.
- Watch for import cycles; if one appears, prefer moving the type to
  `*_model.py`/protocol module over lazy imports (project bans conditional
  imports).
- Notes:

### [ ] 5.2 Dataclass for filter criteria (replace `list[dict[str, Any]]`)
- Introduce `FilterCriterion` (TypedDict minimum, dataclass preferred) used by
  `collect_filters()`, `db_filter.build_query`, playlist builder.
- This pairs naturally with Phase 4; if doing both, land 4.x first.
- Notes:

### [ ] 5.3 `VideoPlayerConfig` dataclass
- Replace raw player-config dicts (`config["id"]`,
  `config.get("executable", "")`, deepcopy defenses, `str(...)` casts) with a
  dataclass; adapt settings persistence + `title_widget.set_video_players`.
- Notes:

## Phase 6 — Error handling consistency (Priority 6)

### [ ] 6.1 Remove dead try/excepts in `AppController` setters
- `set_current_folder`, `set_current_file`: assignments + signal emit cannot
  plausibly throw; align with `set_current_image` / `set_current_tab`.
- If a try/except is kept for a real reason, add a comment saying why.
- Notes:

### [ ] 6.2 Narrow construction-time exception handling in `AppContainer`
- The three `try/except Exception ... raise` init blocks: catch narrower
  (OSError/JsonError/etc.) or switch to `log_util.exception(...)` so the
  traceback is preserved.
- Ensure startup failure path still surfaces a clear log line.
- Notes:

## Phase 7 — Duplication & naming (Priority 7)

### [ ] 7.1 Investigate `ffprobe_util` / `ffprobe_worker` duplication
- Compare `db/ffprobe_util.py` vs `utils/ffprobe_util.py` (same for worker).
- Three outcomes, pick one and record it: (a) merge into `utils/`,
  (b) rename `db/` pair to reflect its role (e.g. catalog-side), (c) confirm
  they serve different layers and document the distinction in
  `doc/quick-context.agent.md`.
- Notes:

### [ ] 7.2 Rename `FolderFilterFilter` / `folder_filter_filter.py`
- Propose + implement clearer names (`FilterPanel`, `FilterPredicate`, or
  similar). Includes file rename, class rename, all references, and
  `doc/quick-context.agent.md` mention of the module's role.
- Only if manageable — record decision even if SKIPPED.
- Notes:

### [ ] 7.3 Fix `populate_view` return contract
- Ensure `FolderList.populate_view` always returns `list[str]`.
- Delete the `isinstance(folder_paths, list)` fallback in
  `AppContainer._on_filtered_items`.
- Notes:

### [ ] 7.4 Normalize folder-path inputs at call sites
- Narrow `AppController.set_root_folders` signature to `Iterable[str] | None`
  (or `list[str]`); callers convert single strings before calling.
- Notes:

## Phase 8 — Tests (continuous; finalize at end)

### [ ] 8.1 Unit tests: window placement parsing
- `_parse_window_size` variants: `1600x900`, `app_size_1600x900`, garbage,
  empty; clamping to `MIN_WINDOW_SIZE`.
- Notes:

### [ ] 8.2 Unit tests: playlist builder
- Folder-rank ordering, search-intersection exclusion, empty-input cases.
- (Depends on 1.2 extraction landing first.)
- Notes:

### [ ] 8.3 Unit tests: filter condition builders
- All preset values, custom ops, malformed inputs → `None`.
- (Depends on 4.2 extraction; skip until landed.)
- Notes:

### [ ] 8.4 Signal registry completeness test
- Covered by 3.2; checkbox here to confirm test exists and runs in CI.
- Notes:

### [ ] 8.5 Final regression pass
- `ci.ps1` (or `ci.sh`) full local CI green.
- Manual smoke: scan a folder, browse, filter, play, restart (settings/
  window geometry persist).
- Notes:

---

## Progress log

| Date       | Tasks done | Notes |
|------------|------------|-------|
| 2026-11-29 | —          | Plan created |
