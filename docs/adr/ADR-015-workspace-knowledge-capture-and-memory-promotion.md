# ADR-015: Capture research knowledge before promoting experiential memory

`status`: `ACCEPTED`

`date`: `2026-09-10`

`tracking`: [GitHub #126](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/126)

Useful facts and conclusions are captured durably in the active capability's Research Ledger without requiring user interruption. Candidate and cross-candidate Research Findings retain their evidence, capability, and Research Referential revision. A conclusion that may be useful beyond its immediate research context becomes a workspace-owned **Learning Proposal** rather than entering trusted memory directly. The proposal is non-blocking, may be curated later from a persistent frontend projection, and may also be offered as a dismissible conversational suggestion.

An accepted proposal creates an **Experiential Memory** entry while preserving and referencing the source finding; promotion never moves, rewrites, or deletes research history. Memory content remains free text with minimal lifecycle, scope, provenance, and supersession metadata. An entry is either shared within its Workspace or scoped to Pesquisa de Preços or Benchmarking, so switching capability cannot reinterpret one capability's conclusions as the other's. Experiential Memory is distinct from Maestro instructions, conversation history, user dispositions, pending Research Decision Requests, and the Research Referential. Confirming memory does not itself change the Referential; a material requirement change follows ADR-010 separately.

The application owns the capture and promotion lifecycle behind a small interface. Model prompts and a future **Learning Curation Policy** may use explicit user guidance and recorded accept/edit/reject feedback to influence which findings are proposed and how proposals are ranked, but they cannot bypass provenance, scope, or explicit promotion. The timing of a prompt is intentionally adaptive: the application can collect proposals silently and ask at a natural checkpoint, when user judgment affects research, or when the user opens the learning projection. A non-blocking proposal is not a suspended HITL interaction.

For the current product, Experiential Memory is Workspace-scoped. Cross-workspace or organization-wide memory is deferred until identity, organization, authorization, conflict resolution, and governance have explicit owners.

## Considered options

- Writing every model conclusion directly into memory was rejected because provisional or contradictory hypotheses would become trusted context.
- Asking the user before persisting any useful conclusion was rejected because it loses knowledge or creates alert fatigue.
- A monolithic evolved prompt was rejected because it conflates procedural instruction with learned domain knowledge and cannot preserve provenance or lifecycle.
- A universal Research Engine was rejected: each research capability owns the semantics of its findings, while Workspace Core owns proposal curation and memory promotion.

## Consequences

- The frontend may render pending Learning Proposals as a list, colored cards, or an idea cloud without coupling them to a specific conversation.
- Research Decision Requests remain durable only as active operational state and audit history, never as entries in the learning projection.
- Candidate Dossier and Focus Packet may project relevant supported findings and confirmed memory, but do not own or mutate them; pending proposals use a separate Workspace projection.
- Existing direct `salvar_aprendizado` persistence and the bounded JSON envelope are transitional implementation details that require a dedicated migration to this lifecycle.
