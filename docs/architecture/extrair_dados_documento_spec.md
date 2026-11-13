# extrair_dados_documento

`status`: `HISTORICAL / SUPERSEDED 2026-11-12`

> This document records the retired internal document-extraction tool design. In the
> current Price Research path, `ler_documento` acquires and returns deterministic,
> source-bound passages; Maestro or a native AGY child interprets them; and admitted
> price facts enter the ledger through the ADR-005 source-observation path.

## Summary

Extract structured data from a procurement document (PDF). This tool is a micro-skill that delegates document access to `ler_documento` and applies domain-specific extraction logic (prices, specs, deadlines).

## Tool Schema

```json
{
  "name": "extrair_dados_documento",
  "description": "Extrai dados estruturados de um documento de licitação (edital, ata, contrato). Use quando precisar identificar preços, especificações técnicas, prazos, ou outros dados-chave de um arquivo.",
  "parameters": {
    "type": "object",
    "properties": {
      "candidate_id": {
        "type": "integer",
        "description": "ID do candidato no workspace"
      },
      "arquivo": {
        "type": ["string", "integer"],
        "description": "ID do arquivo (inteiro legado ou composite 'source__id' como 'ata__101'). Opcional — se omitido, usa o primeiro arquivo disponível."
      },
      "tipo_dados": {
        "type": "string",
        "enum": ["precos", "especificacoes", "prazos", "todos"],
        "description": "Tipo de dados a extrair. 'todos' extrai tudo.",
        "default": "todos"
      }
    },
    "required": ["candidate_id"]
  }
}
```

## Behavior

1. Calls `ler_documento(candidate_id, pergunta="Extraia todos os dados estruturados...", arquivo=arquivo, estrategia="full_context")` to get the document text.
2. Parses the LLM response to extract structured fields:
   - **precos**: valores unitários, globais, tabela de preços
   - **especificacoes**: requisitos técnicos, configurações mínimas
   - **prazos**: garantia, entrega, vigência
3. Returns a structured dict with the extracted data.

## Implementation Notes

- Reuses `ler_documento`'s Phase 1 (Get) pipeline — no duplicate downloads.
- The LLM prompt is specialized for structured extraction (not generic Q&A).
- Future: will support `estrategia="rag"` when vector index is available.

## Dependencies

- `ler_documento` (T5) — must be implemented first ✅
- `extrair_texto_pdf` — already exists ✅

## Acceptance Criteria

- [ ] Returns structured data with at least `precos`, `especificacoes`, `prazos` keys
- [ ] Supports composite file IDs (`ata__101`, `contrato__5`)
- [ ] Falls back gracefully when PDF extraction fails
- [ ] Uses `ler_documento` internally (no direct PDF handling)

## Related Issues

- #70 — ler_documento Quick Mode (prerequisite) ✅
- #69 — comparar_candidato (consumes extracted data)
