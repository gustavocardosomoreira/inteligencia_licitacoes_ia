# T2 — Refactor MaestroAgentService

`wayfinder:task` · Blocked by D1, D2, D3, D5

## Question

Implement the new Maestro agent as a genuine `google.antigravity` SDK agentic loop replacing the current hardcoded pipeline.

Scope:
1. **New `MaestroAgent` class** — Implements the contract defined in D1. Uses `Agent(config)` with `LocalAgentConfig(tools=[...], system_instructions=...)`.
2. **Tool registration** — All domain tools from D2 registered as Python functions with docstrings and type hints.
3. **System prompt** — The Pesquisa de Preços prompt from D3 loaded and injected.
4. **HITL** — The protocol from D5 implemented (likely a blocking tool).
5. **SSE streaming** — `response.thoughts` and `response.tool_calls` streamed to the frontend via the generic event protocol.
6. **Session management** — `SQLiteSession` wired to workspace's `sdk_conversation_id` for cross-session resumption.
7. **Subagent support** — The Maestro can spawn worker subagents for parallel candidate analysis.
8. **Backward compatibility** — The old `run_analysis()` method preserved (deprecated) until the new agent is verified working.
