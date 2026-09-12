# ADR-006: Adaptive child trajectories for candidate investigation

`status`: `ACCEPTED`

`updated`: `2026-09-12`

## Context

Complex procurements often bundle long Editais, Terms of Reference, contracts,
archives, and supporting documents. Comprehensive analysis can exceed the useful
context of the main Maestro, but many candidate questions need only a bounded lookup.
The product must preserve continuity for genuinely long investigations without
forcing every question through one expensive fixed path.

The earlier version of this ADR assumed one static `deep-document-analysis` child
per selected candidate, settled with the parent turn. Product discovery for #94
showed that those assumptions were too rigid: questions can be candidate-focused or
cross-candidate, a useful child may need to be resumed later, and independent or
specialized trajectories may occasionally examine the same candidate.

## Decision

1. **One root orchestrator**
   - The AGY Maestro owns the user dialogue, investigation planning, child topology,
     steering, and final synthesis.
   - A child may request another perspective, but initially cannot create nested
     children directly.

2. **Adaptive deep-analysis intent**
   - “Deep analysis” is a user-facing intent to investigate a candidate, not a fixed
     execution tier or a promise to create exactly one child.
   - The Maestro selects bounded document retrieval, a resumed trajectory, a new
     candidate-focused trajectory, or controlled cross-candidate fan-out according
     to the question, uncertainty, context risk, and policy limits.
   - The Investigation is question-centric while depth may be candidate-centric.
     Cross-candidate breadth may use batched/tool work inside one trajectory; fan-out
     is bounded and used only when independence, parallelism, specialization, or
     context isolation justifies it.

3. **Durable Investigation, replaceable trajectories**
   - The durable line of work is an Investigation centered on a question or
     subproblem and linked to the relevant Workspace, capability, Referential
     Revision, candidates, and outcomes.
   - One or more provider-managed agent trajectories may advance it. Resuming the
     same trajectory is preferred while useful; a successor or independent trajectory
     is allowed when context, staleness, specialization, or verification justifies it.
   - A compact Investigation checkpoint preserves mission, progress, constraints,
     attempted paths, open questions, sources, and next steps when full conversational
     context cannot be retained.

4. **Application-owned truth**
   - Child conversations, checkpoints, and final text do not own case truth.
   - Children use bounded document/evidence tools and propose source-located claims.
     A child may invoke a restricted audited capability operation that performs
     deterministic/source-aware admission; it does not need a ceremonial parent
     approval, but it cannot bypass the owning capability or obtain generic write
     authority.
   - The Candidate Dossier and Focus Packet provide consistent focused context; they
     are not child-owned stores.

5. **One normalized activity and control contract**
   - Parent and child progress use the same safe platform activity contract with
     stable public attribution.
   - User steering remains addressed to the Maestro and may be applied immediately or
     queued at a safe boundary.
   - Provider-private payloads, secrets, and hidden Chain-of-Thought are never exposed.

6. **Harness independence**
   - NotebookLM and future research harnesses are optional execution strategies, not
     competing orchestration or evidence lifecycles.
   - A future harness either replaces the implementation behind `AgentProtocol` or
     runs beneath the Maestro and returns normalized, verifiable outputs.
   - Strategy choice remains empirically comparable through safe provider-neutral
     execution metadata; evaluation telemetry is not research evidence or private
     reasoning.
   - ReSum, DeerFlow, Hermes and Step-DeepResearch are behavioral/code precedents,
     not additional production orchestrators. Direct reuse must preserve upstream
     notices/licenses; materially changed methods receive their own strategy identity
     rather than borrowing an upstream name.

The complete behavior and ownership model is defined in
[`deep_analysis_investigation.md`](../architecture/deep_analysis_investigation.md).

## Considered alternatives

- **One permanent child per candidate.** Rejected as a mandatory topology because
  cross-candidate questions, fresh reviews, and context replacement require more
  flexibility. Candidate-focused resumption remains the preferred common path.
- **Settle every child with its parent turn.** Rejected because it discards useful
  investigative continuity and makes repeated long-document analysis wasteful.
- **Let child output mutate canonical state directly.** Rejected because agent text
  is not verified evidence and cannot bypass capability ownership.
- **Expose raw reasoning for transparency.** Rejected; safe progress, sources,
  hypotheses, decisions, and outcomes provide inspectability without private
  Chain-of-Thought.

## Consequences

- The user experiences one coherent Maestro even when execution uses several
  strategies or trajectories.
- Candidate-focused child continuity is available without making an “eternal agent”
  the owner of a candidate.
- Investigation coordination must remain separate from Price Research and future
  Benchmarking evidence semantics.
- Persistence, IDs, provider conversation mapping, compaction thresholds, exact
  prompts, and parallelism limits remain engineering decisions for #94.
- The engineering design must preserve an evaluation seam so a new strategy is
  adopted by measured quality rather than by changing the product contract.
