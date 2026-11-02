# Backend modular refactor

Status: `IMPLEMENTED / HISTORICAL DELIVERY SPEC`. Merged through PR #124. Architecture aligned with the user on 2026-09-08; legacy pre-triage persistence policy superseded by the user on 2026-09-09.

The problem statement and future-tense acceptance language below describe the pre-refactor baseline and the work that #115–#122 delivered. They are retained as implementation evidence, not as a statement that the legacy behavior still exists or as the current work queue. Resume current work from [`wave2-final-handoff.md`](../handoffs/wave2-final-handoff.md).

Tracker: https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/115

## Problem Statement

Users can see different candidate metadata, file lists and scheduling outcomes depending on whether the request comes from the UI, a Maestro tool or background prefetch. The backend mixes workspace lifecycle, PNCP acquisition, cache semantics, obsolete light-LLM pre-triage, evidence and runtime coordination. This makes ordinary changes risky and would spread future access checks across multiple paths. The obsolete pre-triage remains executable even though the product no longer adopts it.

The immediate need is a dependable shared foundation for the existing Pesquisa de Preços workflow and the later Candidate Dossier work, while preserving the planned multidimensional Benchmarking model and established AGY behavior.

## Solution

Refactor incrementally into one deployable modular backend. Keep a temporary compatibility facade while moving real behavior into Workspace Core, Procurement/PNCP, Price Research and the existing Agent Runtime. Use cohesive application cases for UI, tool and scheduler entry points. Each case obtains workspace scope and delegates to modules that own their invariants.

Remove the abandoned pre-triage behavior end to end. Preserve deterministic quick viability, reversible canonical user disposition, broad candidate discovery, verified evidence, current interaction contracts and supported research data. Retired pre-triage fields and compatibility projections are not part of the target application or target database. Share PNCP acquisition and cache behavior while retaining separate foreground and background scheduling policies. Record future capabilities without building placeholder abstractions.

## User Stories

1. As a researcher, I want initial discovery to preserve natural PNCP relevance order and deduplication, so that a legacy classifier cannot silently reshape my pool.
2. As a researcher, I want deterministic quick viability to remain visible and advisory, so that metadata signals help attention without excluding useful candidates.
3. As a researcher, I want automatic SLM triage and batch reranking removed, so that retired behavior cannot resume from old workspace flags.
4. As a researcher, I want user prioritization and reversible exclusion to have one meaning across cards, tools and reports, so that different screens do not disagree.
5. As a researcher, I want excluded candidates retained in the directory and explicitly recoverable, so that a decision does not destroy research history.
6. As a researcher, I want metadata warmed by the scheduler to agree with foreground metadata, so that opening a candidate does not reinterpret cached lists.
7. As a researcher, I want explicit requests to proceed without waiting behind queued prefetch, so that background work does not monopolize interaction.
8. As an operator, I want PNCP throttling and cooldown honored in all access paths, so that interactive priority does not bypass provider limits.
9. As a researcher, I want background work to fetch only metadata and lists, so that inactive candidates do not trigger document downloads or LLM work.
10. As a researcher, I want successful empty results distinguished from unknown, stale and failed fetches, so that an outage is not presented as absence of evidence.
11. As a researcher, I want ata and contrato records distinguished from their attachment lists, so that cached entity records do not appear as files.
12. As a researcher, I want grounded document tools to retain file identity, provenance and bounded processing, so that refactoring cannot weaken citations or archive safeguards.
13. As a researcher, I want partial source failures reported with usable cached facts, so that one failed resource does not erase everything already known.
14. As a researcher, I want my confirmed Referential to belong to the workspace, so that deleting a conversation does not delete the research definition.
15. As a researcher, I want assessments to reference a confirmed revision, so that a subsequent revision can mark them stale without rewriting history.
16. As a price researcher, I want factual Price Observations separated from comparability, so that the same source can be reassessed without fabricated re-extraction.
17. As a price researcher, I want homologated-first acquisition and the current target-five/minimum-three policy preserved, so that architectural changes do not change the methodology.
18. As a price researcher, I want reports built from frozen eligible observations, so that card values or legacy classifications cannot silently enter statistics.
19. As a future benchmarking researcher, I want coverage and findings per dimension to remain distinct from price quorum, so that the future workflow reflects its planned purpose.
20. As a researcher, I want chat, tools and SSE to preserve checkpoint, cancellation and child-trajectory behavior, so that the runtime remains predictable.
21. As a researcher, I want each operation to validate that its candidate, conversation, cohort or report belongs to its workspace, so that IDs from another workspace cannot cross scopes.
22. As a future administrator, I want a common execution-context seam for access decisions, so that authentication and membership can later be enforced consistently.
23. As an operator, I want request-body actor labels distinguished from trusted identity, so that current audit metadata is not mistaken for implemented access control.
24. As a maintainer, I want business rules exercised through stable module interfaces, so that internal refactors do not require rewriting implementation-shaped tests.
25. As an operator, I want incremental migration in a non-main branch that preserves supported research, credentials and unrelated work while allowing obsolete pre-triage state to be removed from the target database.
26. As a maintainer, I want a verifiable end to the temporary facade, so that incremental migration does not leave two permanent architectures.
27. As a maintainer, I want the later Candidate Dossier to consume shared source acquisition, so that its dedicated spec can focus on canonical composition and bounded projections.
28. As a researcher, I want a Workspace to remain valid when I use only Price Research, so that the flexible lifecycle does not complicate the common pure case.
29. As a researcher, I want a Workspace to remain valid when I use only Benchmarking, so that Benchmarking does not depend on first running Price Research.
30. As a researcher, I want to switch a Workspace from Benchmarking to Price Research or back, so that I can reuse the same referential, candidates, documents and provenance without rebuilding the research context.
31. As a researcher, I want results from each research capability preserved separately across switches, so that benchmark findings never become price evidence and price samples never become benchmark conclusions.

## Implementation Decisions

### Ownership and dependencies

- Workspace Core owns workspace and conversation lifecycle, Referential revisions, candidate membership, decisions, priorities, directory and focus selection. Research modules consume confirmed Referential snapshots; they never mutate its lifecycle.
- Procurement owns shared PNCP acquisition, deduplication mechanics, hydration, cache-aside coordination, source and file identity, and existing document materialization. Its public interface hides local/remote fallback. Transport knows neither ORM nor cache; stores never call the network. Source facts are mode-neutral; search intent and completion policy remain in the appropriate research use case.
- Price Research owns observations, assessments, eligibility, sample freezing and statistical/report projection. Preserve existing deep evidence and document modules instead of moving code solely for directory symmetry.
- Agent Runtime keeps AgentProtocol, AGY lifecycle and RouterLLM behavior. Tool adapters receive scoped application callables; the runtime does not import a central application dispatcher. Domain modules do not import runtime SDK types. A callable invocation loop is supported without a cyclic import graph.
- Application cases coordinate authorization hooks, scope, short transactions and module calls. They are organized by use case, not collected into a replacement monolithic service. Persistence remains behind owned module interfaces; cross-module reads use explicit projections and cross-module writes use the owner.
- No generic ResearchEngine, universal Storage service, speculative Benchmark interface, new event bus or independent network service is introduced. Test adapters are justified at true external dependencies; ordinary local computation needs no abstract port.

### Research capability lifecycle

- A Workspace is the durable shared research container. It is not permanently typed as Price Research or Benchmarking. The active research capability is mutable state used to select the next workflow/prompt.
- Keep `modo_operacao` as a compatibility selector while migrating callers. It may change between supported capabilities without recreating the Workspace. Do not overload it with ownership, evidence eligibility or research completion state.
- Pure Price Research and pure Benchmarking are first-class cases. A Workspace is not required to activate more than one capability during its lifetime.
- Switching capability reuses shared Workspace state: confirmed Referential revisions, candidate directory, PNCP/source hydration, documents, provenance, memory and user dispositions. Each research capability retains its own findings, evidence, lifecycle, samples and reports.
- Do not transform capability-specific outputs during a switch. Benchmark findings cannot satisfy Price Research evidence requirements; Price Observations or frozen price samples cannot satisfy benchmark coverage merely because they exist in the same Workspace.
- A capability switch alone does not create a Referential Revision. A new revision is required only when the underlying research need changes materially under the existing Referential lifecycle. Switching back to a previous capability resumes its preserved outputs when they still reference the active revision; older outputs remain historical/stale after supersession.
- This refactor prepares the lifecycle and ownership seam but does not implement the future Benchmark Research engine. Existing Benchmarking placeholder behavior remains disabled until its dedicated implementation work.

### Shared acquisition and execution policy

- Scheduler selection and pacing remain separate from foreground execution. Foreground, active-workspace background and other background are explicit execution classes; the scheduler owns queued background ordering, not transport retry.
- Within a running drain, the open candidate has an ephemeral scoped selection preference before ordinary active-Workspace/global ordering. Its first failed prioritized unit yields that special preference for the session; failed resources remain deferred while the normal selector continues. Updating/clearing focus performs an authorized local read and never wakes the coordinator or resets deferrals. See ADR-003's 2026-11-02 amendment.
- Opening/switching a candidate retains immediate foreground acquisition. A visible-window return coalesces focus/visibility events and retries only the open candidate with acquisition/request errors, provided no detail/files read is running. Fresh/authoritative empty projections and closed cards do not auto-retry. Return recovery uses Candidate Dossier directly, never a general wake; it owns no periodic timer and cannot detect provider recovery without a later event after idle.
- Interactive requests bypass pending prefetch and never inherit its tiered sleeps. An already-running request need not be preempted. All callers respect common PNCP limits and cooldown. Foreground PNCP attempts use a bounded five-second, single-attempt route budget so partial failure can return promptly; active/background hydration retains the configured long retry budget and can recover the same failed resource on a later natural wake. Inference keeps its independent existing policy. Do not introduce an inference queue or alter provider configuration as part of this refactor.
- Metadata-only requests cannot download ordinary documents, archives, archive members or invoke models. Existing focused document/archive operations retain their current authorization, limits and lazy semantics; the later dossier expansion is deferred.
- Hydration reports freshness and partial errors per resource. A successful empty list is cached as empty; a failed or unattempted request remains distinguishable. Failed refreshes preserve prior successful data and report staleness. Concurrent foreground/background writes must not replace successful data with a failed result or unrelated resource shape. Candidate Dossier reuses current-assembly acquisition results by resource/entity across its stages, including failures, rather than repeating them. Unattempted independent resources (contratação files and files/complements of known entities included) remain eligible for acquisition despite other failures. The assembly's typed reuse validates contratação identity and never persists a new cooldown or suppresses acquisition on another request. This supersedes the multiple-failure local-only expansion rule from `919a1f2`; see ADR-003.
- Distinguish contratação metadata/items, related ata/contrato entities and each entity's files in the cache contract. Existing ambiguous cache values are treated as unverified and safely refreshed or projected only when their shape is proven. Any persistent schema/version expansion is additive; no truncation or destructive data migration.
- Deduplicate discoveries by PNCP identity and preserve canonical natural ordering. Catalog matches remain positive-only discovery signals, never eligibility evidence or negative gates.

### Retire abandoned behavior and remove its persistence contract

- Remove first-party UI state/actions, automatic triggers, routes and runtime callers for legacy light-LLM triage, evaluate-batch, blended-score reranking and the superseded LangGraph research workflow. Remove dormant pre-triage-only implementations when no valid consumers remain. Preserve unrelated provider configuration and supported AGY routes mounted in the same routers.
- Removed legacy commands must return an explicit unsupported/retired outcome if a transitional route remains; they must never report success or execute the old behavior. Other supported response contracts remain compatible.
- Do not preserve retired pre-triage columns, flags or read-time compatibility projections as part of the target application contract. During the incremental migration they may exist only while still required by an unmigrated first-party caller; #122 removes them once #121 has migrated the remaining runtime/scheduler callers.
- The target schema must remove pre-triage-only state, including `Workspace.auto_triage_enabled` and the retired `WorkspaceCandidate` fields `blended_rank`, `triagem_resultado`, `triagem_justificativa`, `triagem_avaliado_em`, `user_flag` and `user_flag_at`, together with obsolete indexes/factories that exist only for that pipeline. Canonical `CandidateDecisionState` and revision-aware research results remain the supported decision/history model.
- A development database recreation is acceptable during the final #122 cleanup if that is the safest way to establish the clean target schema. It is not required when a clean migration is straightforward. Railway production remains immutable and is never reset by this refactor.

### Canonical user disposition

`CandidateDecisionState.user_disposition` is the only supported user prioritization/exclusion state in the target application. Retired `WorkspaceCandidate.user_flag` values are not projected into canonical decisions in the new application/database and do not influence directory ordering, focus selection, reports, statistics or UI defaults.
- Quick viability stays deterministic, advisory and non-terminal. It is not a report-eligibility predicate and does not restore blended ranking. Semantic assessment can remain an explicit revisioned research result; it is no longer a mandatory automatic pre-triage stage. Legacy triage flags and scores do not feed current queue selection, counts or statistics.
- Preserve lightweight grounded extraction workers, document retrieval/RAG strategies and current supported inference. The removal concerns the abandoned pipeline, not model size as a general capability.

### Execution scope and transactions

- Server-created ExecutionContext carries execution origin, workspace scope and a principal representation suitable for a future authorization policy. Current HTTP requests have an explicitly unauthenticated principal; scheduler jobs have an explicit system identity. Do not synthesize real users, roles or tenants.
- Check workspace/child membership at every migrated application entry point. HTTP routes and agent tools may not bypass the case by querying ORM or PNCP directly. Administrative/global cases have explicit scope rather than a fabricated workspace.
- Authorization is invoked through the application seam. The current adapter preserves existing application availability and is explicitly not an authentication implementation. Denying test policies must demonstrate that HTTP, tool and background paths cannot bypass the seam.
- Actor attribution is server-derived for new events. If compatibility retains client labels, mark them untrusted provenance rather than promoting them to authenticated identity. Preserve already stored attribution verbatim.
- Do not hold ORM sessions/transactions across a streamed agent turn or remote inference/network wait. Fetch local snapshots, release, perform remote work, and persist in a short transaction that rechecks membership and active revision when relevant. A revision changed during analysis cannot silently approve stale results for the new revision.
- Full login, roles, membership/tenancy schema, per-tenant quotas and organization-scoped provider administration remain a separate feature. This refactor must not claim the app is access-controlled.

### Migration exit and future contracts

- WorkspaceService is frozen as a transitional facade. Migrated methods only delegate. Migrate all supported first-party endpoints, tools and scheduler consumers, then remove the facade and unused factories/imports. No live or test caller may require the old implementation at completion.
- Candidate Dossier remains a canonical focused record; this refactor does not implement its dedicated assembler, expand obter_detalhes_candidato, or unify all Focus Packet/tool projections. Both existing paths may consume the new acquisition interface while keeping their supported response shapes. No independent dossier store is added.
- Benchmarking remains disabled as currently documented. Preserve its distinct planned evidence and completion semantics; no placeholder is promoted to production.
- Update active docs and prompts to distinguish retained advisory assessments from the removed pre-triage stage. Supported revision-aware research history is preserved; retired pre-triage persistence is removed at migration exit. The final Wave handoff remains owned by the original conversation.

## Testing Decisions

- Prefer externally observable outcomes at application cases and existing deep module interfaces. Use transport adapters with deterministic PNCP responses, local test databases and temporary document stores. Avoid live provider calls for ordinary regression tests.
- Workspace coverage: create/discover, natural ordering, deduplication, quick viability without exclusion, reversible disposition across UI/tool/report surfaces, revision supersession, invalid cross-workspace child IDs, pure Price Research, pure Benchmarking selector behavior, and capability transitions in both directions without loss or cross-conversion of capability-specific outputs.
- Capability-transition coverage distinguishes a mode-only switch from a material Referential change: switching capability alone reuses the active revision; a changed research need creates a successor revision and leaves prior capability outputs historical/stale rather than overwriting them.
- Acquisition coverage: cold and warm cache; empty versus failed versus stale; entity/file separation; partial resource failure; concurrent foreground/background requests and writes; current scheduler pacing; foreground bypass of pending background; common transport cooldown; zero byte downloads/inference for metadata-only calls. Use barriers and a fake clock rather than timing sleeps.
- Document coverage: existing file enrichment and extraction contracts, source identity, attachment types, archive safeguards and provenance. Do not turn the deferred dossier requirements into new acceptance tests here.
- Price coverage: immutable observations; revisioned comparability; unchanged 5/3 and homologated-first policy; report sample reproducibility; legacy card estimates excluded; stale in-flight results not approved under a new revision.
- Runtime coverage: established AgentProtocol, normalized events, streaming, durable conversations, checkpoints, cancellation, trajectory attribution and provider retry behavior. Reuse existing Wave regression cases without executing optional expensive live scenarios by default.
- Authorization seam coverage: inject a denying policy and exercise HTTP, agent tool and background entry points; each rejects before reading/writing the scoped resource. Current production availability is not represented as real authentication.
- Retirement coverage: no supported first-party path reads or writes retired pre-triage fields; removed first-party frontend actions disappear; legacy routes no longer execute old behavior; the final target schema contains no pre-triage-only columns/indexes; supported provider/configuration routes still work.
- Add narrow architecture checks for forbidden cross-module imports/direct transports and facade consumers. Pair these with behavioral tests; file layout alone is not evidence of correctness.
- Prior art: current workspace integration/decision tests, file enrichment and metadata scheduler tests, fetch/cache tests, price evidence/report tests, document/archive tests, frontend workspace store/card/report tests and AGY/RouterLLM/Wave tests.
- Run targeted suites per slice, frontend lint/build when touched, then the full applicable local backend/frontend suites and standards/spec review once at integration. Record pre-existing/environment-dependent failures separately. Existing 62-test acquisition/decision baseline is historical evidence and must not be presented as validation of this refactor.

## Out of Scope

- Candidate Dossier / obter_detalhes_candidato dedicated spec and feature expansion; final Wave handoff update.
- Implementing Benchmarking, new Deep Analysis modes, alternative agent orchestration or inference-provider features.
- Full authentication, authorization product policy, tenant data migrations or permission-management UI.
- General PostgreSQL/SQLite platform migration, destructive cache resets, rewriting supported revision-aware research or deleting stored provider credentials. A scoped development-database recreation solely to establish the #122 clean target schema is explicitly allowed if needed.
- Microservices, new queues/brokers, generic CQRS/event sourcing or speculative plugin frameworks.
- Mutating main, production Railway, unrelated worktrees, or infrastructure/resource/billing configuration.

## Further Notes

This issue replaces the earlier technical-layer hypothesis in issue #115 with the user-aligned capability architecture. The important original requirement remains: independent foreground/background scheduling and external-resource policy. Cache-aside orchestration is now hidden inside Procurement to avoid repeating it in each caller.

Implementation branch: codex/backend-modular-refactor, based on commit 4e36215. The independent crosscut audit used the older dev commit 7edc933; its line references are historical pointers, not the implementation baseline. The current checkout was rechecked for the executable triage paths and conflicting ata/contrato cache meanings.

ADR-014 records the architectural decision and refines the ownership details in ADR-003. ADR-001, ADR-005 through ADR-013 continue governing runtime, evidence, workspace and dossier behavior except the explicitly retired automatic pre-triage pipeline. Target five/minimum three is the existing product policy, not a new claim about a universal statutory requirement.

The final handoff must contain architecture and tracker links, branch and commits, test/review results, remaining limitations and the interface available for the separate Candidate Dossier spec.
