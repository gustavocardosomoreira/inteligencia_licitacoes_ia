# D1 — Agent-Platform Contract Formalization
Date: 2026-08-05
Type: task

`wayfinder:grilling` · **CLOSED / RESOLVED**

## Question

How do we formalize the boundary between "agent" and "platform" in Python code? Should the contract be a Python `Protocol` class (structural typing — any class that has the right methods satisfies it), an ABC (nominal typing — agents must explicitly subclass it), or just a documented convention (no code enforcement)?

## Resolution & Decisions Made

1. **Enforcement Mechanism**: `typing.Protocol` (`AgentProtocol`). Structural typing enables wrapping third-party frameworks (SDK, LangGraph, CrewAI) without forced inheritance hierarchies.
2. **Input Payload**: `AgentInputContext` dataclass containing `workspace_id`, `workspace_type`, `descricao_necessidade`, `criterios`, `maestro_instructions`, `user_message`, `chat_history`, `session_id`, `tools`, `metadata`.
3. **Output Payload**: `AgentEvent` dataclass with 7 `AgentEventType` enum values (`THOUGHT`, `TOOL_CALL`, `TOOL_RESULT`, `CHECKPOINT`, `MESSAGE`, `ARTIFACT`, `ERROR`).
4. **Lifecycle Interface**: Minimal Stream Interface (`async def stream_run(self, context: AgentInputContext) -> AsyncGenerator[AgentEvent, None]`).

## Code Implementation
- Contract implementation created at [agent_contract.py](file:///c:/Users/gusta/Documents/Antigravity%20Projects/inteligencia_licitacoes_ia/backend/app/domain/agent_contract.py).
