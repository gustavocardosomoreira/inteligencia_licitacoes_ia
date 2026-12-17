# Architecture & System Navigation

This directory documents the core technical architecture pillars, system specifications, and design history for **Inteligência de Licitações IA**.

Implementation order is not inferred from this directory. Resume from the
[sole current handoff](../handoffs/wave2-final-handoff.md), then use active specs and
accepted ADRs linked there. Files explicitly marked historical, superseded, delivered,
or non-normative preserve context only.

---

## Active System Architecture

```mermaid
flowchart TB
    subgraph Ingestion ["Phase 1: Descoberta & Ingestão"]
        A["User Search Query / TR Input"] --> B["Quad-Query Expansion Engine"]
        B --> C["PNCP API & Atas RP Ingestion"]
        C --> D["Candidate Pool Ingestion"]
    end

    subgraph SDKAgent ["Phase 2: Adaptive Agentic Investigation (google.antigravity SDK)"]
        D --> DIR["Queryable Workspace Directory"]
        DIR --> SNAP["Bounded root-turn snapshot"]
        SNAP --> I["🎯 Maestro Agent (AGY SDK)<br/>revisioned research referential"]
        I -->|Canonical reads| DIR
        I --> INV["Investigation<br/>question, progress, gaps, outcomes"]
        I -->|Read canonical source| LD["ler_documento → source_ref + passages"]
        LD -->|Interpret| INTP["Maestro / AGY child"]
        INV -->|Long / multi-step work| CHILD["Resumable child trajectory(s)"]
        I -->|Resume canonical state| Q["consultar_pesquisa_precos(target)"]
        INTP -->|Deterministic admission| EX["registrar_observacao_preco(source_ref, passages)"]
        EX -->|Revisioned target comparability| RC["registrar_comparabilidade_preco(observation_id, target)"]
        I -->|Persistence| SV["salvar_analise(candidate_id, analise_dict)"]
    end

    subgraph Evaluation ["Phase 3: Quorum Evaluation & HITL Protocol"]
        RC --> EVAL{"Evidence Eligibility & Sample Check"}
        EVAL -->|Target 5 / minimum 3 with limitation| RPT["Freeze sample and report"]
        EVAL -->|Exhaustion / material decision| HITL["Research Decision Request"]
        EVAL -->|Reusable supported finding| LP["Non-blocking Learning Proposal"]
        
        SV --> SSE["📡 Safe normalized AgentEvents"]
        HITL --> SSE
        LP --> SSE
    end
```

---

## Directory Navigation

### 1. Canonical Technical Architecture References
- **[backend_modular_refactor_spec.md](./backend_modular_refactor_spec.md)**: Implemented modular backend target and acceptance criteria. [ADR-014](../adr/ADR-014-modular-backend-and-incremental-extraction.md) records ownership and trade-offs; the [ticket breakdown](./backend_modular_refactor_tickets.md) records the completed migration trail.
- **[backend_runtime_cost_and_hydration_split_spec.md](./backend_runtime_cost_and_hydration_split_spec.md)**: Delivered Python runtime split: four-service Railway configuration, independent API/hydrator sleep, measured footprint, ownership and rollback. Go remains conditional on new cost evidence.
- **[postgres_sleep_transition_plan.md](./postgres_sleep_transition_plan.md)**: Implemented PostgreSQL recovery contract, database-consumer inventory, bounded retry, ownership, T01–T18 acceptance and rollback. Deployment work is closed; later fixes remain local and operational/economic acceptance is unverified. Dated evidence is in [the validation record](../research/postgres_sleep_validation.md).
- **[candidate_dossier_spec.md](./candidate_dossier_spec.md)**: Implemented contract for the canonical focused candidate read model, its Focus Packet/tool/HTTP projections, archive-manifest query, ownership rules, and consistency semantics. Delivered by [#127](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/127) / PR #140.
- **[deep_analysis_investigation.md](./deep_analysis_investigation.md)**: Accepted high-level behavior for adaptive Investigations, resumable/replaceable child trajectories, checkpoints, evidence admission, Research Artifacts, Workspace-first UX, and active-turn steering. Tracked by [#94](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/94).
- **[deep_analysis_investigation_engineering_spec.md](./deep_analysis_investigation_engineering_spec.md)**: Medium-level #94 engineering contract for ownership/persistence, provider trajectory continuation, semantic checkpoints, capability-owned evidence admission, active-turn steering, deletion/recovery and evals. The [implementation trail](./deep_analysis_investigation_tickets.md) is the seven-ticket sequence #147, #152, #148, #149, #153, #150, #151.
- **[system_architecture.md](file:///E:/gusta/Antigravity%20Projects/inteligencia_licitacoes_ia/docs/architecture/system_architecture.md)**: End-to-end system execution pipeline flowchart, `google.antigravity` SDK 3-layer architecture breakdown, RouterLLM / LiteLLM multi-provider configuration, `AgentProtocol` seam, and machine-readable skill registry.
- **[domain_and_hitl_protocol.md](file:///E:/gusta/Antigravity%20Projects/inteligencia_licitacoes_ia/docs/architecture/domain_and_hitl_protocol.md)**: Domain Tool Catalog, current persistence payload, item-level evidence rules (default target 5, explicit user target override, minimum 3 with limitation), homologated-first policy, and supported AGY interaction/cancellation protocol.
- **[frontend_architecture.md](file:///E:/gusta/Antigravity%20Projects/inteligencia_licitacoes_ia/docs/architecture/frontend_architecture.md)**: Full ASCII Frontend/Backend architecture diagram, `@assistant-ui/react` runtime integration (`MaestroRuntimeAdapter.js`), Client Tool DOM events (`destacar_candidato`, `salvar_analise`, `filtrar_lista`), responsibility matrix, and PNCP Design System style tokens (`Raleway` font, navy `#003366`, slate `#f8fafc`).
- **[maestro_workspace_intelligence.md](file:///E:/gusta/Antigravity%20Projects/inteligencia_licitacoes_ia/docs/architecture/maestro_workspace_intelligence.md)**: Canonical Maestro workspace-awareness, revisioned referential, turn snapshot and canonical reads, UI intent, candidate-state, price-evidence, benchmark-planning, file-manifest, and memory rules.
- **[ADR-015](../adr/ADR-015-workspace-knowledge-capture-and-memory-promotion.md)**: Separates automatic Research Finding capture, non-blocking Learning Proposals, user-confirmed Experiential Memory, and blocking Research Decision Requests.
- **[ADR-016](../adr/ADR-016-workspace-first-adaptive-maestro-interaction.md)**: Keeps the PNCP-like candidate browser as the Workspace entry point while chat, focused content, child inspection, safe activity, and steering use one adaptive interaction shell.
- **[catalog_assisted_discovery.md](file:///E:/gusta/Antigravity%20Projects/inteligencia_licitacoes_ia/docs/architecture/catalog_assisted_discovery.md)**: Positive-only CATMAT/CATSER discovery lane, item-level catalog signals, reversible UI lens, code/file provenance, and strict-filter false-negative safeguards.

### Pesquisa de Preços: entrega de 13/11/2026

A fronteira implementada é definida pela
[ADR-005](../adr/ADR-005-deep-module-extraction-evidence-verification.md) e pelo
[protocolo atual de ferramentas](./domain_and_hitl_protocol.md).
A [proposta entregue](./price_research_tools_redesign_proposal.md) e o
[histórico da estabilização](../historical/2026-11-12-maestro-stabilization-checkpoints.md)
preservam o desenho original e o diagnóstico; não são planos de implementação
pendentes. Execução DEV, aceite funcional e pendência de discussão da qualidade
estão no [handoff](../handoffs/wave2-final-handoff.md).

### 2. Historical implementation baseline
- **[legacy_workflow.md](./legacy_workflow.md)**: Historical map of the retired procedural pipeline. It is useful for regression archaeology only and does not define target behavior.

### 3. Architectural Subdirectories
- **`adrs/`**: Architecture Decision Records.
- **`agent_skills/`**: Micro-skill prompt definitions.
- **`philosophies/`**: Design explorations and historical proposals. They are non-normative unless an accepted ADR or active canonical spec explicitly adopts them.
- **`mockups/`**: UI layout wireframe specifications.

### 4. Historical & Superseded Specifications (`docs/architecture/historical/`)
All historical draft specifications carry their original creation date prefix (`YYYY-MM-DD_`) for chronological sorting:
- **[historical/2026-07-20_pncp_search_behavior.md](file:///E:/gusta/Antigravity%20Projects/inteligencia_licitacoes_ia/docs/architecture/historical/2026-07-20_pncp_search_behavior.md)**: Early PNCP search behavior specification (July 20).
- **[historical/2026-07-26_benchmark_filtragem_semantica.md](file:///E:/gusta/Antigravity%20Projects/inteligencia_licitacoes_ia/docs/architecture/historical/2026-07-26_benchmark_filtragem_semantica.md)**: Semantic pre-filtering benchmark findings (July 26).
- **[historical/2026-07-27_analise_profunda_feature_v1.md](file:///E:/gusta/Antigravity%20Projects/inteligencia_licitacoes_ia/docs/architecture/historical/2026-07-27_analise_profunda_feature_v1.md)**: Initial v1 analysis feature draft (July 27).
- **[historical/2026-08-05_sdk_integration.md](file:///E:/gusta/Antigravity%20Projects/inteligencia_licitacoes_ia/docs/architecture/historical/2026-08-05_sdk_integration.md)**: Early 3-layer SDK integration draft (Aug 5).
- **[historical/2026-08-05_maestro_agent_prompt_spec.md](file:///E:/gusta/Antigravity%20Projects/inteligencia_licitacoes_ia/docs/architecture/historical/2026-08-05_maestro_agent_prompt_spec.md)**: Early system prompt specification output from `/grill-me` (Aug 5).
- **[historical/2026-08-05_assistant_ui_architecture.md](file:///E:/gusta/Antigravity%20Projects/inteligencia_licitacoes_ia/docs/architecture/historical/2026-08-05_assistant_ui_architecture.md)**: Initial `@assistant-ui/react` integration draft (Aug 5).
- **[historical/2026-08-05_hybrid_agent_ui_spec.md](file:///E:/gusta/Antigravity%20Projects/inteligencia_licitacoes_ia/docs/architecture/historical/2026-08-05_hybrid_agent_ui_spec.md)**: Initial hybrid UI specification draft (Aug 5).
- **[historical/2026-08-05_ui_layout_redesign_spec.md](file:///E:/gusta/Antigravity%20Projects/inteligencia_licitacoes_ia/docs/architecture/historical/2026-08-05_ui_layout_redesign_spec.md)**: Initial UI redesign layout spec (Aug 5).
