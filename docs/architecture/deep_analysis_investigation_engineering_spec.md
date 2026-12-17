# Deep Analysis / Investigation engineering specification

`date`: `2026-09-15`

`status`: `ENGINEERING SPEC — ASK-MATT AUDITED`

`implementation`: `#151 CONSOLIDATED — REVIEW READY; #97 RAILWAY DEV CUTOVER REMAINS`

`tracking`: [#94](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/94)

`high-level`: [`deep_analysis_investigation.md`](deep_analysis_investigation.md)

`product E2E`: [`deep_analysis_investigation_e2e_scenarios.md`](deep_analysis_investigation_e2e_scenarios.md)

`decisions`: [ADR-001](../adr/ADR-001-agent-platform-boundary.md),
[ADR-005](../adr/ADR-005-deep-module-extraction-evidence-verification.md),
[ADR-006](../adr/ADR-006-subagent-architecture.md),
[ADR-007](../adr/ADR-007-hitl-aggregation-strategy.md),
[ADR-008](../adr/ADR-008-ler-documento-strategy-dispatch.md),
[ADR-010](../adr/ADR-010-revisioned-workspace-research-referential.md),
[ADR-011](../adr/ADR-011-directory-focus-packet-context-assembly.md),
[ADR-014](../adr/ADR-014-modular-backend-and-incremental-extraction.md),
[ADR-015](../adr/ADR-015-workspace-knowledge-capture-and-memory-promotion.md), and
[ADR-016](../adr/ADR-016-workspace-first-adaptive-maestro-interaction.md).

This document translates the accepted product behavior into implementation seams,
persistence ownership, lifecycle rules, provider mapping, steering, compaction,
evidence admission and verification. It deliberately does **not** select RAG,
NotebookLM or another long-research harness as the mandatory execution strategy,
and it does not invent the future Benchmarking evidence ledger.

> **Post-recovery audit (2026-09-12):** the user accepted the recovered high-level
> parent and two subsequent logic scenarios: adaptive breadth/selective depth across
> 200 candidates, and incremental Workspace growth through another query/pagination.
> This engineering spec was reconciled against those decisions. The parent remains
> authoritative; implementation may now start from the audited seven-ticket trail.

## Problem Statement

The product needs to investigate procurement candidates with very different shapes of
work without making the user choose an execution tier or losing continuity when a
conversation, provider trajectory or candidate population changes. The current fixed
Deep Analysis path is too rigid: a simple document question, a long candidate review,
and a focused question across hundreds of candidates should not all become the same
one-child workflow.

At the same time, investigation must remain auditable. Conversation history is useful
continuation context, but it is not evidence. Durable conclusions must continue to be
owned and admitted by the active capability, tied to verifiable sources, while the
Investigation preserves mission, scope and resumable state.

## Solution

Introduce one Workspace-owned `Investigation` seam under the existing Maestro. The
Maestro remains the only root orchestrator and adaptively chooses direct bounded read,
batch/tool coverage, a resumable child trajectory, a checkpoint-seeded successor,
independent verification or bounded selective fan-out. Cross-candidate answers bind to
an immutable candidate-population snapshot, and later Workspace growth is assessed
incrementally without rewriting the historical answer or the Research Referential.

Users keep the PNCP-like Candidate Browser as the Workspace home, can guide an active
Maestro turn through ordered steering, inspect child trajectories read-only, and open a
Research Artifact synthesized from canonical Investigation scope plus capability-owned
admitted evidence. RAG, NotebookLM and external long-research harnesses remain future
replaceable strategies evaluated against the same contract.

## User Stories

1. As a procurement user, I want to ask a simple question about one document without
   starting a heavy child workflow, so that quick doubts stay quick.
2. As a procurement user, I want the Maestro to deepen automatically when several long
   documents must be compared, so that I do not need to choose an execution mode.
3. As a procurement user, I want a long investigation to resume from prior work, so
   that the system does not reread the same material from zero.
4. As a procurement user, I want the system to preserve what remains open, attempted
   and worth checking next when context is compacted, so that continuity survives long
   gaps and provider limits.
5. As a procurement user, I want an investigation to survive deletion of its original
   chat, so that durable research is not accidentally deleted with conversation UI.
6. As a procurement user, I want a focused question to be asked across many candidates
   efficiently, so that a 200-candidate Workspace does not create 200 deep agents by
   default.
7. As a procurement user, I want ambiguous candidates to receive more analysis than
   obvious ones, so that processing depth follows the evidence actually needed.
8. As a procurement user, I want one reconciled Maestro answer after parallel work, so
   that independent workers do not leave me with competing giant answers.
9. As a procurement user, I want the answer to state unresolved or contradictory
   coverage, so that incomplete research is never presented as complete.
10. As a procurement user, I want a later PNCP query or page to add new candidates to
    the Workspace without silently changing an earlier aggregate conclusion, so that
    historical results remain reproducible.
11. As a procurement user, I want newly discovered candidates assessed first after
    Workspace growth, so that old candidates are not needlessly reread.
12. As a procurement user, I want the same Research Referential Revision preserved when
    I merely widen candidate discovery, so that scope growth is not confused with a
    material change in need.
13. As a procurement user, I want to send guidance while the Maestro is still working,
    so that I can correct direction without waiting for an avoidable long branch.
14. As a procurement user, I want blocking HITL decisions to remain distinct from
    ordinary steering, so that only decisions that truly require me stop the work.
15. As a procurement user, I want to inspect what a child investigator did in a
    read-only panel, so that I can understand progress without creating a second command
    surface.
16. As a procurement user, I want synthetic conclusions to navigate back to every
    supporting source that can actually be verified, so that aggregated intelligence is
    auditable.
17. As a procurement user, I want the Candidate Browser to remain the default Workspace
    surface, so that the application stays familiar while adding agentic investigation.
18. As a product owner, I want future RAG, NotebookLM or research harness strategies to
    plug into the same normalized contract and be compared by evals, so that the product
    can evolve without fragmenting evidence or UX semantics.

## Traceability to scenarios and implementation tickets

| User stories | Canonical behavior / E2E focus | Delivery ticket |
| --- | --- | --- |
| 1–4 | direct read, adaptive depth, healthy resume, checkpoint/successor continuity | #147, #148 |
| 5 | conversation deletion and restart continuity | #152 |
| 6–9 | batch-before-fan-out, selective deepening, one Maestro synthesis, explicit coverage | #153 |
| 10–12 | incremental Workspace growth, immutable historical population, Referential separation | #153 |
| 13–14 | ordered active-turn steering and HITL separation | #149 |
| 15–17 | safe trajectory inspection, Research Artifact, citations and Candidate Browser UX | #150 |
| 18 | strategy observability, compatibility and consolidated eval gate | #151 |

The full procurement narratives remain in
[`deep_analysis_investigation_e2e_scenarios.md`](deep_analysis_investigation_e2e_scenarios.md).
The table is a coverage index, not a replacement for those scenarios.

## 1. Engineering outcome

Implement `Investigation` as a Workspace-owned application module above the existing
conversation/turn runtime. The module gives the Maestro durable continuity for a
question while leaving three existing owners intact:

- `WorkspaceConversation` owns the Maestro conversation and AGY storage identity;
- `WorkspaceTurn` plus `WorkspaceTurnActivity` own execution lifecycle and the safe
  live/activity projection;
- capability modules own admitted evidence, findings, decisions and report state.

`Investigation` therefore persists **why the work exists and how to resume it**. It
does not persist a second transcript, a second evidence ledger, or a second agent
runtime.

The existing AGY `WorkspaceAgentRuntime` remains the initial harness behind
`AgentProtocol`. The current static “Deep Analysis means start exactly one fixed
child” behavior is a migration constraint, not the target architecture.

## 2. Existing seams to reuse

The implementation must deepen existing seams rather than layering replacements.

| Existing seam | Reuse in #94 | Required change |
| --- | --- | --- |
| `WorkspaceConversation` | Durable Maestro conversation, SDK conversation ID and storage path | No ownership change |
| conversation lease | Prevent concurrent root turns in the same conversation | Keep; steering must not acquire a second lease |
| `WorkspaceTurn` | Durable root/child execution envelope | Add Investigation linkage through the Investigation module, not by making turns own research |
| `WorkspaceTurnActivity` / `TurnActivityService` | Safe ordered UI/audit activity | Extend only with application-owned Investigation/trajectory references where needed |
| `WorkspaceAgentRuntime` | AGY orchestration, tool loop, public trajectory hooks and provider persistence | Replace fixed Deep Analysis routing with adaptive Investigation planning and resumable/successor trajectory handling |
| Candidate Dossier / Focus Packet | Bounded trusted candidate context | Add Investigation question/checkpoint context at runtime; do not duplicate Dossier assembly |
| Procurement discovery / Workspace Core candidate membership | Search, canonical PNCP identity, deduplication and ingestion | Reuse the existing write path; Investigation records only the population scope it used and acquisition provenance made available to it, never a second candidate/discovery store |
| `ConversationCases.delete` | Conversation-owned rows and AGY storage cleanup | Add a narrow injected retention preflight port; Workspace Core must not import Investigation models/cases |
| `ler_documento` | Bounded document retrieval strategy seam | Keep `full_context` as the only currently implemented strategy; future strategies remain adapters |
| Price Research cases | Verified Price Observations and revisioned comparability/report state | Child work may invoke these domain operations, but may not bypass their admission rules |
| HITL / `TurnControl` | Blocking Research Decision Requests and resumption of one live turn | Keep distinct from ordinary steering messages |
| frontend `MaestroRuntimeAdapter` | conversation hydration, SSE, cancellation, activity and Deep Analysis-as-chat | Add durable active-turn steering and Investigation projections |
| `ReasoningAccordion` | verified child trajectory activity and inspection entry point | Evolve into safe trajectory inspection; never render raw provider payloads/CoT |

Deletion test: if the Investigation module disappeared, callers would have to
reimplement cross-conversation continuity, revision binding, trajectory successor
logic, checkpoint policy, conversation-deletion survival and artifact assembly.
That is sufficient depth to justify the seam.

## 3. Persistence ownership

### 3.1 `WorkspaceInvestigation`

Create one durable Workspace-owned record with at least:

- application-owned UUID;
- `workspace_id`;
- immutable `referential_revision` captured when the Investigation starts, when a
  confirmed revision exists;
- primary capability at initiation (`pesquisa_precos`, future `benchmarking`, or a
  capability-neutral/ad-hoc value when no ledger admission is requested yet);
- original question/mission;
- origin (`user_chat`, `candidate_action`, `maestro_autonomous`);
- minimal lifecycle: `open`, `completed`, `cancelled`, `superseded`;
- optional predecessor/successor Investigation link;
- safe one-line `summary_line` for list/navigation UX;
- timestamps and an optional completion reason.

Do **not** mirror execution states such as `running`, `awaiting_input`, `failed` or
`stopped` on this record. Those belong to turns/trajectories. An Investigation can
remain open after a child failure, a cancelled turn, a closed browser or a pause of
weeks.

A material Research Referential revision never mutates the Investigation's revision
in place. Work that must continue under the successor revision opens a successor
Investigation linked to the historical one. Existing admitted outcomes remain
reproducible under the revision that governed them.

### 3.2 Candidate links

Use a small association owned by the Investigation module to relate an Investigation
to zero, one or many Workspace candidates. Candidate-free Investigations are valid
for ad-hoc normative questions or Workspace-wide concerns. A candidate link is
navigation/scope metadata; it does not transfer candidate ownership to the module.

These links represent the candidates ever made relevant to the Investigation; they
are not sufficient by themselves to claim the population behind a historical
cross-candidate synthesis. Exact historical scope is captured separately below.

Document/item references may appear in the Investigation's bounded scope metadata,
but must use canonical Dossier/Procurement/Price Research identities. Do not create
a second document or item registry.

### 3.3 Candidate-population snapshots

Persist an immutable logical `InvestigationScopeSnapshot` whenever exact population
matters: at the initial cross-candidate scope, after an explicit membership expansion,
and before publishing or refreshing an aggregate synthesis. It records at least:

- application-owned ID, Investigation and monotonically increasing scope sequence;
- the immutable Research Referential Revision governing the Investigation;
- the exact Workspace candidate membership considered by that scope, or an equally
  reproducible append-only representation hidden by the module;
- population count and a reason such as initial scope, new query, pagination/limit
  expansion, explicit user selection or refreshed synthesis;
- the acquisition/turn/steering reference that caused the change when available;
- bounded discovery provenance supplied by the acquisition result, including the
  query/page descriptor and returned/duplicate/new counts when known; and
- timestamps plus the previous scope snapshot link.

The snapshot owns neither candidates nor evidence. It does not decide comparability,
eligibility or truth, and it is not a Research Cohort or frozen report sample. Those
semantics remain capability-owned. Its purpose is to let a Research Artifact or
answer say exactly which candidate population was in scope after the Workspace later
grows.

The interface exposes a complete immutable snapshot regardless of whether the
implementation stores full membership rows, append-only deltas or a stable set
fingerprint plus reconstructible membership. Callers and tests do not depend on that
storage choice. A discovery that returns only existing candidates may record an
attempt/checkpoint but does not create a false new candidate-population version.

Workspace growth does not automatically mutate every open Investigation. The module
records a new scope only when the expansion is explicitly attributed to that
Investigation or a later Maestro plan elects to incorporate the new candidates.

### 3.4 Trajectory links

Persist application-owned `InvestigationTrajectory` links independently from
`WorkspaceTurn`. Each link records:

- its Investigation;
- the application trajectory identifier used in safe activity;
- candidate focus when applicable;
- purpose/role hint as descriptive metadata (for example investigate, verify,
  critique or independent review), not as a rigid agent class;
- the originating Maestro conversation and relevant root/child turn identifiers
  while they still exist;
- an internal opaque provider trajectory reference only when required for resume;
- predecessor/successor relation and the reason for replacement;
- whether direct provider resumption is currently available, checkpoint-only, or no
  longer available;
- first/last activity timestamps and safe evaluation metadata.

The Investigation link survives deletion of the owning `WorkspaceConversation`.
Conversation/turn foreign keys therefore use nullable/`SET NULL` semantics rather
than cascading the Investigation record away. Provider-private identifiers never
become public IDs.

`WorkspaceTurn` remains the execution/audit record for concrete runs. Do not move
turn status, activity sequencing or lease ownership into the Investigation tables.

### 3.5 Semantic checkpoints

Persist immutable `InvestigationCheckpoint` records. A checkpoint belongs to an
Investigation and may point to the trajectory/conversation/turn that produced it,
but those source references are nullable so the checkpoint survives deletion.

The versioned payload contains only continuation-safe state:

- mission/question and current scope;
- current candidate-population snapshot and changes since the previous synthesis;
- current progress;
- explicit decisions/constraints;
- attempted paths worth not repeating;
- open hypotheses and questions, clearly marked as unverified where applicable;
- important canonical source references;
- admitted Finding/evidence references already established;
- next recommended steps;
- known limitations.

It does not contain hidden Chain-of-Thought, raw provider transcript dumps, secrets
or unverified text presented as fact.

Checkpoint reasons are operational metadata such as context pressure, explicit user
request, trajectory replacement, conversation deletion, provider unavailability or
handoff. The payload schema is versioned; checkpoints are not edited in place.

### 3.6 No Research Artifact table in the first implementation

`ResearchArtifact` is generated from the Investigation, the selected immutable
candidate-population snapshot, and admitted ledger state/provenance. It is not a
second truth store and must never substitute the current Workspace directory for the
historical population that produced an earlier synthesis. An implementation may
later cache the projection only after measurement, keyed by Investigation,
scope/checkpoint and ledger/revision versions; the initial #94 implementation renders
it on demand.

Where no owning capability ledger exists yet, notably pre-#100 Benchmarking, a
source-aware conversational synthesis remains conversation work plus clearly marked
Investigation hypothesis/checkpoint state; deleting that conversation cannot promote
it into canonical truth. The artifact explicitly reports that no durable capability
Finding was admitted.

## 4. Investigation module interface

Create one application module, expected under `backend/app/investigation/`, with a
small scoped interface. Names may follow repository conventions, but callers should
need roughly these cases rather than a generic repository bag:

```python
class InvestigationCases:
    def start(self, db, context, request) -> InvestigationSnapshot: ...
    def get(self, db, context, workspace_id, investigation_id) -> InvestigationSnapshot: ...
    def list_for_workspace(self, db, context, workspace_id, query) -> list[InvestigationSnapshot]: ...
    def capture_scope(self, db, context, request) -> InvestigationScopeSnapshot: ...
    def prepare_trajectory(self, db, context, request) -> TrajectoryPlan: ...
    def checkpoint(self, db, context, request) -> InvestigationCheckpointView: ...
    def finish(self, db, context, request) -> InvestigationSnapshot: ...
    def research_artifact(self, db, context, workspace_id, investigation_id) -> ResearchArtifact: ...
```

`prepare_trajectory` hides candidate/Dossier context selection, prior trajectory
availability, checkpoint selection, revision validation and successor bookkeeping.
The Agent Runtime receives a ready bounded `TrajectoryPlan`; it must not reconstruct
Investigation policy from database rows.

`capture_scope` accepts canonical Workspace candidate identities and optional
acquisition provenance returned by existing Procurement/Workspace operations. It
deduplicates membership, detects no-op expansions, links the predecessor snapshot and
returns one immutable scope projection. It never performs PNCP search or candidate
ingestion itself. This keeps the module deep: callers do not coordinate historical
scope rows, set comparison and version bookkeeping.

Ordinary user steering remains a turn/runtime operation and is deliberately not a
method on the Investigation aggregate. The steering record may reference an
Investigation for attribution, but steering targets the active Maestro turn.

All cases use the server-created `ExecutionContext` and revalidate Workspace scope.
No network/model wait holds an ORM transaction open.

Dependency direction stays acyclic:

```text
HTTP / Agent Runtime
        -> InvestigationCases
              -> scoped Workspace reads + Candidate Dossier + capability ports
        -> Workspace ConversationCases
              -> injected ConversationRetentionPort
                    <- Investigation retention adapter

InvestigationCases -> TrajectoryPlan -> Agent Runtime provider adapter
```

Investigation never imports the concrete Agent Runtime, and Workspace Core never
imports Investigation persistence. Production and in-memory test adapters exercise
the retention port through the same deletion interface.

## 5. Invocation, idempotency and revision binding

### User paths

- normal chat can open or continue an Investigation;
- `@candidate` supplies explicit candidate scope to the visible user message;
- the candidate **Deep analysis** action requires a question and submits the same
  logical Maestro message/intent as chat;
- an ad-hoc question may start candidate-free and acquire candidate/source links as
  the investigation evolves.

Button and chat paths must share one idempotent application command. A retry with the
same idempotency key does not create a duplicate Investigation or duplicate visible
user message.

### Maestro paths

The Maestro may autonomously start an Investigation while pursuing the confirmed
Workspace objective. The action is visible in safe activity and receives the same
revision/capability binding as user-started work.

### Referential changes

Before every new trajectory or capability admission, revalidate the Investigation's
referential revision against the Workspace state. If a material successor revision is
now active, do not silently reinterpret the old Investigation. The Maestro may:

1. finish the old Investigation as historical if its question was resolved under the
   old revision; or
2. open a successor Investigation under the new revision, seeded from admissible
   prior outcomes and a checkpoint.

Changing active capability alone does not create a new Referential Revision and does
not convert evidence between ledgers.

### Candidate discovery and scope growth

Adding a search query, loading another page or increasing the result limit for the
same confirmed need does not create a Referential successor. The existing
Procurement/Workspace path searches, deduplicates by canonical PNCP identity and
ingests candidates. Its result supplies enough application data for the relevant
Investigation to capture a successor candidate-population snapshot without owning
the acquisition itself.

Authorization is decided before the write. A user's explicit chat instruction or UI
action to expand is already authorization and must not trigger a redundant second
HITL. A Maestro-originated material expansion uses the existing Research Decision
Request before `buscar_pncp` as required by ADR-004/ADR-007.

The relevant Investigation expands only when the request/plan attributes the new
population to it. Other Investigations retain their prior snapshots. After growth,
adaptive planning assesses new candidates first and reuses old candidate work unless
freshness, changed evidence, another question or a Referential successor requires
reanalysis.

An earlier answer/artifact remains bound to its earlier scope snapshot. The current
projection reports that a newer population exists rather than silently recalculating
historical coverage. A later synthesis binds to a successor scope snapshot and may
confirm, weaken or supersede the prior scoped conclusion without rewriting it.

## 6. Adaptive planning and trajectory policy

Deep Analysis does not call a fixed `deep-document-analysis` path first. The Maestro
receives a small strategy vocabulary and chooses the minimum sufficient action:

1. answer from already-admitted/cached state when the question is already resolved;
2. perform one bounded Dossier/document read for a narrow question;
3. perform a bounded batch/tool scan when the same narrow question spans many
   candidates and does not yet justify isolated child contexts;
4. resume a useful existing trajectory when the provider can do so safely;
5. start a successor/focused trajectory when context is unavailable, stale, polluted
   or materially different;
6. start an independent verifier/critic when a second perspective is justified;
7. use bounded fan-out for unresolved, independent or context-isolated units of work
   after cheaper coverage has been considered; or
8. invoke a compatible future research strategy through the harness seam.

Fan-out units are questions, ambiguities, verification tasks or candidate-deep
contexts selected for a stated reason; they are not mechanically one child per
candidate. Selection rationale and excluded/unresolved scope remain visible to the
Maestro so a later synthesis cannot hide cherry-picking.

The Maestro/harness may externalize a plan, question tree, hypothesis map or coverage
map when complexity warrants it. These are optional provider-neutral work projections,
not mandatory records for every Investigation and not admitted case truth.

The current `_DeepAnalysisInference` behavior that forces `START_SUBAGENT` on the
first decision must be removed. As refined by #184/#187, the runtime pre-tool hook
must not impose a research-order or fixed child-call budget either: breadth, depth,
batching and selective delegation remain Maestro decisions. Nested child creation
remains disabled initially; children may recommend another trajectory and the Maestro
decides.

Operational resource controls may still exist at infrastructure/provider boundaries,
but they are not normal research policy and must not become a second planner in the
Maestro hook. Steering, authorization/integrity, lifecycle, HITL, explicit user tool
cardinality and real capability-owned closing obligations remain enforceable.

Initial child coordination is hub-and-spoke through the Maestro and capability-owned
admitted state. A child may request another perspective or return exploratory context;
it does not form an uncontrolled peer mesh or consume another trajectory's private
history directly.

## 7. Focus Packet and child context

The [ADR-011 refinement](../adr/ADR-011-directory-focus-packet-context-assembly.md) governs root-turn context and the native AGY child integration. Children receive their own instructions, scoped tools and a delegated question/focus. The bounded focused context and checkpoint below describe the canonical trajectory inputs when supplied by the runtime; delegation may also arrive as a message without an additional Focus Packet.

The bounded `TrajectoryPlan`, when supplied to a new/follow-up child, is composed from:

- the Investigation question and explicit candidate/document scope;
- the current canonical Candidate Dossier / Focus Packet;
- the immutable Investigation Referential Revision;
- relevant admitted findings/evidence and confirmed Workspace knowledge;
- the latest semantic checkpoint when continuation requires one;
- concise “do not redo” information from the checkpoint;
- a purpose/role hint selected by the Maestro;
- the capability-specific tool set and constraints.

A wide batch plan instead receives the compact `WorkspaceDirectory`, the selected
candidate-population snapshot/delta and a bounded result contract. It does not expand
all Candidate Dossiers into one prompt. When the Workspace has grown, the plan can
target only candidates added since the preceding scope snapshot while retaining the
prior aggregate/admitted state needed for synthesis.

Do not inject the entire Workspace, every prior transcript or every candidate into a
child. While an existing provider child conversation is healthy, resume its original
history instead of replacing it with a summary; the new packet supplies only changed
trusted context and the new question/instruction.

Role hints are prompt/runtime metadata, not permanent agent species. The Maestro may
use labels such as investigator, verifier, critic or synthesizer, or a more specific
plain-language role. Behavior is defined by the mission, capabilities and tools, not
the label.

## 8. Provider continuation and successor trajectories

The application distinguishes semantic continuity from provider-specific resume.

### Same provider trajectory

Prefer direct resume when the adapter can prove that the original child trajectory
is resumable and its context remains useful. Keep using the original provider
history; do not compact solely because another user turn begins.

### Successor trajectory

Create a linked successor when:

- the installed provider cannot address/resume the original child independently;
- the parent conversation was deleted;
- provider storage is unavailable;
- context quality/age makes reuse undesirable;
- a material referential successor requires fresh work; or
- the Maestro deliberately requests an independent perspective.

Seed a successor with the latest checkpoint plus current trusted Workspace state and
admitted evidence. The successor is not presented as the same physical agent; UI may
show “continuação” / “nova perspectiva” through safe metadata.

The integration pins `google-antigravity==0.1.23` and uses the canonical public
`INVOKE_SUBAGENT` launch name (`START_SUBAGENT` remains an SDK alias). The application
adapter still has no addressable “send message to child trajectory X” operation. #94 must therefore keep
the resume capability behind the provider adapter and support checkpoint-based
successors as the reliable fallback instead of depending on private AGY storage
details.

The 2026-11-11 upgrade is validated locally; see the current handoff for deployment
status and [the upgrade evidence](../research/2026-11-11-agy-sdk-upgrade.md).
Version-specific observations in the dated consolidation evidence below describe
0.1.8 and do not set the current dependency pin.

## 9. Checkpoint and compaction policy

Provider compaction and Investigation checkpointing are related but not identical.

- Provider/harness compaction may preserve its own conversation continuity.
- The application semantic checkpoint preserves provider-neutral work continuity.

Generate or refresh a semantic checkpoint at meaningful boundaries, not after every
thought:

- provider/context pressure or a provider compaction boundary;
- explicit user request to compact/handoff;
- deliberate trajectory replacement;
- before deleting a conversation that owns the only resumable trajectory for an
  open Investigation;
- recovery from provider/storage unavailability;
- an explicit long-lived handoff boundary chosen by the runtime.

Extended inactivity alone does not require a background timer in the first version.
On later resume, policy may decide to create/refresh a checkpoint before continuing.

Checkpoint summarization may use a cheaper configured summarization model. It is a
bounded transformation, not a free-running agent: no tools, no hidden research, and a
validated structured output. If summarization fails at a destructive boundary such
as conversation deletion, create a minimum deterministic checkpoint from the
Investigation question, safe activity, admitted outcomes and open application state
so deletion never silently erases all continuation state.

Open hypotheses, dead ends and fog in a checkpoint are scoped to the Investigation.
They are not injected into unrelated conversations as Workspace truth. A different
conversation sees admitted capability state by default and receives exploratory
checkpoint content only when it explicitly resumes or inspects that Investigation.

## 10. Evidence proposal and admission

Child output is a proposal, not truth. A trajectory may return:

- proposed claims;
- canonical source/file references and exact evidence quotes when available;
- candidate/item scope;
- uncertainty/limitations;
- open hypotheses/questions;
- suggested capability operation.

Admission follows the owning capability.

### Pesquisa de Preços

Use the scoped Price Research source/admission operations. `ler_documento` returns bounded
source passages and a durable `source_ref`; Maestro or the child interprets those passages
and `registrar_observacao_preco` admits one immutable Price Observation at a time. The
admission path validates real passage references, source version and explicit price basis.

`salvar_analise` and legacy candidate JSON are working/compatibility analysis state,
not a Research Ledger and not completion evidence. The new child capability set must
not treat generic `salvar_analise` as a route to establish findings. Likewise,
Candidate-wide compatibility output is not Price Research evidence. Canonical comparison
is `registrar_comparabilidade_preco` against a confirmed `reference_target_key`; child and
main runtime use `consultar_pesquisa_precos` to resume the same ledger state.

### Benchmarking

#94 creates no placeholder Benchmarking ledger, dimension schema or fake Research
Finding store. The Investigation architecture can carry a Benchmarking question and
operational work, but durable Benchmarking admission becomes available only when the
Benchmarking capability defines its ledger/coverage contract. Until then, the
runtime may return a source-aware conversational result/hypothesis while explicitly
reporting that no Benchmarking finding was admitted.

### Synthetic claims

A synthetic statement such as “four of six comparable references required a
contractual guarantee” points to the four admitted source/evidence records that
support the proposition. Artifact/UI markers project the capability's locator and
quote/page/context metadata. #94 does not invent a competing universal citation
store.

The verified source-evidence identity and textual fragment are the primary anchors.
Page, OCR block, coordinates, archive member, thumbnail and text offsets are auxiliary
navigation locators retained only when the extraction path can prove them. A model
must never invent a page or attach one decorative citation to a sentence whose
components are supported by different sources.

## 11. Completion semantics

A child final message never completes an Investigation by itself.

The Maestro may mark an Investigation `completed` only after it can render a coherent
Research Artifact/final response that records:

- the question and immutable candidate-population/scope snapshot actually
  investigated;
- the governing Referential Revision;
- admitted outcomes and their owning capability, where durable admission exists;
- supporting source/evidence references;
- material limitations and unresolved questions;
- the completion reason.

For cross-candidate work, coverage is not one generic score. The artifact projects
separate acquisition, decisive-support, contradiction/unresolved and
capability-defined comparability coverage when those measures exist. Investigation
stores the historical scope reference; the owning capability remains responsible for
the semantics and calculation of its coverage.

An Investigation may remain open after producing useful partial findings. “No
sufficient evidence found” is a valid supported outcome when the searched scope and
limitations are recorded; it is not equivalent to child/runtime failure.

Publishing a useful answer does not force `completed`. The Investigation may remain
`open` and appear inactive/dormant through a derived UI summary until resumed or
explicitly archived; do not add a large lifecycle state machine to mirror every
execution phase.

## 12. Active-turn steering

### Invariant

The composer remains usable while a Maestro turn is active. A new user message is
addressed to the Maestro and must not attempt to acquire a second conversation lease.

### Durable steering queue

Add a durable ordered `WorkspaceTurnSteering` record (name may follow conventions)
owned by the runtime/conversation layer, with:

- workspace, conversation and active root `turn_id`;
- optional Investigation attribution;
- durable user-message identity and content;
- monotonically ordered sequence;
- idempotency key;
- requested delivery policy (`auto` initially);
- resolved delivery mode (`immediate`, `queued`, or promoted to a successor turn);
- lifecycle timestamps/status.

This is not research evidence and not an HITL checkpoint.

The steering endpoint persists the user message/queue item immediately. The existing
frontend whole-history save is transitional and must become idempotent with these
server-owned messages so reload cannot lose or duplicate steering text.

### Safe boundaries

The runtime consumes steering in order at boundaries where it will not split a
domain mutation or corrupt provider state, including:

- before a new model/harness decision;
- after a completed tool result;
- after a child report/trajectory boundary;
- after resolving a blocking HITL checkpoint;
- before terminal synthesis/finalization.

`immediate` means apply at the earliest interruptible boundary supported by the
adapter. `queued` means preserve order until the current non-interruptible provider
step reaches a safe boundary. If a message arrives after terminal finalization is no
longer safely interceptable, promote it to the next normal Maestro turn rather than
discarding it or returning 409.

The initial AGY adapter need not mutate a model response mid-token. Provider-native
steering may later implement an earlier safe boundary behind the same application
contract.

### SSE/activity

Public events may report `steering_received`, `steering_applied` and safe queue state
using application IDs. Do not emit raw provider steering payloads. The root final
assistant response remains a distinct message from live activity.

## 13. HITL versus steering

Keep the existing ADR-007 distinction:

- ordinary steering is non-blocking user direction;
- a Research Decision Request/HITL checkpoint is used only when the investigation
  cannot responsibly proceed without a material user decision.

If a steering message answers the currently active HITL question, route it through
the existing checkpoint acceptance path rather than creating two conflicting inputs.
Otherwise queue it normally.

## 14. Conversation deletion and retention

Deleting a conversation may delete its UI chat projection, Workspace turns/activity
and AGY storage as it does today. It must not delete:

- Investigations;
- candidate-population snapshots;
- semantic checkpoints;
- admitted Price Research/Benchmarking outcomes;
- Research Artifacts as reproducible projections;
- Candidate Dossier facts;
- Research Referential revisions;
- confirmed Workspace memory.

Before deleting an inactive conversation, the Investigation module identifies open
Investigations whose only resumable trajectory depends on that conversation. For each
one it persists a current semantic checkpoint (model-produced or deterministic
fallback), marks the old trajectory checkpoint-only/unavailable, and only then allows
provider storage cleanup.

Integrate this through an injected `ConversationRetentionPort` (exact protocol name
may follow conventions) called by the scoped conversation-deletion case after lease
validation and before deleting conversation-owned rows. The port implementation is
owned by Investigation; Workspace Core does not import its ORM models or cases.

The deletion transaction performs no model/network call. #152 uses the latest
existing semantic checkpoint when sufficient and otherwise writes a minimum
deterministic fallback from canonical Investigation/scope/admitted references and
safe application state. A richer cheap-model checkpoint may have been produced at an
earlier runtime boundary, or may be refreshed later, but deletion never waits for it.
The port revalidates Workspace/conversation scope in the same transaction so a failed
preflight aborts deletion rather than leaving the Investigation dependent on removed
storage.

Active conversations continue to reject deletion while their lease is held.

Cross-conversation queries use admitted findings/artifacts, candidate-population
snapshots and Investigation checkpoints first. They never inject an unlimited
transcript from another conversation.
If an old provider child remains directly resumable, the adapter may reuse it; if
not, the current Maestro conversation creates a successor trajectory from checkpoint
+ trusted state.

## 15. Failure, retry and cancellation

- A transient provider/tool failure does not fail the Investigation.
- Retry the same trajectory only when the adapter can do so without replaying a
  non-idempotent completed operation.
- Otherwise checkpoint what is known and start a linked successor.
- Capability admission operations require idempotency keys/source identities so a
  retry cannot duplicate Price Observations/findings.
- Cancelling/stopping the active turn stops that execution but leaves the
  Investigation `open` unless the user explicitly cancels the Investigation itself.
- An independent verifier failure does not invalidate another trajectory's admitted
  evidence; reconciliation reports the missing perspective.
- Provider storage loss is surfaced as a continuation limitation and triggers the
  checkpoint successor path, never silent restart “from zero”.

## 16. Evaluation and harness observability

Persist safe evaluation metadata on trajectory links or an equivalent application
projection:

- strategy/harness identifier and version;
- model identifier when safe/available;
- bounded target/scope count;
- major trajectory/tool transitions;
- steering count and delivery mode;
- start/end, completion/failure/cancellation;
- latency and provider-reported usage/cost when available;
- proposed-claim count and admitted-evidence yield.

This metadata is not case evidence and does not influence the Research Artifact as a
fact source. It exists so RAG, NotebookLM, AGY-native children and future long-research
harnesses can be compared empirically instead of promoted by assumption.

Any direct reuse from ReSum, DeerFlow, Hermes, Step-DeepResearch or another project
must preserve the upstream license/notices and record the adapted strategy's origin.
If behavior is materially changed, publish it under a distinct internal strategy
identifier rather than presenting the modified method as the upstream project. One
normalized Maestro result and the application's evidence contract remain mandatory
regardless of implementation origin.

## 17. Frontend interaction contract

### Workspace shell

The PNCP-like Candidate Browser remains the default Workspace surface. #94 adds
Investigation affordances around it rather than replacing it with an agent dashboard.

When discovery grows the directory, new deduplicated candidates appear in that same
browser. A reversible “recently added” lens/highlight may expose the delta. Historical
aggregate answers display their candidate-population snapshot/count; while an
expanded scope is pending, the UI must not label the old synthesis as current for the
larger directory.

The Workspace Investigation index uses progressive disclosure: safe generated title
or one-line summary, candidate/scope, origin conversation, last activity and a small
open-work signal. Provider identifiers, token accounting and full hypothesis trees
are not default-list content.

### During active work

- `ChatComposer` remains editable and sendable while `isRunning` is true;
- the adapter routes active-turn messages to the steering endpoint instead of opening
  a competing `/chat/stream` request;
- the user's message appears immediately with a small delivery state when useful;
- live activity continues below/alongside the conversation;
- the terminal assistant message appears when synthesis completes;
- reversible Maestro view commands may filter/highlight/scroll/open candidates.

The existing 409 overlap rule remains correct for a second **root turn**. It is no
longer the user-facing behavior for a steering message sent to the already-active
root turn.

### Child/trajectory inspection

The current child “Inspecionar” action opens a related read-only panel. Its source is
the application's safe activity/message/checkpoint projection, not raw AGY storage.
It shows at least:

- Investigation question and candidate/scope;
- role/purpose label;
- active/completed/failed/stopped execution state derived from turns;
- safe parent↔child messages/activity;
- latest checkpoint/continuation status when relevant;
- admitted findings/evidence links produced by that work;
- breadcrumb/back navigation to the Maestro and an agent/trajectory list for
  discoverability.

The main composer remains addressed to the Maestro even while this panel is open.

### Mobile

Use one principal surface at a time: Candidate Browser, Maestro conversation,
trajectory inspection, document/evidence or Research Artifact. Preserve a persistent
back/status route instead of compressing all desktop panes. Exact breakpoints,
animations and dock dimensions remain prototype decisions.

## 18. Public transport/API shape

Exact Pydantic names may follow current conventions. The implementation needs these
application capabilities:

- create/list/get an Investigation;
- capture/list immutable candidate-population snapshots and attribute an explicit
  discovery expansion to an Investigation;
- fetch a Research Artifact projection;
- fetch trajectory/inspection projection for an Investigation;
- submit ordered steering to an active root turn;
- hydrate pending/applied steering with conversation history/activity;
- explicitly cancel/finish an Investigation separately from stopping a turn.

Existing chat/stream and activity endpoints remain the execution transport. Do not
create a second “deep analysis stream”. Candidate-card Deep Analysis continues to
enter through the ordinary Maestro conversation path.

Every new endpoint uses `ExecutionContext`, Workspace authorization and public
application identifiers. Provider conversation/trajectory IDs remain internal.

## 19. Tests and eval scenarios

### Module/integration tests

- user chat, `@candidate` and candidate action create the same idempotent Investigation
  semantics;
- narrow document question can complete without a child;
- multi-document task may create a child and links child turns to the Investigation;
- a healthy trajectory is resumed when the adapter supports it;
- unavailable/deleted trajectory creates a checkpoint-seeded successor;
- two trajectories may examine the same candidate for an explicit independent-review
  reason and remain distinguishable;
- cross-candidate fan-out stays bounded and reconciles into one Maestro synthesis;
- a wide question considers bounded batch/tool coverage before candidate-deep fan-out
  and records the rationale for selectively deepened units;
- query/pagination growth deduplicates candidate identity, leaves the Referential
  Revision unchanged and captures a successor candidate-population snapshot only for
  the attributed Investigation;
- a duplicate-only discovery attempt does not create a false population version;
- a synthesis over the old population remains reproducible after Workspace growth,
  while the refreshed synthesis binds to the successor population;
- incremental planning assesses newly added candidates first and does not reread all
  old candidates without a freshness/question/revision reason;
- Investigation stays open across a stopped/failed turn;
- Referential successor produces a successor Investigation instead of mutating the
  old revision;
- capability switch does not convert Price Research evidence;
- child generic analysis cannot bypass capability evidence admission;
- synthetic conclusion cites all supporting admitted sources;
- conversation deletion preserves Investigation/checkpoint/ledger and removes only
  conversation-owned state;
- the injected conversation-retention port creates a deterministic fallback without
  network/model I/O and aborts deletion atomically when preservation fails;
- Research Artifact is reproducible from canonical state and contains explicit
  limitations/open questions;
- steering preserves order, survives reload and never opens a second lease;
- late steering is promoted to a successor normal turn rather than rejected/lost;
- blocking HITL and non-blocking steering remain distinct;
- cancellation does not implicitly cancel the Investigation;
- authorization prevents cross-Workspace Investigation/trajectory access.

### Runtime/contract tests

- packaged AGY public hooks still produce verified application trajectory identity;
- accepted `START_SUBAGENT` launch that is omitted from the provider step stream still
  materializes a child link/activity entry;
- provider-private payloads, hidden CoT, secrets and raw tool arguments/results never
  enter public inspection/checkpoints;
- model/tool retries cannot duplicate admitted evidence;
- provider storage loss follows the successor path;
- concurrency policy is enforced without allowing nested children.

### Product evals

Maintain scenario evals that measure both routing and answer quality:

1. one-document direct question — unnecessary child creation is a regression;
2. long multi-document candidate question — insufficient shallow reading is a
   regression;
3. same question across several candidates — serial full reanalysis of every
   candidate when bounded fan-out suffices is a regression;
4. same focused question across roughly 200 candidates — skipping cheap batch
   coverage, hiding unresolved cases or launching one child per candidate is a
   regression;
5. Workspace growth after a scoped answer — duplicate candidates, silently expanded
   historical coverage or unconditional reanalysis of old candidates is a regression;
6. follow-up one week later — losing prior progress/evidence is a regression;
7. independent verification — silently merging contradictory trajectories is a
   regression;
8. evidence claim — unsupported or misattributed source citation is a hard failure;
9. user steering — ignoring a correction until after an avoidable long branch is a
   regression;
10. conversation deletion/restart — restarting “from zero” without indicating lost
   provider continuity is a regression.

These compact eval cases are grounded by the canonical procurement acceptance
narratives in [`deep_analysis_investigation_e2e_scenarios.md`](deep_analysis_investigation_e2e_scenarios.md).
Implementation/eval work must preserve the user-visible outcomes in those narratives,
not merely satisfy the internal object lifecycle.

These evals decide whether a future NotebookLM/RAG/long-research adapter earns a
default role. Architecture alone does not grant preference.

### #151 consolidation evidence (2026-09-15)

The final consolidation keeps one execution transport and one synthesis owner. The
superseded `app/api/analysis_stream.py` router and frontend `/deep_analysis/*`
EventSource path are removed. Candidate and Workspace "Deep Analysis" actions now
queue an explicit adaptive Maestro intent and enter through the ordinary conversation
transport; HITL input and cancellation use the normal turn-control endpoints. The
fixed one-child assumption is removed from the runtime contract. #184/#187 later
removed the remaining pre-tool child budget so the Maestro may launch another focused,
wide or independent trajectory when the evidence justifies it. Nested children remain
disallowed.

The packaged AGY `0.1.8` provider boundary has one important limitation: an accepted
`START_SUBAGENT` launch can be visible to the public tool hook but omitted from the
ordinary provider step stream. The runtime therefore records every accepted public
launch and, for each launch that never receives a matching provider step, materializes
one application-attributed synthetic child trajectory. This preserves normalized,
verified parent/child attribution without promoting provider-private conversation or
trajectory IDs into canonical provenance. AGY still exposes no application-level
"send to child trajectory X" operation, so checkpoint-seeded successor behavior
remains the portable recovery path when direct provider continuity is unavailable.

The product-eval seam in `app/investigation/evaluation.py` is deterministic and
offline. A Maestro synthesis hard-fails when an established claim has no admitted
source, cites a non-admitted source, attributes a source to the wrong candidate, or
hides required supporting provenance. Pre-#100 Benchmarking artifacts hard-fail if
they attempt to expose canonical admitted evidence/Findings. Harness output remains a
single Maestro-owned normalized synthesis over application-owned artifact/scope/
revision identifiers. The existing ADR-006 strategy rule is unchanged: direct reuse
from ReSum, DeerFlow, Hermes, Step-DeepResearch or another upstream project must retain
licenses/notices and origin, and materially changed methods require a distinct strategy
identity.

Executable coverage now verifies the complete acceptance surface rather than relying
on prose: direct bounded reads and deep multi-document work; long-later continuation
and conversation deletion; ordered steering; independent verification and multiple
accepted child launches; roughly-200-candidate batch-before-selective-fan-out;
Workspace growth after a scoped answer; immutable historical population snapshots;
duplicate-only discovery; incremental assessment of new candidates; Referential
Revision separation; storage-loss successors; retry idempotency; cancellation;
capability separation; authorization; and hard evidence/provenance failures.

The consolidated backend matrix was executed from this worktree with the project venv
and four workers:

```text
backend/venv/Scripts/python.exe -m pytest -n 4 --dist=worksteal
  backend/tests/test_investigation_cases_147.py
  backend/tests/test_investigation_migration_147.py
  backend/tests/test_focused_investigation_148.py
  backend/tests/test_active_turn_steering_149.py
  backend/tests/test_active_turn_steering_migration_149.py
  backend/tests/test_investigation_projection_150.py
  backend/tests/test_investigation_projection_api_150.py
  backend/tests/test_investigation_product_evals_151.py
  backend/tests/test_conversation_retention_152.py
  backend/tests/test_wide_investigation_153.py
  backend/tests/test_workspace_trajectories.py
  backend/tests/test_railway_agy_runtime.py
  backend/tests/test_scoped_execution_121.py
  backend/tests/test_price_evidence.py
  backend/tests/test_price_evidence_api.py
  backend/tests/test_price_research_cases_120.py
  backend/tests/test_turn_control.py
  backend/tests/test_turn_activity.py
  backend/tests/test_turn_activity_checkpoints.py
  backend/tests/test_workspace_endpoints.py
  backend/tests/test_maestro_antigravity_sdk.py
```

Result: **271 passed, 5 skipped, 29 warnings in 102.54s** (276 collected). The five
skips are the suite's explicit optional/integration skips; no failure is hidden. A
fixture that recognized the previous fixed-one-child denial wording was updated to
the configurable child-budget wording and its runtime case was separately rechecked
green before the full rerun.

The remaining runtime cutover proof is exclusively #97 in authorized Railway DEV.
#151 itself performs no Railway mutation.

## 20. Migration sequence

Implement #94 through reviewable tracer bullets, each leaving the product coherent:

1. **#147:** add the Investigation module, persistence, candidate links, immutable
   candidate-population snapshots, semantic checkpoints and read/create/scope
   projections.
2. **#152:** integrate conversation-deletion retention and checkpoint-seeded
   continuation through the narrow injected retention port.
3. **#148:** connect Agent Runtime to adaptive direct read/child trajectory planning,
   Focus Packets, public trajectory linkage and capability-owned admission; remove
   forced one-child Deep Analysis behavior and generic child write shortcuts.
4. **#149:** implement durable ordered active-turn steering end-to-end and unlock the composer
   without weakening the one-root-turn lease invariant.
5. **#153:** add batch-before-fan-out coverage, bounded selective deepening and
   incremental Workspace-growth assessment bound to immutable population snapshots.
6. **#150:** complete read-only trajectory inspection, Research Artifact projection and
   responsive Workspace interaction states.
7. **#151:** completed in the review-ready consolidation worktree: the #94 eval/contract
   suite is consolidated, superseded Deep Analysis paths are removed, provider
   attribution gaps are normalized, and canonical handoff/docs are updated. #97 now
   owns the only remaining Railway DEV cutover proof.

Do not run #62 RAG, #63 NotebookLM or a new external research harness as a prerequisite
for this sequence. They are optional future adapters evaluated after the core contract
works.

## 21. Explicit non-goals

- no universal Research Engine;
- no second evidence/finding store owned by Investigation;
- no mandatory permanent agent per candidate;
- no raw child Chain-of-Thought persistence/display;
- no second concurrent root turn in the same conversation;
- no fake Benchmarking ledger or completion policy;
- no automatic promotion of child output into Experiential Memory;
- no hard dependency on NotebookLM, local RAG or a specific long-research harness;
- no replacement of the PNCP-like Candidate Browser as the Workspace home;
- no production/Railway infrastructure mutation as part of engineering planning.

## 22. Post-recovery readiness result

The user accepted the recovered parent and the post-recovery consistency audit is
complete. The two validated logic prototypes are preserved on the throwaway branch
`codex/issue-94-scenario-prototype` (`713c206`, `eb983a0`); this specification captures
their accepted decisions without merging the HTML shell into the implementation
branch.

Readiness conditions:

- the old issues that prescribe mandatory RAG/NotebookLM or one-child-per-candidate
  behavior are marked historical/superseded or downgraded;
- #94 links this engineering spec and its tracer-bullet tickets;
- the handoff names those tickets and #97 as the post-#94 end-to-end gate;
- tests/tickets preserve the existing runtime seams above rather than introducing a
  parallel orchestrator.

This synchronized spec/ticket/handoff update satisfies the readiness conditions only
when the seven-ticket trail (#147, #152, #148, #149, #153, #150, #151) is reflected in
the tracker and handoff. #147 is the first implementation issue.
