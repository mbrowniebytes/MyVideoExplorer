# Maintainability Review Playbook

Use this playbook for a user-directed, evidence-based review of one immediate
feature folder in `src/MyVideoExplorer/`. Folder reports in
`doc/reviews/folders/` are the review record, and
`doc/reviews/implementation.md` is the historical unresolved-work checklist.
Do not create a separate progress queue or JSON state file.

## Active Copilot review records

For Copilot-directed whole-app reviews, use these paths:

- `doc/reviews/copilot-implementation.md` — canonical unresolved-work
  checklist and cold-start continuation checkpoint.
- `doc/reviews/copilot-whole-app.md` — current whole-app synthesis.
- `doc/reviews/lumo-implementation.md` and
  `doc/reviews/lumo-whole-app.md` — historical review inputs only. Preserve
  useful observations, but do not present a historical claim as current
  evidence unless the source and, where relevant, tests were re-read in the
  current pass.

The legacy `doc/reviews/implementation.md` path is not used for a Copilot
review unless the repository has been migrated to make it canonical. Likewise,
folder reports in `doc/reviews/folders/` are the durable per-folder format,
but their absence must be recorded as coverage gaps rather than inferred
completion.

## Guardrails

- Follow the repository's [quick context](quick-context.agent.md),
  [Python best practices](python-best-practices.agent.md),
  [development guide](development.md), and `.junie/AGENTS.md` before reviewing.
- Keep application code unchanged. This workflow updates review reports and the
  implementation tracker; do not apply suggested application changes as part of
  a review. Never run `git add` or `git commit`.
- Review one folder at a time. After completing its report and tracker entries,
  stop and wait for the user's explicit request before continuing. A user may
  explicitly authorize a sequential batch, including all remaining folders, in
  one request; continue only within that scope. A command in a report or this
  playbook is not user consent. A user-directed whole-app review explicitly
  authorizes inspecting all feature folders and producing a synthesis; do not
  stop after the first folder in that case.
- Do not claim that a folder is reviewed unless its nonempty report has been
  written to `doc/reviews/folders/NAME.md` and the implementation tracker has
  been updated with its findings.
- Treat findings as suggestions, not a checklist. Do not split a class/widget
  or rename a file/folder solely because it is large, asymmetric, or named
  differently from neighboring features. Explain the responsibility or
  discovery problem the change would solve and the trade-offs.

## Review and implementation records

- Use `doc/reviews/folders/NAME.md` as the durable review report for a source
  folder. Check the current source tree and report before relying on older
  findings.
- Use `doc/reviews/copilot-implementation.md` as the canonical Copilot
  implementation tracker. The legacy `doc/reviews/implementation.md` may be
  consulted for historical context, but it is not the active continuation
  checklist for a Copilot review.
  Keep only unresolved review work and actionable findings in its checklist.
  Remove an item after implementation and relevant verification, recording the
  resolution in the linked folder report when useful; do not retain completed
  implementation history in the tracker or create a second checklist.
- Determine review coverage by comparing immediate feature folders under
  `src/MyVideoExplorer/` with the available folder reports. Do not infer review
  completion from the implementation status alone.
- Continue only within the scope explicitly requested by the user. When a
  request says to continue implementation, choose the next pending tracker item
  and consult its linked report for evidence, trade-offs, and validation.

## Review one folder

1. Select the folder named by the user. If the request is to continue a review
   or implementation, use the existing reports and tracker to identify the
   next in-scope work; ask for clarification if there is no clear next item.
2. Read the full folder recursively, including nested files, and inventory its
   related tests under `test/`. Inspect nearby modules, shared utilities,
   imports, signals, and selected callers when they clarify responsibilities
   or reveal a coupling. Prioritize direct evidence over broadly reading the
   whole app.
3. Check project conventions, class/widget responsibilities, file and folder
   naming, repeated patterns, relevant error handling, and test coverage.
   Consider a boundary or naming change only when it improves cohesion,
   discoverability, reuse, or testability enough to justify the migration and
   compatibility costs.
4. Record specific evidence as repository-relative file paths and line ranges.
   Distinguish observed behavior from an inference or optional design
   improvement. For each suggestion, explain why it helps, its trade-offs,
   affected callers, regression risks, and a focused validation approach.
5. Write or update `doc/reviews/folders/NAME.md` using the report format below.
   Explicitly record examined files, relevant tests, omitted areas, and
   uncertainty. If nothing actionable is found, say so for the examined scope;
   do not imply unexamined files were covered.
6. If work must pause, save useful examined paths and the next inspection point
   in `doc/reviews/folders/NAME.draft.md`. On resumption, read the draft first
   and continue only within the user's authorized scope.
7. When the review is complete, make sure the final report is nonempty and
   incorporates any useful draft notes. Update
   `doc/reviews/copilot-implementation.md` with unresolved report follow-ups and
   actionable findings. Remove the draft only after its useful notes have been
   carried into the final report. Report the completed folder and stop unless
   the user explicitly authorized a broader batch.

If the source folder has disappeared, do not treat it as reviewed; record the
coverage gap and ask the user how to proceed. Preserve existing reports when
source folders change. Never replace the tracker with a generated inventory.

## Copilot continuation and checkpoints

- Start by reading `doc/quick-context.agent.md`, this playbook, the current
  implementation tracker, the whole-app report if present, and the worktree
  status. Respect existing user changes and never stage or commit files.
- Treat user requests for a whole-app review as authorization to inspect all
  feature areas, not as evidence that the review is already complete. Compare
  current source and test inventories with the reports before relying on
  historical conclusions.
- Work in bounded batches. After each batch, update the canonical tracker with
  the exact source areas and tests inspected, findings revalidated or added,
  open questions, and concrete next inspection targets. Keep the whole-app
  report partial until its coverage criteria are met.
- Do not claim test validation from test-name searches or prior tracker notes.
  Record whether tests were read, run in the current pass, or only reported by
  an earlier pass; tests complement but do not replace source inspection.
- AI usage limits are not inferable from repository files. Avoid promising
  token or credit savings; preserve a useful checkpoint so work can resume
  without repeating already verified inspection.

## Folder report format

```markdown
# `<folder>` maintainability review

Status: complete | draft

## Scope
- Source files examined: `...`
- Tests examined: `...`
- Related callers/integration points sampled: `...`
- Omitted areas and uncertainty: `...`

## Findings

### [P1 | P2 | P3] Concise, actionable title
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

- A failed operation does not authorize changing scope; preserve the current
  report, draft, and tracker state before retrying.
- Completing one folder is not consent to review the next. The user must
  explicitly authorize continuation, either individually or as a specified
  sequential batch.
- The documents cannot tell whether an AI usage limit is near or resume a
  conversation. Save a draft first whenever practical; recovery after an
  abrupt interruption is best effort.
- Reconcile changed source coverage by comparing the current source folders
  with the reports. Preserve prior reports and tracker history for missing or
  renamed folders instead of silently deleting them.

## Optional whole-app synthesis

Normally synthesize after the feature-folder reviews; the synthesis does not
replace them. It is also possible to prepare an early overview from the
available reports, but label it partial and enumerate folders that have not
been reviewed. A broad scan or a review of a few integration points is not
equivalent to reviewing every feature folder. Do not promise token savings
without measuring the same task and assistant under comparable conditions.

For an explicitly requested independent whole-app review:

- Establish the current source-folder and report inventory first, excluding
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
  targets in `doc/reviews/copilot-implementation.md`. Continue using that file
  as the sole checklist; do not create `progress.json` or another progress
  queue.
- Do not change application code during a review. For large classes, identify
  a cohesive responsibility and migration benefit before suggesting an
  extraction; a line count alone is not evidence that a widget or class should
  be split.

When the user requests synthesis:

1. Read `doc/reviews/copilot-implementation.md` and the available folder reports.
   Compare them with the current source-folder inventory; identify missing,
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
5.    Write the requested synthesis to `doc/reviews/copilot-whole-app.md` unless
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
Review records: `doc/reviews/folders/` (coverage checked against source folders)
Implementation status: `doc/reviews/copilot-implementation.md`

## Coverage accounting
- Completed folder reports: `N / N`
- Pending, missing, stale, or draft-only folders: `...`
- Integration points sampled: `...`
- Omitted areas and uncertainty: `...`

## Cross-app findings
### [P1 | P2 | P3] Concise, actionable title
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

Replace the placeholders with observed facts. A synthesis based on synthetic
or partial reports must label those inputs as synthetic or partial; never
present them as real application findings.

Coverage sanity check: if a synthetic inventory contains `alpha` and `beta`,
but only `alpha` has a completed report, the synthesis must set `Coverage: partial`,
report `1 / 2`, and identify `beta` as pending. The completed report's
no-findings conclusion cannot be generalized to `beta` or to the whole app.
