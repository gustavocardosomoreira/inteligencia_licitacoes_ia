# Issue #46b: FileEnrichmentService Module (NEW)

**Labels:** `wayfinder:map`, `ready-for-agent`
**Blocked by:** #43, #45
**Blocks:** #46, #47

## Problem Statement

The `obter_detalhes_candidato` tool currently reads files from `arquivos_json` and enriches them with `tipo_documento_nome`. But it has no support for ata or contrato files. The original spec proposed merging ata/contrato files directly in the tool, which would mix DB reads with network I/O and make the tool a shallow module.

## Solution

Create a new deep module `FileEnrichmentService` at `backend/app/services/file_enrichment.py` that handles all file enrichment logic behind a single method. The tool calls this service, keeping itself as a thin orchestrator.

## Design Decision

**Deep Module Choice:** Single method `enrich_candidate_files(candidate) → list[dict]` hides:
- Cache check (arquivos_json, atas_json, contratos_json)
- PNCPClient fallback (if cache empty)
- File merge (unified list)
- `tipo_documento_nome` derivation (via `get_tipo_documento_nome`)

**Dependency category:** Remote but owned (PNCPClient) + local-substitutable (DB)

## Interface

```python
class FileEnrichmentService:
    def __init__(self, pncp_client: PNCPClient, db: Session):
        ...
    
    def enrich_candidate_files(self, candidate: WorkspaceCandidate) -> list[dict]:
        """
        Returns unified file list for a candidate, enriched with tipo_documento_nome.
        
        1. Reads arquivos_json (edital/TR files)
        2. Reads atas_json (ata files) — fetches from PNCP if cache empty
        3. Reads contratos_json (contrato files) — fetches from PNCP if cache empty
        4. Merges all files into unified list
        5. Annotates each file with tipo_documento_nome
        """
```

## Implementation

### Cache Check
- Read `arquivos_json`, `atas_json`, `contratos_json` from candidate
- If `atas_json` is empty and `tem_resultado=True`, call `pncp_client.buscar_atas_por_compra(ncp)` → `pncp_client.listar_arquivos(ncp, source_type="ata")` → cache in `atas_json`
- Same for `contratos_json`

### File Merge
- Concatenate all three lists
- Deduplicate by `id` (in case of overlap)

### Enrichment
- For each file, call `get_tipo_documento_nome(file.get("tipo_documento_id"))`
- Add `tipo_documento_nome` to file dict

### Cache Write
- If fetched from PNCP, write to `atas_json`/`contratos_json` and set `atas_fetched_at`/`contratos_fetched_at`

## Seams and Contracts

- **External seam:** `enrich_candidate_files(candidate)` method
- **Internal seams:** Cache check, PNCP fetch, merge, enrichment (private methods)
- **ADR-001 compliance:** Returns raw data with `tipo_documento_nome` — no agent-specific tags
- **ADR-002 compliance:** Uses `pncp_enums.py` for `get_tipo_documento_nome()`

## Testing

- Mock PNCPClient → test enrichment with pre-cached data
- Mock PNCPClient → test PNCP fallback when cache is empty
- Assert `tipo_documento_nome` is populated correctly
- Assert files are merged and deduplicated
- Assert cache is written after PNCP fetch

## Out of Scope

- Agent-facing logic (handled by #46, #48)
- Prompt design (handled by #48)
- Verification logic (handled by #49)
