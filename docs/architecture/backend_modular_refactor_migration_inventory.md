# Backend modular refactor migration inventory

Tracker: #115. This inventory records the incremental migration seam; it is not the final Wave handoff.

## #119 Workspace Core

Migrated through scoped application cases:

- Workspace lifecycle reads and updates, candidate directory/order, canonical user disposition, active capability selection and confirmed Referential revisions.
- Durable conversation create/read/rename/delete and history persistence.
- Candidate decision, cohort and frozen-report operations with workspace membership checks and injected authorization policy.
- HTTP workspace operations introduced by #119 build a server-side `ExecutionContext`; client actor labels are preserved only as untrusted audit provenance.

Capability switching changes only the active `modo_operacao` selector. Shared Workspace state and existing Price Research outputs remain intact. Benchmarking has no implemented engine or capability-specific storage in this refactor, so there is nothing to convert into or from Price Research; its future output model remains deferred to the dedicated Benchmarking work.

Referential editing and confirmation are separate operations. Editing criteria changes the mutable Workspace draft only. An explicit material-change confirmation snapshots the current need into the next immutable revision and marks prior revision-aware results historical/stale through the decision owner.

## #120 Price Research

Migrated through scoped Price Research application cases:

- Price Observation create/read/list, revisioned comparability, partial promotion, collection status, normalization and derived-observation operations.
- Frozen sample creation/read and consolidated report projection/generation/export inputs, preserving the existing evidence ledger, eligibility rules and reproducible frozen samples.
- Price Research HTTP adapters use a server-created `ExecutionContext` and injected authorization policy; compatibility actor labels remain untrusted audit provenance.
- Price Research agent tools use an `AGENT_TOOL` execution origin, invoke the same cases for scoped reads/writes and revalidate workspace scope plus active Referential after PNCP acquisition or model inference before persisting results.
- External PNCP/model waits release local ORM transactions where the migrated flow can do so safely. A Referential superseded during in-flight expansion, report generation or extraction is rejected before stale output can be accepted for the new revision.

Price Research keeps homologated-first acquisition planning and the existing target-five/minimum-three completion policy. Shared Procurement acquisition remains mode-neutral. Switching `modo_operacao` does not transform or delete Price Research evidence, samples or reports. Benchmarking remains disabled and receives no placeholder engine, storage or generic completion abstraction in this slice.

## #121 Agent runtime and scheduler execution seam

Migrated through explicit execution contexts and short-lived persistence adapters:

- agent/chat/SSE turn entry authorizes Workspace and Conversation scope before leases, activity or runtime effects; generic turn input/cancel and activity reads use the same authorization seam;
- conversation leases renew and release through scoped Conversation cases, while runtime activity remains a safe application projection persisted in short sessions;
- Agent Runtime receives normal injected tool callables plus a narrow `ScopedAgentRuntimeBinding` for conversation identity and checkpoints, rather than retaining the request ORM session;
- child tool invocation uses `AGENT_TOOL` origin and opens an invocation-local session only after authorization; PNCP/document acquisition stays behind Procurement interfaces;
- scheduler selection and hydration use `SCHEDULER` origin, scoped Workspace cases and per-candidate sessions while preserving the existing pacing/execution classes;
- request/local transactions are released before AGY/model/network waits, streamed turns and live checkpoint waits; persisted writes re-enter through short scoped operations.

The established AgentProtocol, AGY lifecycle, RouterLLM retry/provider behavior, cancellation, trajectory attribution and deterministic Wave behavior remain unchanged at the runtime boundary. #122 completed the compatibility-facade removal and retired pre-triage schema cleanup.

## Exit in #122

#122 verified every supported first-party endpoint, tool and scheduler path against this inventory, removed the temporary `WorkspaceService` facade and rejects reintroduction of direct ORM/transport bypasses with narrow architecture checks.

The target app/database has no retained compatibility contract for the abandoned pre-triage pipeline. #122 removes the pre-triage-only schema (`Workspace.auto_triage_enabled`; `WorkspaceCandidate.blended_rank`, `triagem_resultado`, `triagem_justificativa`, `triagem_avaliado_em`, `user_flag`, `user_flag_at`) and implementation/tests that existed only to support those fields. Canonical decisions and revision-aware research history remain. The cleanup is delivered by Alembic migration `d2e3f4a5b620`; no development or production database reset is required.

### Final HTTP inventory

Workspace lifecycle, scope and research operations in `workspace_endpoints.py` are owned by `WorkspaceLifecycleCases`, `ConversationCases`, `CandidateDecisionCases`, `ResearchCohortCases`, `FrozenReportCases`, `InvestigationCases`, `InvestigationProjectionService`, `TurnSteeringService`, `WorkspaceCoreService`, `WorkspaceContextService`, `CandidateDossierCases` and `WorkspaceDocumentDownloadService` as appropriate. The supported route functions are `create_workspace`, `list_workspaces`, `get_workspace`, `list_investigations`, `get_investigation_research_artifact`, `finish_investigation`, `inspect_investigation_trajectory`, `list_workspace_conversations`, `create_workspace_conversation`, `get_workspace_conversation`, `rename_workspace_conversation`, `delete_workspace_conversation`, `get_workspace_candidates`, `list_candidate_decisions`, `get_candidate_decisions`, `record_quick_viability`, `record_semantic_triage`, `set_candidate_disposition`, `set_candidate_analysis_lifecycle`, `set_candidate_evidence_eligibility`, `advance_candidate_referential_revision`, `list_research_cohorts`, `create_research_cohort`, `add_research_cohort_member`, `remove_research_cohort_member`, `download_research_cohort_files`, `freeze_research_report`, `get_frozen_research_report`, `update_criteria`, `switch_research_capability`, `list_referential_revisions`, `confirm_referential_successor`, `cancel_workspace_turn`, `answer_workspace_turn`, `steer_workspace_turn`, `run_agent_task`, `workspace_chat`, `workspace_chat_stream`, `get_workspace_activity`, `get_workspace_chat`, `save_workspace_chat`, `get_conversation_chat`, `save_conversation_chat`, `get_candidate_detail`, `get_candidate_archive_manifest`, `download_all_files_zip`, `download_candidate_files_zip`, `report_preview` and `report_export`.

The old `auto-triage`, `llm-batch`, `evaluate-batch` and `rerank` commands remain only as HTTP 410 tombstones (`toggle_auto_triage`, `toggle_llm_batch`, `evaluate_batch`, `rerank_workspace`). They do not read workspace state, call inference, rank candidates or mutate persistence.

The former `analysis_stream.py` `/deep_analysis/*` transport was retired by the #94/#151 consolidation. Candidate and Workspace investigation intent now enters through the ordinary Maestro chat/stream path in `workspace_endpoints.py`; active-turn guidance uses scoped turn steering, and blocking checkpoint/HITL responses use the normal turn-input endpoint. These paths all build a server-side `ExecutionContext` before persistence or runtime effects, preserving one root Maestro conversation and one execution transport.

Price Research operations in `price_evidence_endpoints.py` are `create_price_observation`, `list_price_observations`, `get_price_observation`, `assess_price_observation`, `list_price_assessments`, `promote_price_assessment`, `get_price_evidence_summary`, `get_price_evidence_report_projection`, `freeze_price_evidence`, `get_frozen_price_evidence`, `create_normalization_proposal`, `list_normalization_proposals`, `approve_normalization_proposal`, `create_derived_price_observation` and `assess_derived_price_observation`. They enter through `PriceResearchCases` and retain revision/scope checks.

The general `/api` router keeps separate global/configuration contracts rather than pretending they are workspace-scoped operations. Supported non-refactor routes are NotebookLM status, backup, LLM provider CRUD/order/toggle, RouterLLM test and LLM status. Their direct configuration ORM access is intentionally outside the Workspace/Procurement adapter rule. `pesquisa-inteligente` and every old `/workflow/*` research endpoint, including `workflow/pre-search-counts`, are compatibility tombstones that return HTTP 410 and execute no retired workflow or direct PNCP acquisition. E2E identity/workspace routes remain isolated test-harness contracts.

### Final agent-tool inventory

The scoped tool registry now contains eighteen supported tools: `salvar_aprendizado`, `listar_candidatos`, `obter_detalhes_candidato`, `listar_fontes_referenciais`, `ler_fonte_referencial`, `ler_documento`, `salvar_analise`, `destacar_candidato`, `gerar_relatorio_art23`, `buscar_pncp`, `buscar_evidencias_preco`, `registrar_observacao_preco`, `consultar_pesquisa_precos`, `registrar_comparabilidade_preco`, `transformar_base_preco`, `preparar_cobertura_investigacao`, `registrar_cobertura_investigacao` and `registrar_sintese_pesquisa_precos`. Workspace-owned reads/writes go through scoped Workspace cases; candidate acquisition/document access goes through Procurement interfaces; Price Research writes go through Price Research cases. The #183 referential-source tools resolve immutable Workspace sources through Workspace Core, without a synthetic PNCP candidate, and reuse the existing extraction/coverage pipeline. The runtime receives the resulting callables and does not own their persistence. The former `extrair_tabela_de_precos` and `comparar_candidato` entries are historical compatibility concepts and are not exposed by the current Price Research registry.

### Final scheduler inventory

The supported scoped HTTP adapter also exposes
`PUT /api/workspace/{workspace_id}/candidate/{candidate_id}/hydration-focus`
(`set_candidate_hydration_focus`): it validates local Workspace ownership and
authorization before setting/clearing the coordinator's preference, with no remote
acquisition and no general wake.

`HydrationCoordinator` (the compatibility name `MetadataScheduler` remains importable) retains only scheduling policy and execution-class pacing. Active-workspace selection and global fallback use `BackgroundCases` with `ExecutionOrigin.SCHEDULER`; each candidate is revalidated in a short session before `ProcurementAcquisition` hydration. The coordinator owns idempotent `wake -> drain -> idle`, an ephemeral open-candidate preference before active-Workspace priority, deterministic dynamic 70/15/15 selection, session-local deferral of exhausted failures, and the final wake-generation check. The first failed prioritized unit yields the open candidate's special preference for that session. Focus updates are local-only and do not wake/rearm work; window-return recovery reads only the open candidate through the existing foreground Dossier path. Queue construction reads Procurement resource state locally; it does not query Workspace ORM models directly or call PNCP transport directly.

### Architecture exit checks

`test_backend_modular_refactor_122.py` keeps the route/tool inventory executable and rejects reintroduction of the facade, retired pre-triage modules/schema, direct Workspace ORM or PNCP transport access from the migrated research adapters, runtime-to-API cycles, runtime SDK imports in domain modules, and transport/store inversion inside Procurement. Behavioral tests remain the primary evidence for scope, revision, runtime and acquisition invariants.
