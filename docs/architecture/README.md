# Architecture & System Navigation

This directory documents the core architectural pillars, agent skill specifications, and system design for **Inteligência de Licitações IA**.

## End-to-End System Pipeline

```mermaid
flowchart TD
    A["User Search Query / TR Input"] --> B["Quad-Query Expansion Engine"]
    B --> C["PNCP API & Atas RP Integration"]
    C --> D["Candidate Pool Ingestion"]
    
    subgraph PreTriage ["Phase 1: Pre-Triage"]
        D --> E{"HelBERT Engine (Threshold 0.10 - 0.35)"}
        E -->|Discard| F["Filtered Out"]
        E -->|Candidate Match| G["Batch SLM Pre-Triage (Gemini Flash)"]
    end

    subgraph DeepAnalysis ["Phase 2: Deep Analysis (Agentic)"]
        G --> H["Document Extraction (.pdf, .zip, .7z)"]
        H --> I["Agent Orchestrator & Subagents"]
        I --> J["NotebookLM / Custom RAG Engine"]
    end

    subgraph Output ["Phase 3: Consolidated Synthesis"]
        J --> K["Market Research Report (Excel Art. 23 / PDF / JSON)"]
    end
```

---

## Directory Navigation

### 1. Core Architectural Philosophies (`docs/architecture/philosophies/`)
The 3 structural pillars governing system design:
- [Philosophy 1: Custom Vector RAG](file:///home/gustavo/Documentos/Antigravity%20Projects/inteligencia_licitacoes_ia/docs/architecture/philosophies/philosophy_1_custom_vector_rag.md) — Custom in-memory vector indexing over third-party vector databases.
- [Philosophy 2: Agentic Map-Reduce](file:///home/gustavo/Documentos/Antigravity%20Projects/inteligencia_licitacoes_ia/docs/architecture/philosophies/philosophy_2_agentic_map_reduce.md) — Partitioning document analysis across subagent workers with orchestrator synthesis.
- [Philosophy 3: NotebookLM Integration](file:///home/gustavo/Documentos/Antigravity%20Projects/inteligencia_licitacoes_ia/docs/architecture/philosophies/philosophy_3_notebooklm.md) — Hybrid routing between local workers and NotebookLM file API.

### 2. Agent Micro-Skills (`docs/architecture/agent_skills/`)
Prompts and specifications for agent tools:
- [analisar_tr_orgao](file:///home/gustavo/Documentos/Antigravity%20Projects/inteligencia_licitacoes_ia/docs/architecture/agent_skills/analisar_tr_orgao.md) — Agent skill prompt for extracting object definitions, quantities, and criteria from the user's Termo de Referência (TR).

### 3. Historical Investigations & Benchmarks (`docs/architecture/historical/` & `docs/benchmarks/`)
Past research notes and active benchmark suites:
- **Active Benchmarks**:
  - [Pre-Triage Batching Benchmark](file:///home/gustavo/Documentos/Antigravity%20Projects/inteligencia_licitacoes_ia/docs/benchmarks/pre_triage_batching.md)
  - [helBERT vs. Ground Truth Benchmark](file:///home/gustavo/Documentos/Antigravity%20Projects/inteligencia_licitacoes_ia/docs/benchmarks/helbert_vs_ground_truth.md)
- **Historical Research**:
  - [benchmark_filtragem_semantica.md](file:///home/gustavo/Documentos/Antigravity%20Projects/inteligencia_licitacoes_ia/docs/architecture/historical/benchmark_filtragem_semantica.md)
  - [pncp_search_behavior.md](file:///home/gustavo/Documentos/Antigravity%20Projects/inteligencia_licitacoes_ia/docs/architecture/historical/pncp_search_behavior.md)
  - [analise_profunda_feature_v1.md](file:///home/gustavo/Documentos/Antigravity%20Projects/inteligencia_licitacoes_ia/docs/architecture/historical/analise_profunda_feature_v1.md)
