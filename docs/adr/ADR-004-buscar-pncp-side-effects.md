# buscar_pncp performs search, deduplication, and ingestion

The `buscar_pncp` domain tool was originally scoped as search-only — return results, let the agent or user decide what to ingest. We decided instead that the tool should also deduplicate against existing workspace candidates and automatically ingest new results.

The alternative (search-only, agent presents results, user picks which to ingest) would add a tedious HITL round-trip after the user already approved expanding the search. The user's decision point is the HITL checkpoint *before* `buscar_pncp` is called — not after.

## 2026-09-12 clarification: explicit user direction is the decision

When the user's current chat instruction or direct UI action explicitly requests the
query/pagination expansion, that instruction already supplies the pre-write decision;
the agent must not ask the same question again through
`solicitar_decisao_usuario`. When Maestro proposes a material expansion autonomously,
it still opens a Research Decision Request and waits for acceptance before calling
`buscar_pncp`. In both paths, authorization precedes ingestion and there is no second
selection round-trip after deduplication.

## Considered Options

- **Search + dedup + ingest** (chosen) — tool mutates the workspace, returns summary of what was added
- **Search only** — tool returns results, agent/user decides ingestion separately

## Consequences

- `buscar_pncp` is the only domain tool that writes to the workspace besides `salvar_analise`. Future tools that ingest candidates should follow the same pattern: dedup first, then insert.
- Autonomous agent expansion must obtain a Research Decision Request before
  `buscar_pncp`; an explicit current user instruction/UI action already satisfies
  that decision. The tool never asks for confirmation internally.
