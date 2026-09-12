# Historical Legacy Maestro Workflow Architecture (Procedural Pipeline)

> [!WARNING]
> **Status: HISTORICAL IMPLEMENTATION BASELINE.** This document captures retired
> procedural behavior that existed before the AGY-based Maestro and modular backend.
> It is retained only for regression archaeology. Auto-approval, fixed batches,
> NotebookLM-first routing, legacy pre-triage, and the states below are not target
> requirements. Resume current work from
> [`../handoffs/wave2-final-handoff.md`](../handoffs/wave2-final-handoff.md).

## 1. Full Flow Diagram

The legacy `run_analysis()` function is an async generator that orchestrates the pipeline, yielding specific SSE events at each step:

```mermaid
flowchart TD
    Start[User Clicks 'Pesquisa Completa'] --> V(Fase 1: Varredura Rápida)
    V --> Q{ALTO >= 3?}
    
    Q -- Yes (Auto-Approve) --> D
    Q -- No --> C1[HITL Checkpoint 1]
    
    C1 --> |User Chooses: expandir / redirecionar| D(Fase 2: Análise Profunda)
    C1 --> |User Chooses: parar| End[Stop]
    
    D --> Loop[Iterate over Top N Candidates]
    Loop --> |For each cand| S[destacar_candidato]
    S --> A[analisar_candidato_individual]
    
    A --> R{Has NotebookLM?}
    R -- Yes --> NBLM[NotebookLMDeepAnalysisTool]
    R -- No / Fallback --> Local[LocalDeepAnalysisTool]
    
    NBLM --> SaveDB[(Save JSON to DB)]
    Local --> SaveDB
    
    SaveDB --> Emit[Yield 'candidato' event]
    
    Emit --> BatchCheck{Analisados % 10 == 0?}
    BatchCheck -- Yes --> C2[HITL Batch Checkpoint]
    C2 --> |continue| Loop
    C2 --> |parar| Finish
    
    BatchCheck -- No --> Loop
    
    Loop --> |Exhausted| Finish[Yield 'concluido' event]
```

## 2. Decision Logic

- **Auto-Approval Quorum (Art. 23)**: In Fase 1, the system checks how many candidates have a potential of "ALTO" (meaning they have attached technical documents). If `ALTO >= 3`, the pipeline *skips* Checkpoint 1 completely to run unattended.
- **Batch Checkpoints**: During Fase 2, the pipeline pauses every 10 candidates. It yields a `checkpoint` event and waits up to 600s on an `asyncio.Queue` for the user to decide whether to continue, redirect the search, or stop.
- **Fallback Logic**: When calling `analisar_candidato_individual`, the pipeline attempts to route to NotebookLM. If NotebookLM is unavailable, or if it returns an `"erro"` status (e.g. rate limits or parsing failure), it automatically falls back to `LocalDeepAnalysisTool`.

## 3. Tool Routing & Micro-Skills

The `LocalDeepAnalysisTool` orchestrates 4 sequential micro-skills executed by the `worker_llm`. It feeds a truncated document (`texto_documento[:20000]`) through LangChain pipes:

1. **`analisar_escopo`**: Extracts the general scope of the document.
2. **`extrair_precos`**: Extracts price tables.
3. **`comparar_specs`**: Compares the document text against the reference criteria (`criterio_completo`).
4. **`avaliar_compatibilidade`**: Takes the outputs of the previous 3 micro-skills and grades the final compatibility.

## 4. SSE Event Protocol

The legacy pipeline yielded raw dictionaries that the frontend consumed directly as Server-Sent Events (SSE):

- `iniciando`: Triggered at phase boundaries.
- `raciocinio`: Fake thought stream to keep the user engaged.
- `tool_call`: Pushed fire-and-forget UI updates (e.g. `destacar_candidato(id)`).
- `varredura`: Output of Fase 1 containing the `resumo_potenciais`.
- `checkpoint`: Paused the generator. Supplied an ID (e.g. `cp1`), a message, and a list of options (e.g., `["expandir", "parar"]`).
- `analisando`: Indicated which candidate was currently being evaluated (for progress bars).
- `candidato`: The final output payload of a candidate analysis, containing the structured JSON or error.
- `concluido`: Sent when the pipeline finished.
- `erro`: Sent on fatal exceptions.

## 5. State Transitions

The database model `WorkspaceCandidate` tracked progress through the pipeline:
1. `pending` (or NULL): Pre-pipeline.
2. `scanned`: Set after Fase 1 (Varredura Rápida) assigns a `potencial_aprofundamento` (ALTO/MÉDIO/BAIXO).
3. `analyzed`: Set after Fase 2 successfully saves `analise_profunda_json`.
4. `failed`: Set if Fase 2 throws an exception or fails both NotebookLM and Local fallbacks.
