# 45b — IngestionService Cache-Aware Methods for Arquivos, Atas, Contratos

**Part of #45**
**Labels:** `ready-for-agent`
**Blocked by:** 45a
**Blocks:** 45c

---

## What to build

Extend `IngestionService` with three new cache-aware methods that follow the existing `buscar_metadados_com_cache` pattern: check `CacheContratacao` (with `source_type` filter) first, then call PNCP API if cache miss, update cache, return data. This gives the scheduler and on-demand callers a single PNCP boundary.

**Design decision (ADR-003):** All PNCP interaction goes through `IngestionService`. The scheduler is purely a scheduling concern — it picks *what* to fetch next and *when*, but `IngestionService` owns *how*.

New methods:
- `buscar_arquivos_com_cache(numero_controle_pncp) -> list[dict]` — file metadata only (names, URLs, types), not file bytes
- `buscar_atas_com_cache(cnpj, ano, sequencial) -> list[dict]` — ata metadata from PNCP
- `buscar_contratos_com_cache(cnpj, ano, sequencial) -> list[dict]` — contrato metadata from PNCP

Each method: check `CacheContratacao` where `source_type` matches, return cached data if fresh (3-month TTL), otherwise call `PNCPClient` method, store in cache, return.

## Blocked by

- **45a** — needs the `source_type` column on `CacheContratacao`

## Status

done

## Acceptance criteria

- [ ] `buscar_arquivos_com_cache` exists on `IngestionService` and delegates to `pncp_client.listar_arquivos()`
- [ ] `buscar_atas_com_cache` exists on `IngestionService` and delegates to `pncp_client.buscar_atas_por_compra()`
- [ ] `buscar_contratos_com_cache` exists on `IngestionService` and delegates to `pncp_client.buscar_contratos_por_compra()`
- [ ] All three methods check `CacheContratacao` with `source_type` filter before hitting PNCP
- [ ] Cache TTL follows the existing 3-month pattern (`CACHE_TTL_MESES`)
- [ ] Methods return raw `list[dict]` — no enrichment, consistent with ADR-001 (agent-agnostic cache)

## File Targets

- `backend/app/services/ingestion.py`
