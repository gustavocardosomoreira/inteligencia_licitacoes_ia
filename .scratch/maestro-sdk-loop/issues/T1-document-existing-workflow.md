# T1 — Document Existing Workflow
Date: 2026-08-05
Type: task

`wayfinder:task` · Unblocked (frontier)

## Question

Before refactoring `MaestroAgentService`, document the complete existing workflow so nothing is lost.

Scope:
1. **Full flow diagram** — Map every step of `run_analysis()`: Varredura Rápida → HITL Checkpoint 1 → candidate filtering → iterative deep analysis → periodic checkpoints → completion.
2. **Decision logic** — Document the auto-approval threshold (≥ 0.80), the quorum check (3+ ALTO = skip HITL), the fallback logic (NotebookLM → Local), the batch checkpoint every 10 candidates.
3. **Tool routing** — How `analisar_candidato_individual` routes to NotebookLM vs. Local, and how the 4 micro-skills (analisar_escopo, extrair_precos, comparar_specs, avaliar_compatibilidade) are sequenced.
4. **SSE event protocol** — Document every event type currently emitted and what the frontend does with each.
5. **State transitions** — How `WorkspaceCandidate.analise_profunda_status` moves through `pending` → `scanned` → `analyzed` / `failed`.

Output: A markdown document in `docs/architecture/` capturing the full workflow, ready to serve as the reference implementation for the new agent's "Pesquisa Completa" behavior.
