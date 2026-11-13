# comparar_candidato

`status`: `HISTORICAL / SUPERSEDED 2026-11-12`

> This specification describes the retired candidate-wide comparison tool. Canonical Price
> Research comparability is now recorded per `PriceObservation` and confirmed
> `reference_target_key` through `registrar_comparabilidade_preco`; see ADR-005 and
> `price_research_tools_redesign_proposal.md`. This file is retained for regression history.

## Summary

Compare a candidate's cached extracted data against the active Research Referential revision. The result is a structured, item-level comparability assessment; desired price direction or budget fit never changes evidence validity.

## Tool Schema

```json
{
  "name": "comparar_candidato",
  "description": "Compara os dados extraídos de um candidato com os requisitos do usuário. Retorna um score de compatibilidade e análise detalhada.",
  "parameters": {
    "type": "object",
    "properties": {
      "candidate_id": {
        "type": "integer",
        "description": "ID do candidato no workspace"
      },
      "referential_revision": {
        "type": "integer",
        "description": "Revisão confirmada; se omitida, usa a revisão ativa do workspace."
      }
    },
    "required": ["candidate_id"]
  }
}
```

## Behavior

1. Calls `extrair_dados_documento(candidate_id)` to get structured data from the candidate's documents.
2. Loads the immutable normalized criteria projected from the requested/active referential revision.
3. Compares items and relevant dimensions separately, including scope, specifications, unit/period, quantity structure, delivery/warranty, and unresolved discrepancies.
4. Returns dimension scores, evidence references, a structured rationale, overall comparability score, and usable-item list.
5. Records the referential revision and source hashes so the result can become stale without being overwritten.

## Scoring Rules

- `>=80`: directly comparable when evidence and price-basis requirements also pass.
- `50-79`: partial/analogous; expose the resolvable and non-resolvable mismatches.
- `<50`: incompatible under this referential revision, while preserving the result for later revision/review.
- Price magnitude or a desired upper/lower result is not a comparability dimension.
- Price-basis relation (`same_basis`, `derived_from_global`, `converted_basis`, `unclear`) is revision-specific and does not overwrite this score. Any derived/converted value follows ADR-012 and #166 and remains separately auditable.

## Implementation Notes

- Consumes `extrair_dados_documento` output — no duplicate extraction.
- Persist a structured comparison rationale and evidence, never private Chain-of-Thought.
- Reuse cached extraction when file hashes remain current.
- Investigation weights may influence benchmark depth, but not the factual evidence state.

## Dependencies

- `extrair_dados_documento` (T2) — must be implemented first
- `ler_documento` (T5) — already implemented ✅

## Acceptance Criteria

- [ ] Returns a score between 0-100
- [ ] Returns detailed justification referencing specific document data
- [ ] Uses the active workspace referential revision when one is not explicitly selected
- [ ] Supports partial data (graceful degradation when some fields missing)
- [ ] Records dimension scores, evidence references, referential revision, and source hashes
- [ ] Keeps directional price objectives out of validity scoring

## Related Issues

- #68 — extrair_dados_documento (prerequisite)
- #70 — ler_documento Quick Mode (prerequisite) ✅
- #74 — Cross-Candidate Comparison (builds on this)
- #166 — auditable price-basis transformations and revisioned price-basis relation
