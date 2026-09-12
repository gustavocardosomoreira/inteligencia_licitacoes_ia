# Candidate Dossier follow-up handoff

`status`: `HISTORICAL — DELIVERED BY #127 / PR #140`

> This document preserves the interface handoff produced by the earlier modular
> refactor. It is not the current project handoff and does not describe remaining
> Candidate Dossier work. Resume from
> [`wave2-final-handoff.md`](../handoffs/wave2-final-handoff.md); the implemented
> contract remains documented in [`candidate_dossier_spec.md`](candidate_dossier_spec.md).

Tracker context: backend modular refactor #115, integration slice #122.

This handoff describes interfaces made available by the modular refactor for the dedicated Candidate Dossier work. The product and implementation contract is now defined in [`candidate_dossier_spec.md`](candidate_dossier_spec.md) and was delivered by [#127](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/127) / PR #140. This historical handoff does not itself expand `obter_detalhes_candidato`, add a dossier assembler/store, or update the final Waves handoff.

## Scope and identity supplied to the implemented Dossier

`ExecutionContext` carries origin, workspace scope and principal/audit identity. Workspace-owned operations should enter through the scoped Workspace cases and keep membership checks there rather than querying Workspace ORM models from a Dossier adapter. `WorkspaceCoreService`, `WorkspaceLifecycleCases`, `ConversationCases`, `CandidateDecisionCases`, `ResearchCohortCases` and `FrozenReportCases` expose the durable workspace/referential/candidate/decision boundaries established by #119-#121.

`WorkspaceContextService` provides the existing workspace context/focus projection used by current runtime paths. It is a reusable projection seam, not the canonical Dossier representation. The Dossier migration may consume it where its current response contract is appropriate, but should not silently equate Focus Packet, tool detail output and Dossier.

## Acquisition and document interfaces

`ProcurementDiscovery` owns shared PNCP candidate/source discovery through the Procurement boundary. `ProcurementAcquisition` owns cache-aware hydration and external acquisition policy. `ProcurementFileService` owns file identity and retrieval, while `ProcurementDocumentService` owns document materialization/extraction-facing access. `CandidateDossierCases` composes bounded focused candidate projections from those supported interfaces and the Workspace/Price Research owners. `WorkspaceDocumentDownloadService` packages ZIP downloads directly over scoped Workspace and Procurement interfaces.

The Dossier must reuse these interfaces for source acquisition and document identity instead of creating a second PNCP client/cache path. Procurement source facts remain mode-neutral; Dossier composition must not mutate Referential lifecycle or reinterpret Price Research evidence eligibility.

## Research interfaces

`ReferentialRevisionService` and Workspace lifecycle cases expose the active confirmed revision. A Dossier result that depends on the research need should record or carry the revision it was derived from and must not treat a capability switch as a new revision.

`PriceResearchCases` owns Price Observation, comparability, normalization/derived evidence, frozen samples and report projection. The Dossier may project supported Price Research facts, but must not write around these cases or convert price evidence into Benchmarking findings. Benchmarking remains unimplemented and no generic `ResearchEngine` or shared speculative storage layer was introduced.

ADR-015 separates capability-owned Research Findings, Workspace-owned Learning Proposals, and confirmed Experiential Memory. Candidate Dossier may project relevant supported findings and confirmed memory as read-only knowledge, preserving capability and Referential Revision. It must not promote memory, expose pending proposals as trusted context, or own the Workspace learning projection. Research Decision Requests remain part of the live runtime/HITL state rather than Dossier knowledge.

## Agent-runtime consumption

Agent Runtime continues to receive scoped callables plus `ScopedAgentRuntimeBinding`; it does not become the owner of Dossier persistence. Dossier tool adapters authorize through `ExecutionContext`, use short-lived persistence around remote/model waits, and call the Dossier/application owner rather than importing a central dispatcher.

## Scope that was deferred at the time

The following were deferred by #115/#122 and were subsequently delivered by #127 / PR #140: canonical Dossier schema, assembler/composition rules, bounded projections, expansion of `obter_detalhes_candidato`, reconciliation with Focus Packet/tool response shapes, and the focused archive-manifest query. The Dossier has no dedicated knowledge write store: it composes the supported source, research, decision, and Workspace-knowledge interfaces. The current Waves status is maintained only in the final handoff linked above.

## Refactor completion evidence

The completed refactor is tracked by [GitHub #115](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/115) and [GitHub #122](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/122), with the architecture contract in [`backend_modular_refactor_spec.md`](backend_modular_refactor_spec.md), and is implemented on `codex/backend-modular-refactor` from baseline `4e36215`. The final integration milestone is `9cc0aac` (`remove compatibility facade and retired pretriage`) followed by `8f4cf75` (`address final modular refactor review findings`) and the final evidence/documentation commit. Earlier slice commits and their issue mapping are recorded in [`backend_modular_refactor_tickets.md`](backend_modular_refactor_tickets.md).

Final local verification: backend `733 passed, 10 skipped`; focused post-review integration matrix `72 passed`; frontend Vitest `140 passed`; frontend lint and build succeeded. The final backend-only corrections did not modify frontend files. Alembic reports the single head `d2e3f4a5b620`, which removes the retired pre-triage-only target schema, and `git diff --check` passes.

The single authorized #122 Spec/Standards subagent review found material gaps in deep-analysis entry scoping, direct Maestro persistence and bounded archive materialization; those findings were corrected. The final direct #115 integration review also closed the cached-archive byte-budget edge case. Benchmarking remains a disabled/unimplemented future capability and the authorization seam is not a full login/tenancy system. Candidate Dossier expansion is no longer deferred: it was delivered by #127 / PR #140.
