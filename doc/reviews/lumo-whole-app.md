# Whole-App Review — Code Quality, Maintainability & Best Practices

> Source: Lumo review of the whole app, based on `doc/quick-context.agent.md`,
> `doc/python-best-practices.agent.md`, and inspection of core files
> (`app_container.py`, `app_controller.py`, `app_signals.py`, `db_filter.py`).
> Companion task checklist: `doc/reviews/lumo-implementation.md`.

## Overall assessment

The codebase is in good shape: clean feature folders, consistent naming,
one-class-per-file discipline, dated SQL migrations, POSIX path discipline,
and a deliberate DI/container architecture. The suggestions below are where to
invest next, ordered by expected payoff vs. risk.

---

## 1. `app_container.py` is doing too much (highest impact)

`AppContainer` is simultaneously: DI composition root, signal wiring hub,
query-worker lifecycle manager, playlist builder, and window placement logic.

Suggested extractions (each self-contained and low-risk):

- **Window placement** (`_parse_window_size`, `_apply_window_size`,
  `_apply_window_position`, `resize_window`, the `DEFAULT_WINDOW_SIZE` /
  `MIN_WINDOW_SIZE` constants) → a dedicated service, e.g.
  `app/window_placement.py`. The container delegates.
- **Playlist building** (`_build_filtered_playlist_paths` and the enqueue
  plumbing) → pure logic in its own module; highly testable in isolation.
- **Query worker lifecycle**: `AppQueryDispatcher` already exists, but the
  container still holds `_query_workers`, `_latest_search_request_id`,
  `_cancel_query_workers`, `_invalidate_*`. Finish the extraction so the
  container only *composes* and wires.

## 2. Violations of the project's own decoupling rule (Law of Demeter)

Best practices say widgets must stay self-contained, but the container reaches
deep into peers:

```python
self.media_info_side_view.side_content_widget.tag_cloud_widget.tag_clicked
self.folder_list.folder_list_view.property("last_selected_folder")
```

- `media_info_side_view` should re-expose `tag_clicked` as its own signal.
- The `last_selected_folder` dedup check stores app state as a Qt property on
  a widget — view-layer state. Move it into `AppState` (which already has
  `prior_folder`) and let the controller decide "is this a change".

## 3. Stringly-typed signal registry

In `app_signals.py`, `METADATA` duplicates every signal name as a bare string
keyed by string. `emit_payload` guards with `hasattr` and raises at runtime —
a typo in a signal name only fails when that code path executes.

- Derive names from the `Signal` attributes themselves (iterate class attrs)
  or use `Final` constants / an enum, so renames are caught statically.
- Drop the silent-fallback `cast(str, metadata.get(...))`; log a warning when
  a registered signal lacks metadata.
- Add a completeness test: every `Signal` attribute has a `METADATA` entry.
- `SignalPayload.data: Any` erases payload typing. Consider `data: object`
  plus per-signal payload type comments or a few `TypedDict` payload types.

## 4. Filter values encoded in magic strings, parser logic duplicated

`db_filter.py` parses strings like `"custom|>=|2026-01-01"`, `"<12"`,
`"never"`; the producing widgets (`filter_qty_played_widget`,
`filter_last_played_widget`, genre combo) encode the matching strings on the
other side. Nothing enforces agreement — a renamed preset silently produces no
filter condition.

- Define a single `FilterCriterion` representation + parser module (extend
  `utils/filter_criteria_value.py`) as the only place that knows the
  encodings, imported by both producers and consumers.
- Round-trip tests: every widget-emittable value must parse; every parsed
  value must map to a SQL condition.

## 5. Typing escapes

- `DbFilter.__init__(self, settings_state: Any, ...)` — inject the concrete
  settings model type.
- Filters flow through the app as `list[dict[str, Any]]`
  (`collect_filters()`, `_build_filtered_playlist_paths`). A `TypedDict` or
  dataclass would turn `f.get("filter", "")` mistakes into type errors.
- Player configs are raw dicts accessed as `config["id"]`,
  `config.get("executable", "")`, defended with `deepcopy` and string casts.
  A small `VideoPlayerConfig` dataclass removes the defensive code.

## 6. Inconsistent error handling

- `AppController.set_current_folder` / `set_current_file` wrap trivial
  assignments in `try/except Exception` that cannot realistically throw,
  while sibling setters (`set_current_image`, `set_current_tab`) do not.
  Remove the dead try/excepts or justify them.
- `app_container.__init__` has three sequential `try/except Exception ... raise`
  blocks. Broad catches during construction hide bugs (an `AttributeError`
  becomes "Error initializing Settings"). Catch narrower, or log with
  traceback (`log_util.exception` / `repr(e)`).

## 7. Possible duplication: `ffprobe_util` / `ffprobe_worker` in `db/` and `utils/`

Two same-named module pairs is a smell. Either they diverged intentionally
(then rename to disambiguate, e.g. `db/ffprobe_catalog.py`) or one is stale.
Check before someone updates the wrong one.

## 8. Contracts made flexible to compensate for unclear types

- `_on_filtered_items` runtime self-heals:
  ```python
  if not isinstance(folder_paths, list):
      folder_paths = sorted(...)
  ```
  Fix the contract instead: `populate_view` always returns `list[str]`, then
  delete the fallback. Otherwise a future refactor could silently take the
  fallback path forever.
- `AppController._normalize_folder_paths` accepts
  `list | tuple | set | str | None`, pushing union-handling complexity into
  the controller. Normalize at call sites.

## 9. Smaller items

- **Naming**: `folder_filter/folder_filter_filter.py` with class
  `FolderFilterFilter` — the stutter suggests an unclear module boundary.
  Consider clearer names (`FilterPanel`, `FilterPredicate`).
- **`AppContainer._connect(signal, slot)`** adds nothing over
  `signal.connect(slot)`. Drop it — or give it a real job, e.g. a central
  connection-logging/debug hook (useful for a signal-bus architecture).
- **`db_filter.py` mixes concerns**: SQL building, date math, and path
  helpers in one class. Splitting condition-builders into
  `db/filter_conditions.py` makes them unit-testable without the class.
- **Unit-test targets** (cheap, high-value pure logic, if not already
  covered): `db_filter` condition builders, `_parse_window_size`,
  `_build_filtered_playlist_paths`.

## Priority order

1. Extract window placement + playlist building from `AppContainer`.
2. Kill deep peer-widget reach-throughs; move `last_selected_folder` into `AppState`.
3. Type-safe signal names + completeness test.
4. Centralize filter-value encoding with round-trip tests.
5. Typing cleanup (`Any` injections, filter dicts → dataclasses).
6. Resolve the `ffprobe` duplication.
