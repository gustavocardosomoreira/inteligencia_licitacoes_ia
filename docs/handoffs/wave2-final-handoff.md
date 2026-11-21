# Price Research effectiveness — active handoff

Updated: 2026-11-20. Active branch: `codex/fix-idle-resources-20261118`.

## Railway DEV idle-resource remediation

- DEV was observed at about 667 MiB RSS, 51 threads, and roughly 28–34% CPU while
  hydration remained in `draining`.
- Railway DEV backend and frontend now track `codex/fix-idle-resources-20261118`.
  Commit `394a393` deployed successfully on 2026-11-20, restoring the optimized global
  hydration behavior and completing Action 6 idle-state release. Production was untouched.
- The global `LLMStatusBar` no longer polls `/api/llm/status` every 12 seconds; it
  refreshes on mount and user interaction.
- Heavy AGY/LLM/report/XLSX dependencies are lazy-loaded. A fresh local `main` import
  dropped from about 332 MiB to about 99 MiB and no longer imports Antigravity,
  LiteLLM, NumPy, OpenPyXL, or ReportLab.
- OpenBLAS/OMP/NumExpr worker counts are capped at one in the backend image.
- Focused validation: 65 scheduler/hydration/import tests, 167 affected backend
  functional tests, 18 frontend tests, frontend build, and focused frontend lint pass.
- DEV deployment verified on 2026-11-18. Backend deployment `60d6a599-f815-4409-9e41-051d108b8bf6`
  and frontend deployment `3090f767-78e2-42f6-8119-9cfd32435ae6` succeeded.
- Post-deploy backend idle measurement: about 111 MiB RSS/HWM, 2 threads, and 0.30% CPU
  over 10 seconds. `/health` is OK, hydration reports `idle_complete`, and no
  `/api/llm/status` requests were observed in the following five-minute HTTP-log window.
- User clarification on 2026-11-20: global hydration and forgotten browser tabs are
  expected behavior. The former workspace-only restriction was replaced by efficient
  global selection preserving ADR-003. The revised proposal is saved in
  [idle resources and global hydration](../architecture/idle_resources_and_global_hydration_proposal.md).
  The canonical next-work plan is
  [minimal hydration runtime](../architecture/minimal_hydrator_execution_plan.md).
- Audit on 2026-11-20 correctly rejected choosing Go from selector-only evidence. That
  uncertainty is now superseded by the 2026-11-21 Railway split measurement: the complete
  Python hydrator runs at about 41 MB and low single-digit millivCPU average during a real
  drain. The accepted gate does not require a Go implementation when measured Python
  economics already solve the cost problem, so Go is deferred rather than declared
  technically inferior.
- E4 restores startup/global hydration, preserves active/focused priority, batches
  candidate and cache reads in bounded groups, stores a lightweight derived cache-state
  projection, uses a per-session selection index, and refreshes only the workspace
  affected by a candidate commit instead of rebuilding the global corpus. Migration
  `f180a7b8c9d0` is additive, backfills existing v1 envelopes in batches, and dual-write
  keeps legacy/invalid-record fallback.
- PostgreSQL benchmark after the audit fix: 5,019 candidates / 25,095 cache states,
  RSS 85.96 -> 101.79 MiB (+15.83 MiB), index build 1.0156 CPU-s, then 100 selections
  in 0.03125 CPU-s with no SQL. An affected workspace of 169 rows refreshes only those
  169 rows. Ten idle seconds used zero process CPU and no additional RSS.
- Affected regression: 195 tests pass with no failures, including explicit 256/256/88
  batching and per-workspace invalidation tests. Migration upgrade/downgrade/backfill
  and Python/Go deterministic trace evidence remain valid. E5 forgotten-tab suppression is
  implemented. The optimized global implementation and independent Python hydrator are
  deployed in DEV.
- Action 6 was completed on 2026-11-20: idle transition now drops the reconstructible
  completed/deferred/excluded/yielded-focus sets as well as selection indexes and worker
  ownership. The affected regression is now 197 tests passing, including explicit
  `idle_complete` and `idle_deferred` release checks.
- Full backend regression initially reported 1,602 passed / 11 skipped / 3 failed. One
  failure was an outdated wake mock and was fixed; two were unrelated Maestro/LiteLLM
  timeouts. All three failing tests passed on isolated rerun.
- Railway evidence on 2026-11-20: deployed backend 7-day average 578.6 MB / 0.1176 vCPU
  because the window includes the earlier expensive behavior; its latest light sample is
  105.6 MB / 0.00034 vCPU. Current PostgreSQL sample is about 280 MB / 0.00126 vCPU.
  Official container rates are $10/GB-month RAM and $20/vCPU-month CPU.
- Baseline-memory work is now implemented locally. The audited fresh `main` import was
  105.50 MiB; the current branch measures **92.1–92.3 MiB** in fresh Windows processes. The
  minimal hydrator imports at **39.8–39.9 MiB** and the full local hydrator process measured
  about **48.25 MiB idle** / **48.37 MiB peak while draining** in the split integration.
- The follow-up audit for actions 1–4 and the independent-runtime split is frozen in
  [backend runtime cost and hydration split](../architecture/backend_runtime_cost_and_hydration_split_spec.md).
  Fresh-process remeasurement on the current branch produced `db.session` 85.60 MiB,
  scheduler 85.75 MiB, workspace endpoints 103.82 MiB and `main` 105.50 MiB. The spec
  records the accepted sequence. Actions 1–4, PostgreSQL cross-process coordination,
  the standalone Python hydrator, external hydration gateway and forgotten-tab polling
  protections are implemented locally. The disposable-DB split integration against real
  DEV PostgreSQL passed, including API-off/hydrator-draining and foreground-preemption
  behavior. Backend regression is **1619 passed / 11 skipped**; frontend is **470 passed**
  with lint warnings only and a successful production build.
- Railway DEV split validation completed on 2026-11-21. The API measured about **103.0 MB**
  while awake. The hydrator measured about **41.0 MB average / 41.55 MB max** and
  **0.00791 vCPU average** over a five-minute real drain. After the last backend HTTP
  request at 03:28:30 UTC, Railway put the API into **SLEEPING** at 03:35:50 while the
  hydrator remained `draining` and renewed its executor lease. A later request woke the
  API and returned the same drain session. At current rates, a deliberately conservative
  24/7 month of hydration projects to about **$0.57/month** for hydrator RAM+CPU, versus
  the user's historical **$4.0316/month** backend RAM+CPU. Go is therefore deferred unless
  later sustained billing materially misses this result.

## Goal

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
- The active user instruction authorizes branch publication and Railway DEV deployment
  for this cost-remediation work. Railway production remains immutable.

Railway production remains immutable. OpenAI models remain prohibited inside Maestro.
