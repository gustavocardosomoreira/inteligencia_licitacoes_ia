# Architecture & System Navigation

This directory documents the core architectural pillars, agent skill specifications, and system design for **Inteligência de Licitações IA**.

## End-to-End System Pipeline

```mermaid
flowchart TD
    A["User Search Query / TR Input"] --> B["Quad-Query Expansion Engine (3 Queries)"]
    B --> C["PNCP API & Atas RP Integration"]
    C --> D["Candidate Pool Ingestion"]
    
    subgraph PreTriage ["Phase 1: SLM Pre-Filtering (Ranking)"]
        D --> E{"Metadados / Regex Filtering"}
        E -->|Candidate Match| G["Batch SLM Pre-Filtering (Gemini Flash)<br/>Reorders list: MATCH / PARTIAL / DISCARD"]
    end

    subgraph DeepAnalysis ["Phase 2: Agentic Deep Analysis (google-antigravity SDK)"]
        G --> H["Document Extraction (.pdf, .zip, .7z)"]
        H --> I["Orchestrator Maestro (sdk_conversation_id)"]
        I -->|Primary Analyst| J["Google NotebookLM Tool"]
        I -->|Fallback Engine| K["LocalDeepAnalysisTool (PyPDF + Flash Workers)"]
    end

    subgraph Evaluation ["Phase 3: Quorum Evaluation & HITL"]
        J --> L{"Similarity Score Evaluation"}
        K --> L
        L -->|Score >= 0.80| M["Auto-Approved Silently<br/>Saved to Candidate Card Accordion"]
        L -->|Score < 0.80 or Quorum < 3| N["HITL Checkpoint Tool<br/>(solicitar_decisao_usuario)"]
    end

    subgraph Output ["Phase 4: Synthesis Report (Art. 23)"]
        M --> O["Market Research Report (Excel 3 Abas / PDF / JSON)"]
    end
```

---

## Directory Navigation

### 1. Core Architectural Philosophies (`docs/architecture/philosophies/`)
- [Philosophy 1: Custom Vector RAG](file:///c:/Users/gusta/Documents/Antigravity%20Projects/inteligencia_licitacoes_ia/docs/architecture/philosophies/philosophy_1_custom_vector_rag.md) — Local PyPDF extraction and worker agents fallback.
- [Philosophy 2: Agentic Map-Reduce](file:///c:/Users/gusta/Documents/Antigravity%20Projects/inteligencia_licitacoes_ia/docs/architecture/philosophies/philosophy_2_agentic_map_reduce.md) — Chunked Map-Reduce query strategy for streaming SSE.
- [Philosophy 3: NotebookLM Integration](file:///c:/Users/gusta/Documents/Antigravity%20Projects/inteligencia_licitacoes_ia/docs/architecture/philosophies/philosophy_3_notebooklm.md) — Primary deep analysis tool using Google NotebookLM RPC API.

### 2. Frontend & UI Redesign Specifications
- [assistant_ui_architecture.md](file:///c:/Users/gusta/Documents/Antigravity%20Projects/inteligencia_licitacoes_ia/docs/architecture/assistant_ui_architecture.md) — Integration architecture of `@assistant-ui/react` Full Mode, unified Maestro agent, and session persistence (`workspace_chats`).
- [ui_layout_redesign_spec.md](file:///c:/Users/gusta/Documents/Antigravity%20Projects/inteligencia_licitacoes_ia/docs/architecture/ui_layout_redesign_spec.md) — UI Specification for **Ideia 4** (Floating Command Bar + Modal Glassmorphic Checkpoint) and preserved Ideia 1 (Drawer).
- [hybrid_agent_ui_spec.md](file:///c:/Users/gusta/Documents/Antigravity%20Projects/inteligencia_licitacoes_ia/docs/architecture/hybrid_agent_ui_spec.md) — Master SPEC for the Hybrid Agentic Application (auto-approval $\ge 80\%$, Fire-and-forget client tool calls, candidate card spec tables).
