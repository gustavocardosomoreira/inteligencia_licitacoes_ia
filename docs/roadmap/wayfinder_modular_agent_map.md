# 🗺️ Wayfinder Map: Modular Agent Testbed — Maestro SDK Agentic Loop

`wayfinder:map`

## Destination

Refactor the **Inteligência de Licitações IA** backend so that the agent is a **replaceable black box** behind a stable platform (Cards UI, PNCP ingestion, database, SSE transport, HITL modal). The first — and currently only — agent implementation is the **Maestro**, rebuilt as a genuine free-form agentic loop using `google.antigravity` SDK's `agent.chat()` with registered domain tools and a rich system prompt. The Maestro should feel like Google Antigravity / Claude Code applied to licitações: smart, autonomous, conversational, with an optional structured "Pesquisa Completa" mode guided by the prompt (not hardcoded control flow). The architecture makes it cheap to add a second agent implementation (e.g., LangGraph-based) later without touching the platform.

## Notes

- **Domain**: Agentic Public Bidding — Art. 23 (Lei 14.133/2021) Market Research & future Benchmarking/ETP.
- **Reference**: *Towards Long-Horizon Agents: A Survey* (Dong et al., 2026) — Agent = π_θ ⊕ H. Our platform is H (harness), our agent is π_θ.
- **Standing preference**: The frontend (Candidate Cards + Floating Command Bar + Glassmorphic HITL Modal + `@assistant-ui/react`) stays untouched in spirit — only its event consumption changes.
- **Standing preference**: The current hardcoded pipeline in `run_analysis()` can only be deleted once the equivalent flow is documented and working in the new agent.
- **Skills to consult**: `/grilling`, `/domain-modeling`, `/codebase-design`, `/prototype`.
- **SDK facts confirmed**: Custom tools via `LocalAgentConfig(tools=[fn])`, native subagent support (`define_subagent` / `invoke_subagent`), `SQLiteSession` for conversation resumption, lifecycle hooks (`PreToolUse` / `PostToolUse`) for HITL, resumable workflows (v1.16+).

## Decisions so far

- [Card UI & Unobtrusive Bar Retention](file:///c:/Users/gusta/Documents/Antigravity%20Projects/inteligencia_licitacoes_ia/PROJECT.md) — Frontend UX stays fixed: total-height candidate cards, floating command bar pill, glassmorphic HITL modal.
- [Agent as Replaceable Black Box](#) — The seam is at the top: the platform exposes domain tools and consumes a generic event stream; the agent is a plug-in that uses tools and emits events. Different paradigms (SDK loop, LangGraph, CrewAI) implement different agents behind the same contract.
- [SDK Drives the Loop](#) — The Maestro uses `google.antigravity` SDK's `agent.chat()` natively: registered Python-function tools, streaming `response.thoughts` / `response.tool_calls`, `SQLiteSession` for cross-session resumption. No hand-rolled orchestration loop.
- [Generic SDK Events as Contract](#) — The agent emits generic events (`thought`, `tool_call`, `tool_result`, `checkpoint`, `message`, `artifact`). The frontend translates domain-specific reactions (e.g., highlighting a card when `destacar_candidato` tool is called).
- [Two-Layer Capability Model](#) — Layer 1 (Domain Tools): platform-provided tools any agent can call. Layer 2 (Meta-Skills): agent-implementation-specific behaviors (Pesquisa Completa, Grill-me, Goal mode, Teams).
- [Workspace Type Shapes Context](#) — Workspace has a type (Pesquisa de Preços vs. Benchmarking) set at creation, shaping the system prompt and default behavior. Agent is free-form within that context and can pivot if the conversation demands it (confirmed with user).
- [Structured Mode = Prompt-Guided Behavior](#) — "Pesquisa Completa" is NOT a black-box pipeline tool. The agent drives Art. 23 step-by-step using individual tools, guided by the system prompt. This enables subagent spawning, mid-course adaptation, and genuine reasoning at each step.
- [PNCP Search is Rare](#) — `buscar_pncp` stays in the toolkit but is a break-glass tool. Candidates are already ingested from the user's query; the agent works with what's there unless results are completely inadequate.
- [R1 — NotebookLM Structured Output](file:///c:/Users/gusta/Documents/Antigravity%20Projects/inteligencia_licitacoes_ia/docs/research/R1-notebooklm-structured-output-findings.md) — NotebookLM **cannot** produce strict structured output (no native JSON schema enforcement). Recommended: use Gemini 1.5 Flash/Pro via GenAI SDK (`response_schema` + Pydantic) for structured extraction. Reserve NotebookLM for qualitative Q&A and summaries.
- [R2 — Intelligence Memory Solutions](file:///c:/Users/gusta/Documents/Antigravity%20Projects/inteligencia_licitacoes_ia/docs/research/R2-intelligence-memory-findings.md) — Hybrid Relational + Metadata-Filtered Vector (MVIS) is the recommended architecture. Three tiers: Core Memory (in-context system prompt), Relational Working Memory (SQL candidates + structured analysis), Experiential Memory (`maestro_instructions` evolution). Pure graph/Zep/Mem0 rejected as poor fit for tabular procurement data.
- [D1 — Agent-Platform Contract Formalization](file:///c:/Users/gusta/Documents/Antigravity%20Projects/inteligencia_licitacoes_ia/docs/roadmap/wayfinder_tickets/D1-agent-platform-contract.md) — Formalized Python `typing.Protocol` (`AgentProtocol`) at `backend/app/domain/agent_contract.py`. Defined `AgentInputContext` (workspace context, history, user message, tools), `AgentEvent` with 7 `AgentEventType` enum values, and a minimal stream interface (`stream_run`).
- [D2 — Domain Tool Catalog Design](file:///c:/Users/gusta/Documents/Antigravity%20Projects/inteligencia_licitacoes_ia/docs/roadmap/wayfinder_tickets/D2-domain-tool-catalog.md) — Defined Tool Factory `create_domain_tools(db, workspace_id)` and 10 domain tools (`extrair_especificacoes`, `comparar_itens`, `ler_documento`, `obter_detalhes_candidato`, `listar_candidatos`, `salvar_analise`, `solicitar_decisao_usuario`, UI helper tools, `gerar_relatorio_art23`, `buscar_pncp`). Handles ZIP archives and unzipped files via `arquivo: str | int = None`.
- [D3 — Pesquisa de Preços System Prompt](file:///c:/Users/gusta/Documents/Antigravity%20Projects/inteligencia_licitacoes_ia/docs/roadmap/wayfinder_tickets/D3-pesquisa-precos-prompt.md) — **RESOLVED**. Crafted specific persona and step-by-step logic for Art. 23 compliance using the `google.antigravity` SDK meta-instruction pattern.
- [D4 — Frontend SDK Event Adaptation](file:///c:/Users/gusta/Documents/Antigravity%20Projects/inteligencia_licitacoes_ia/docs/roadmap/wayfinder_tickets/D4-frontend-sdk-events.md) — **RESOLVED**.
- [D5 — HITL Protocol in SDK Model](file:///c:/Users/gusta/Documents/Antigravity%20Projects/inteligencia_licitacoes_ia/docs/roadmap/wayfinder_tickets/D5-hitl-protocol-sdk.md) — **RESOLVED**. Defined callback interfaces for human-in-the-loop intervention during tool execution (blocking vs. non-blocking).
- [T1 — Document Existing Workflow](file:///c:/Users/gusta/Documents/Antigravity%20Projects/inteligencia_licitacoes_ia/docs/roadmap/wayfinder_tickets/T1-document-workflow.md) — **RESOLVED**. Mapping the hardcoded pipeline logic to serve as a baseline for the Maestro's autonomous loop.
- [T2 — Refactor MaestroAgentService](file:///c:/Users/gusta/Documents/Antigravity%20Projects/inteligencia_licitacoes_ia/docs/roadmap/wayfinder_tickets/T2-refactor-maestro.md) — **RESOLVED**.
- [T3 — Frontend Implementation](file:///c:/Users/gusta/Documents/Antigravity%20Projects/inteligencia_licitacoes_ia/docs/roadmap/wayfinder_tickets/T3-frontend-implementation.md) — **RESOLVED**.

## Frontier Tickets

### Unblocked (takeable now)

*All initial architecture and implementation tickets (D1–D5, T1–T3) have been resolved.*

### Blocked

- **[T3 — Frontend Implementation](file:///c:/Users/gusta/Documents/Antigravity%20Projects/inteligencia_licitacoes_ia/docs/roadmap/wayfinder_tickets/T3-frontend-implementation.md)** `wayfinder:task` — blocked by D4

## Not yet specified

- **Benchmarking mode system prompt** — The second workspace type. Shape unclear until Pesquisa de Preços mode is working and we understand what the prompt-guided-behavior pattern looks like in practice.
- **Intelligence memory architecture** — How the agent stores and retrieves accumulated knowledge (specs, similarity scores, user decisions, discovered patterns). Depends on R2 research findings.
- **Cross-workspace experiential memory** — "Lessons learned" that carry over between workspaces. Depends on intelligence memory being solved first.
- **Multi-agent orchestration topologies** — Whether to support DAG-style multi-agent teams (separate Searcher, Analyzer, Verifier) vs. single Maestro with subagents.
- **Self-evolution / skill internalization** — Offline distillation of successful trajectories.

## Out of scope

- **Direct fine-tuning of foundation models** during live UI sessions — model training remains an offline pipeline if ever pursued.
- **Second agent implementation** (LangGraph, CrewAI, etc.) — The contract enables it, but building a second agent is a separate effort after the Maestro is working.
