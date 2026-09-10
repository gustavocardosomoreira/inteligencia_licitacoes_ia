# ADR 003: Background Scheduler for PNCP Metadata Pre-fetch

`date`: `2026-08-10`
`status`: `ACCEPTED`

## Context

PNCP metadata, file lists, atas, and contratos need to be pre-fetched for workspace candidates under strict rate limits (3-stage delays: 300ms / 5s / 10s, plus exponential backoff on 429). Previously, this was done inline during `create_workspace` via `prefetch_candidate_values_sequential` — a synchronous, per-workspace method that blocked the response and only fetched `metadata_json`. The new requirement is to pre-fetch all 4 data types continuously, even when the user is not actively using the app.

## Decision

1. **Standalone scheduler module:** `services/scheduler.py` (class `MetadataScheduler`) owns background selection and pacing. In the final modular architecture it is separate from Workspace Core application cases and from Procurement, which owns PNCP acquisition/cache coordination. The former `WorkspaceService` compatibility facade no longer exists.

2. **Always-on daemon:** The scheduler runs a `threading.Thread(daemon=True)` with a sleep-and-poll loop. It never exits — when all candidates are fetched, it sleeps and re-polls. New workspaces and candidates are picked up automatically on the next cycle.

3. **Workspace-aware priority:** The scheduler tracks the "active workspace" via a `set_active_workspace_id()` method called from the API route when the user opens a workspace. It fetches all candidates in the active workspace first (strict priority), then rotates to other workspaces by `updated_at` recency. If no workspace is active, it falls back to the most recent workspace with unfetched candidates.

4. **Replaces inline prefetch:** `prefetch_candidate_values_sequential` is deleted. The scheduler handles the same 3-stage delay logic (300ms/5s/10s) as module-level constants, reusable across all 4 data types.

5. **Cache strategy:** `IngestionService` is extended with cache-aware methods (`buscar_arquivos_com_cache`, `buscar_atas_com_cache`, `buscar_contratos_com_cache`) that follow the existing `buscar_metadados_com_cache` pattern. The global `CacheContratacao` table is extended with a `source_type` column instead of creating separate tables per data type.

6. **Decoupled from user requests:** User/LLM tool calls (e.g., `obter_detalhes_candidato`) are direct and never throttled by the scheduler. They check `WorkspaceCandidate.*_json` first, then call PNCP endpoints directly if missing. The scheduler is purely a background optimization.

7. **Metadata only:** The scheduler caches file metadata (names, URLs, types), not actual file bytes. Focused operations own all byte downloads: `ler_documento` downloads a selected document or archive member for reading, while Candidate Dossier assembly may download a focused ZIP, RAR, or 7z file solely to persist its bounded manifest. Neither path runs through or consumes the scheduler queue.

## 2026-09-08 ownership refinement

ADR-014 retains separate background scheduling and shared foreground acquisition. Procurement owns cache-aside coordination behind its interface, with local-only persistence adapters and a remote-only PNCP transport adapter. Scheduler selection/pacing calls that shared acquisition interface with metadata-only background intent. Foreground requests bypass queued prefetch and its delays while respecting the same PNCP transport limits and cooldown. The earlier references to direct caller-side cache checks and IngestionService are transitional implementation details superseded by that decision; byte-download and focused-archive rules remain unchanged.

## 2026-09-09 refactor completion note

#121 moved scheduler workspace selection/hydration behind `BackgroundCases` plus `ProcurementAcquisition`, using `ExecutionOrigin.SCHEDULER` and short per-candidate sessions. #122 removed the temporary `WorkspaceService` facade and the abandoned pre-triage persistence contract. The scheduler does not query Workspace ORM models or call PNCP transport directly.

## Original consequences

- **Positive:** Workspace data is always warm when the user opens it. The 3-stage delay logic lives in one place. Adding new data types is a matter of adding a new `IngestionService` method and a queue entry.
- **Negative:** The scheduler thread adds a permanent background process. If the app crashes, in-flight fetches are lost — but this is acceptable since the data is a cache and will re-fetch on restart.
- **Migration:** `prefetch_candidate_values_sequential` callers must be updated to not call it (the scheduler picks up the work). The `arquivos_fetched_at` column and `source_type` on `CacheContratacao` require ALTER TABLE statements in `inicializar_banco()`.
