# Maintainability Review Playbook

Use this playbook for evidence-based reviews of `src/MyVideoExplorer/` and
directly related tests. Store review reports and trackers in `doc/reviews/`.
Consult `doc/quick-context.agent.md` and `doc/python-best-practices.agent.md`
for project conventions; read `doc/development.md` when workflow details matter.

## Review records

- Use `copilot-implementation.md` / `copilot-whole-app.md` or
  `junie-implementation.md` / `junie-whole-app.md` for the corresponding AI.
- All AIs may read all records; each uses only its own tracker and synthesis as
  official working records. Do not create another queue or state file.
- The implementation tracker is canonical for unresolved work and continuation.
  Mark items `[X]` complete, `[ ]` pending, and `[-]` active.

## Guardrails

- Never run `git add` or `git commit`.
- Change reports and your own tracker only; implement application changes only
  when separately requested. Review one package unless broader scope is authorized.
- Preserve report/tracker history; reconcile stale coverage instead of erasing
  findings. Suggestions require evidence; avoid mechanical split/rename claims.
- Ignore `.venv`, `build/`, `dist/`, caches, runtime `db/`, `cfg/`, `log/`, and
  generated assets unless source defaults or packaging are directly involved.

## Review boundaries

Start with the named feature and its mirrored tests. Follow only direct callers,
signals, workers, and shared utilities needed to verify behavior; use the
architecture and package map in `doc/quick-context.agent.md` to locate them.

## Review workflow

1. Select the requested package, or the tracker item for an authorized continuation.
2. Read the package and inventory mirrored tests; trace only relevant integrations.
3. Assess responsibility/cohesion, discoverability, errors, threading/lifecycle,
   and test coverage.
4. Report evidence (repository-relative path and lines), inference, focused
   suggestion, benefit/trade-offs, affected callers/risk, and validation.
5. Update the canonical report and tracker; stop at the authorized scope.

For requested implementation continuation, take the next pending item with
linked evidence, follow its report's scope/validation, and mark `[X]` only after
verification. Preserve history and do not expand scope to adjacent concerns.

## Package report format

```markdown
# maintainability review

Status: complete | draft

## Scope
Source/tests examined: `...`; integrations sampled: `...`; omissions or
uncertainty: `...`.

## Findings

### [status] [P1 | P2 | P3] Concise, actionable title
- Evidence: `path/to/file.py:10-24`; state observed behavior without overclaiming.
- Suggestion and rationale/trade-offs: Focused change, responsibility clarified,
  benefit, and cost.
- Callers and regression risks: `...`
- Validation: Focused tests or checks: `...`

## Review conclusion
State the most important next action, or say no actionable findings were
identified in the examined scope. This is not a claim about omitted areas.
```

Priorities: `P1` high-impact/prompt, `P2` meaningful/focused, `P3` optional/low
risk. Do not invent findings; a complete report may have none.

## Pauses, failures, and explicit continuation

- Failures do not expand scope; preserve reports and tracker history. One
  package's completion does not authorize another.
- On interruption, checkpoint reviewed paths, findings, open questions, and
  next inspection targets. Reconcile moved folders; do not erase old evidence.

## Optional whole-app synthesis

Synthesize after package reports; synthesis supplements, not replaces, direct
folder evidence. Label early overviews partial and list unreviewed packages.

For an explicitly requested independent whole-app review:

- Inventory current source packages and reports, excluding generated/runtime
  files. Read code before historical reports; use reports for navigation, not
  as evidence for new findings.
- Sample source, tests, and relevant wiring across features. Record examined vs
  inventoried/sampled areas; representative reads do not imply full coverage.
- Claim `complete` only when every feature folder has a current completed report
  and coverage is reconciled. Separate historical completion from findings
  revalidated now.
- If a full pass is impractical, checkpoint exact coverage, findings, questions,
  and next targets in `doc/reviews/[ai]-implementation.md`; use it as the sole
  checklist, with no extra queue/state file.
- Do not change application code. Suggest class extraction only for a cohesive
  responsibility and clear migration benefit, never line count alone.

When the user requests synthesis:

1. Compare the tracker and package reports with the current package inventory;
   identify missing, stale, and draft-only coverage.
2. Group overlapping findings by responsibility/integration. Keep clearest
   evidence, distinguish repeated symptoms from independent risks, and preserve
   priority and uncertainty.
3. Target-read relevant entry points and wiring; follow only dependencies,
   signals, and consumers needed to verify cross-feature claims.
4. Verify findings in current code with repository-relative paths/lines; state
   unresolved integration questions and focused validation.
5. Write `doc/reviews/[ai]-whole-app.md` (unless directed elsewhere) with
   coverage, cross-app and deduplicated folder findings, omissions, and conclusion.

Title early work **Partial whole-app overview** and list unreviewed areas. Final
coverage is `complete` only with a current report for every inventoried feature;
otherwise list gaps. Synthesis is not evidence about unexamined files.

## Whole-app report format

```markdown
# Whole-app maintainability synthesis

Coverage: partial | complete
Implementation status: `doc/reviews/[ai]-implementation.md`

## Coverage accounting
Completed: `N/N`; pending/missing/stale/draft: `...`; integrations sampled and
omitted areas/uncertainty: `...`.

## Cross-app findings
### [status] [P1 | P2 | P3] Concise, actionable title
- Evidence: `path/to/file.py:10-24`; related reports: `...`
- Cross-boundary observation; suggestion and trade-offs: `...`
- Affected callers/risks; focused validation: `...`

## Deduplicated folder findings
Group related findings, link reports, and distinguish recurring symptoms from
independent risks.

## Conclusion
State whether coverage is complete, the highest-value next action, and what
remains unverified. For partial coverage, name the gaps explicitly.
```

Update [status] with [-] for in progress, [X] for complete, [ ] for pending.

Replace the placeholders with observed facts. A synthesis based on synthetic
or partial reports must label those inputs as synthetic or partial; never
present them as real application findings.
