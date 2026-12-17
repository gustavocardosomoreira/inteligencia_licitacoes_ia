# System Architecture & SDK Integration

`date`: `2026-08-26`
`updated`: `2026-11-12`
`status`: `ACTIVE CANONICAL REFERENCE`

> **Canonical Technical Reference** detailing the `google.antigravity` SDK 3-Layer architecture, multi-provider model routing, `AgentProtocol` seam, and end-to-end system execution pipeline for **Inteligência de Licitações IA**.

Workspace intelligence, context assembly, research-referential, evidence, candidate-state,
and UI-intent rules are canonicalized in
[maestro_workspace_intelligence.md](./maestro_workspace_intelligence.md).

---

## 1. End-to-End System Pipeline

```mermaid
flowchart TB
    subgraph Ingestion ["Phase 1: Descoberta & Ingestão"]
        A["User Search Query / TR Input"] --> B["Quad-Query Expansion Engine"]
        B --> C["PNCP API & Atas RP Ingestion"]
        C --> D["Candidate Pool Ingestion"]
        D --> G["Deterministic quick viability<br/>advisory metadata; never excludes candidates"]
    end

    subgraph SDKAgent ["Phase 2: Adaptive Agentic Investigation (google.antigravity SDK)"]
        G --> DIR["Queryable Workspace Directory"]
        DIR --> SNAP["Bounded root-turn snapshot"]
        SNAP --> I["🎯 Maestro Agent (AGY SDK)<br/>durable conversation + revisioned referential"]
        I -->|Canonical reads| DIR
        I --> FP["Candidate Dossier / focused detail on demand"]
        FP --> H["Bounded document/archive processing"]
        I --> INV["Investigation<br/>question, progress, gaps, outcomes"]
        INV -->|Bounded grounded retrieval| LD["ler_documento → source_ref + passages"]
        INV -->|Long, multi-step, or context-risking work| SA["Resumable AGY child trajectory(s)"]
        LD -->|Interpretation| INTP["Maestro / AGY child"]
        I -->|Resume canonical state| Q["consultar_pesquisa_precos(target)"]
        INTP -->|Deterministic admission| EX["registrar_observacao_preco"]
        EX -->|Target-specific assessment| CP["registrar_comparabilidade_preco"]
        I -->|Persistence| SV["salvar_analise(candidate_id, analise_dict)"]
    end

    subgraph Evaluation ["Phase 3: Quorum Evaluation & HITL Protocol"]
        CP --> EVAL{"Observation comparability & quorum check"}
        EVAL -->|Target 5 direct observations| RPT["Freeze evidence sample and report"]
        EVAL -->|3-4 observations| RPTL["Report with explicit limitation"]
        EVAL -->|Below 3 after bounded expansion / material doubt| HITL["solicitar_decisao_usuario()"]
        
        SV --> SSE["📡 Safe normalized AgentEvents<br/>(no raw payloads or hidden reasoning)"]
        HITL --> SSE
    end
```

---

## 2. Antigravity SDK 3-Layer Architecture Breakdown

| Layer | Component | Function in Project Architecture |
|:---|:---|:---|
| **Layer 1** | `Agent` + `LocalOpenAIAgentConfig` | Top-level declaration of agent capabilities, system instructions, skill directories (`skills_paths`), MCP server manifests (`mcp_servers`), subagents, and Model Endpoints. |
| **Layer 2** | `Conversation` (`agent.chat()`) | Interactive execution loop managing provider-exposed safe reasoning summaries, strongly typed tool calls, supported interaction loops, compaction, and session history. Hidden Chain-of-Thought is neither requested nor persisted. |
| **Layer 3** | `LocalOpenAIConnectionStrategy` | Low-level transport layer routing standard OpenAI-compatible completions & SSE streams between `google.antigravity` and an external LiteLLM Proxy / `RouterLLM`. |

---

## 3. Multi-Provider Router Integration via `LocalOpenAIAgentConfig`

The `google.antigravity` SDK includes built-in support for an OpenAI-compatible API backend via **`LocalOpenAIAgentConfig`**. The following is conceptual boundary pseudocode; exact iterators and configuration calls must be verified against the pinned SDK during engineering planning:

```python
from google.antigravity import Agent, LocalOpenAIAgentConfig, CapabilitiesConfig

# Configure Antigravity Agent to point at our multi-provider RouterLLM / LiteLLM Proxy
config = LocalOpenAIAgentConfig(
    model="router-maestro",  # Routes across Gemini 1.5 Pro, Claude 3.5 Sonnet, GPT-4o, DeepSeek
    base_url="http://localhost:8000/api/v1/llm",  # Local RouterLLM endpoint or LiteLLM proxy
    skills_paths=["backend/app/skills"],
    capabilities=CapabilitiesConfig(
        file_reads=True,
        file_writes=False,
        command_execution=False,
        subagents=True,
        mcp=True
    ),
    conversation_id=workspace.sdk_conversation_id
)

async with Agent(config=config) as agent:
    response = await agent.chat("Execute a análise profunda dos melhores candidatos.")
    
    # Every provider event crosses an application-owned safety/normalization boundary.
    async for provider_event in iter_supported_provider_events(response):
        public_event = normalize_agent_event(provider_event)
        if public_event is not None:
            yield public_event
```

### Key Advantages:
1. **Zero Vendor Lock-In**: Use Gemini, Claude, OpenAI, DeepSeek, or Grok dynamically via `RouterLLM`.
2. **Full Agentic Loop**: Tool calls, tool returns, supported interaction states, safe provider reasoning summaries, and subagent delegation are handled natively by SDK Layer 2.
3. **Stable `@assistant-ui/react` Compatibility**: SDK events are normalized into the application-owned activity contract before reaching the UI; provider payloads do not map directly into public events.

---

## 4. Agent-Platform Protocol Seam (`AgentProtocol`)

To make the agent a **replaceable black box** behind a stable platform, the contract is formalized in Python using `typing.Protocol` at `backend/app/domain/agent_contract.py`:

- **`AgentInputContext` Dataclass**: `workspace_id`, `workspace_type`, `descricao_necessidade`, `criterios`, `maestro_instructions`, `user_message`, `chat_history`, `session_id`, `tools`, `metadata`.
- **`AgentEvent` Dataclass**: Emits 7 `AgentEventType` enum values (`THOUGHT`, `TOOL_CALL`, `TOOL_RESULT`, `CHECKPOINT`, `MESSAGE`, `ARTIFACT`, `ERROR`).
- **`stream_run` Signature**: `async def stream_run(self, context: AgentInputContext) -> AsyncGenerator[AgentEvent, None]`.

---

## 5. Machine-Readable Skill Registry

All backend skills are consolidated under `backend/app/skills/` and cataloged in `_registry.yaml`:

```
backend/app/skills/
├── _registry.yaml                ← Machine-readable manifest
├── pesquisa_precos_maestro.md   ← Maestro Art. 23 System Prompt (6 sections)
├── analisar_tr_orgao.md          ← TR parsing to criterios_dict
├── analisar_escopo.md            ← Scope & perimeter extraction
├── extrair_precos.md             ← Grounded price extraction
├── comparar_specs.md             ← Technical cost driver comparison
├── avaliar_compatibilidade.md    ← Art. 23 legal compatibility rating
├── pesquisa_mercado.md           ← Market research orchestrator
└── gerar_relatorio.md            ← Legal opinion & report generator
```
