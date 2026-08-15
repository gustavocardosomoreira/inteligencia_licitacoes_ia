# Issue #45: DB Caching & Load Balancer Queue for Atas/Contratos

**Part of #40**
**Labels:** `wayfinder:map`, `ready-for-agent`
**Blocked by:** #43
**Blocks:** FileEnrichmentService (#46b), #46

---

## Objective

Add database cache columns for Atas and Contratos on `WorkspaceCandidate` and implement a load balancer queue in `WorkspaceService` to fetch metadata safely under PNCP rate limits.

## Design Decision

**Deep Module Choice (Grilling Session):** Separate `atas_json`/`contratos_json` columns with raw PNCP data. Consistent with existing `arquivos_json` pattern (stores raw `model_dump()`, enriches at read time). `tipo_documento_nome` derived at read time by `FileEnrichmentService`.

## File Targets

- `backend/app/db/workspace_models.py`
- `backend/app/services/workspace_service.py`
- `backend/app/db/migrations/` *(add migration script)*

## Detailed Technical Requirements

### 1. DB Schema Update (`workspace_models.py`)

Add to `WorkspaceCandidate`:
```python
atas_json = Column(Text, nullable=True)        # Cached list of ata file metadata (raw PNCP)
atas_fetched_at = Column(DateTime, nullable=True)  # Timestamp of last ata fetch
contratos_json = Column(Text, nullable=True)    # Cached list of contrato file metadata (raw PNCP)
contratos_fetched_at = Column(DateTime, nullable=True)  # Timestamp of last contrato fetch
```

Data format: Raw PNCP data, consistent with `arquivos_json`:
```json
[
  {
    "id": 123,
    "titulo": "Ata de Registro de Preço nº 2024/001",
    "url": "https://...",
    "tipo_documento_id": 11,
    "sequencial_documento": 1
  }
]
```

### 2. Metadata Fetching Queue (`workspace_service.py`)

Implement a load balancer queue to fetch metadata safely under PNCP rate limits.

**Trigger condition:** `tem_resultado == True` — only candidates with known results get queued for ata/contrato fetching.

**Queue weighting:**
- 70% `detalhes_contratacao` — standard metadata fetches
- 15% `buscar_atas` — ata discovery via PNCPClient
- 15% `buscar_contratos` — contrato discovery via PNCPClient

**Rate limit protection:**
- Insert mandatory jitter delays between requests to prevent HTTP 429
- Use exponential backoff on rate limit responses
- Queue processes candidates in background (non-blocking)

**Queue behavior:**
- When a candidate is ingested with `tem_resultado=True`, it's added to the queue
- Queue processes at configured rate (respecting 70/15/15 weighting)
- Results are cached in `atas_json`/`contratos_json`
- `atas_fetched_at`/`contratos_fetched_at` timestamps updated on success

## Seams and Contracts

- **External seam:** `WorkspaceCandidate` model (SQLAlchemy columns) + `WorkspaceService` queue methods
- **Internal seam:** Queue scheduling logic (private to workspace_service)
- **No ADR-001 impact:** Cache stores raw data, not agent-specific tags
- **No ADR-002 impact:** `tipo_documento_nome` derived at read time by `FileEnrichmentService`

## Acceptance Criteria

- [ ] Database columns created cleanly without breaking existing workspaces.
- [ ] Candidates with `tem_resultado=True` have their linked atas/contratos cached in DB.
- [ ] Load balancer enforces 70/15/15 ratio during background ingestion.
- [ ] Jitter delays prevent HTTP 429 rate limit bans.
- [ ] `atas_fetched_at` and `contratos_fetched_at` are set on cache write.

## Testing Plan

- Run `pytest backend/tests/test_workspace_service.py`
- Assert new columns exist on `WorkspaceCandidate`
- Assert JSON serialization/deserialization round-trips correctly
- Assert queue respects 70/15/15 weighting
- Assert jitter delays are inserted between requests

## Out of Scope

- Enrichment logic (handled by FileEnrichmentService #46b)
- Agent-facing logic (handled by #46, #48)
