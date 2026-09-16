# Issue #94: conversational continuity vs canonical Research Findings

Date: 2026-09-11

Scope: behavioral research note for issue #94. This note reconciles the repository's current architecture with the user-provided Codex context-compaction prompt. It does not change any ADR, specification, or implementation contract.

## Executive finding

The subagent's conversational context and canonical Research Findings solve different problems and both matter.

The conversation/session is **operational memory for continuity**: it preserves enough of the trajectory for the same agent to resume coherently, including the current objective, decisions already made, constraints, unresolved work, and references needed to continue. The canonical Research Ledger is **durable case knowledge**: it stores evidence-linked conclusions, citations, provenance, revision scope, and outcome independently of whether the originating conversation survives or is compacted.

The bridge between them should be selective. Context that explains *why a question arose*, *what has already been tried*, *which hypotheses remain open*, or *what the next step is* can be essential to resuming good reasoning, but it should not automatically become a Research Finding. Conversely, a finding that must survive conversation deletion or compaction cannot depend only on chat history.

## Findings

### 1. Conversation history is legitimate future model context, but it is not the case record

The canonical `agentConversation` is explicitly a compactable AGY session whose step/message history supplies future model context. It is kept distinct from turn activity, which is an audit/UI projection and is never replayed into model context (`CONTEXT.md:150-153`). The product notebook independently states that conversation is interface and interaction history, not owner of the case; deleting a conversation must not delete candidates, referential, evidence, decisions, reports, findings, or confirmed memory (`docs/roadmap/procurement_product_notebook.md:30`).

For #94, this supports preserving resumable subagent conversational state because continuity has real value, while also requiring that durable research state remain independent of that conversation.

### 2. Codex-style compaction is a good model for what conversational continuity should retain

The user-provided Codex compaction prompt asks a model to checkpoint four things: current progress and key decisions; important context, constraints, and user preferences; remaining work and next steps; and critical data, examples, or references needed to continue. Its goal is seamless continuation by another LLM, not creation of a domain evidence ledger.

That is the useful lesson for #94: compaction should preserve a **semantic handoff of the reasoning trajectory** rather than replaying the full transcript. It should be allowed to retain open questions, attempted paths, local assumptions, and task state that help the child resume intelligently even when those items are not canonical findings.

This also matches the repository's broader context policy: bounded projections and child trajectories are preferred over eager raw-document replay (`docs/adr/ADR-011-directory-focus-packet-context-assembly.md:7,11,15`).

### 3. A Research Finding has a higher evidentiary bar than conversational context

The repository defines the Research Ledger as the durable body of evidence, findings, decisions, citations, freshness, and progress for a capability; conversation history is explicitly excluded (`CONTEXT.md:278-280`). A Research Finding is an evidence-linked conclusion for one or more candidates, scoped to its capability and Research Referential revision; ungrounded model opinion is excluded (`CONTEXT.md:282-284`).

ADR-015 reinforces the same boundary: useful facts and conclusions are durably captured with evidence, capability, and Referential Revision, while provisional or contradictory model conclusions must not be promoted automatically into trusted memory (`docs/adr/ADR-015-workspace-knowledge-capture-and-memory-promotion.md:9,19-22`).

Therefore a compacted subagent context may safely contain hypotheses, discarded approaches, reminders, and unresolved questions that would be inappropriate as Research Findings.

### 4. Context can be part of the provenance of a finding without making the whole conversation canonical

The product notebook already anticipates ad hoc investigations that record the question, the **context that originated it**, consulted sources, answer/conclusion, confidence, candidate/item/document linkage, and effect on research state (`docs/roadmap/procurement_product_notebook.md:37-40`).

This resolves an important false dichotomy. The application does not have to choose between “save only `candidate X does Y`” and “treat the entire subagent conversation as canonical research.” A finding can preserve the decision-useful origin context that makes the conclusion intelligible and auditable, while the richer conversational trajectory remains operational session memory.

### 5. Completion requires promotion from conversation into durable structured research state

The canonical architecture states that an analysis is complete only when structured findings, citations, Referential Revision, source hashes, and outcome are durably persisted; a final text message alone is insufficient (`docs/architecture/maestro_workspace_intelligence.md:220-222`). It also requires conversation deletion never to delete workspace research state (`docs/architecture/maestro_workspace_intelligence.md:224-235`).

For #94, a child may converse, compact, resume, reconsider, and continue across multiple tasks, but any conclusion that must count as completed research has to cross this persistence boundary. The child session is not the sole source of truth for finished research.

### 6. The parent should receive compact findings; raw documents and hidden reasoning should stay outside durable domain intelligence

ADR-006 says deep-analysis children return structured findings and limitations to the parent while domain tools own durable price facts and comparability assessments (`docs/adr/ADR-006-subagent-architecture.md:13-16`). The canonical architecture likewise says heavy document reading occurs in focused tools or child trajectories and the Maestro receives compact structured findings and citations (`docs/architecture/maestro_workspace_intelligence.md:41-56`). It further says grounded reusable findings are retained, while speculative prose, repeated logs, raw tool payloads, and hidden reasoning are not domain intelligence (`docs/architecture/maestro_workspace_intelligence.md:181`).

The research skill encodes the same reliability habit for repository research: investigate primary sources, write findings to one artifact, and cite each claim (`.agents/skills/research/SKILL.md:6-12`). Applied behaviorally to #94, the useful durable product of a deep analysis is a cited, inspectable finding set, not a dump of the child's internal transcript.

### 7. Issue #94 must reconcile a real lifecycle mismatch in the current ADR set

At the time of this research, ADR-006 said the configured deep-analysis child was started for a selected candidate and settled with the parent turn. That conflicted with the newly desired behavior discussed for #94: prefer resuming the same child across turns when useful, while allowing the Maestro to create another child for a fresh perspective or polluted context. **Resolution (2026-09-12):** ADR-006 now defines a durable Investigation with resumable or replaceable trajectories and no mandatory one-agent-per-candidate topology.

This dated research note did not itself amend ADR-006. The mismatch was subsequently
resolved by the 2026-09-12 ADR/spec update referenced above. The valuable invariant
preserved by that resolution is the separation between the child's conversational
lifecycle and the capability-owned durable findings.

## Behavioral model recommended for #94

1. A deep-analysis child has resumable conversational continuity. Its context may be compacted into a semantic checkpoint containing mission, progress, decisions, constraints, unresolved work, useful references, and enough prior trajectory to avoid a "braindead" restart.
2. The child may keep hypotheses, exploratory reasoning state, attempted paths, and questions in that conversation even when they do not qualify as domain findings.
3. When the child reaches a conclusion useful to the case, it emits a structured, evidence-linked Research Finding (or the appropriate capability-specific evidence object). The finding preserves enough origin context to explain what question it answers and why it matters.
4. Findings survive child compaction, child replacement, parent-conversation deletion, and capability-appropriate later reuse. Conversational checkpoints do not acquire that authority merely because they are durable.
5. A new child can be briefed from trusted workspace state plus a Maestro-generated compact handoff from prior analysis. It need not inherit another child's full transcript to avoid starting from zero.
6. Candidate Dossier / Focus Packet may project supported findings and confirmed memory as needed, but they remain projections rather than owners of those records (`docs/adr/ADR-015-workspace-knowledge-capture-and-memory-promotion.md:26-28`; `docs/adr/ADR-011-directory-focus-packet-context-assembly.md:9-15`).

## Practical test for deciding what belongs where

Ask two separate questions:

- **Would losing this make the same child materially worse at continuing the task?** If yes, it belongs in conversational/session continuity or its compacted handoff.
- **Would losing this make the case's evidence, conclusions, auditability, or later research incorrect after the conversation is gone?** If yes, it belongs in capability-owned durable research state, with the required provenance.

Some information legitimately answers both questions. In that case the conversation may contain the richer working context while the Research Finding stores the grounded conclusion plus the minimum origin context needed to interpret and audit it.

## Primary sources used

- `.agents/skills/research/SKILL.md:6-12`
- `CONTEXT.md:150-153`, `278-292`
- `docs/roadmap/procurement_product_notebook.md:30`, `34-40`
- `docs/adr/ADR-006-subagent-architecture.md:11-26`
- `docs/adr/ADR-011-directory-focus-packet-context-assembly.md:7-15`
- `docs/adr/ADR-015-workspace-knowledge-capture-and-memory-promotion.md:9-28`
- `docs/architecture/maestro_workspace_intelligence.md:7-29`, `41-56`, `181`, `216-236`
- User-provided Codex context-compaction prompt in the issue #94 design conversation, 2026-09-11 (used as behavioral precedent, not as normative repository authority).
- `prompt agy.txt` (user-supplied raw AGY prompt capture, preserved in the repository on 2026-09-12).
- `docs/research/2026-09-12-agent-harness-prompt-references.md` (versioned prompt/reference index and accepted Q20-Q22 behavioral consequences).
