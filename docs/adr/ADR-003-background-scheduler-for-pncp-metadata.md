# ADR 003: Background Scheduler for PNCP Metadata Pre-fetch

`date`: `2026-08-10`
`status`: `ACCEPTED`

## Context

PNCP metadata, file lists, atas, and contratos need to be pre-fetched for workspace candidates under strict rate limits (3-stage delays: 300ms / 5s / 10s, plus exponential backoff on 429). Previously, this was done inline during `create_workspace` via `prefetch_candidate_values_sequential` — a synchronous, per-workspace method that blocked the response and only fetched `metadata_json`. The new requirement is to pre-fetch all 4 data types continuously, even when the user is not actively using the app.

## Decision

1. **Standalone scheduler module:** `services/scheduler.py` (class `HydrationCoordinator`; `MetadataScheduler` remains only as a compatibility alias) owns background selection and pacing. In the final modular architecture it is separate from Workspace Core application cases and from Procurement, which owns PNCP acquisition/cache coordination. The former `WorkspaceService` compatibility facade no longer exists.

2. **Event-driven hydration coordinator (amended 2026-09-28 by #169/#170):** the scheduler follows `wake -> drain -> idle`. Startup, opening a Workspace, and committed creation of an eligible candidate issue a natural wake. One idempotent worker reconstructs pending work from Workspace candidates plus Procurement cache/resource state, drains useful work, and exits completely at `idle_complete` or `idle_deferred`. Idle owns no polling loop or timer.

3. **Workspace-aware priority:** Opening a Workspace calls `wake(reason="workspace_opened", active_workspace_id=...)`, which records that Workspace as the active background priority and signals the existing drain worker instead of creating a second one. The coordinator drains eligible work from the active Workspace first, then continues through inactive Workspaces by the established `updated_at` recency order. If no Workspace is active, it starts with the most recent Workspace that has eligible work.

4. **Replaces inline prefetch:** `prefetch_candidate_values_sequential` is deleted. The scheduler handles the same 3-stage delay logic (300ms/5s/10s) as module-level constants, reusable across all 4 data types.

5. **Cache strategy:** `IngestionService` is extended with cache-aware methods (`buscar_arquivos_com_cache`, `buscar_atas_com_cache`, `buscar_contratos_com_cache`) that follow the existing `buscar_metadados_com_cache` pattern. The global `CacheContratacao` table is extended with a `source_type` column instead of creating separate tables per data type.

6. **Decoupled from user requests:** User/LLM tool calls (e.g., `obter_detalhes_candidato`) are direct and never throttled by the scheduler. They check `WorkspaceCandidate.*_json` first, then call PNCP endpoints directly if missing. The scheduler is purely a background optimization.

7. **Metadata only:** The scheduler caches file metadata (names, URLs, types), not actual file bytes. Focused operations own all byte downloads: `ler_documento` downloads a selected document or archive member for reading, while Candidate Dossier assembly may download a focused ZIP, RAR, or 7z file solely to persist its bounded manifest. Neither path runs through or consumes the scheduler queue.

## 2026-09-08 ownership refinement

ADR-014 retains separate background scheduling and shared foreground acquisition. Procurement owns cache-aside coordination behind its interface, with local-only persistence adapters and a remote-only PNCP transport adapter. Scheduler selection/pacing calls that shared acquisition interface with metadata-only background intent. Foreground requests bypass queued prefetch and its delays while respecting the same PNCP transport limits and cooldown. The earlier references to direct caller-side cache checks and IngestionService are transitional implementation details superseded by that decision; byte-download and focused-archive rules remain unchanged.

## 2026-09-09 refactor completion note

#121 moved scheduler workspace selection/hydration behind `BackgroundCases` plus `ProcurementAcquisition`, using `ExecutionOrigin.SCHEDULER` and short per-candidate sessions. #122 removed the temporary `WorkspaceService` facade and the abandoned pre-triage persistence contract. The scheduler does not query Workspace ORM models or call PNCP transport directly.

## 2026-09-28 drain-to-idle amendment

#169 supersedes the permanent polling lifecycle while preserving continuous hydration whenever the backend is awake. #170 implements one reconstructible coordinator whose public lifecycle is `draining`, `idle_complete`, or `idle_deferred`. A monotonic wake generation protects the final empty-check transition so committed work or a Workspace-priority change cannot be lost.

Queue construction performs local-only Procurement state inspection. `FRESH` and authoritative `EMPTY` resources are satisfied; missing, stale, and prior failed resources become eligible only inside a naturally woken drain. Exhausted failures are persisted by Procurement and deferred for the current drain session, while healthy work continues. A later natural wake creates a new session and may retry those failures; time passing or a cached resource becoming stale never schedules a wake by itself.

The 70/15/15 policy is deterministic and dynamic across metadata/items/contratação file metadata, Atas, and Contratos. It uses satisfied coverage to choose the largest weighted deficit, with stable track ties, then prefers never-attempted work and the established natural candidate order. The ratio controls ordering only: an exhausted track never prevents the others from finishing. The active Workspace drains before inactive Workspaces, which retain the existing global recency order.

The coordinator never terminates FastAPI and never calls Railway scaling controls. Railway observes the resulting lack of application activity and remains responsible for scale-to-zero.

#171 completes foreground admission without duplicating transport ownership. A foreground Procurement acquisition registers its presence for the duration of the call; background acquisition requests admission before each resource operation. Background I/O that was already admitted continues safely when foreground arrives, but no later background resource starts until all foreground work has finished. The same Procurement interface remains authoritative for cache preference, in-flight coalescing, retry/backoff, `Retry-After`, terminal responses, and shared PNCP cooldown. Foreground HTTP attempts are bounded to one attempt of at most five seconds per PNCP route so an unavailable detail family cannot hold the interactive request for the scheduler's long recovery budget. Active/background hydration retains the configured retry and timeout policy; failed foreground resources remain failed/stale and are eligible again on a later natural wake or explicit retry.

Candidate Dossier passes the current assembly's typed acquisition results, including
ata supplements, into file discovery. Results are reused by resource kind and entity
identity, including failed/stale-with-error outcomes, so another internal stage does
not repeat the same acquisition. This reuse is scoped to one assembly and validates
the contratação identity; another request can retry normally. Unattempted resources
still go through shared Procurement acquisition, including contratação files and
files/complements of known entities. Failure in another resource never prevents a
first independent acquisition. No cache TTL, transport retry or coordinator policy
changes are required.

This replaces the `919a1f2` heuristic that counted two base failures as a systemic
detail-family outage and switched later discovery to local-only. Cumulative review
reproduced healthy documents being skipped; the user approved removing that inference
on 2026-11-02. Multiple failures remain evidence to investigate, not authority to
suppress unrelated endpoints.

#171 also publishes a bounded application contract. `POST /api/hydration/wake` returns only the wake acknowledgement (`started`, `already_running`, or `idle`), lifecycle (`draining`, `idle_complete`, or `idle_deferred`), and drain-session correlation identifier. `GET /api/hydration/status` projects only lifecycle and drain-session correlation for on-demand observability. Neither endpoint creates a heartbeat, timer, or scheduler poll; clients are not required to poll the status route.

## 2026-11-02 focused candidate and scoped recovery amendment

The coordinator keeps an ephemeral `(workspace_id, candidate_id)` focus preference,
matching the existing single active-Workspace model. During a running drain, eligible
resources of that candidate precede the ordinary active-Workspace selection. A failed
focused work unit yields its special preference for the remainder of that session;
failed resources remain deferred and ordinary 70/15/15 selection continues. A healthy
focused candidate can finish its eligible resources first. Selection changes affect
the next decision; admitted I/O is not cancelled.

`PUT /api/workspace/{workspace_id}/candidate/{candidate_id}/hydration-focus` accepts
`{"active": true|false}` after a scoped, authorized local candidate read. It updates
selection only: it never starts a worker, clears session deferrals, or performs PNCP
I/O. Closing clears only the matching focus. The frontend serializes/coalesces these
best-effort writes so a delayed old close cannot overwrite the new selection. This
is process-local UI preference, not a durable queue or a multi-user presence registry.

2026-11-20 deployment-shape clarification: while hydration runs inside the same
process as the web API, this preference may remain process-local. If hydration is
cut over to the independently sleepable runtime allowed by ADR-014, the same
ephemeral focus/active-Workspace preference may be projected through the shared
PostgreSQL coordination seam so that the separate executor can observe current
priority without waking the web process for each decision. That projection remains
transient and coalesced: it is not canonical Workspace state, not a durable work
queue, not a historical presence log, and not a multi-user presence registry. Newer
focus generations supersede delayed older updates, preserving the existing rule that
an old close cannot clear a newer focus.

Opening/switching cards retains immediate foreground Candidate Dossier acquisition.
Returning to a visible window coalesces `focus` and `visibilitychange` (200 ms) and
retries only the currently open candidate when its projection has failed resources,
section errors, or a request error, and no detail/files request is already running.
The existing cache-aware foreground path preserves healthy data and shared in-flight
acquisition. It does not issue `/hydration/wake` or rearm another candidate's deferred
resources. Fresh/authoritative empty projections do not trigger automatic recovery.
Closing/switching/unmounting cancels pending return handling. A repeated failure
awaits another user event; no periodic recovery timer or global circuit breaker is
introduced. An unchanged open card cannot detect PNCP recovery after the drain stops.

General wakes retain their existing semantics: an active drain reuses its session
without resetting deferrals; a new drain clears session bookkeeping. This amendment
supersedes active-Workspace-only ordering in Decision 3 and the drain amendment above.

## 2026-11-10 PNCP search-summary amendment

The current PNCP Editais search response already carries the lightweight base summary
used by the Workspace browser: contratação identity/title/object, órgão/local,
modalidade, SRP, publication/update dates, estimated and homologated values, and the
budget-secrecy indicator. A normalized Edital discovery occurrence whose payload
contains that current summary schema satisfies the scheduler's first `METADATA`
opportunity while the Procurement metadata resource is still `UNATTEMPTED`.

The coordinator therefore skips that one redundant initial `METADATA` request and
continues warming independent resources such as items, contratação file metadata,
atas and contratos. Ata-only parents and legacy/sparse Edital occurrences still
hydrate `METADATA` as before. Existing `STALE`/`FAILED` metadata keeps the established
refresh/retry semantics, and focused Candidate Dossier/detail reads may still request
`METADATA` through Procurement when they need the authoritative detail resource.

This is a source-capability optimization, not a new cache authority: the search
snapshot remains discovery provenance, while Procurement continues to own detailed
resource acquisition, freshness and retry behavior.

## Consequences

- **Positive:** Workspace data continues warming automatically while the backend is awake, with active-Workspace priority and reconstructible progress from canonical Workspace and Procurement state. The 3-stage pacing logic remains centralized in the coordinator, and idle owns no scheduler polling loop or timer.
- **Tradeoff:** An active drain still owns one daemon worker, and process termination can discard in-flight work. This is acceptable because the database and Procurement cache remain authoritative and a later natural wake reconstructs pending work instead of relying on a durable scheduler queue.
- **Migration:** `prefetch_candidate_values_sequential` callers must be updated to not call it (the scheduler picks up the work). The `arquivos_fetched_at` column and `source_type` on `CacheContratacao` require ALTER TABLE statements in `inicializar_banco()`.
