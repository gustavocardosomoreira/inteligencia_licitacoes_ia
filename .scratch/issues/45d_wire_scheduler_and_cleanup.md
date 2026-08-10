# 45d — Wire Scheduler into App & Replace Inline Prefetch

**Part of #45**
**Labels:** `ready-for-agent`
**Blocked by:** 45c
**Blocks:** #46b, #46

---

## What to build

Integrate `MetadataScheduler` into the FastAPI app lifecycle so it starts on boot and tracks the active workspace. Delete `prefetch_candidate_values_sequential` from `WorkspaceService` — the scheduler now handles all pre-fetching.

### Wiring

- **App startup:** Import and start `MetadataScheduler` in `main.py` (or the FastAPI `lifespan` handler). The scheduler thread begins polling immediately.
- **Active workspace tracking:** Add `scheduler.set_active_workspace_id(workspace_id)` calls to the API route(s) that load a workspace (e.g., `GET /workspaces/{id}`). This is a single line — the API already knows which workspace the user opened.
- **Prefetch removal:** Delete `prefetch_candidate_values_sequential` and all call sites (e.g., `create_workspace` post-ingestion call). The scheduler picks up the work on its next poll cycle.
- **Keep on-demand path intact:** `obter_detalhes_candidato` and tool calls continue to check `WorkspaceCandidate.*_json` first, then call PNCP directly if missing. These are never throttled by the scheduler.

## Blocked by

- **45c** — the `MetadataScheduler` module must exist before wiring

## Status

done

## Acceptance criteria

- [ ] `MetadataScheduler` is started during FastAPI app startup (via `lifespan` or `startup` event)
- [ ] Opening a workspace via API triggers `scheduler.set_active_workspace_id()`
- [ ] `prefetch_candidate_values_sequential` is deleted from `WorkspaceService`
- [ ] No call sites reference the deleted method
- [ ] On-demand tool calls (`obter_detalhes_candidato`, etc.) still work — they bypass the scheduler entirely
- [ ] Existing tests pass (`pytest backend/tests/test_workspace_service.py` — update/remove tests that called `prefetch_candidate_values_sequential`)
- [ ] App starts without errors and scheduler thread is alive (verifiable via logs)

## File Targets

- `backend/app/main.py` (or wherever FastAPI app is created)
- `backend/app/services/workspace_service.py` (delete `prefetch_candidate_values_sequential`)
- `backend/app/routers/` or `backend/app/api/` (add `set_active_workspace_id` call)
- `backend/tests/test_workspace_service.py` (update/remove prefetch tests)

## Downstream unblocked

Once this ticket is merged, the full pre-fetch pipeline is live:
- **#46b** → FileEnrichmentService can read from the populated `arquivos_json`/`atas_json`/`contratos_json`
- **#46** → `obter_detalhes_candidato` enriches from cached data
- **#47** → `ler_documento` infers source type from populated caches
- **#48** → Prompt with `tipo_documento_nome` cascade
