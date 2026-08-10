# 45c — MetadataScheduler: Always-On Background Daemon

**Part of #45**
**Labels:** `ready-for-agent`
**Blocked by:** 45a, 45b
**Blocks:** 45d

---

## What to build

Create a standalone `services/scheduler.py` module containing a `MetadataScheduler` class — an always-on background daemon that continuously pre-fetches PNCP metadata for workspace candidates, respecting rate limits.

**Design decision (ADR-003):** The scheduler is a separate module from `WorkspaceService` (which handles user-facing operations) and from `IngestionService` (which owns PNCP interaction). Its job is purely scheduling: *which* candidate to fetch next and *when*.

### Core behavior

- **Threading:** Runs a `threading.Thread(daemon=True)` with a sleep-and-poll loop. Never exits. New workspaces and candidates are picked up automatically on each cycle.
- **Workspace priority:** Strict ordering — fetch all candidates in the active workspace first, then rotate to other workspaces by `updated_at` recency. Falls back to the most recent workspace with unfetched candidates if none is active.
- **Active workspace signal:** `set_active_workspace_id(workspace_id)` method, called from the API route when the user opens a workspace. Thread-safe (simple shared variable).
- **Rate limiting:** Reuse existing 3-stage delay logic (300ms for top 5, 5s for #6-30, 10s for #31+) as module-level constants. Exponential backoff on 429 (already handled by `PNCPClient._request_with_retry`).
- **Queue weighting:** 70% `detalhes_contratacao`, 15% `buscar_atas`, 15% `buscar_contratos`. This controls *what type of call* to make next.
- **Data types:** Fetches all 4: metadata, arquivos, atas, contratos. Metadata only (no file byte downloads).
- **Trigger condition:** Only candidates with `tem_resultado == True` are queued.
- **Idle behavior:** Sleep 60s between polls when nothing to fetch. Always re-poll.

### What it replaces

`prefetch_candidate_values_sequential` in `WorkspaceService` — the scheduler subsumes its logic (3-stage delays, metadata fetching) and extends it to all 4 data types across all workspaces.

## Blocked by

- **45a** — needs the new columns on `WorkspaceCandidate` and `source_type` on `CacheContratacao`
- **45b** — calls the new `IngestionService` cache-aware methods

## Status

done

## Acceptance criteria

- [ ] `MetadataScheduler` class exists in `backend/app/services/scheduler.py`
- [ ] `start()` spawns a daemon thread that polls continuously
- [ ] `set_active_workspace_id(workspace_id)` sets the prioritized workspace (thread-safe)
- [ ] Active workspace candidates are fetched before any other workspace
- [ ] Non-active workspaces are processed in `updated_at` DESC order
- [ ] 70/15/15 weighting is respected across metadata/atas/contratos calls
- [ ] 3-stage delay logic (300ms/5s/10s) matches existing timer constants
- [ ] Only `tem_resultado == True` candidates are queued
- [ ] All 4 data types are fetched (metadata, arquivos, atas, contratos)
- [ ] Candidate columns (`*_json`, `*_fetched_at`) are written on successful fetch
- [ ] Scheduler re-polls after idle cycle (60s sleep) and picks up new workspaces/candidates
- [ ] On 429, exponential backoff is applied (delegated to `PNCPClient._request_with_retry`)

## File Targets

- `backend/app/services/scheduler.py` (new file)
