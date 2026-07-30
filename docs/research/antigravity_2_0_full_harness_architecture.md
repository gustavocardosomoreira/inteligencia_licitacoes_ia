# Antigravity 2.0 Full Harness Architecture Blueprint

## 1. LocalOpenAIAgentConfig & Multi-Model Routing
The SDK provides `LocalOpenAIAgentConfig` which accepts a `base_url` pointing to an OpenAI-compatible endpoint. To wire this with the multi-model environment (`RouterLLM`), you can expose `RouterLLM` via a LiteLLM proxy server or a simple FastAPI wrapper running locally. 

```python
from google.antigravity import Agent, types
from google.antigravity.connections.local.local_openai_connection_config import LocalOpenAIAgentConfig

config = LocalOpenAIAgentConfig(
    base_url="http://localhost:4000/v1",  # URL to LiteLLM / RouterLLM proxy
    model="gemini-1.5-pro",               # Model target registered in the proxy
    capabilities=types.CapabilitiesConfig(
        mcp=True,
        subagents=True,
        file_reads=True,
        file_writes=True,
        command_execution=True
    ),
    skills_paths=["backend/app/skills/"]
)
```

## 2. Streaming Events to FastAPI SSE / `@assistant-ui/react`
Antigravity 2.0's `Agent.chat()` natively yields `StreamChunk` objects (`Thought`, `Text`, and `ToolCall`). For `ToolResult` (tool returns), we use the `post_tool_call` lifecycle hook.

```python
import asyncio
from google.antigravity.hooks import hooks
from google.antigravity import types, Agent

# Queue for SSE streaming to the client
sse_queue = asyncio.Queue()

@hooks.post_tool_call
async def stream_tool_return(result: types.ToolResult):
    await sse_queue.put({
        "type": "tool_return", 
        "payload": {
            "tool_name": result.name, 
            "result": result.result, 
            "error": result.error
        }
    })

config.hooks = [stream_tool_return]

async def run_agentic_loop(prompt: str):
    async with Agent(config=config) as agent:
        response = await agent.chat(prompt)
        
        async for chunk in response:
            if isinstance(chunk, types.Thought):
                await sse_queue.put({"type": "raciocinio", "payload": {"thoughts": chunk.text}})
            elif isinstance(chunk, types.ToolCall):
                await sse_queue.put({"type": "tool_call", "payload": {"tool_name": chunk.name, "arguments": chunk.args}})
            elif isinstance(chunk, types.Text):
                await sse_queue.put({"type": "mensagem", "payload": {"texto": chunk.text}})
```

## 3. Permission Policies & System Instructions
Permissions are handled via `hooks.policy` and are passed to the `LocalOpenAIAgentConfig`. System instructions can be configured via `TemplatedSystemInstructions`.

```python
from google.antigravity.hooks import policy

# Policy: allow all or selectively deny tools
config.policies = [policy.allow_all()] 

# System Instructions: Templated or Custom
config.system_instructions = types.TemplatedSystemInstructions(
    identity="Você é um agente maestro de licitações responsável pela análise profunda.",
    sections=[
        types.SystemInstructionSection(
            title="Regras de UI", 
            content="Sempre use as ferramentas de UI Fire-and-Forget para feedback visual."
        )
    ]
)
```

## 4. MCP Servers and Skills Loading
Skill folders are natively loaded by passing their directory paths to `skills_paths`. The SDK automatically reads the `SKILL.md` files.
MCP servers are defined via `types.McpStdioServer` or `types.McpStreamableHttpServer`.

```python
# Configure the local MCP server (e.g. licinexus)
mcp_licinexus = types.McpStdioServer(
    name="licinexus",
    command="python",
    args=["-m", "mcp_licinexus_server"]
)

config.mcp_servers = [mcp_licinexus]
config.skills_paths = ["backend/app/skills/"]
```

## 5. Step-by-Step Implementation Guide
1. **Proxy Setup**: Ensure `RouterLLM` is running as an OpenAI-compatible endpoint (via FastAPI or LiteLLM proxy).
2. **SDK Configuration**: Replace the manual orchestration in `maestro_agent.py` with `LocalOpenAIAgentConfig` pointing to the proxy `base_url`.
3. **SSE Queue Wiring**: Inject an `asyncio.Queue` into the service to push structured domain events (`raciocinio`, `tool_call`, `tool_return`, etc.).
4. **Hook Registration**: Register `@hooks.post_tool_call` to intercept and emit tool returns.
5. **Yielding Events**: Call `Agent.chat()` and iterate over the chunks, translating `types.Thought`, `types.ToolCall`, and `types.Text` into the existing SSE event schemas.
6. **Subagents & Artifacts**: Enable `CapabilitiesConfig(subagents=True, file_writes=True)`. The agent will automatically use the builtin `start_subagent` and `create_file` tools.
