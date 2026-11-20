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
- E0–E4 were executed locally on `codex/fix-idle-resources-20261118`. Python and Go
  selector prototypes match the same deterministic trace; Go is much smaller for the
  isolated selector, but G2/G3 were not demonstrated with equivalent PostgreSQL and
  coordination runtimes. The selected E3 architecture is therefore the optimized
  single Python backend; no second service is introduced.
- E4 restores startup/global hydration, preserves active/focused priority, batches
  cache reads, stores a lightweight derived cache-state projection, uses a per-session
  selection index, and avoids global DB rescans for every hydration unit. Migration
  `f180a7b8c9d0` is additive, backfills existing v1 envelopes in batches, and dual-write
  keeps legacy/invalid-record fallback.
- Integrated local benchmark, 5,000 satisfied candidates: 104.2 MiB process before
  index and 115.8 MiB after (+11.5 MiB); first selection 1.0625 CPU-seconds. With
  5,000 pending candidates, the next 100 in-memory selections used 0.0312 CPU-seconds
  total (0.312 ms/unit). These are SQLite/local comparison numbers, not Railway cost.
- Focused E4 regression: 216 tests pass; migration upgrade/downgrade/backfill passes;
  Python/Go deterministic traces match. E5 remains responsible for forgotten-tab
  traffic suppression. No Railway deployment was performed for E0–E4.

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
