# ADR-014: Modular backend with incremental extraction of real capabilities

`status`: `ACCEPTED`

`date`: `2026-09-08`

Keep one deployable backend and local database transactions, organized around Workspace Core, Procurement/PNCP, Price Research, and the existing Agent Runtime. Workspace Core owns the confirmed Research Referential and its lifecycle; research modules consume immutable revisions. Procurement hides acquisition, cache coordination, source identity, hydration and document access behind a small interface, without research-mode policy. Its transport adapter performs remote I/O only; its persistence adapters perform local I/O only. Price Research owns observations, revisioned comparability and frozen report samples. Agent Runtime retains AgentProtocol and the established AGY/RouterLLM contracts.

WorkspaceService is a temporary compatibility facade: no new business rules enter it, and migrated methods only delegate to cohesive use cases. HTTP, SSE, agent tools and scheduler jobs use those cases with a server-created execution context and workspace scope. The facade is removed after all first-party callers migrate and contract tests pass; compatibility responses can remain at transport adapters. Application coordination must not become a replacement god module. Inject scoped callable tools into Agent Runtime so runtime-to-tool invocation does not create a module import cycle.

Benchmark Research remains a documented future capability until its evidence model and lifecycle exist; no speculative generic ResearchEngine is introduced. Workspace identity is independent from the currently active research capability: `modo_operacao` remains a mutable compatibility selector for Price Research or future Benchmarking. Pure single-capability workspaces remain valid, and a workspace may later switch capability while preserving shared referential, candidates, documents, provenance and user decisions. Capability-specific findings and reports are never converted into the other capability's evidence model, and a mode switch alone does not force a Referential Revision. Candidate Dossier remains the canonical focused record specified by ADR-011, with future assembly composing workspace, research and source facts; it is not assigned a separate aggregate or write store by this refactor. Its dedicated spec remains deferred.

The retired automatic light-LLM pre-triage, batch scoring and authoritative reranking are intentionally removed. Quick viability remains a deterministic, advisory metadata signal and cannot exclude candidates or establish evidence eligibility. Historical assessments and evidence remain preserved. Lightweight models for grounded extraction and document retrieval remain supported.

2026-09-09 amendment: the user explicitly removed the compatibility requirement for retired pre-triage persistence in the target application/database. The incremental branch may temporarily carry those fields while unmigrated #121 callers still exist, but #122 must remove the pre-triage-only columns, projections and factories rather than preserve them as historical compatibility. Canonical `CandidateDecisionState` and revision-aware research artifacts remain the supported history model. A scoped development-database recreation is acceptable if needed; production remains immutable.

## Considered options

- Keeping WorkspaceService as the final implementation preserves conflicting ownership and scattered policy.
- Technical layers alone (one universal Storage facade plus network facades) hide dependencies but scatter each research invariant across callers. Local stores remain specialized internal adapters; cache-aside coordination belongs to Procurement rather than being repeated in every use case.
- A generic research engine would force quantitative observations and multidimensional findings into an unproven common lifecycle.
- Distributed services and an event bus add consistency and operational costs without a demonstrated independent deployment need.

## Consequences

Foreground and background callers share acquisition semantics while background selection, pacing and metadata-only policy stay separate. Interactive work bypasses the prefetch queue but honors PNCP transport limits, retry and cooldown. PNCP and inference never share a request queue. Preserve current inference policy; this refactor does not introduce a new inference broker or change provider budgets.

The application seam permits future access control. Current execution identities must remain explicitly unauthenticated/system identities until authentication and membership are implemented; body-provided actor strings are not authenticated principals. Tenant schemas, roles and login are deferred. Each module owns its writes, and workspace-scoped child lookup remains mandatory.

Schema changes, if required to distinguish cached source entities from file lists, must be additive and preserve existing data. Ambiguous legacy caches cannot be treated as authoritative empty results. No network or model call holds a database transaction open; commits recheck scope and referential revision where interpretation is revision-dependent.
