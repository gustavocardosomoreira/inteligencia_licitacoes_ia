# Frontend Architecture & PNCP Design System

`date`: `2026-08-05`
`status`: `ACTIVE CANONICAL REFERENCE`

> **Canonical Technical Reference** detailing `@assistant-ui/react` runtime integration, client-side tool DOM event listeners, and PNCP Design System style tokens for **Inteligência de Licitações IA**.

---

## 1. Full Frontend/Backend Architecture Diagram

```text
┌─────────────────────────────────────────────────────────────────────────────────┐
│                                FRONTEND (React)                                 │
│                                                                                 │
│   ┌─────────────────────────────────────────────────────────────────────────┐   │
│   │                 PAINEL UNIFICADO DE CHAT / AGENTE MAESTRO               │   │
│   │                 (Powered by @assistant-ui/react Full Mode)               │   │
│   │                                                                         │   │
│   │  • Floating Command Bar (Rodapé Central - Layout Ideia 4)               │   │
│   │  • Modal Glassmorphic de Checkpoint HITL (Pop-up Central)               │   │
│   │  • Accordion <Reasoning> (Passos de pensamento do agente colapsados)    │   │
│   │  • Respostas limpas com tabelas Markdown (sem JSON bruto)               │   │
│   │  • Histórico de conversa hidratado (via GET/PUT /api/workspaces/id/chat)│   │
│   │  • Client Tool Calls (Fire-and-Forget: destaque, filtros ao vivo, scroll)│   │
│   └────────────────────────────────────┬────────────────────────────────────┘   │
│                                        │                                        │
│   ┌────────────────────────────────────┴────────────────────────────────────┐   │
│   │                      FILA DE CONTRATAÇÕES (100vh)                         │   │
│   │                                                                         │   │
│   │  • Accordion Tabela de Itens/Especificações Extraída por IA (Card)      │   │
│   │  • Botão de Análise Profunda Sob Demanda (🔬 Análise no Card)            │   │
│   └─────────────────────────────────────────────────────────────────────────┘   │
└────────────────────────────────────────┬────────────────────────────────────────┘
                                         │  (SSE Streaming & REST)
                                         ▼
┌─────────────────────────────────────────────────────────────────────────────────┐
│                                BACKEND (FastAPI)                                │
│                                                                                 │
│   ┌─────────────────────────────────────────────────────────────────────────┐   │
│   │                 HARNESS AGÊNTICO SDK google.antigravity                     │   │
│   │                                                                         │   │
│   │  • MaestroAgentService (stream_run(), hitl_state_json, SQLiteSession)   │   │
│   │  • RouterLLM (Tiers: maestro para Gemini Pro, worker para Gemini Flash) │   │
│   │  • Auto-aprovação Silenciosa (Score >= 0.80 / MATCH 100%)               │   │
│   │  • Tool HITL Agêntica (solicitar_decisao_usuario para < 80% ou escassez) │   │
│   │  • NotebookLM & PyPDF Local Analysis Tools                              │   │
│   └─────────────────────────────────────────────────────────────────────────┘   │
└─────────────────────────────────────────────────────────────────────────────────┘
```

---

## 2. `@assistant-ui/react` Runtime Integration (`MaestroRuntimeAdapter.js`)

The frontend adapter consumes generic `AgentEvent` values from the EventSource SSE stream and manages `@assistant-ui/react` thread state:

- **`useExternalStoreRuntime`**: Binds `messages`, `isRunning`, `onNew: onNewMessage` to the Assistant UI runtime provider (`<AssistantRuntimeProvider runtime={runtime}>`).
- **Status Objects**: Every message in state carries `status: { type: 'complete' }` (or `status: { type: 'in_progress' }` while streaming).
- **Reasoning Accordion**: Thinking traces (`thought` / `raciocinio` events) are rendered in a collapsible `<Reasoning>` block.
- **Thread Persistence**: Conversation thread hydrated on workspace load via `GET /api/workspace/{id}/chat` and updated via `PUT /api/workspace/{id}/chat`.
- **Stateless Resumption (`resumeCheckpoint`)**: Calls `POST /api/workspace/{id}/deep_analysis/resume` with user choice payloads to reconnect to the stream.

---

## 3. Client Tool Calls Specification (Browser Side-Effects)

Tools called by the agent emit browser DOM events (`CustomEvent`) without blocking backend execution:

| Client Tool | Event Dispatched | Browser UI Side Effect |
| :--- | :--- | :--- |
| `destacar_candidato(id)` | `maestro:destacar_candidato` | Applies temporary CSS highlight elevation to target candidate card in queue. |
| `salvar_analise(id, dict)` | `maestro:candidato_analisado` | Triggers real-time update of candidate card accordion specification tables. |
| `filtrar_lista(texto)` | `maestro:filtrar_lista` | Filters `CandidateQueue.jsx` list in real-time based on agent filter string. |
| `rolar_para_card(id)` | `maestro:rolar_para_card` | Smooth scrolls candidate queue container to center target candidate card. |

---

## 4. Responsibility Matrix: Antigravity SDK vs `@assistant-ui/react`

| Camada | Tecnologia | Responsabilidade |
| :--- | :--- | :--- |
| **Backend & Orquestração** | **`google.antigravity` SDK** | Roteamento de modelos (`RouterLLM`), gerenciamento de `thoughts`, `tool_calls`, `compaction_threshold` (50k tokens), `sdk_conversation_id`, auto-aprovação ($\ge 0.80$), ferramenta de HITL agêntico (`solicitar_decisao_usuario`), integração NotebookLM e cálculo estatístico do Art. 23. |
| **Frontend & Interface** | **`@assistant-ui/react` (Full Mode)** | Renderização da janela de chat, layout Floating Command Bar + Modal Glassmorphic, auto-scroll sem overflow, accordion `<Reasoning>`, tabelas Markdown responsivas, botões HITL e Client Tool Calls no browser. |

---

## 5. PNCP Design System & Style Tokens

### Typography & Tokens
- **UI Headings & Body**: `Raleway` font family (`font-family: "Raleway", sans-serif`).
- **Code, Metadata & Prices**: `Inconsolata` font family (`font-family: var(--font-mono)`).
- **Official PNCP Palette**:
  - Deep Navy Blue (Primary actions, headings): `#003366` / `#1B365D`
  - Slate Gray (Cards background, borders): `#f8fafc` / `#475569` / `#cbd5e1`
  - Emerald Green (Success, high similarity): `#059669`
  - Amber (Warnings, sigiloso, hitl pending): `#d97706`

### Candidate Cards (`CandidateCard.jsx`)
- **Full Object Description**: Display complete, unclipped procurement object descriptions in continuous paragraph text with bold label headers (`Objeto:`).
- **Interactive Tooltips**: Action buttons feature hover tooltips detailing precise functions (*"🔬 Executar Análise Profunda neste edital"*, *"Ver Detalhes do Edital e Links PNCP"*).
