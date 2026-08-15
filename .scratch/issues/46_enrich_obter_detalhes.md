# Issue #46: Unified Files Context Enrichment in `obter_detalhes_candidato`

**Part of #40**
**Labels:** `wayfinder:map`, `ready-for-agent`
**Blocked by:** #43, #45, #46b (FileEnrichmentService)
**Blocks:** #47, #48

---

## Objective

Update `obter_detalhes_candidato` domain tool to merge files from linked Atas, Contratos, and Editais into a single unified `arquivos` list decorated with `tipo_documento_nome` and `source` metadata.

## Design Decision

**Deep Module Choice (Grilling Session):** The tool's interface stays the same (`candidate_id → dict`). The enrichment complexity is hidden behind `FileEnrichmentService`. `priority` field replaced with `tipo_documento_nome` (ADR-001 compliance). Agent decides priority from document names.

## File Targets

- `backend/app/domain/tools.py`
- `backend/tests/test_domain_tools.py`

## Detailed Technical Requirements

1. In `obter_detalhes_candidato(candidate_id: int)`:
   - Retrieve candidate from DB.
   - Call `FileEnrichmentService.enrich_candidate_files(candidate)` to get unified, enriched file list.
   - The service fetches cached (or queries via `PNCPClient`) atas and contratos.
   - The service collects files from all 3 sources (compra, ata, contrato).
   - The service annotates each file with `tipo_documento_nome` via `get_tipo_documento_nome()`.
   - Return dict payload with enriched `arquivos` array.

2. Each file entry must contain:
   - `id` — document ID
   - `titulo` — document title
   - `url` — download URL
   - `tipo_documento_nome` — official PNCP document type name (e.g., "Ata de Registro de Preço", "Edital")
   - `source` — provenance metadata indicating which PNCP endpoint the file came from: `"compra"`, `"ata"`, or `"contrato"`

3. Return dict payload:
   ```python
   {
       "id": cand.id,
       "numero_controle_pncp": cand.numero_controle_pncp,
       "title": cand.title,
       "description": cand.description,
       "orgao_nome": cand.orgao_nome,
       "uf": cand.uf,
       "valor_estimado": cand.valor_estimado,
       "valor_homologado": cand.valor_homologado,
       "arquivos": arquivos_decorados,  # unified list with tipo_documento_nome + source
       "analise_profunda_json": cand.analise_profunda_json
   }
   ```

## Seams and Contracts

- **External seam:** `obter_detalhes_candidato(candidate_id)` — unchanged interface
- **Internal seam:** `FileEnrichmentService` — handles all enrichment logic
- **ADR-001 compliance:** No agent-specific tags. Files annotated with `tipo_documento_nome` and `source` only.
- **ADR-002 compliance:** `tipo_documento_nome` derived from `pncp_enums.py` at read time.

## Acceptance Criteria

- [ ] Maestro receives unified `arquivos` array containing files from compra, atas, and contratos.
- [ ] Each file entry contains `id`, `titulo`, `url`, `tipo_documento_nome`, and `source`.
- [ ] `tipo_documento_nome` correctly maps to official PNCP document type names.
- [ ] `source` correctly indicates provenance (`compra`, `ata`, `contrato`).

## Testing Plan

- Run `pytest backend/tests/test_domain_tools.py`
- Mock `FileEnrichmentService` → assert tool returns enriched files
- Assert tool interface unchanged (candidate_id → dict)
- Assert `tipo_documento_nome` present on all files
- Assert `source` field present on all files
- Assert ata/contrato files appear in unified list

## Out of Scope

- `ler_documento` routing (handled by #47)
- Prompt design (handled by #48)
- Verification logic (handled by #49)
