# Backend modular refactor migration inventory

Tracker: #115. This inventory records the incremental migration seam; it is not the final Wave handoff.

## #119 Workspace Core

Migrated through scoped application cases:

- Workspace lifecycle reads and updates, candidate directory/order, user flags, active capability selection and confirmed Referential revisions.
- Durable conversation create/read/rename/delete and history persistence.
- Candidate decision, cohort and frozen-report operations with workspace membership checks and injected authorization policy.
- HTTP workspace operations introduced by #119 build a server-side `ExecutionContext`; client actor labels are preserved only as untrusted audit provenance.

Capability switching changes only the active `modo_operacao` selector. Shared Workspace state and existing Price Research outputs remain intact. Benchmarking has no implemented engine or capability-specific storage in this refactor, so there is nothing to convert into or from Price Research; its future output model remains deferred to the dedicated Benchmarking work.

Referential editing and confirmation are separate operations. Editing criteria changes the mutable Workspace draft only. An explicit material-change confirmation snapshots the current need into the next immutable revision and marks prior revision-aware results historical/stale through the decision owner.

## Deferred to #121

The following runtime paths intentionally remain outside the #119 migration:

- agent/chat/SSE turn orchestration;
- conversation leases and long-running turn lifecycle;
- child tool invocation adapters;
- scheduler/background execution adapters;
- runtime activity, checkpoint, cancellation and trajectory plumbing.

These paths must move to scoped application callables under explicit execution origins in #121 while preserving the existing Agent Runtime behavior.

## Exit in #122

#122 verifies every supported first-party endpoint, tool and scheduler path against this inventory, removes the temporary `WorkspaceService` facade and rejects remaining direct ORM/transport bypasses with narrow architecture checks.
