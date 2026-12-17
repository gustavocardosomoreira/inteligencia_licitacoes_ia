# Deep Analysis and Investigation Architecture

`date`: `2026-09-12`

`status`: `ACCEPTED HIGH-LEVEL SPEC`

`tracking`: [#94](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/94)

`engineering`: [`deep_analysis_investigation_engineering_spec.md`](deep_analysis_investigation_engineering_spec.md)

`product E2E`: [`deep_analysis_investigation_e2e_scenarios.md`](deep_analysis_investigation_e2e_scenarios.md)

This document defines the product and architectural behavior for candidate-focused
investigation, child-agent collaboration, continuity, evidence admission, and user
steering. It deliberately stops before database schemas, API payloads, prompts,
provider-specific events, model budgets, and exact visual composition.

**Authority rule:** this is the parent specification for issue #94. Engineering
specifications, tickets, prompts, and provider adapters must be read through this
document rather than used to reconstruct the product behavior from implementation
details. If a lower-level document conflicts with this one, stop and reconcile the
lower-level document before implementation.

The canonical end-to-end procurement scenarios that pressure-test this behavior are
recorded in [`deep_analysis_investigation_e2e_scenarios.md`](deep_analysis_investigation_e2e_scenarios.md).
They are acceptance narratives, not implementation examples.

## 1. Outcome and user mental model

The user works with one **Maestro** inside a Workspace. The Maestro may answer a
bounded question directly, inspect one document, continue an existing child-agent
trajectory, start a new trajectory, or widen the work across candidates. These are
implementation strategies behind one coherent research experience, not separate
products or modes the user must learn.

**Deep analysis** is the user-facing intent to investigate a candidate carefully.
It is not a fixed amount of computation and does not guarantee one child agent per
candidate. The Maestro selects the minimum sufficient strategy and may deepen or
widen it as evidence and open questions evolve.

The central architectural rule is:

> **The Investigation is question-centric; the depth may be candidate-centric.**

That rule preserves rich, resumable candidate work without turning every candidate
into a permanent agent or forcing cross-candidate questions through hundreds of
full deep-analysis sessions.

The product-quality invariant is stronger than any harness choice:

> **No conclusion without traceable evidence is presented as fact; uncertainty,
> contradiction, and incomplete coverage are never hidden.**

The familiar PNCP-like candidate browser remains the default surface when a
Workspace is opened or reopened. It remains useful independently of the agent:
the user can scan cards, expand items, open details and source documents, and
navigate the candidate set. Chat, live activity, child inspection, documents, and
research artifacts complement this surface rather than replacing it.

## 2. Canonical concepts and ownership

| Concept | Meaning and owner | It is not |
| --- | --- | --- |
| **Investigation** | Workspace-owned, capability-aware line of inquiry centered on a question or subproblem. Maestro/Agent Runtime advances it while the Workspace preserves its identity, continuity, trajectory references, and links to durable outcomes. | A universal Research Engine, an evidence store, or a transcript mirror. |
| **Agent trajectory** | One provider-managed execution and conversational continuity attempt used to advance an Investigation. The Maestro owns topology and may resume or replace it. | Case truth, a permanent agent identity, or necessarily one-per-candidate. |
| **Investigation checkpoint** | Compact continuation state: mission, progress, decisions, constraints, attempted paths, open questions, important sources, and next steps. | Evidence, a final answer, or private Chain-of-Thought. |
| **Research Ledger** | Capability-owned canonical evidence, findings, citations, decisions, freshness, and completion state. | Conversation history or a shared generic research lifecycle. |
| **Research artifact** | On-demand/reconstructible human- and LLM-readable synthesis of an Investigation and its admitted ledger state: question, scope, sources, conclusions, evidence, limitations, and open questions. | A mandatory pipeline stage, a second source of truth, or an unverified transcript dump. |
| **Candidate Dossier** | Read-only canonical focused projection of candidate facts, documents, research state, decisions, freshness, and relevant confirmed Workspace knowledge. | A separate aggregate or write store. |
| **Focus Packet** | Bounded context assembled from the Candidate Dossier, current question, pertinent Referential Revision, and relevant admitted knowledge for focused consumers, including child context when supplied by the runtime. Root-turn prompt assembly follows the [ADR-011 snapshot contract](../adr/ADR-011-directory-focus-packet-context-assembly.md). | All Workspace data or the child's complete lifetime history. |

An Investigation may concern one candidate, several candidates, one document, or a
cross-candidate question. Candidate focus is an important link, not the identity of
the work itself. This lets the same architecture support both “understand everything
relevant about candidate @37” and “ask the same warranty question of the six most
comparable candidates”.

“Live investigation state” is a view, not a requirement to serialize every thought.
While a child conversation remains healthy, that conversation is the richest working
state. Efficient continuation is assembled from the healthy trajectory when
available, the latest checkpoint when needed, admitted Findings/evidence, open
questions, and current trusted Workspace context. Hypotheses, dead ends, and fog may
exist in the trajectory/checkpoint without being promoted to case truth.

The Investigation may externalize a plan, question tree, hypothesis map, or coverage
map when complexity makes that useful. None is a mandatory form for simple work and
none becomes case truth merely because an agent used it to organize the search.
Deep, wide, multimodal-grounding, and synthesis patterns are internal execution
strategies that may coexist inside one Investigation; they are not user-selected
product modes.

## 3. Invocation and adaptive planning

An Investigation may start in either direction:

- the Maestro autonomously opens or continues one while pursuing the confirmed
  research objective; or
- the user asks in chat, references a candidate with `@`, or invokes a candidate
  action such as **Deep analysis** and supplies a question or prompt.

All paths become visible user instructions to the Maestro and share the same
auditable turn semantics. A card action is an ergonomic shortcut, not a hidden
second command system.

The Maestro plans adaptively:

1. Use focused retrieval or one bounded document read when that is sufficient.
2. Prefer a resumable candidate-focused child trajectory for long, multi-document,
   or multi-step work that would pollute the Maestro's context.
3. Widen through bounded fan-out, batches, or a compatible research strategy when
   a question is naturally cross-candidate.
4. Deepen only where uncertainty, contradiction, missing evidence, or user intent
   justifies the additional work.

The available execution continuum is deliberately broader than “direct answer vs
subagent”:

```text
focused question
    -> tool/document query
    -> focused child
    -> long/resumable focused child
    -> wide scan in batches
    -> bounded parallel children when decomposition pays off
    -> synthesis + verification
```

Wide work does **not** imply one child per candidate. A narrow question across a
large candidate set may be answered by batched/tool operations in one trajectory,
followed by selective deepening only for missing, ambiguous, or contradictory cases.
Fan-out is adaptive and bounded; use it when independent subproblems, parallel
latency, specialization, or context isolation justify the coordination cost.

The user never has to choose a harness, agent topology, token budget, or processing
tier. The interface may explain the strategy in plain language, such as “checking a
document” or “comparing six candidates”, without exposing provider internals.

A representative wide question illustrates the intended topology. If the user asks
whether a service is commonly classified as a common service or an engineering
service across roughly 200 candidates, the Maestro should first seek bounded evidence
across the set. Clear cases can be handled in batches; only missing, ambiguous, or
contradictory cases justify selective candidate-deep trajectories. Launching 200
full child investigations is not the default interpretation of “wide”.

### Workspace growth and candidate-population snapshots

A Workspace accumulates a deduplicated union of candidates discovered by its initial
search, later queries, pagination/limit expansion, catalog-assisted discovery, or
other authorized acquisition paths. A query is discovery provenance, not the
Workspace's identity, and the current operational default of 200 candidates is not a
semantic ceiling.

Candidate growth does not by itself create a Research Referential Revision. Adding a
synonym or loading another result page normally preserves the confirmed need. Asking
a different analytical question may create another Investigation under the same
revision. Only a material change to the confirmed need follows the explicit
Referential-successor lifecycle.

Cross-candidate synthesis is bound to a **candidate-population snapshot**: the exact
candidate scope that was available or deliberately selected, together with the
coverage actually achieved. When the Workspace later grows, the earlier synthesis
remains reproducible for its original population but no longer silently represents
the expanded directory. A refreshed synthesis uses a new population snapshot and
preserves the earlier one rather than rewriting it.

Growth is applied to an Investigation deliberately, not broadcast to every historical
line of inquiry. If the user or Maestro expanded discovery to answer an active
Workspace-wide Investigation, the new candidates enter that Investigation as pending
scope. If the Workspace grew for another purpose, an older Investigation keeps its
prior population until the Maestro or user explicitly expands or links new work.

After expansion, the normal path is incremental: deduplicate by canonical candidate
identity, retain all earlier work, assess new candidates first, and revisit an old
candidate only when changed evidence, freshness, a new question, or a Referential
Revision justifies it. Coverage cannot be reduced to one misleading percentage. At a
minimum, the product distinguishes source acquisition, decisive support for the
question, and — when the owning capability defines it — coverage of the population
considered genuinely comparable.

If the user directly requests or invokes expansion, that instruction is already the
authorization to ingest deduplicated results. If the Maestro proposes a material
expansion autonomously, the existing Research Decision Request occurs before the
write; the ingestion operation does not ask again afterward.

## 4. Child-agent collaboration and continuity

The Maestro is always the root orchestrator and the user's primary interlocutor.
A child may report progress, contradictions, missing information, hypotheses, and
requests for another perspective back to the Maestro. Initially, only the Maestro
creates children; a child may recommend another trajectory but does not recursively
create one.

When a child needs user authority or information, it reports that need to the
Maestro. The Maestro remains the single interlocutor and decides whether to answer
from existing state, use another tool/trajectory, or ask the user.

Children normally collaborate through the Maestro and admitted shared state. One
trajectory consumes another's Findings/evidence rather than forming an uncontrolled
peer-to-peer conversation mesh. If exploratory context from another trajectory is
material, the Maestro deliberately transfers or requests it and preserves
attribution. This is an initial coordination policy, not a denial that the underlying
harness may technically support peer messaging.

Resuming the same child conversation is preferred while its context remains valid
and useful. The original history is richer than a summary and should not be discarded
merely because another turn begins. A new trajectory is nevertheless legitimate when:

- an independent review or different expertise is useful;
- the existing context is polluted, overlong, unavailable, or based on stale inputs;
- the work has split into materially different questions; or
- parallelism provides a clear benefit within policy and cost limits.

Two trajectories may therefore examine the same candidate. They remain attributable
to the same or related Investigations, and the Maestro reconciles their outputs; the
application does not silently choose one conclusion or merge incompatible claims.

At context pressure, explicit user request, extended inactivity, or a handoff
boundary, the system may compact a trajectory into an Investigation checkpoint.
If the original trajectory cannot be resumed, a successor receives the checkpoint
plus current trusted Workspace state and relevant evidence. Cross-conversation reuse
relies on admitted findings, artifacts, and checkpoints rather than injecting an
unbounded old transcript. Exact transcript retention and compaction thresholds are
engineering-policy decisions still to be made.

The Workspace owns the durable Investigation index. A conversation may expose the
active/idle trajectories that belong to that conversation, but opening an old
Investigation first opens its Investigation view; it does not silently wake an old
provider agent. Continuing the work is an explicit Maestro decision to resume,
fork at the harness level, or create a linked successor. A provider “fork” is a
context-transport strategy, not a domain concept unless future evals justify
promoting it.

The index uses progressive disclosure. Its compact view may show a cheap-model title
or one-line summary, candidate/scope, origin conversation, last activity, and a small
signal of open hypotheses or pending work. Provider IDs, token accounting, internal
agent classes, and full hypothesis trees stay out of the default view. Exact fields
and visual density remain prototype decisions.

## 5. Knowledge, evidence, and completion

Conversation and child output are operational work state, not case truth. A child
may propose a claim and may invoke a **restricted, audited capability operation** to
register it when that operation can enforce the required source/provenance/admission
invariants. This does not require a ritual second approval by the Maestro. The child
never receives generic database authority and still cannot directly revise the
Research Referential, change candidate disposition, promote memory, or bypass the
owning capability's rules. The application, not the model hierarchy, is the final
admission authority.

The evidence path is:

```text
question / concern
        -> Investigation and one or more trajectories
        -> proposed claims and source locators
        -> deterministic/source-aware verification
        -> capability-specific admission and Maestro synthesis
        -> Research Ledger findings / decisions
        -> Research artifact and final user response
```

Every admitted material claim must remain traceable to its source evidence and the
active Research Referential revision. A synthetic claim may aggregate many sources,
for example “four of six comparable references required a contractual guarantee”.
Its citation markers must identify which four sources support the proposition and,
when extraction permits, navigate to a verified file, page, fragment, or OCR/text
locator. The UI may use NotebookLM-like markers and hover previews, but must preserve
the application's own identity, provenance, and verification semantics.

The verified textual fragment/source-evidence identity is the primary citation
anchor. Page number, OCR block, coordinates, archive member, thumbnail, or text offset
are navigation aids retained when the extraction path can prove them; the model must
not invent those locators. A source may support only part of a synthetic sentence,
so support relationships remain granular rather than attaching a decorative citation
to the whole answer.

A Research Finding is created when an assertion crosses the boundary from “useful
for thinking” to something the system intends to rely on: comparison, a material
answer, a decision, a report, or future reuse. A conversational answer need not
become a Finding merely because it was useful in the moment.

Finding provenance has two complementary directions:

- **evidentiary provenance** — candidate/source/document/verified fragment (plus
  page/block/OCR locator when available), which answers why the assertion is
  supported; and
- **investigative provenance** — Investigation and, when useful, trajectory,
  checkpoint/successor lineage, which answers in what work/context the assertion
  became a Finding and lets the user inspect the originating read-only history.

Findings may be candidate-scoped, cross-candidate, or Workspace/capability-scoped.
When later evidence or user objection changes the interpretation, preserve the old
Finding and mark/link it as contested or superseded rather than rewriting history.
Archiving an Investigation does not delete Findings already admitted to the owning
Research Ledger.

Unsupported but useful ideas remain visible as hypotheses, open questions, or fog
inside the Investigation. They do not need to be discarded, but they cannot masquerade
as admitted evidence. Raw hidden reasoning is neither stored nor displayed.

Provisional hypotheses do not automatically leak into unrelated Maestro
conversations. Other conversations receive canonical admitted state by default; if
they explicitly resume the Investigation, they may receive its relevant checkpoint
and available trajectory history.

An Investigation can remain open or partially answered. A child finishing a turn is
not completion. Completion requires the relevant verified research state, citations,
limitations, Referential Revision, and outcome to be durably recorded according to
the active capability's rules.

Stopping/cancelling a concrete execution does not by itself cancel the Investigation
or erase useful admitted work. Investigation lifecycle stays intentionally small;
rich progress belongs to trajectory/checkpoint/activity projections rather than a
large formal state machine. Short UI titles/status summaries may be derived by a
cheap model without becoming domain truth.

Answering the initial question does not force irreversible closure when useful open
questions remain. The Investigation may stay available, become inactive/dormant in
the UI, or be explicitly archived. Historical Investigation count may grow with the
Workspace; only active execution concurrency is bounded by operational policy.

## 6. Capability and harness boundaries

Investigations coordinate work without defining a universal evidence model.
Pesquisa de Preços continues to own Price Observations, comparability, statistical
eligibility, and frozen report samples. Benchmarking will own its future
multidimensional findings and coverage semantics. Changing the active capability
does not convert evidence from one ledger into the other.

Shared Workspace state may inform either capability: the Research Referential,
candidate and document facts, user decisions, admitted cross-candidate findings,
and confirmed memory. A question typical of Benchmarking may arise during Pesquisa
de Preços; the Maestro routes it to the appropriate capability rather than weakening
the current capability's evidence contract. One Investigation may coordinate
subquestions routed to different capabilities, but each admitted outcome retains its
own capability and ledger semantics.

AGY remains the initial root harness behind `AgentProtocol`. A future long-research
harness may be introduced only in one of two compatible forms:

- as a replacement implementation behind the same platform boundary; or
- as a subordinate execution strategy invoked by the Maestro and normalized before
  integration.

The product must never expose competing giant answers from independent harnesses.
The Maestro produces one coherent response, and no adapter may weaken provenance,
evidence verification, Workspace scope, or capability ownership.

The accepted research precedents are concrete and intentionally asymmetric:

| Reference | Concept reuse | Direct code reuse | Current role for #94 |
| --- | --- | --- | --- |
| **ReSum** | Very high | Low-medium | Primary precedent for semantic checkpoint/compaction; do not treat its stack-specific implementation as a tiny plug-in. |
| **DeerFlow 2.0** | Very high | Medium | Strong precedent for adaptive fan-out, isolated contexts, batching and selective deepening; embedding the whole harness now would risk a competing orchestrator. |
| **Hermes Agent** | High | Medium | Strong precedent for compression/delegation structures and behavioral tests. |
| **Step-DeepResearch** | High | Low | Strong precedent for single-trajectory research, reflection/verification and batched wide work without mandatory multi-agent fan-out. |

AGY therefore remains the only initial production orchestrator. The other projects
inform mechanisms and future adapters; they do not become production dependencies
until evals show a net gain behind the same application contract. See
[`2026-09-12-long-research-harness-architecture-comparison.md`](../research/2026-09-12-long-research-harness-architecture-comparison.md)
and [`deep_research_procurement_benchmarking.md`](../research/deep_research_procurement_benchmarking.md)
for the underlying comparison.

Reuse must preserve methodological identity. If code is copied/adapted, retain the
applicable upstream license/copyright/notices and record what was reused. If only a
method or design idea is borrowed, cite the project/paper in the architecture/research
record. If adaptation materially changes the original methodology, give the strategy
its own identity and evaluate it as such instead of continuing to label the result as
the upstream harness. In the user's shorthand: do not mutate an apple into an orange
and keep calling it the apple.

Replaceability must be empirically testable. Each Investigation retains safe,
provider-neutral execution metadata sufficient to compare strategies: selected
strategy and version, bounded scope, major trajectory/tool transitions, user steering,
completion/failure, latency and cost where available, and evidence-admission yield.
This evaluation trace is neither research evidence nor private reasoning. Exact
metrics and evaluation suites are deferred, but a harness cannot be integrated as an
opaque path that prevents quality comparison.

## 7. Interaction architecture

### 7.1 Workspace-first adaptive shell

- The Workspace Candidate Browser is the default/home surface.
- The Maestro conversation is the single logical dialogue and control thread, but
  need not always occupy the largest visual region.
- Candidate details, documents, maps, evidence, reports, or research artifacts may
  become the focal content while chat remains docked, collapsible, or expandable.
- On mobile, show one principal surface at a time with persistent status and a clear
  route back, instead of compressing multiple desktop columns.

The exact desktop proportions, breakpoints, transitions, labels, and default dock
position require a prototype; the ownership and navigation rules above do not.

### 7.2 Active-turn collaboration

The interface keeps three things distinct:

1. **Messages** that direct the Maestro.
2. **Live activity** that safely summarizes progress, tools, child attribution,
   evidence counts, requests, and errors.
3. **Final response** emitted as its own message when the turn reaches a terminal
   state.

The composer remains available while work is active. User messages are always
addressed to the Maestro and can be applied immediately or queued for the next safe
boundary. The exact default and control labels remain a prototype decision, but the
system may not globally block steering while a long investigation runs.

Opening a child shows a related, read-only activity/conversation panel with clear
parent navigation, candidate/question identity, real status, and an agent list or
equivalent discoverability mechanism. The main composer still talks to the Maestro,
which may relay the instruction, replan, or start another trajectory.

Discoverability has two levels: conversation UI may list that conversation's
trajectories/agents, while the Workspace provides the durable Investigation index.
This keeps provider agents session-local without making durable research disappear
when the originating conversation is gone.

Live activity exposes useful summaries, not raw provider payloads or hidden
Chain-of-Thought. Status and provenance may not rely on color alone, and keyboard,
focus, screen-reader, reduced-motion, and touch-target behavior must survive the
adaptive layout.

### 7.3 Maestro control of the candidate browser

The Maestro may visibly and reversibly filter the candidate browser, highlight a
candidate, scroll it into view, or open a related projection. These are presentation
commands. They never exclude a candidate, establish evidence eligibility, alter
canonical ordering, delete data, or silently change a user decision.

## 8. High-level invariants

- One Maestro owns user dialogue, planning, child topology, and final synthesis.
- Deep analysis is adaptive intent, not a fixed processing tier.
- Investigation continuity and admitted knowledge survive individual model turns.
- Agent conversations and checkpoints aid continuation but never become evidence by
  themselves.
- Capability ledgers remain the only owners of capability-specific findings.
- Every material claim shown as established remains auditable to source evidence.
- The familiar PNCP-like candidate browser remains the Workspace entry point.
- Users can steer long-running work without losing completed useful work.
- Child activity is inspectable without exposing private reasoning.
- External harnesses speak one normalized application language and cannot bypass
  evidence or ownership rules.
- Investigation strategies remain observably comparable without making evaluation
  metadata part of case truth.

## 9. Deferred engineering decisions

This high-level specification intentionally does not own the implementation details
below. The medium-level decisions that are now settled are recorded in
[`deep_analysis_investigation_engineering_spec.md`](deep_analysis_investigation_engineering_spec.md);
the remaining items stay deliberately empirical or prototype-driven:

- the first Benchmarking ledger schema and coverage/completion policy;
- exact citation-locator fallback order for native text, OCR, page images, and archive
  members;
- desktop/mobile wireframes, labels, dimensions, animations, and notification rules;
- whether and when a specialized external research harness outperforms the initial
  AGY strategy, including the exact metrics and eval datasets used to decide.

## 10. Compatibility map

| Existing decision | Compatibility condition |
| --- | --- |
| ADR-001 AgentProtocol boundary | Provider and harness details remain behind the normalized platform contract. |
| ADR-005/008 document intelligence | Bounded retrieval and deterministic evidence verification remain mandatory; routing depth is adaptive rather than a user-visible fixed mode. |
| ADR-007 HITL | Ordinary steering remains non-blocking; only material Research Decision Requests block progress. |
| ADR-009 AGY orchestration | AGY Maestro remains the initial orchestration owner; RouterLLM remains inference rather than a second orchestrator. |
| ADR-010 Research Referential | Investigations and findings are scoped to immutable confirmed revisions. |
| ADR-011 Candidate Dossier and Focus Packet | Focused contexts are projections from one canonical dossier, not parallel hydration paths. |
| ADR-014 modular backend | Investigation coordinates work but does not become a generic Research Engine or own capability evidence. |
| ADR-015 memory lifecycle | Findings, Learning Proposals, and confirmed Experiential Memory remain distinct. |
| ADR-016 interaction architecture | Workspace-first navigation, adaptive chat, safe activity, and steering define the UX shell. |
