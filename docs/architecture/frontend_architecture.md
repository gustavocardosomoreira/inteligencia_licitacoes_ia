# Frontend Architecture & PNCP Design System

`date`: `2026-08-05`
`updated`: `2026-09-15`
`status`: `ACTIVE CANONICAL REFERENCE`

> **Canonical Technical Reference** for the target interaction invariants, the current
> `@assistant-ui/react` integration baseline, client-side view commands, and PNCP
> Design System tokens for **Inteligência de Licitações IA**. Where the implementation
> baseline conflicts with the target section below or accepted ADRs, it is transitional.

---

## 0. Target interaction architecture

- The PNCP-like candidate browser is the default surface when a Workspace opens or
  reopens. It remains a complete direct navigation surface for candidate cards,
  expanded items, details, sources, and documents.
- Maestro chat is the single logical dialogue and control thread, but it is visually
  adaptive: Workspace content, Candidate Dossier, documents, maps, evidence, reports,
  or research artifacts may be focal while chat is docked or expanded.
- On mobile, one principal surface is shown at a time with persistent activity state
  and a clear route between Workspace, Maestro, child activity, and focused content.
- User messages, safe live activity, and the final assistant response are separate.
  The composer remains usable during a running turn; steering is addressed to Maestro
  and may be immediate or queued at a safe boundary.
- Child trajectories are visible in related read-only panels with parent navigation,
  candidate/question identity, and real lifecycle status. The user does not bypass
  Maestro through a competing writable child channel.
- Maestro-initiated filter, highlight, scroll, and open commands are visible,
  explainable, and reversible view state. They do not mutate candidate disposition,
  evidence eligibility, or persisted research state.
- “Deep analysis” is a question-driven investigation intent. It does not prescribe a
  fixed processing tier or unconditional child creation.
- Safe activity never exposes provider-private payloads or hidden Chain-of-Thought.
  Status cannot depend on color alone, and the adaptive shell must preserve keyboard,
  focus, screen-reader, reduced-motion, and touch accessibility.

Exact layout, breakpoints, labels, animations, and immediate/queued controls are
deferred to an interaction prototype. See
[`deep_analysis_investigation.md`](deep_analysis_investigation.md) and ADR-016.

## 1. Current frontend/backend implementation topology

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
│   │  • Timeline de atividade segura (sem Chain-of-Thought privado)          │   │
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
│   │  • Investigações adaptativas e trajetórias filhas                       │   │
│   │  • HITL apenas para decisões materiais de pesquisa                      │   │
│   │  • Estratégias de documento normalizadas e verificáveis                 │   │
│   └─────────────────────────────────────────────────────────────────────────┘   │
└─────────────────────────────────────────────────────────────────────────────────┘
```

---

## 2. `@assistant-ui/react` Runtime Integration (`MaestroRuntimeAdapter.js`)

The frontend adapter consumes generic `AgentEvent` values from the EventSource SSE stream and manages `@assistant-ui/react` thread state:

- **`useExternalStoreRuntime`**: Binds `messages`, `isRunning`, `onNew: onNewMessage` to the Assistant UI runtime provider (`<AssistantRuntimeProvider runtime={runtime}>`).
- **Status Objects**: Every durable message in Maestro state carries `status: { type: 'complete' }` (or `status: { type: 'in_progress' }` while streaming). The `convertMessage` boundary may omit assistant-only runtime fields from user/system messages when projecting that durable state into Assistant UI; this conversion does not mutate the persisted Maestro message.
- **Safe public activity projection**: private `thought` / `raciocinio` events remain in the runtime lifecycle but are never rendered as product UI. Each assistant turn exposes a single collapsible public activity surface containing tool calls plus optional brief, material public comments. Tool presentation uses human labels and allow-listed short targets only; raw arguments, results, arbitrary provider payloads, and private reasoning remain hidden. The final answer stays outside that activity surface.
- **Thread Persistence**: Conversation thread hydrated on workspace load via `GET /api/workspace/{id}/chat` and updated via `PUT /api/workspace/{id}/chat`.
- **Checkpoint/HITL Resumption (`resumeCheckpoint`)**: Uses the active Maestro turn input transport (`POST /api/workspace/{id}/turns/{turn_id}/input`, with the compatibility singular-turn alias where needed). Ordinary guidance sent while the root turn is running uses the consolidated steering endpoint and the same Maestro conversation; it never opens a separate `/deep_analysis/*` stream.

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
| **Backend & Orquestração** | **`google.antigravity` SDK** | Conversa do Maestro, planejamento e trajetórias filhas por trás de `AgentProtocol`; inferência via `RouterLLM`; ferramentas escopadas; checkpoints; steering; HITL material; atividade pública normalizada. Evidência e estado de pesquisa permanecem nos módulos da aplicação. |
| **Frontend & Interface** | **`@assistant-ui/react` (Full Mode)** | Conversa e compositor do Maestro, atividade segura, resposta final, painéis relacionados, conteúdo focal responsivo, botões HITL e comandos reversíveis de apresentação. |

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
- **Interactive Tooltips**: Action buttons describe their outcome (*“Investigar este candidato”*, *“Ver detalhes e fontes”*) without promising a fixed agent strategy. A candidate investigation action asks for the user's question before sending the visible instruction to Maestro.
