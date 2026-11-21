# Price Research effectiveness — active handoff

Updated: 2026-11-20. Active branch: `codex/fix-idle-resources-20261118`.

## Railway DEV idle-resource remediation

- DEV was observed at about 667 MiB RSS, 51 threads, and roughly 28–34% CPU while
  hydration remained in `draining`.
- Railway DEV still runs the 2026-11-18 hotfix in which background hydration is
  workspace-scoped. The local branch described below restores the required global
  behavior but has **not** been deployed.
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
  expected behavior. The deployed workspace-only restriction must be replaced by
  efficient global selection preserving ADR-003. The revised proposal is saved in
  [idle resources and global hydration](../architecture/idle_resources_and_global_hydration_proposal.md).
  The canonical next-work plan is
  [minimal hydration runtime](../architecture/minimal_hydrator_execution_plan.md).
- Audit on 2026-11-20: the original claim that E0–E4 were fully executed was too
  strong. Actions 1–4 of the optimized single backend are implemented and validated,
  but G2/G3 remain unproven because Python and Go do not yet have equivalent
  PostgreSQL/coordination runtimes. The optimized single Python backend is therefore
  the provisional architecture, not evidence that Go loses.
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
  and Python/Go deterministic trace evidence remain valid. E5 remains responsible for
  forgotten-tab traffic suppression. The optimized global implementation is not deployed.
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
- Baseline-memory investigation reproduces Railway locally: importing `main` reaches
  about 105.2–105.6 MiB. A bare Python+psutil process is about 18.1 MiB; FastAPI alone
  about 43.5 MiB; FastAPI+SQLAlchemy about 61.9 MiB; adding psycopg reaches about
  68.4 MiB. `app.db.session` alone reaches about 85.7 MiB and `workspace_endpoints`
  about 103.7 MiB. One concrete avoidable cost is package initialization for
  `app.investigation`: importing its persistence module executes the heavy package
  `__init__`; bypassing that package initialization reduced the equivalent DB startup
  path from about 85.8 MiB to 75.6 MiB locally. No baseline optimization has yet been
  committed; these numbers are diagnostic evidence for the next pass.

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
- No Railway deployment, push, or production mutation is authorized by this handoff.

Railway production remains immutable. OpenAI models remain prohibited inside Maestro.
