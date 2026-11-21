# Active handoff — runtime cost and PostgreSQL sleep planning

Updated: 2026-11-21. Branch: `codex/fix-idle-resources-20261118`.
Audited code: `e1e47c1347a4cfdbe52484d158cd5364de20a811`.

## Current task — planning complete; stop before implementation

The user requested a formal, audited plan for safe PostgreSQL sleep, then a stop
so another model can implement it. The next executable reference is
[PostgreSQL sleep transition](../architecture/postgres_sleep_transition_plan.md).
It contains the database-consumer inventory, ADR compatibility, four stages,
fault tests, economics, rollback, and explicit evidence gates.

No application code, Railway configuration, migration, deployment or sleep test
was changed/executed in this planning turn. Wait for the user's execution instruction.
The four execution stages remain pending; a saved plan is not implementation.

Resume in `.worktrees/fix-idle-resources-20261118`. The primary checkout contains
unrelated user changes, including its own handoff; preserve them.
Production is immutable. Before any future push, verify that Git autodeploy cannot
trigger production; do not assume the DEV branch is exclusive to DEV.

## Existing implementation and measured limits

- The optimized global Python hydrator and API are separate in DEV. API sleep while
  hydration continued was observed; later API, frontend and hydrator were observed
  sleeping. PostgreSQL remains always on. DB sleep/wake has not been validated.
- Existing contract: all Workspaces, focus/active priority, 70/15/15 coverage,
  300 ms/5 s/10 s pacing, shared cooldown/foreground admission/fencing, and no idle
  polling. See [runtime split spec](../architecture/backend_runtime_cost_and_hydration_split_spec.md)
  and [hydration plan](../architecture/minimal_hydrator_execution_plan.md).
- Previous regression: backend 1619 passed / 11 skipped; frontend 470 passed,
  build successful. This is evidence for the split, not for the proposed DB change.
- Brief Linux drain measurements: API about 103 MB awake; hydrator about 41–43 MB
  and 0.008–0.009 vCPU. The earlier 15.83 MiB figure was incremental selector memory,
  not the complete hydrator process. Go remains deferred.
- Last DB observation on 2026-11-21: about 204.3 MB and 0.00038 vCPU average over
  one hour; shared_buffers 128 MiB and max_connections 500. Tuning to smaller
  values has only been proposed. No savings or 100–120 MB target is proven.
- The roughly $0.57/month prior extrapolation covers only hydrator compute at the
  sampled mean. It is not total system cost or a peak guarantee. The user's prior
  $4.0316 CPU+RAM amount had no established monthly interval; do not use that
  comparison as a measured savings percentage.
- Known planning risks: SQL in API health/startup, initial discovery, agent leases
  and checkpoints, commit-to-wake gap, uncertain write results, and provider/log
  persistence. The new plan covers these consumers explicitly.
- PostgreSQL sleep is compatible with existing ownership if bounded recovery resumes
  admitted work, preserves transactions/identities and does not introduce idle polling.
  TCP-private wake and actual savings remain gates, not established facts.

## Pesquisa de Preços — evaluator

Build an evaluator that remains independent from the app's live state while giving Codex
high-signal regression feedback for deterministic behavior and separate semantic feedback
for Maestro behavior. ChatGPT Web is a historical capability reference, not absolute gold.

## Accepted contract

- Canonical spec: `docs/architecture/price_research_evaluation_contract.md`.
- Immutable evaluation packets survive deletion/change of app Workspaces and database rows.
- The evaluator/oracle owns a small stable schema and does not use app ORM/services or the
  live DB as evaluation truth.
- Deterministic replay checks objective invariants only; it never decides semantic
  comparability or emits a general research-quality score.
- Maestro behavior changes require new focused agent evals; replay cannot measure a change
  in agent reasoning.
- Full live research is occasional end-to-end acceptance, not the normal inner loop.
- Semantic judging uses the fixed 12-question rubric in the canonical spec and allows
  `not_evaluable`; no criterion assumes knowledge of the unknown universe of sources.
- Initial durable storage is immutable versioned files, not a second database.

The earlier prototype note is retained as historical evidence at
`docs/research/2026-11-15-price-research-evaluation-harness.md` and is explicitly marked
superseded.

## Current implementation and next step

- The contract is implemented under `evals/price_research/` with no ORM/service dependency
  in the evaluator/oracle.
- The app exposes only two evaluation seams: a pure deterministic adapter and a read-only
  capture/export boundary. A captured packet remains usable after its Workspace is deleted;
  this is covered by integration tests.
- The old ORM-coupled scorer, aggregate deterministic quality score, live scorer, and old
  benchmark file have been removed.
- Developer entry point: `python -m evals.price_research.cli {validate,replay,semantic-case,capture}`.
- Preserve/import historical elevator/ChatGPT evidence only where the evidence actually
  supports a field; unsupported dimensions remain `not_evaluable`.
- Historical baselines are now frozen under
  `evals/price_research/cases/elevator-600kg-maintenance/`: ChatGPT Web capability
  reference plus Maestro runs from 2026-11-13 and 2026-11-15, each with a validated
  12-question semantic judgment. Current Workspace state was not used as historical truth.
- Before the next new Maestro research run used as evaluation evidence, capture its terminal
  state immediately as a durable packet. Full live research remains occasional acceptance.
- Validation on 2026-11-15: 10 evaluator tests and 6 app-boundary tests pass; the focused
  Price Research evidence/statistics regression set passes 75 tests with 1 skipped.
- The current task is documentation only. Await the user's next execution instruction;
  do not infer permission to deploy from historical authorization.

Railway production remains immutable. OpenAI models remain prohibited inside Maestro.
