# PNCP observability

PNCP observability is split across the existing Procurement seams. `ProcurementAcquisition`
emits one final acquisition event per requested resource. `PNCPMetadataTransport` binds the
normalized `ResourceKind` operation to the current acquisition context. `PNCPClient` emits
request-attempt and cooldown events from its shared retry loop, so every remote route keeps
the same retry, backoff and process-wide cooldown policy.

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
