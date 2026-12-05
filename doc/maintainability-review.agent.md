# Maintainability Review Playbook

Use this playbook for evidence-based reviews of feature packages in
`src/MyVideoExplorer/`. It applies only to application source and directly
related tests; keep review reports and implementation trackers under `doc/reviews/`.

Before work, read `doc/quick-context.agent.md`,
`doc/python-best-practices.agent.md`, `doc/development.md`, and
`.junie/AGENTS.md`.

## Review records

- Copilot: `doc/reviews/copilot-implementation.md` and
  `doc/reviews/copilot-whole-app.md`.
- Junie: `doc/reviews/junie-implementation.md` and
  `doc/reviews/junie-whole-app.md`.

Every AI may read every `[ai]-implementation.md` and `[ai]-whole-app.md`, but
only its own implementation and synthesis files are its official working
records. Do not create a separate progress queue or JSON state file.

For Copilot reviews, the implementation tracker is canonical for unresolved
work and cold-start continuation. Mark completed items `[X]` and unresolved
items `[ ]`; mark active synthesis or review work `[-]`.

## Guardrails

- Never run `git add` or `git commit`.
- A review changes reports and its own tracker only. Do not implement application
  changes unless the user separately requests implementation.
- Review one package at a time unless the user explicitly authorizes a batch or
  whole-app review.
- Preserve existing reports and tracker history. Reconcile stale source coverage
  rather than silently replacing historical findings.
- Treat findings as evidence-based suggestions, not proof that a mechanical
  split or rename is required.
- Ignore `.venv`, `build/`, `dist/`, cache directories, runtime `db/`, `cfg/`,
  `log/`, and generated assets unless a finding directly involves source-owned
  defaults or packaging.

## Current app boundaries

Start with the named feature package and its mirrored `test/` package. Follow
only relevant nearby boundaries:

- Entry: `src/MyVideoExplorer/main.py` and `__main__.py`.
- Startup/composition: `app/app_main.py`, `app/app_container.py`, `app/app.py`,
  `app/app_builder.py`, and `app/app_state_handler.py`.
- App control: `app/app_controller.py`, `app/app_signals.py`,
  `app/app_signal_wiring.py`, and `app/app_interaction_handler.py`.
- Async coordination: `app_operations/`.
- DB domain: `db/`.
- UI navigation/media: `folder_*`, `file_list/`, `image_list/`, `media_*`,
  `media_nav_search/`, `tag_cloud/`, and `video_player/`.
- Shared behavior: `utils/`, `theme/`, `settings/`, `lang/`, and `widgets/`.

## Review workflow

1. Select the package named by the user, or use the official tracker for an
   explicitly authorized continuation.
2. Read the package recursively and inventory its mirrored tests. Follow only
   direct callers, signals, utilities, and workers needed to verify behavior.
3. Check responsibilities, cohesion, discoverability, naming, error handling,
   thread boundaries, lifecycle, and test coverage.
4. Cite repository-relative paths and line ranges. Distinguish source evidence,
   inference, and optional improvement.
5. For each finding, state the observation, focused suggestion, benefit and
   trade-offs, affected callers/regression risk, and validation.
6. Update the canonical tracker and report; then stop unless broader scope was
   explicitly authorized.

## Implementation continuation

When asked to continue implementation:

- Choose the next pending tracker item with clear, linked evidence.
- Consult the linked report for scope and validation.
- Mark `[X]` only after relevant verification.
- Preserve completed and unresolved history.
- Do not expand scope because of an adjacent concern.

## Package report format

```markdown
# maintainability review

Status: complete | draft

## Scope
- Source files examined: `...`
- Tests examined: `...`
- Related callers/integration points sampled: `...`
- Omitted areas and uncertainty: `...`

## Findings

### [status] [P1 | P2 | P3] Concise, actionable title
- Evidence: `path/to/file.py:10-24`
- Observation: What the code currently does, without overstating evidence.
- Suggestion: A focused change and the responsibility/boundary it clarifies.
- Benefit and trade-offs: Why this is worthwhile and what it costs.
- Callers and regression risks: Affected integrations and likely failure modes.
- Validation: Focused tests or checks that would establish safety.

## Review conclusion
State the most important next action, or say no actionable findings were
identified in the examined scope. This is not a claim about omitted areas.
```

Use priorities consistently: `P1` for a high-impact maintainability or
correctness risk that merits prompt attention, `P2` for a meaningful focused
improvement, and `P3` for a low-risk optional refinement. Do not manufacture a
finding to fill the template. A complete report with no findings is valid.

## Pauses, failures, and explicit continuation

- A failed operation does not authorize changing scope; preserve the report,
  draft, and tracker before retrying.
- Completing one package is not consent to review the next.
- Save a checkpoint after interruption: reviewed paths, findings, open
  questions, and exact next inspection targets.
- Reconcile renamed or moved folders instead of silently deleting historical
  evidence.

## Optional whole-app synthesis

Normally synthesize after package reports. Synthesis does not replace direct
folder evidence. An early overview must be labeled partial and enumerate
unreviewed packages.

For an explicitly requested independent whole-app review:

- Establish the current source-package and report inventory first, excluding
  caches and generated files. Read application code directly before consulting
  historical reports; use those reports as navigation and comparison material,
  not as evidence for newly claimed findings.
- Sample the important source and test boundaries across every feature area,
  then follow the wiring needed to verify cross-app behavior. Record which
  files and tests were directly examined and which were only inventoried or
  sampled. Do not imply that a representative read covers every file or test.
- Keep the synthesis `partial` unless every feature folder has a current
  completed report and the report-to-source coverage has been reconciled.
  Distinguish historical report completion from findings independently
  revalidated in the current pass.
- When usage limits or context make a full pass impractical, checkpoint the
  exact reviewed areas, verified findings, open questions, and next inspection
  targets in `doc/reviews/[ai]-implementation.md`. Continue using that file
  as the sole checklist; do not create `progress.json` or another progress
  queue.
- Do not change application code during a review. For large classes, identify
  a cohesive responsibility and migration benefit before suggesting an
  extraction; a line count alone is not evidence that a widget or class should
  be split.

When the user requests synthesis:

1. Read `doc/reviews/[ai]-implementation.md` and the available package reports.
   Compare them with the current source-package inventory; identify missing,
   stale, draft-only, or absent reports rather than treating them as complete.
2. Group overlapping findings by underlying responsibility or integration,
   retain the clearest evidence, and distinguish repeated symptoms from
   independent risks. Preserve priority and uncertainty; do not inflate
   severity because multiple reports mention the same concern.
3. Target-read root entry points and wiring that connect features, such as
   `src/MyVideoExplorer/main.py`, `src/MyVideoExplorer/__main__.py`,
   `src/MyVideoExplorer/app/app_main.py`,
   `src/MyVideoExplorer/app/app_container.py`,
   `src/MyVideoExplorer/app/app_signals.py`, and
   `src/MyVideoExplorer/app/app_controller.py`. Follow only the relevant
   constructor dependencies, signals, and selected consumers needed to verify
   cross-feature claims. Use reports to choose further reads rather than
   reloading every module.
4. Verify each synthesized finding against current code and cite
   repository-relative paths and line ranges. Note any integration questions
   that could not be confirmed, along with focused validation that would reduce
   the uncertainty.
5. Write the requested synthesis to `doc/reviews/[ai]-whole-app.md` unless
   the user specifies another path. Include review coverage (completed, pending,
   missing, stale, and draft-only folders), cross-app findings, deduplicated
   folder-level findings, omitted integration areas, and an overall conclusion.
   Do not create this report during setup.

For an early overview, title the report **Partial whole-app overview** and say
which feature reports or integration points remain unreviewed. For a final
synthesis, only claim complete folder coverage if every inventoried feature
folder has a current completed report; otherwise label it partial and list the
gaps. The synthesis is a reasoned aggregation and targeted integration check,
not evidence that unexamined files are defect-free.

## Whole-app report format

```markdown
# Whole-app maintainability synthesis

Coverage: partial | complete
Implementation status: `doc/reviews/[ai]-implementation.md`

## Coverage accounting
- Completed folder reports: `N / N`
- Pending, missing, stale, or draft-only folders: `...`
- Integration points sampled: `...`
- Omitted areas and uncertainty: `...`

## Cross-app findings
### [status] [P1 | P2 | P3] Concise, actionable title
- Evidence: `path/to/file.py:10-24`
- Related folder reports: `...`
- Observation and why it crosses boundaries: `...`
- Suggested improvement and trade-offs: `...`
- Affected callers and regression risks: `...`
- Focused validation: `...`

## Deduplicated folder findings
- Group related findings and link their folder reports; retain priority and
  distinguish recurring symptoms from independently verified issues.

## Conclusion
State whether coverage is complete, the highest-value next action, and what
remains unverified. For partial coverage, name the gaps explicitly.
```

Update [status] with [-] for in progress, [X] for complete, [ ] for pending.

Replace the placeholders with observed facts. A synthesis based on synthetic
or partial reports must label those inputs as synthetic or partial; never
present them as real application findings.
