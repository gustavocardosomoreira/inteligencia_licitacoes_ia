# Price Research effectiveness — active handoff

Updated: 2026-11-30. Canonical integration target: `main`.

## Maestro — ponte AGY -> AG-UI -> Assistant UI

A implementação atual está em `codex/maestro-agui-full-bridge`. O objetivo é
delegar o ciclo genérico de conversa às bibliotecas: AGY executa e persiste a
conversa do agente, AG-UI transporta eventos e Assistant UI controla runtime,
composer, transcript live e fila local. O Maestro mantém somente responsabilidades
de produto e lacunas upstream comprovadas.

Foram removidos o runtime frontend antigo, parser/SSE e montagem manual paralela,
scheduler/readiness/leases próprios do chat, espelho de mensagens e transporte
backend destacando tasks. Cancelamento usa o lifecycle/lock do AGY; reasoning é
somente apresentação frontend. A fila não enviada não precisa sobreviver a restart
e um processo que morre durante o turno pode perder apenas aquele turno.

Seams customizados que permanecem: auth/workspace e contexto de licitações,
RouterLLMBridge, `StopHook` de síntese, vínculo persistente conversa do produto ->
conversa/save-dir AGY, sidecar mínimo de resultado de tool frontend + binding único
de id quando o provider id aparece depois, tradução temporária de subagentes para
`SUBAGENT_*`, e a pequena extensão privada de config exigida pelas versões AGY/
ag-ui-antigravity instaladas. Nenhum deles deve virar segundo transcript, fila ou
state machine.

Contrato atual: [ponte completa](../architecture/maestro_agui_full_bridge_contract.md)
e [migração da conversa](../architecture/maestro_assistant_ui_migration.md).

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
  A technically justified, explicitly acknowledged deviation may remain acceptable; it
  must not be presented as user-authorized when it was not.
- Price Research defaults to 5 directly valid observations per target, but an explicit
  user-requested cardinality replaces that acquisition target for the affected turn. The
  minimum usable sample remains 3 and the target does not impose a rigid search cutoff.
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
- Integration validation: backend/evaluator regressions pass 203 tests with 5 skipped;
  the frontend runtime adapter passes 82 tests; frontend build and lint pass with
  existing warnings. Reorganized implementation has the same application/eval files
  as the previously validated branch; only integration documentation changes.
- The nine follow-up commits are consolidated into five logical commits after the
  existing #185–#188 implementation. Historical evaluation packets are retained.
- Last validated research baseline in Railway DEV used branch `dev`, commit `6d60da8`; the explicit sample-goal
  adjustment has local regression coverage but has not received another live acceptance.
- Production frontend/backend autodeploys were explicitly disabled with user permission
  before publishing `main`. Existing production deployments/data remain untouched.

Railway production remains immutable. OpenAI models remain prohibited inside Maestro.

## UX #172 / Research Referential #189 — 2026-11-16

#172 is closed after user acceptance of appearance, motion and Maestro UX, and a live DEV T10 mode-switch/reopen check in the existing cleaning Workspace. Mode switching is direct; it does not require initial capability confirmation. #189 tracks consultation/editing and successor revisions of the Research Referential separately. The confirmed Benchmarking object/initial question display from e31fd08 is reapplied selectively on current main, preserving later item-description behavior; no Home, runtime or evidence changes. The old ux-integration-172 remote branch was deleted after proving ancestry; issue-172-ux-finalization remains preserved.
