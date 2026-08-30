# System Architecture & SDK Integration

`date`: `2026-08-26`
`status`: `ACTIVE CANONICAL REFERENCE`

> **Canonical Technical Reference** detailing the `google.antigravity` SDK 3-Layer architecture, multi-provider model routing, `AgentProtocol` seam, and end-to-end system execution pipeline for **Inteligência de Licitações IA**.

Workspace intelligence, context assembly, research-referential, evidence, candidate-state,
and UI-intent rules are canonicalized in
[maestro_workspace_intelligence.md](./maestro_workspace_intelligence.md).

---

## 1. End-to-End System Pipeline

```mermaid
flowchart TB
    subgraph Ingestion ["Phase 1: Ingestão & Pré-filtragem"]
        A["User Search Query / TR Input"] --> B["Quad-Query Expansion Engine"]
        B --> C["PNCP API & Atas RP Ingestion"]
        C --> D["Candidate Pool Ingestion"]
        D --> G["Recall-first semantic triage<br/>advises ordering; does not irreversibly discard"]
    end

    subgraph SDKAgent ["Phase 2: Agentic Deep Analysis (google.antigravity SDK)"]
        G --> DIR["Complete compact Workspace Directory"]
        DIR --> I["🎯 Maestro Agent (AGY SDK)<br/>durable conversation + revisioned referential"]
        I --> FP["Focus Packet on @ reference, UI priority,<br/>or autonomous candidate choice"]
        FP --> H["Bounded document/archive processing"]
        I -->|Structured Extraction| EX["extrair_tabela_de_precos(alvo, arquivo)"]
        I -->|Grounded Document Retrieval| LD["ler_documento(candidate_id, pergunta, arquivo)"]
        I -->|Multi-file Deep Analysis| SA["AGY start_subagent(deep-document-analysis)"]
        I -->|Structured Comparison| CP["comparar_candidato(candidate_id)"]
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

The `google.antigravity` SDK includes built-in support for any OpenAI-compatible API backend via **`LocalOpenAIAgentConfig`**:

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
    
    # Direct pipe to @assistant-ui/react SSE stream
    async for thought in response.thoughts:
        yield {"type": "thought", "payload": {"thoughts": thought.text}}
        
    async for call in response.tool_calls:
        yield {"type": "tool_call", "payload": {"name": call.name, "args": call.args}}
```

### Key Advantages:
1. **Zero Vendor Lock-In**: Use Gemini, Claude, OpenAI, DeepSeek, or Grok dynamically via `RouterLLM`.
2. **Full Agentic Loop**: Tool calls, tool returns, supported interaction states, safe provider reasoning summaries, and subagent delegation are handled natively by SDK Layer 2.
3. **Pristine `@assistant-ui/react` Compatibility**: SDK event iterators map 1-to-1 with `@assistant-ui/react` stream requirements (`thought`, `tool_call`, `tool_result`, `checkpoint`, `message`, `artifact`, `error`).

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
├── gerar_relatorio.md            ← Legal opinion & report generator
└── workspace_agent.md            ← Interactive workspace Q&A prompt
```
