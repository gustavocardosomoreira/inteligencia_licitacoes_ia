# Deep Analysis / Investigation — product E2E scenarios

`date`: `2026-09-12`

`status`: `CANONICAL PRODUCT ACCEPTANCE NARRATIVES`

`tracking`: [#94](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/94), [#151](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/151)

`high-level`: [`deep_analysis_investigation.md`](deep_analysis_investigation.md)

`engineering`: [`deep_analysis_investigation_engineering_spec.md`](deep_analysis_investigation_engineering_spec.md)

These scenarios are the product-level pressure test for the #94 implementation. They
exist to prevent a technically correct agent runtime from forgetting the procurement
job the application is meant to solve.

The user's mental model is always procurement work inside a familiar PNCP-like
Workspace. `Investigation`, trajectories, checkpoints, harnesses and steering are
infrastructure. The user should not need to reason about agent topology to obtain a
useful, auditable answer.

Every scenario follows the same product trace:

```text
human action in the Workspace
        -> Maestro interprets the procurement need
        -> minimum sufficient investigation strategy
        -> source-aware work / child trajectories where useful
        -> capability-owned evidence admission where available
        -> one coherent useful outcome for the procurement process
        -> durable continuity for what remains worth resuming
```

## Scenario 1 — narrow candidate question without unnecessary deep analysis

### User need

While browsing a candidate, the user asks something bounded such as:

> “Este edital exige garantia de 36 meses. Isso está realmente no documento e em
> qual trecho?”

### Visible product behavior

1. The Workspace remains on the PNCP-like candidate browser or candidate detail.
2. The user asks through normal chat, `@candidate`, or a candidate action.
3. The Maestro uses already admitted/cached state or one bounded document read when
   that is sufficient.
4. The answer cites the verified source locator and can navigate the user back to the
   document/fragment.
5. No child is created merely because the UI action was named “Deep analysis”.

### Internal/product contract

- A simple question does not require a permanent child identity.
- If no durable capability finding is needed, a source-aware conversational answer
  is valid; transient answers do not need to be promoted into case truth.
- If the question later expands materially, the Maestro may open/continue an
  Investigation and deepen the strategy without making the user restart.

### Regression signals

- launching a child or reading every candidate document for a one-document fact;
- returning an uncited factual answer when a source locator is available;
- replacing the candidate browser with an agent-centric screen for this task.

## Scenario 2 — deep single-candidate investigation

### User need

The user asks:

> “Analise profundamente o candidato @37. Quero saber os principais riscos,
> especificações potencialmente restritivas e práticas relevantes nos documentos.”

This is intentionally broader than one document and may require several reads,
cross-document reconciliation and follow-up questions.

### Visible product behavior

1. The Maestro opens an Investigation linked to the candidate and current Research
   Referential Revision.
2. Because the work is long/multi-document, the Maestro may create or resume a
   focused child trajectory to protect its own context.
3. The user sees safe live activity such as documents inspected, relevant branches,
   contradictions, evidence counts and child attribution. Hidden Chain-of-Thought is
   never exposed.
4. The user can keep navigating the candidate browser and can inspect the child in a
   read-only panel without changing who the main interlocutor is.
5. The Maestro returns one synthesis: what was investigated, conclusions supported
   by evidence, limitations, open questions and source markers.

### Evidence and continuity

- Child output is proposal/work state, never truth by itself.
- Durable evidence enters only through the owning capability's admission rules.
- The Research Artifact is a readable projection over the Investigation and admitted
  state, not a second evidence store.
- If work remains open, a semantic checkpoint preserves mission, progress, attempted
  paths, open hypotheses, important sources and next steps.

### Regression signals

- treating the child's final message as the canonical result without verification;
- forcing one child per candidate regardless of question complexity;
- losing unfinished investigative state because one turn ended;
- exposing provider payloads or private reasoning as “auditability”.

## Scenario 3 — one procurement question across several candidates

### User need

The user asks a practical comparative question such as:

> “Esse serviço costuma ser enquadrado como serviço comum ou serviço comum de
> engenharia?”

To answer well, the Maestro may infer related checks — wording of the object,
responsibility requirements, technical qualification, engineering references and
how comparable notices classified the service — and examine several candidates.

### Visible product behavior

1. The Maestro treats this as one cross-candidate Investigation, not as an obligation
   to run a complete deep analysis of every candidate.
2. It uses bounded fan-out/batches to ask the same focused question across the most
   relevant candidates.
3. A candidate gets deeper treatment only when the bounded pass reveals ambiguity,
   contradiction or missing evidence.
4. Existing useful candidate trajectories may be resumed; a fresh trajectory is not
   created merely to preserve a one-agent-per-candidate rule.
5. The Maestro reconciles all branches into one answer tied to the procurement
   decision, with explicit coverage and source markers.

### Current capability boundary

Until #100 defines the Benchmarking ledger and coverage contract, #94 may return a
source-aware comparative conversational result/hypothesis and preserve Investigation
continuity, but it must not pretend that a durable canonical Benchmarking Finding was
admitted. Price Research evidence remains owned by Price Research and is never
converted merely because the question became comparative.

### Regression signals

- full serial reanalysis of every candidate when bounded fan-out suffices;
- presenting a collection of child answers instead of one reconciled Maestro answer;
- silently promoting provisional comparative synthesis into a nonexistent
  Benchmarking ledger;
- hiding how many candidates/sources were actually examined.

## Scenario 4 — user steers a long turn without stopping procurement work

### User need

During a long investigation about warranty and technical requirements, the user
notices that the real concern is different and sends:

> “Dê menos peso à garantia. Quero que você priorize prazo de entrega e assistência
> no Rio de Janeiro.”

### Visible product behavior

1. The composer remains available while work is active.
2. The message is persisted immediately and remains visibly addressed to the Maestro.
3. The runtime applies it at the earliest safe boundary; useful completed work is not
   thrown away merely because the direction changed.
4. Live activity shows that the instruction was received/applied without exposing raw
   provider steering internals.
5. The final answer reflects the revised focus and distinguishes completed evidence
   from work that became lower priority.

### Investigation semantics

- A refinement of the same procurement question updates the live/current scope and
  next steps through steering/checkpoint state; it need not rewrite the immutable
  original question.
- If the new message is materially a different research question, the Maestro may
  open a linked Investigation and preserve the first one instead of mutating history.
- Steering never creates a concurrent root Maestro turn or a second conversation
  lease.

### Regression signals

- disabling the composer throughout a long turn;
- losing the steering message on reload;
- allowing two concurrent root turns to race over the same conversation;
- restarting all completed work after a focus correction.

## Scenario 5 — ad-hoc procurement doubt during another line of work

### User need

While doing another task, the user asks an unplanned question that arose from the
real process, for example:

> “Preciso de uma fonte pública melhor para o preço deste item de tratamento de
> chorume. Dá para procurar agora?”

### Visible product behavior

1. The Maestro can start a candidate-free/ad-hoc Investigation without requiring the
   user to have predicted the question in the original Research Referential.
2. As relevant candidates/items/sources are found, canonical links are attached to
   the Investigation.
3. If a concrete price is found and satisfies Price Research admission rules, the
   result becomes a verified `PriceObservation`; otherwise the Maestro may return a
   source-aware answer/hypothesis with explicit limitations.
4. The prior line of work remains intact and discoverable. The user can return to it
   after the ad-hoc question is resolved.

### Knowledge outcome

The effect depends on what was actually established: transient answer,
PriceObservation, Research Finding when the owning capability exists, Research
Decision Request, Learning Proposal, or a proposed Referential successor only when
the confirmed understanding of the need materially changed.

### Regression signals

- forcing every spontaneous question to mutate the Research Referential;
- losing the prior investigation when the user follows a tangent;
- storing an unverified price as a PriceObservation;
- making ad-hoc questions impossible unless attached to a candidate first.

## Scenario 6 — real continuity days later or after conversation deletion

### User need

Days later, or from another conversation, the user asks:

> “E aquela investigação do candidato @37 sobre garantia e qualificação técnica?
> O que faltava descobrir?”

The old Maestro conversation may still exist, may be compacted, or may have been
deleted.

### Visible product behavior

1. The Workspace can locate the relevant Investigation from durable application state.
2. If the original child/provider trajectory is still safely resumable, the Maestro
   prefers that richer continuity.
3. If it is not resumable, the system explicitly creates a successor seeded from the
   latest semantic checkpoint plus current trusted Workspace/admitted evidence.
4. The user is never told or led to believe that a successor is the same physical
   agent when provider continuity was lost.
5. Already admitted findings/evidence, decisions, Research Referential history and
   useful Investigation state survive conversation deletion according to ownership.

### Regression signals

- restarting “from zero” while pretending continuity was preserved;
- keeping evidence only inside an old chat transcript;
- deleting canonical research state because the user deleted a conversation;
- injecting an unlimited historical transcript into a new conversation instead of
  using admitted state/checkpoints first.

## Scenario 7 — the Workspace grows after a cross-candidate answer

### User need

After receiving a comparative answer over 200 candidates, the user adds another PNCP
query with useful synonyms or explicitly loads more results from the existing query.
The intent is to improve coverage of the same confirmed procurement need.

### Visible product behavior

1. Search results are deduplicated by canonical candidate identity. Existing cards do
   not reappear; when provenance is available they can show that another query also
   discovered them.
2. New candidates enter the complete PNCP-like Candidate Browser. A reversible lens
   may show “recently added” candidates without hiding or disposing the previous set.
3. The earlier answer remains visible as a synthesis of its original
   candidate-population snapshot. It is not rewritten to imply that it examined the
   enlarged Workspace.
4. While new candidates are pending, the UI distinguishes the current directory size
   from the older answer's scope and reports that its synthesis is being updated.
5. The Maestro assesses new candidates first, reuses earlier admitted evidence, and
   deepens only new or newly material ambiguities. It does not reread every old
   candidate merely because the denominator changed.
6. The updated answer is tied to a successor population snapshot and may confirm,
   weaken or reverse the earlier conclusion. Either way, both snapshots remain
   attributable to the evidence and scope that produced them.

### Referential, Investigation and authorization behavior

- Search-query or pagination growth for the same need does not create a Research
  Referential Revision.
- When the expansion was requested specifically for the active cross-candidate
  Investigation, its scope grows explicitly. Unrelated historical Investigations do
  not silently absorb every new Workspace candidate.
- A different analytical question may open a separate Investigation over the same
  growing directory. A material change to the confirmed need follows ADR-010 and
  requires an explicit successor Referential Revision.
- A user's direct expansion request or UI action is already authorization for the
  deduplicating ingestion. Maestro-originated material expansion uses the existing
  Research Decision Request before `buscar_pncp`, never a redundant confirmation
  after results have been acquired.

### Coverage behavior

The product does not present one undifferentiated “coverage” percentage. It keeps
source acquisition, decisive support for the question, unresolved/contradictory
cases, and capability-defined comparable-population coverage distinguishable. A
larger denominator can temporarily reduce current coverage without erasing any
completed trustworthy work.

### Regression signals

- duplicating the same PNCP candidate because two queries found it;
- mutating the Research Referential merely because the user loaded another page;
- making an answer over 200 candidates appear to cover 228 after expansion;
- automatically reopening every historical Investigation when the Workspace grows;
- rereading all old documents instead of incrementally assessing new/changed scope;
- hiding a conclusion change or deleting the earlier scoped synthesis.

## Cross-scenario acceptance invariants

The implementation is not product-complete merely because persistence and agent
calls work. Across all scenarios:

1. The user remains a procurement practitioner, not an operator of agent topology.
2. The PNCP-like candidate browser remains the Workspace home and independently
   useful navigation surface.
3. The Maestro selects the minimum sufficient investigation strategy and is the only
   root user interlocutor/final synthesizer.
4. Longer/deeper work can use children without requiring one permanent child per
   candidate.
5. Every factual claim presented as established has source-aware provenance; durable
   evidence is admitted only by the owning capability.
6. Unsupported but useful intelligence may remain hypothesis/fog/open question rather
   than being discarded or falsely promoted.
7. The user can steer active work without creating competing root turns or losing
   useful completed work.
8. Conversation/runtime continuity and canonical evidence are related but never
   conflated.
9. External harnesses, RAG or NotebookLM may later improve execution, but must fit the
   same product language, evidence rules and Maestro synthesis instead of producing a
   parallel product experience.
10. Failure/retry/cancellation must preserve trustworthy work and make lost provider
    continuity explicit.
11. Workspace growth preserves deduplicated candidate identity and historical
    population scope; aggregate answers never silently expand their claimed coverage.

These narratives are acceptance inputs for #151 and for the final Railway DEV
validation in #97. If an implementation makes one of them feel unnatural or forces
the user to understand `Investigation`, trajectory, checkpoint or harness mechanics,
the architecture should be revisited before calling #94 complete.
