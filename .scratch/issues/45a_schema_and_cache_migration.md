# 45a — Schema & Cache Migration for Metadata Pre-fetch

**Part of #45**
**Labels:** `ready-for-agent`
**Blocked by:** None — can start immediately
**Blocks:** 45b, 45c

---

## What to build

Extend the database schema so `WorkspaceCandidate` can store cached atas, contratos, and track fetch timestamps for all 4 data types. Extend the global `CacheContratacao` table with a `source_type` column so one table serves metadata, arquivos, atas, and contratos caching. Add the corresponding migration statements to `inicializar_banco()`.

**Design decision (ADR-003):** One unified `CacheContratacao` table with `source_type` discriminator instead of separate cache tables per data type. The NCP URL pattern is the same — only the endpoint differs.

## Blocked by

None — can start immediately.

## Status

done

## Acceptance criteria

- [ ] `WorkspaceCandidate` has 5 new columns: `atas_json`, `atas_fetched_at`, `contratos_json`, `contratos_fetched_at`, `arquivos_fetched_at` (the `arquivos_json` column already exists but had no timestamp)
- [ ] `CacheContratacao` has a new `source_type` column (VARCHAR, default `"metadata"`) with composite uniqueness on `(numero_controle_pncp, source_type)`
- [ ] `inicializar_banco()` in `session.py` includes `ALTER TABLE` statements for all new columns
- [ ] Existing workspaces and cache entries survive the migration (nullable columns, safe defaults)
- [ ] Model changes follow existing patterns (`Text`, `DateTime`, `nullable=True`)

## File Targets

- `backend/app/db/workspace_models.py`
- `backend/app/db/session.py` (migration statements)
- `backend/app/services/ingestion.py` (CacheContratacao model if defined there)
