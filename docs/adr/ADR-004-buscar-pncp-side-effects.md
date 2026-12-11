# ADR-004 — PNCP expansion searches, deduplicates, and incorporates

`pncp_expandir` queries the PNCP and, by default, deduplicates and incorporates new results into the Workspace. It returns the outcome in a receipt. With `incorporar=false`, it queries the PNCP without incorporating results.

The default keeps query and incorporation in one operation once the scope of the expansion is decided.

## User direction and Maestro responsibility

An explicit user request to expand is interpreted by Maestro as part of the
current turn. Maestro also decides, from the user's intent and the research
state, when an expansion should proceed directly and when the native HITL
interaction is appropriate. That behavioral policy and its frequency belong
to #192. `pncp_expandir` itself adds no authorization checkpoint: it
deterministically applies its arguments and the Workspace's access permissions.

## Considered Options

- **Search + dedup + ingest** (chosen) — tool mutates the workspace, returns summary of what was added
- **Search only** — tool returns results, agent/user decides ingestion separately
