import asyncio
from types import SimpleNamespace
import pytest
from app.domain.agent_contract import AgentEvent, AgentEventType, AgentInputContext
from app.services.maestro_agent import WorkspaceAgentRuntime

@pytest.mark.asyncio
async def test_backend_agy_sse_semantics():
    class FakeConversation:
        async def receive_steps(self):
            # AGY includes the user input in the low-level trajectory. It is
            # not assistant output and must never be forwarded as MESSAGE.
            yield SimpleNamespace(
                type="TEXT_RESPONSE",
                source="USER",
                target="TARGET_USER",
                trajectory_id="main",
                step_index=0,
                content_delta="test",
                content="test",
            )
            # Step with empty delta but full content (snapshot re-emit)
            yield SimpleNamespace(
                type="TEXT_RESPONSE",
                source="MODEL",
                target="TARGET_USER",
                trajectory_id="main",
                step_index=1,
                content_delta="",
                content="Hello World"
            )
            # Step with actual delta
            yield SimpleNamespace(
                type="TEXT_RESPONSE",
                source="MODEL",
                target="TARGET_USER",
                trajectory_id="main",
                step_index=2,
                content_delta=" How are you?",
                content="Hello World How are you?"
            )
            # Non-public step (e.g. system instruction)
            yield SimpleNamespace(
                type="SYSTEM_MESSAGE",
                trajectory_id="main",
                step_index=3,
                content_delta="Internal system stuff",
                content="Internal system stuff"
            )
            
            # Step that is not a public response (should not emit message)
            yield SimpleNamespace(
                type="FINISH",
                trajectory_id="main",
                step_index=4,
                content="Final response payload",
                content_delta=""
            )

    class FakeAgent:
        def __init__(self, config):
            self.conversation_id = "c" * 32
            self.conversation = FakeConversation()

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            return None

        async def chat(self, prompt):
            class FakeResponse:
                @property
                def chunks(self):
                    async def stream():
                        yield None
                    return stream()
            return FakeResponse()

    class FakeBridge:
        def __init__(self):
            self.model = "test"
            self.base_url = "test"
        def __enter__(self):
            return self
        def __exit__(self, *_):
            return None

    runtime = WorkspaceAgentRuntime(
        llm=None,
        bridge_factory=lambda **kwargs: FakeBridge(),
        agent_factory=FakeAgent,
    )

    context = AgentInputContext(
        workspace_id="test",
        workspace_type="test",
        descricao_necessidade="test",
        criterios={},
        maestro_instructions="",
        user_message="test",
    )

    events = [event async for event in runtime.stream_run(context)]
    
    messages = [e for e in events if e.event_type == AgentEventType.MESSAGE]
    
    # Prove that only the correct public output reaches SSE with unambiguous semantics
    assert len(messages) == 2
    assert messages[0].payload["text"] == "Hello World"
    assert messages[0].payload["delta"] is False
    assert messages[1].payload["text"] == " How are you?"
    assert messages[1].payload["delta"] is True
