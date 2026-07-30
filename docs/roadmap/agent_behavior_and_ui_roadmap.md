# 🧭 Wayfinder Roadmap: Agent Behavior & PNCP Visual Alignment

> **Canonical Strategy Document** for the evolution of the Maestro Agent and UI in **Inteligencia de Licitações IA**.

---

## 1. Agent Behavior Strategy: Proactive, Intelligent & Unobtrusive

### Principles
1. **Plan-Before-Act**: The agent must never jump straight into expensive document scans or API spams without evaluating available workspace metadata first. For tasks involving $>5$ candidates, it formulates a brief plan and presents it to the user.
2. **Proactive Intelligence**: The agent continuously monitors procurement patterns (e.g. unit price dispersion across states, missing SLAs, contract renewals) and offers **1-click contextual action chips** (e.g., *"Verificar SLA predominante"*, *"Corrigir inflação por IPCA"*).
3. **Unobtrusive Feedback**: The agent works silently in the background, emitting micro-updates through unidimensional Client Tool Calls (`destacar_candidato`, `filtrar_lista`, `rolar_para_card`) and inline thoughts without interrupting user navigation.
4. **Structured API First, PDF Second**: High-fidelity structured PNCP endpoints (`/itens` line items and `/resultados` winning bid execution prices) are queried first. Unstructured PDF documents are analyzed only when structured data is incomplete.

### Technical Architecture (`google-antigravity` SDK L2)
- **Harness**: Adopt native SDK Layer 2 `Conversation` (`agent.chat()`) for state tracking, CoT reasoning streaming, and 50,000 token auto-compaction.
- **Model Backend**: Currently routes via `RouterLLM` / `LocalOpenAIAgentConfig`. Future phase migrates to a LiteLLM Proxy server (`http://localhost:4000/v1`).
- **Model-Agnostic Deep Research**: Instead of web-only weights models, implement a **tool-native ReAct research loop** (inspired by StepDeepResearch & deer-flow) using general API models (Gemini Flash/Pro, Claude 3.5, GPT-4o) operating over local files and `licinexus` MCP tools.

---

## 1.5 Confirmed Maestro System Prompt Specification (`/grill-me` Output)

*Doc: [docs/architecture/maestro_agent_prompt_spec.md](file:///c:/Users/gusta/Documents/Antigravity%20Projects/inteligencia_licitacoes_ia/docs/architecture/maestro_agent_prompt_spec.md)*

1. **Persona & Tone**: Consultor Técnico-Jurídico em Licitações Públicas (Lei 14.133/2021 / Art. 23). Objective, concise, zero conversational filler.
2. **Core Function**: Factual Extraction & Audit Compiler operating autonomously on high-potential candidates (`ALTO`).
3. **Data Delivery**: Dual-payload tool return `salvar_analise_candidato(candidato_id, itens_tabela, valores_estimados, specs_tecnicas, grau_compatibilidade)` updating SQLite DB + populating UI card accordions.
4. **Audit Safety**: Strict non-hallucination flagging (`valores_encontrados: false`, `status: "parcial_sem_preco"`), excluding incomplete candidates from Art. 23 statistical calculations.
5. **UI Progress**: Unobtrusive micro-feedback loop (`destacar_candidato`, thin queue progress bar, single collapsible `<Reasoning>` step per item).

---

## 2. PNCP Visual Theme & User Experience Overhaul

### Primary UI Requirements
1. **Official PNCP Portal Styling (`https://pncp.gov.br/app/editais`)**:
   - Adopt official PNCP color palette (deep navy blue `#003366` / `#1B365D`, slate grays `#475569`, status emeralds `#059669`, warning ambers `#D97706`).
   - Standardize typography (clean sans-serif / Inter / Rawline style) matching federal procurement portals.
2. **Maestro Agent UI Visibility**:
   - Change Maestro UI from a hidden floating pill to **visible and expanded by default** on workspace load.
3. **Interactive Hover Tooltips**:
   - Add mouse hover tooltips to every interactive button detailing its specific function (e.g. *"🔬 Executar Análise Profunda neste edital"*, *"🚩 Sinalizar como Relevante"*).
4. **Full Contratação Description Display**:
   - Remove truncated text line-clamps from candidate cards; display complete, unclipped procurement object descriptions with clean formatting.
5. **UI Flare, Micro-Animations & Micro-Interactions**:
   - Add smooth CSS card elevations on hover, glassmorphic backdrop filters, status badge pulses, dynamic list transitions, and fluid drawer animations.
6. **Interface Simplification (Future)**:
   - Consolidate secondary buttons into a streamlined action bar with fewer, high-use primary buttons.

---

## 3. Wayfinder Map & Decision Index

| Decision / Feature | Target Component | Priority | Status |
|:---|:---|:---|:---|
| **SDK L2 Adoption** | `backend/app/services/maestro_agent.py` | High | Approved (Phase 1) |
| **PNCP Theme Alignment** | `frontend/src/index.css` & Components | High | Next Sprint |
| **Maestro UI Visible by Default** | `frontend/src/components/AgentChatWindow.jsx` | High | Next Sprint |
| **Button Tooltips** | Frontend UI Components | Medium | Next Sprint |
| **Full Description Text** | `frontend/src/components/CandidateCard.jsx` | High | Next Sprint |
| **Plan-Before-Act Skill** | `backend/app/skills/planejar_pesquisa.md` | Medium | Phase 2 |
| **Structured PNCP Items/Results** | `backend/app/services/ingestion.py` & MCP | High | Phase 2 |
| **Model-Agnostic Deep Research** | `backend/app/services/deep_analysis_tools.py` | High | Phase 3 |
