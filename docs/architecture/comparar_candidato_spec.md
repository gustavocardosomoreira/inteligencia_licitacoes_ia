# comparar_candidato

## Summary

Compare a candidate's extracted document data against the user's requirements (specs, budget, deadlines). This tool is a micro-skill that consumes the output of `extrair_dados_documento` and scores the candidate.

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
      "criterios": {
        "type": "object",
        "description": "Critérios de comparação. Se omitido, usa os critérios do workspace.",
        "properties": {
          "especificacoes": {
            "type": "array",
            "items": {"type": "string"},
            "description": "Lista de especificações técnicas obrigatórias"
          },
          "orcamento_max": {
            "type": "number",
            "description": "Orçamento máximo aceitável"
          },
          "prazo_minimo_garantia": {
            "type": "integer",
            "description": "Prazo mínimo de garantia em meses"
          }
        }
      }
    },
    "required": ["candidate_id"]
  }
}
```

## Behavior

1. Calls `extrair_dados_documento(candidate_id)` to get structured data from the candidate's documents.
2. Merges explicit `criterios` with workspace-level criteria (`criterios_json`).
3. Computes a compatibility analysis:
   - **Spec match**: checks each required spec against extracted specs
   - **Price fit**: compares extracted prices against budget
   - **Deadline compliance**: checks guarantee/delivery dates
4. Returns a structured comparison result with score and justification.

## Scoring Logic

```python
score = 0.0
# Spec matching (0-60 points)
matched_specs = len(required_specs & extracted_specs)
score += (matched_specs / len(required_specs)) * 60

# Price fit (0-25 points)
if extracted_price <= budget:
    score += 25
elif extracted_price <= budget * 1.1:  # 10% tolerance
    score += 15

# Deadline compliance (0-15 points)
if guarantee_months >= required_months:
    score += 15
elif guarantee_months >= required_months * 0.8:
    score += 8
```

## Implementation Notes

- Consumes `extrair_dados_documento` output — no duplicate extraction.
- The scoring logic is deterministic (no LLM call for scoring itself).
- LLM is used only for generating the justification text.
- Future: will support weighted criteria per workspace.

## Dependencies

- `extrair_dados_documento` (T2) — must be implemented first
- `ler_documento` (T5) — already implemented ✅

## Acceptance Criteria

- [ ] Returns a score between 0-100
- [ ] Returns detailed justification referencing specific document data
- [ ] Uses workspace criteria when explicit criteria not provided
- [ ] Supports partial data (graceful degradation when some fields missing)

## Related Issues

- #68 — extrair_dados_documento (prerequisite)
- #70 — ler_documento Quick Mode (prerequisite) ✅
- #74 — Cross-Candidate Comparison (builds on this)