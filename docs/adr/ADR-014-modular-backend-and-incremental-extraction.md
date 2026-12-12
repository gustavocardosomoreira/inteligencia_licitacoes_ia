# ADR-014: Modular backend with incremental extraction of real capabilities

`status`: `ACCEPTED`

`date`: `2026-09-08`

Keep one deployable backend and local database transactions, organized around Workspace Core, Procurement/PNCP, Price Research, and the existing Agent Runtime. Workspace Core owns the confirmed Research Referential and its lifecycle; research modules consume immutable revisions. Procurement hides acquisition, cache coordination, source identity, hydration and document access behind a small interface, without research-mode policy. Its transport adapter performs remote I/O only; its persistence adapters perform local I/O only. Price Research owns observations, revisioned comparability and frozen report samples. Agent Runtime retains AgentProtocol and the established AGY/RouterLLM contracts.

`WorkspaceService` was used only as a temporary compatibility facade during the incremental migration. #122 removed it after all supported first-party HTTP, SSE, agent-tool and scheduler callers moved to cohesive scoped cases/services with server-created execution context and workspace scope. Compatibility tombstones remain only at transport adapters for retired commands. Application coordination must not become a replacement god module. Scoped callable tools are injected into Agent Runtime so runtime-to-tool invocation does not create a module import cycle.

Benchmark Research remains a documented future capability until its evidence model and lifecycle exist; no speculative generic ResearchEngine is introduced. Workspace identity is independent from the currently active research capability: `modo_operacao` remains a mutable compatibility selector for Price Research or future Benchmarking. Pure single-capability workspaces remain valid, and a workspace may later switch capability while preserving shared referential, candidates, documents, provenance and user decisions. Capability-specific findings and reports are never converted into the other capability's evidence model, and a mode switch alone does not force a Referential Revision. Candidate Dossier remains the canonical focused record specified by ADR-011, with future assembly composing workspace, research and source facts; it is not assigned a separate aggregate or write store by this refactor. Its dedicated spec remains deferred.

The retired automatic light-LLM pre-triage, batch scoring and authoritative reranking are intentionally removed. Quick viability remains a deterministic, advisory metadata signal and cannot exclude candidates or establish evidence eligibility. Historical assessments and evidence remain preserved. Lightweight models for grounded extraction and document retrieval remain supported.

2026-09-09 amendment: the user explicitly removed the compatibility requirement for retired pre-triage persistence in the target application/database. #122 removes the pre-triage-only columns, projections and factories rather than preserving them as historical compatibility. Canonical `CandidateDecisionState` and revision-aware research artifacts remain the supported history model. Migration `d2e3f4a5b620` establishes the clean target schema without resetting development or production data; production remains immutable.

2026-09-12 implementation note: wording above that calls Candidate Dossier “future” or “deferred” describes the boundary of the #115 refactor, not current product status. Candidate Dossier was subsequently implemented by #127 and merged through PR #140 without changing the ownership decision in this ADR.

## Considered options

- Keeping `WorkspaceService` as the final implementation would preserve conflicting ownership and scattered policy; the final architecture therefore has no facade implementation.
- Technical layers alone (one universal Storage facade plus network facades) hide dependencies but scatter each research invariant across callers. Local stores remain specialized internal adapters; cache-aside coordination belongs to Procurement rather than being repeated in every use case.
- A generic research engine would force quantitative observations and multidimensional findings into an unproven common lifecycle.
- Distributed services and an event bus add consistency and operational costs without a demonstrated independent deployment need.

## Consequences

Foreground and background callers share acquisition semantics while background selection, pacing and metadata-only policy stay separate. Interactive work bypasses the prefetch queue but honors PNCP transport limits, retry and cooldown. PNCP and inference never share a request queue. Preserve current inference policy; this refactor does not introduce a new inference broker or change provider budgets.

The application seam permits future access control. Current execution identities must remain explicitly unauthenticated/system identities until authentication and membership are implemented; body-provided actor strings are not authenticated principals. Tenant schemas, roles and login are deferred. Each module owns its writes, and workspace-scoped child lookup remains mandatory.

Schema changes, if required to distinguish cached source entities from file lists, must be additive and preserve existing data. Ambiguous legacy caches cannot be treated as authoritative empty results. No network or model call holds a database transaction open; commits recheck scope and referential revision where interpretation is revision-dependent.

## 2026-11-20 conditional hydration runtime decision

The user accepted planning a separately deployable minimal hydration runtime only
if equivalent behavior and lower total resource cost are demonstrated. This is a
conditional exception to the single-deployable shape, not a general service split.
Workspace Core and Procurement keep their ownership; cross-process foreground
admission, resource claims and PNCP cooldown must replace process-local coordination
before separation can be adopted. Language is selected by a Python/Go comparison.
The [execution plan](../architecture/minimal_hydrator_execution_plan.md) defines the
evidence gates and local integration. Until those gates pass, the single-backend
implementation remains the operational shape. This decision authorizes neither
implementation nor Railway configuration/deployment in the planning-only task.

## 2026-11-20 accepted cost/sleep target

After measuring the web baseline at about 100–105 MiB and confirming that the hydration
selector itself can be small, the user accepted a phased target in which the Python web
process is first reduced through import/composition work and hydration is then extracted
into an independently sleepable deployable. This is now the target deployment shape for
the cost-remediation work; the **cutover** remains gated by behavior, coordination and
measured economics.

The exception remains narrow. Workspace Core and Procurement retain ownership, canonical
facts remain in PostgreSQL/cache, and no general event bus or service decomposition is
introduced. Process-local foreground admission, single-flight, cooldown and executor
ownership must be replaced by process-independent coordination before the split is active.
The hydrator must not keep the web process awake by calling it for each work unit.

Implementation note, 2026-11-21: the process-independent PostgreSQL coordination seam,
external hydration gateway and standalone minimal Python hydrator are implemented and
have passed local split integration against disposable state on Railway DEV PostgreSQL.
Railway DEV subsequently validated the complete split: the API slept while a real global
drain continued in the hydrator, then woke on demand without interrupting that drain.
The hydrator measured about 41 MB and 0.0079 vCPU average during the observed drain. This
satisfies the economic gate for the Python implementation; a Go port is deferred unless
later sustained Railway billing materially changes the result. Production remains
unchanged.

Language is still evidence-driven. The implementation sequence builds/measures a minimal
Python hydrator first and evaluates Go when the Python footprint or projected always-on
cost makes the extra implementation worthwhile. The complete implementation contract is
[backend_runtime_cost_and_hydration_split_spec.md](../architecture/backend_runtime_cost_and_hydration_split_spec.md).

## 2026-12-12 document-export worker sleep/cost amendment

The separately deployable `download-worker` remains a narrow execution runtime for Workspace
document exports. `WorkspaceDocumentExport` in PostgreSQL is the durable source of truth for
pending, running and completed work. The worker therefore does not require a second durable
queue or a continuously polling consumer. After the backend commits a queued export, it sends
a private best-effort wake signal. Startup and wake processing reconcile stale leases and drain
durable pending work. Once the drain is empty, the runtime must become database-silent so both
the worker and PostgreSQL remain eligible for Railway sleep.

The cost target favors a single minimal Python process with direct `psycopg` access and a small
private HTTP surface for health, wake and artifact delivery. Existing lease, `run_token`, fencing,
recovery-count and artifact-TTL semantics remain required. Periodic database polling solely for
queue consumption or artifact cleanup is removed; cleanup runs on startup, wake, end-of-drain and
artifact access. This is another narrow deployment exception justified by an independently
sleepable workload, not authorization for general microservice decomposition or an event bus.

Implementation note, 2026-12-12: the minimal download runtime is implemented locally on
`codex/workspace-tools-consolidated`. Its resident import graph excludes SQLAlchemy, Pydantic,
FastAPI, Uvicorn and Huey; the service uses the standard-library HTTP server, direct `psycopg`
and `zipstream-ng`. Local Linux/Python 3.12 measurement observed about 36.4 MiB RSS at idle and
36.6 MiB peak while streaming/compressing a simulated 20 MiB source package, with no measurable
idle CPU during the sampled 10-second window. The implemented wake handoff closes the drain-exit
race, status reads can issue a bounded wake for expired running leases, and cleanup removes old
unreferenced final ZIPs while preserving active attempts and clearing expired artifact references.
The final local backend suite passed 1,759 tests with 17 skipped, and the focused frontend export
suite passed 52 tests. Railway DEV cutover and billing/resource measurement remain the operational
evidence gate before treating the local resource figures as production cost data.
