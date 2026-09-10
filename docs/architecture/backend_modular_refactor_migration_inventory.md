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

## Deferred to #121

The following runtime paths intentionally remain outside the #119/#120 migration:

- agent/chat/SSE turn orchestration;
- conversation leases and long-running turn lifecycle;
- child tool invocation adapters and the runtime wiring that supplies scoped callables;
- scheduler/background execution adapters, including deny-policy coverage for the background origin;
- runtime activity, checkpoint, cancellation and trajectory plumbing.

These paths must move to scoped application callables under explicit execution origins in #121 while preserving the existing Agent Runtime behavior.

## Exit in #122

#122 verifies every supported first-party endpoint, tool and scheduler path against this inventory, removes the temporary `WorkspaceService` facade and rejects remaining direct ORM/transport bypasses with narrow architecture checks.

The target app/database has no retained compatibility contract for the abandoned pre-triage pipeline. After #121 migrates the remaining runtime and scheduler callers, #122 removes the pre-triage-only schema (`Workspace.auto_triage_enabled`; `WorkspaceCandidate.blended_rank`, `triagem_resultado`, `triagem_justificativa`, `triagem_avaliado_em`, `user_flag`, `user_flag_at`) and any implementation/tests that exist only to support those fields. Canonical decisions and revision-aware research history remain. A scoped recreation of the development database is acceptable if needed to establish the clean schema; production remains immutable.
