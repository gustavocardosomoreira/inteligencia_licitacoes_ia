# Issue #43: PNCPClient Ata/Contrato Endpoints & Download Routes

**Part of #40**
**Labels:** `wayfinder:map`, `ready-for-agent`
**Blocked by:** —
**Blocks:** FileEnrichmentService (#46b), #46

---

## Objective

Extend `PNCPClient` in `backend/app/integrations/pncp.py` to support querying linked Atas de Registro de Preços and Contratos, including file listing and binary PDF downloads. Use a generalized `source_type` parameter to keep the interface deep (few methods, polymorphic routing).

## Context & Rationale

Empirical research confirmed that Atas and Contratos are 5-10 page PDFs containing winning homologated prices and technical specifications. Using these shortcuts bypasses the need to read 150-page Edital PDFs.

## Design Decision

**Deep Module Choice (Grilling Session):** Generalize existing methods with `source_type` parameter. Endpoint routing is an implementation detail. Discovery methods remain separate (different endpoints, different return shapes). Interface grows from 8 to ~10 methods (not 14).

## File Targets

- `backend/app/integrations/pncp.py`
- `backend/tests/test_pncp_client_atas_contratos.py` *(NEW)*

## Detailed Technical Requirements

### Generalized Methods (source_type parameter)

`source_type` values: `"contratacao"` (default), `"ata"`, `"contrato"`

1. **`list_arquivos(ncp: str, source_type="contratacao") -> list[dict]`**:
   - `source_type="contratacao"` → `GET /pncp-api/v1/orgaos/{cnpj}/compras/{ano}/{sequencial}/arquivos` (existing)
   - `source_type="ata"` → `GET /pncp-api/v1/orgaos/{cnpj}/compras/{ano}/atas/{sequencial_ata}/arquivos`
   - `source_type="contrato"` → `GET /pncp-api/v1/orgaos/{cnpj}/contratos/{ano_contrato}/{sequencial_contrato}/arquivos`
   - Returns structured dictionaries containing document sequence numbers, names, and URLs.

2. **`baixar_arquivo(ncp: str, id_documento: str, source_type="contratacao", url_direta: Optional[str] = None) -> Optional[bytes]`**:
   - Routes to correct endpoint based on `source_type`
   - `source_type="ata"` → downloads ata PDF binary
   - `source_type="contrato"` → downloads contrato PDF binary
   - `source_type="contratacao"` → existing download logic
   - Existing fallback (`url_direta`) preserved

### Discovery Methods (separate — different endpoints, different return shapes)

3. **`buscar_atas_por_compra(cnpj: str, ano: int, sequencial: int) -> list[dict]`**:
   - Endpoint: `GET /pncp-api/v1/orgaos/{cnpj}/compras/{ano}/{sequencial}/atas`
   - Returns list of atas linked to the procurement

4. **`buscar_contratos_por_compra(cnpj: str, ano: int, sequencial: int) -> list[dict]`**:
   - Primary Endpoint: `GET /api/search/?q={cnpj}-1-{sequencial}/{ano}&tipos_documento=contrato`
   - Direct Fallback Endpoint: `GET /pncp-api/v1/orgaos/{cnpj}/compras/{ano}/{sequencial}/contratos`
   - Returns list of contratos linked to the procurement

## Error Handling

- Methods must properly handle HTTP 200, 204 (empty), and 404 cleanly without throwing unhandled exceptions.
- Rate limit (HTTP 429) handling preserved from existing retry/backoff logic.

## Seams and Contracts

- **External seam:** `PNCPClient` class interface
- **Internal seam:** Endpoint routing logic (private methods for each source type)
- **ADR-001 compliance:** No agent-specific logic. Raw PNCP data returned.
- **ADR-002 compliance:** Uses `pncp_enums.py` for type constants if needed.

## Acceptance Criteria

- [ ] `listar_arquivos` returns correct data for `source_type="ata"`, `"contrato"`, `"contratacao"`
- [ ] `baixar_arquivo` routes to correct endpoint and returns PDF bytes
- [ ] `buscar_atas_por_compra` returns linked atas
- [ ] `buscar_contratos_por_compra` returns linked contratos (with fallback)
- [ ] Methods properly handle HTTP 200, 204 (empty), and 404
- [ ] Returns structured dictionaries containing document sequence numbers, names, and URLs
- [ ] Full unit tests written with `httpx` mock responses

## Testing Plan

- Run `pytest backend/tests/test_pncp_client_atas_contratos.py`
- Mock PNCP API responses for each source type
- Assert correct routing for each `source_type` value
- Assert error handling for 200, 204, 404

## Out of Scope

- Caching (handled by #45)
- File enrichment (handled by #46b)
- Agent-facing logic (handled by #46, #48)
