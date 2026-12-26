# ADR-007: Adaptive HITL aggregation and pattern reporting

`status`: `ACCEPTED`

`tracking`: [GitHub #71](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/71)

Maestro researches autonomously and aggregates evidence before asking for user direction. A blocking Human-in-the-Loop checkpoint is reserved for a **Research Decision Request**: a material choice needed to continue responsibly, such as expanding the candidate pool, changing search terms, stopping below the usable sample, changing the procurement approach, or confirming a material Research Referential revision. Approximately fifteen evaluated candidates remains a configurable heuristic for a natural review point, not a domain invariant; pool exhaustion, conflicting evidence, material uncertainty, and the state of the active research capability are stronger signals.

An explicit current user message or direct UI action that requests an exact pool/query
expansion is already the decision and must not be repeated as another blocking
checkpoint. The Research Decision Request is required when Maestro needs authority
for a material expansion it is proposing, not as a ceremonial confirmation of an
instruction already given.

Useful evidence, candidate findings, and cross-candidate findings are persisted without waiting for a checkpoint. A potentially reusable conclusion becomes a non-blocking **Learning Proposal** under ADR-015. It may appear in a persistent frontend learning projection or as an optional conversational suggestion, but it never suspends research merely to avoid losing knowledge. Promotion to Experiential Memory is a separate user-confirmed action and does not alter the Research Referential.

Hit-rate metrics exclude technical failures such as PNCP timeouts, corrupt documents, and failed extraction from their evidence-quality denominator. Quick Viability is only an advisory metadata signal and may appear only in explicitly named diagnostic metrics; it is never a rejection or evidence-eligibility decision. When a Research Decision Request is required, Maestro presents the aggregate pattern, its source-backed explanation, and concrete alternatives rather than interrupting after every weak candidate.

## Consequences

- Research can preserve useful intelligence continuously without creating alert fatigue.
- Blocking checkpoints remain tied to the live research state and expire or resolve with that decision; they are not permanent knowledge cards.
- Learning curation and research control can evolve independently.
- Fixed batch size, model prompt, proposal ranking, and presentation style remain replaceable policy rather than domain state.

## Amendment — 2026-12-25

Issue #203 supersedes the inclusion of formal Research Referential confirmation in the Research Decision Request category. Formal changes are confirmed explicitly in the shared editor, including proposals prepared by Maestro. The original HITL protocol continues to apply to the other material research decisions described above.
