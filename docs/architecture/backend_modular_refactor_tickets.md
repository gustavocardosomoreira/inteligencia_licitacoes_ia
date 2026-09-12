# Backend modular refactor — published ticket breakdown

Parent: https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/115

Status: `COMPLETED / HISTORICAL TICKET BREAKDOWN` — #116–#122 are closed and the complete refactor was merged through PR #124.

The checklist below preserves the original decomposition. Any remaining unchecked Markdown boxes are archival formatting, not open work and must not be resumed. Current status and sequencing live in [`wave2-final-handoff.md`](../handoffs/wave2-final-handoff.md).

All slices use the integration branch codex/backend-modular-refactor. Preserve existing data, the temporary facade and supported contracts until callers migrate. Each slice must be verifiable through a supported entry point; directory-only moves do not complete a slice. The Candidate Dossier feature, Benchmarking implementation, full access control and final Wave handoff remain outside every ticket.

## 1. Retire automatic pre-triage and unify candidate decisions

GitHub: #116 — https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/116

**Blocked by:** None.

**What it delivers:** A researcher creates or reopens a workspace, sees the complete naturally ordered candidate pool, uses deterministic quick viability and reversible disposition, and cannot accidentally reactivate the retired SLM pipeline.

- [ ] Characterize create/list/prioritize/exclude/reintroduce behavior at workspace endpoints and frontend consumers before replacing legacy paths.
- [ ] Stored auto-triage or batch flags cannot trigger inference, blended ranking, candidate exclusion or report eligibility.
- [ ] Remove first-party controls/triggers and unsupported legacy workflow commands; preserve supported configuration and AGY routes in shared routers.
- [ ] Quick viability is deterministic, visible and advisory; canonical user decisions take precedence over explicit legacy user actions. Historical machine classifications cannot become user exclusion.
- [ ] Preserve old persisted columns and evidence. Document the idempotent compatibility mapping and test ambiguous legacy records.
- [ ] Keep canonical source order and deduplication; explicit focus/user priority remains separate from natural directory rank.
- [ ] Workspace store/card/report and backend decision regressions pass through supported interfaces. Update active triage documentation/prompts as consumers are retired.

## 2. Share metadata acquisition between foreground and scheduler

GitHub: #117 — https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/117

**Blocked by:** None; can be prepared independently of #116.

**What it delivers:** Opening candidate detail and prefetching the same candidate use one acquisition/cache contract; explicit requests do not queue behind background work.

- [ ] Introduce the deep Procurement metadata interface and migrate at least the current foreground detail path and scheduler through it, with the compatibility facade delegating.
- [ ] Procurement hides cache-aside coordination; transport performs no local persistence and stores perform no remote calls.
- [ ] Separate metadata/items, ata/contrato entities and each entity's files; prove safe handling of existing ambiguous cache values without data deletion.
- [ ] Empty, failed, stale and unattempted resources remain distinct; partial errors preserve successful data.
- [ ] Metadata-only requests perform zero document/archive downloads and zero inference.
- [ ] Interactive work bypasses pending background and tiered sleeps while all callers honor transport cooldown/rate limits. No shared PNCP/LLM queue is introduced.
- [ ] Use controlled concurrency and a fake clock to verify priority, concurrent writes, freshness, cache hits/misses and restart-safe refetch behavior.

## 3. Route existing document and focused-detail consumers through Procurement

GitHub: #118 — https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/118

**Blocked by:** #117.

**What it delivers:** Existing UI file access, focused context and document tools share source/file identity and acquisition behavior while retaining current response shapes.

- [ ] Migrate existing file enrichment, focused-detail hydration and document/archive acquisition consumers from direct PNCP/cache access to the owned interface.
- [ ] Preserve attachment document-type labels, collision-safe identity, extracted evidence provenance and existing archive/download safeguards.
- [ ] Ordinary detail/list operations do not gain new eager PDF or archive downloads. Preserve existing focused archive behavior without implementing the deferred dossier expansion.
- [ ] Partial failures and stale cached content are reported consistently at these existing entry points.
- [ ] Existing Focus Packet and obter_detalhes_candidato can remain separate projections; no new dossier assembler or write store is introduced.
- [ ] File enrichment, document extraction, archive and focused-context contract tests verify warm/cold behavior without real PNCP calls.

## 4. Move workspace operations behind scoped application cases

GitHub: #119 — https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/119

**Blocked by:** #116.

**What it delivers:** Workspace, conversation, referential, active research capability and decision operations consistently validate resource membership and expose one future authorization seam. Pure Price Research, pure Benchmarking and later transitions share the same durable Workspace without mixing research outputs.

- [ ] Workspace Core owns Referential lifecycle, candidate membership, directory/focus selection, decisions, active research-capability selection and durable workspace/conversation state.
- [ ] `modo_operacao` remains a mutable compatibility selector rather than an immutable Workspace type. A Workspace can stay pure Price Research, stay pure Benchmarking, or switch capability without recreation.
- [ ] A capability switch preserves shared referential, candidates, documents/source state, provenance and user dispositions while preserving each capability's outputs separately; no automatic Benchmark-to-Price or Price-to-Benchmark evidence conversion occurs.
- [ ] Switching capability alone keeps the active Referential Revision. A material change in research need follows the normal confirmed successor-revision lifecycle, and prior outputs remain historical/stale.
- [ ] Workspace use cases receive a server-created ExecutionContext. Current caller identities remain explicitly unauthenticated/system; no synthetic roles or tenant ownership are inferred.
- [ ] HTTP workspace operations use cases rather than direct ORM mutation. Scope checks reject cross-workspace child IDs before effects.
- [ ] New event attribution comes from execution context; compatibility client labels remain explicitly untrusted. Existing stored attribution is preserved.
- [ ] Confirmed revisions are immutable, and conversation deletion does not delete Referential or research output.
- [ ] An injected denying policy rejects before scoped access. The current permissive production adapter is explicitly not an authentication feature.
- [ ] Facade methods migrated by this ticket contain delegation only; no business rule moves into a new all-purpose Application class.

## 5. Route price evidence, expansion and reports through Price Research

GitHub: #120 — https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/120

**Blocked by:** #117, #119.

**What it delivers:** Price research tools and endpoints use the same revision-aware observation, comparability and frozen-report behavior while acquisition remains mode-neutral.

- [ ] Reuse the existing evidence ledger and deep extraction/comparison modules; expose coherent Price Research cases for their consumers.
- [ ] Homologated-first planning and target-five/minimum-three completion stay owned by Price Research, never Procurement.
- [ ] Extraction facts remain distinct from comparability and report eligibility. Frozen samples are reproducible and legacy card values remain outside statistics.
- [ ] Release database transactions around external acquisition/inference and recheck revision/scope before persistence. A superseding revision cannot silently approve stale output.
- [ ] Price endpoints and tools invoke scoped use cases; cross-workspace and denying-policy tests exercise both adapters.
- [ ] A Price Research case can run on a Workspace whose active capability was previously Benchmarking, reusing shared Workspace state while creating/using only Price Research evidence and lifecycle state.
- [ ] Benchmarking implementation remains disabled; no shared generic completion engine or placeholder interface is introduced.

## 6. Connect agent tools and scheduler to scoped execution without runtime changes

GitHub: #121 — https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/121

**Blocked by:** #118, #119, #120.

**What it delivers:** A researcher chats, requests documents, receives checkpoints and resumes analysis through scoped cases, while background jobs use the same application interfaces under a system context.

- [x] Tool factories receive scoped application callables rather than a turn-long ORM session; no direct ORM/PNCP bypass remains in migrated tools.
- [x] HTTP/SSE turn entry, child tools and scheduler jobs use explicit execution origin and scope. An injected denying policy rejects each relevant entry before scoped effects.
- [x] Agent Runtime depends on AgentProtocol and injected tool interfaces; no cyclic import of the application dispatcher is introduced.
- [x] Preserve durable conversation lifecycle, leases, safe activity/events, checkpoints, cancellation, trajectory attribution and existing RouterLLM retry/provider behavior.
- [x] No ORM transaction spans a network wait, entire streamed turn or checkpoint suspension; short commits revalidate relevant scope/revision.
- [x] Existing deterministic AGY/Wave and scheduler regression suites pass. No inference broker, provider configuration or new deep-analysis mode is added.

## 7. Remove the compatibility facade and verify the complete refactor

GitHub: #122 — https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/122

**Blocked by:** #116, #117, #118, #119, #120, #121.

**What it delivers:** The supported app runs solely on the new module interfaces, with no executable legacy pipeline or permanent double architecture.

- [x] All first-party facade callers have migrated; remove WorkspaceService compatibility implementation and unused pre-triage factories/imports after verifying no remaining caller needs them.
- [x] Check every supported endpoint, agent tool and scheduler operation against an explicit migration inventory. Administrative/configuration routes retain their own explicit scope and supported contracts.
- [x] Narrow architecture checks reject direct transport/ORM bypasses in application adapters and forbidden dependency cycles; behavioral tests remain the primary acceptance evidence.
- [x] Verify no obsolete triage score influences queueing, counts, report samples or UI defaults. Preserve historical data and supported document/RAG workers.
- [x] Run applicable full local backend/frontend suites, frontend lint/build and standards/spec review; distinguish pre-existing failures from regressions and fix material review findings.
- [x] Commit verified functional milestones on the refactor branch and provide branch/commit, issue, test and review evidence.
- [x] Produce a refactor handoff describing the acquisition and scope interfaces available to the later Candidate Dossier spec. Do not write that spec or update the final Wave handoff.

Completion evidence: the final backend suite passed with 733 tests and 10 skips; the focused post-review matrix passed with 72 tests. Frontend Vitest passed 140 tests and frontend lint/build completed successfully before the backend-only final review corrections. Alembic has the single head `d2e3f4a5b620`, and `git diff --check` passes. The single #122 Spec/Standards subagent review round was completed and all material findings were corrected; the final #115 integration review was performed directly without additional subagents. Integration commits are `9cc0aac` and `8f4cf75` plus the final evidence/documentation commit.

## Published graph

The user approved the seven-slice granularity and dependency graph. #116 and #117 are the initial independent frontier; all later edges are registered both in issue text and through native GitHub issue dependencies.
