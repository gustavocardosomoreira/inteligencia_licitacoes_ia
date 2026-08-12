# buscar_pncp performs search, deduplication, and ingestion

The `buscar_pncp` domain tool was originally scoped as search-only — return results, let the agent or user decide what to ingest. We decided instead that the tool should also deduplicate against existing workspace candidates and automatically ingest new results.

The alternative (search-only, agent presents results, user picks which to ingest) would add a tedious HITL round-trip after the user already approved expanding the search. The user's decision point is the HITL checkpoint *before* `buscar_pncp` is called — not after.

## Considered Options

- **Search + dedup + ingest** (chosen) — tool mutates the workspace, returns summary of what was added
- **Search only** — tool returns results, agent/user decides ingestion separately

## Consequences

- `buscar_pncp` is the only domain tool that writes to the workspace besides `salvar_analise`. Future tools that ingest candidates should follow the same pattern: dedup first, then insert.
- The agent must call `solicitar_decisao_usuario` *before* `buscar_pncp` — the tool does not ask for confirmation internally.
