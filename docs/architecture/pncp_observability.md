# PNCP observability

PNCP observability is split across the existing Procurement seams. `ProcurementAcquisition`
emits one final acquisition event per requested resource. `PNCPMetadataTransport` binds the
normalized `ResourceKind` operation to the current acquisition context. `PNCPClient` emits
request-attempt and cooldown events from its shared retry loop. Foreground routes use one
attempt capped at five seconds, while active/background hydration retains the configured
retry/backoff budget; all execution classes keep the same process-wide cooldown semantics.
Candidate Dossier reuses typed resource/entity results from earlier stages of the same
assembly, including failures and ata supplements, instead of reacquiring them. Resources
not yet attempted remain eligible, including contratação files and files of known related
entities, even when other endpoints fail. Another request is a new acquisition opportunity.
This supersedes the two-failure local-only heuristic from `919a1f2`, which incorrectly
skipped healthy independent documents. No systemic-outage classification gates acquisition.

The internal contract is `PNCPEvent` plus `PNCPEventSink` in
`app.integrations.pncp_observability`. Production uses `LoggingPNCPEventSink`, which writes a
single JSON object per event. Tests can inject `MemoryPNCPEventRecorder`; clocks, sleepers and
acquisition correlation-id factories are independently replaceable.

| Event | Meaning |
| --- | --- |
| `pncp.acquisition.completed` | Final cache/remote acquisition result, including `ResourceKind`, `ExecutionClass`, cache outcome, latency and final resource state. |
| `pncp.remote.attempt` | One HTTP attempt, including normalized operation, attempt number, outcome, status/category, retryability and latency. |
| `pncp.remote.cooldown` | A 429/`Retry-After` cooldown scheduled or an existing shared cooldown actually waited. |

Events may contain only normalized low-cardinality operation/resource names, technical
correlation ids, timing, status/category and state fields. They never contain PNCP control
numbers, entity ids, credentials, headers, request/response bodies, document text, complete
responses, full URLs, query strings or raw exception messages. Public search failures expose
the stable value `pncp_request_failed` instead of the underlying transport exception text.

Observability is best-effort: a failing sink is isolated and cannot change cache, retry,
backoff, cooldown or acquisition outcomes.

## Failure and absence semantics (2026-11-02)

Open-card recovery follows ADR-003's focused-candidate amendment: local focus updates
change ordering without PNCP I/O or a general wake. Window return retries the failed
open candidate through the existing foreground Dossier path, so its attempts remain
observable with the same `foreground` execution class. A failed prioritized background
unit yields the special focus preference for its drain session, while other resources
continue through ordinary selection. This is not a global provider-outage classifier:
503 and timeout still use existing transport retry/error semantics, and another
candidate's success remains independent. Regressions cover coordinator ordering,
deferral preservation, scoped focus HTTP access and coalesced window-return recovery.

All PNCP entry points preserve transport, HTTP and payload failures. Compatibility
collection methods delegate to their strict counterparts rather than returning `[]`
on exception. Search retains the public `pncp_request_failed` error envelope;
malformed HTTP 200 payloads also produce that error. Collections accept validated
lists (including empty lists), HTTP 204, and supported HTTP 404 absence responses.

A missing fallback route cannot establish absence after the preferred route failed.
Metadata/items and document downloads preserve that failure unless another route
actually succeeds. A failed later contract page cannot commit a partial collection
as complete. Foreground requests spend at most one five-second attempt per route so
the UI receives partial failed/stale state promptly. Active/background hydration keeps
the configured retry limits and backoff. The shared 429 cooldown applies to all callers.

Successful nonempty resources retain their existing TTL (90 days by default).
Successful empty resources have a separate five-minute TTL, capped by the normal
TTL, so prior false-empty records and later publication can recover on ordinary
hydration without deleting cache rows or Workspace data. This TTL is a freshness
policy, not a provider recovery deadline or an unbounded retry loop. Failed refreshes
preserve previously acquired facts as stale; no previous facts means failed.
The background coordinator records successful resources for the current drain so
their expiry cannot requeue them indefinitely or starve another Workspace. A later
wake clears this session bookkeeping and can refresh them again.

The detail UI shows an unknown count for unavailable empty sections, keeps the
failure visible and offers an explicit retry. Confirmed empty sections still show
zero; known totals survive projection truncation. Retrying the same candidate
retains prior facts/errors during request failure. Buffered document downloads try
alternative routes after body-read failure; streaming failures propagate. ZIPs keep
available documents and record failed downloads in `omitted_files.json` with a safe
reason. Regression coverage lives in `backend/tests/test_pncp_outage_semantics.py` and
`frontend/src/components/PreviewPanel.test.jsx`.
