# 🚀 Antigravity SDK Integration Architecture & Provider Router

> **Goal**: Achieve complete agentic flow (CoT reasoning, tool execution, permissions, subagent orchestration, SSE streaming) using the native **google.antigravity** Python SDK **without locking into a single LLM vendor**, via LiteLLM / `RouterLLM` integration.

---

## 1. Antigravity SDK 3-Layer Architecture Breakdown

| Layer | Component | Function in Project Architecture |
|:---|:---|:---|
| **Layer 1** | `Agent` + `LocalOpenAIAgentConfig` | Top-level declaration of agent capabilities, system instructions, skill directories (`skills_paths`), MCP server manifests (`mcp_servers`), subagents, and Model Endpoints. |
| **Layer 2** | `Conversation` (`agent.chat()`) | Interactive execution loop managing CoT thinking traces (`response.thoughts`), strongly typed tool calls (`response.tool_calls`), tool execution approval loops, auto-compaction (50,000 tokens threshold), and session history. |
| **Layer 3** | `LocalOpenAIConnectionStrategy` | Low-level transport layer routing standard OpenAI-compatible completions & SSE streams between `google.antigravity` and an external LiteLLM Proxy / `RouterLLM`. |

---

## 2. Multi-Provider Router Integration via `LocalOpenAIAgentConfig`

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
    response = await agent.chat("Quantos editais você encontrou?")
    
    # Direct pipe to @assistant-ui/react SSE stream
    async for thought in response.thoughts:
        yield {"type": "raciocinio", "payload": {"thoughts": thought.text}}
        
    async for call in response.tool_calls:
        yield {"type": "tool_call", "payload": {"name": call.name, "args": call.args}}
```

### Key Advantages:
1. **Zero Vendor Lock-In**: Use Gemini, Claude, OpenAI, DeepSeek, or Grok dynamically via `RouterLLM`.
2. **Full Agentic Loop**: CoT reasoning, tool calls, tool returns, re-thinking, and subagent delegation are handled natively by SDK Layer 2.
3. **Pristine `@assistant-ui/react` Compatibility**: SDK event iterators map 1-to-1 with `@assistant-ui/react` stream requirements (`steps`, `tool-calls`, `text-delta`).

---

## 3. Machine-Readable Skill Registry

All backend skills are consolidated under `backend/app/skills/` and cataloged in `_registry.yaml`:

```
backend/app/skills/
├── _registry.yaml           ← Machine-readable manifest
├── analisar_tr_orgao.md     ← TR parsing to criterios_dict
├── analisar_escopo.md       ← Scope & perimeter extraction
├── extrair_precos.md        ← Grounded price extraction
├── comparar_specs.md        ← Technical cost driver comparison
├── avaliar_compatibilidade.md ← Art. 23 legal compatibility rating
├── pesquisa_mercado.md      ← Market research orchestrator
├── gerar_relatorio.md       ← Legal opinion & report generator
├── notebooklm_analyst.md    ← NotebookLM batch processing prompt
└── workspace_agent.md       ← Interactive workspace Q&A prompt
```
