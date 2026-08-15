"""
Agent-Platform Contract (D1 Specification)
Formalizes the boundary between the platform (FastAPI/SSE, DB, UI) and any agent engine.

!!! GUARD RAIL WARNING (ADR-001) !!!
This file defines the absolute contract boundary between the platform and agents.
Any changes to AgentProtocol, AgentEventType, or AgentInputContext will break tests
and require explicit review against ADR-001 (Agent as Replaceable Black Box).
Keep this contract agent-agnostic.
"""

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any, AsyncGenerator, Callable, Protocol


class AgentEventType(str, Enum):
    THOUGHT = "thought"          # Streaming reasoning token / delta
    TOOL_CALL = "tool_call"      # Agent invoking a tool (name, call_id, args)
    TOOL_RESULT = "tool_result"  # Output returned by a tool
    CHECKPOINT = "checkpoint"   # HITL pause (question, options, checkpoint_id)
    MESSAGE = "message"          # Text response to the user
    ARTIFACT = "artifact"        # Structured output (e.g. Art. 23 report payload, specs table)
    ERROR = "error"              # Exception / failure notification
    PIPELINE_STEP = "pipeline_step"  # Pipeline progress update (step name, status)


@dataclass
class AgentEvent:
    event_type: AgentEventType
    payload: dict[str, Any]
    timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


@dataclass
class AgentInputContext:
    workspace_id: str
    workspace_type: str  # "pesquisa_precos" | "benchmarking"
    descricao_necessidade: str
    criterios: dict[str, Any]
    maestro_instructions: str  # Experiential memory / instructions
    user_message: str  # Prompt or user command
    chat_history: list[dict[str, Any]] = field(default_factory=list)
    session_id: str | None = None  # sdk_conversation_id for resumption
    tools: list[Callable[..., Any]] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)


class AgentProtocol(Protocol):
    """Protocol that all agent engines (Maestro SDK, LangGraph, etc.) must fulfill."""

    async def stream_run(
        self, context: AgentInputContext
    ) -> AsyncGenerator[AgentEvent, None]:
        """Runs or resumes the agent loop, yielding real-time AgentEvents."""
        ...
