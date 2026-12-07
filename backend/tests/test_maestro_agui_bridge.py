"""Contract tests for the scoped AG-UI spine (no external model calls)."""
import json
from pathlib import Path

import pytest
from ag_ui.core import RunAgentInput, UserMessage
from google.antigravity import CapabilitiesConfig, types

from app.llm.router_bridge import RouterLLMBridge
from app.services.agent_runtime_binding import AgentRuntimeBindingState


class Binding:
    def __init__(self, directory):
        self.state = AgentRuntimeBindingState(None, str(directory), "conv-a")

    def load(self):
        return self.state

    def persist_identity(self, identity):
        self.state = AgentRuntimeBindingState(
            identity, self.state.sdk_storage_path, self.state.conversation_record_id
        )
        return True


class LocalRouter:
    def __init__(self):
        self.calls = []

    async def astream_raw(self, messages, **kwargs):
        self.calls.append(messages)
        yield {"choices": [{"delta": {"role": "assistant", "content": "local reply"},
                            "finish_reason": "stop"}]}


class SubagentRouter(LocalRouter):
    def __init__(self):
        super().__init__()
        self.launched = False

    @staticmethod
    def tool(name, args, call_id):
        return {"choices": [{"delta": {"role": "assistant", "tool_calls": [{
            "index": 0,
            "id": call_id,
            "type": "function",
            "function": {"name": name, "arguments": json.dumps(args)},
        }]}, "finish_reason": "tool_calls"}]}

    async def astream_raw(self, messages, **kwargs):
        self.calls.append(messages)
        prompt = "\n".join(str(getattr(message, "content", "")) for message in messages)
        names = {
            (tool.get("function") or {}).get("name")
            for tool in kwargs.get("tools") or []
            if isinstance(tool, dict)
        }
        if "child-evidence" in prompt:
            yield {"choices": [{"delta": {"role": "assistant", "content": "child result"},
                                "finish_reason": "stop"}]}
            return
        if "delegate-child" in prompt and "invoke_subagent" in names and not self.launched:
            if getattr(messages[-1], "type", None) != "tool":
                self.launched = True
                yield self.tool(
                    "invoke_subagent",
                    {"Subagents": [{
                        "TypeName": "deep-document-analysis",
                        "Role": "analista",
                        "Prompt": "child-evidence",
                    }]},
                    "model-child-launch",
                )
                return
        yield {"choices": [{"delta": {"role": "assistant", "content": "parent result"},
                            "finish_reason": "stop"}]}


def request(run_id, message_id, content):
    return RunAgentInput(
        threadId="conv-a", runId=run_id,
        messages=[UserMessage(id=message_id, content=content)],
    )


def make_agent(binding, bridge, tmp_path, **kwargs):
    from app.services.maestro_agui_bridge import MaestroAguiAgent

    return MaestroAguiAgent(
        binding=binding, router_bridge=bridge,
        app_data_dir=str(tmp_path / "home"),
        system_instructions="Scoped procurement test",
        capabilities=CapabilitiesConfig(
            enable_subagents=False,
            agent_behavior=types.AgentBehavior.AUTONOMOUS,
            enabled_tools=[],
        ),
        workspaces=[str(tmp_path)],
        **kwargs,
    )


async def collect(agent, inp):
    return [event async for event in agent.run(inp)]


@pytest.mark.asyncio
async def test_persistent_binding_resumes_same_conversation(tmp_path):
    binding = Binding(tmp_path / "history")
    router = LocalRouter()
    with RouterLLMBridge(router=router, model="router-maestro") as bridge:
        agent = make_agent(binding, bridge, tmp_path)
        try:
            events = await collect(agent, request("run-1", "u1", "first"))
            assert events[-1].type == "RUN_FINISHED", events
            identity = binding.load().sdk_conversation_id
            assert identity
        finally:
            await agent.close()

        agent = make_agent(binding, bridge, tmp_path)
        try:
            events = await collect(agent, request("run-2", "u2", "second"))
            assert events[-1].type == "RUN_FINISHED", events
            assert len(router.calls) == 2
            assert agent.session_manager.get("conv-a").agent.conversation_id == identity
            assert binding.load().sdk_conversation_id == identity
        finally:
            await agent.close()

class SlowRouter(LocalRouter):
    async def astream_raw(self, messages, **kwargs):
        import asyncio

        self.calls.append(messages)
        if len(self.calls) == 1:
            await asyncio.sleep(60)
        yield {"choices": [{"delta": {"role": "assistant", "content": "after cancel"},
                            "finish_reason": "stop"}]}


async def wait_until(predicate):
    import asyncio

    async with asyncio.timeout(15):
        while not predicate():
            await asyncio.sleep(0.02)


@pytest.mark.asyncio
async def test_explicit_cancel_drains_before_next_run(tmp_path):
    import asyncio

    binding = Binding(tmp_path / "history")
    router = SlowRouter()
    with RouterLLMBridge(router=router, model="router-maestro") as bridge:
        agent = make_agent(binding, bridge, tmp_path)
        first = asyncio.create_task(collect(agent, request("a", "u1", "slow")))
        try:
            await wait_until(lambda: len(router.calls) == 1)
            session = agent.session_manager.get("conv-a")
            order = []
            original_cancel = session.conversation.cancel
            original_reset = session.reset_stream

            async def cancel():
                assert session.lock.locked()
                order.append("cancel")
                await original_cancel()

            async def reset():
                assert session.lock.locked()
                order.append("reset")
                return await original_reset()

            session.conversation.cancel = cancel
            session.reset_stream = reset
            assert await asyncio.wait_for(agent.cancel("a"), 20)
            events = await asyncio.wait_for(first, 10)
            assert events[-1].type == "RUN_ERROR"
            assert events[-1].code == "CANCELLED"
            assert order == ["cancel", "reset"]
            session.conversation.cancel = original_cancel
            session.reset_stream = original_reset
            assert session.conversation.is_idle
            assert not session.lock.locked()
            assert not await agent.cancel("a")
            second = await asyncio.wait_for(
                collect(agent, request("b", "u2", "next")), 15
            )
            assert second[-1].type == "RUN_FINISHED", second
            assert len(router.calls) == 2
            assert agent.session_manager.get("conv-a") is session
        finally:
            if "session" in locals():
                session.conversation.cancel = original_cancel
                session.reset_stream = original_reset
            if not first.done():
                first.cancel()
            await agent.close()

@pytest.mark.asyncio
async def test_product_configuration_survives_official_agent_factory(tmp_path):
    from google.antigravity import hooks
    from app.services.maestro_agui_bridge import MaestroAguiAgent

    def lookup(query: str) -> str:
        """Look up a scoped procurement reference."""
        return query

    stop_calls = []

    async def stop(args):
        stop_calls.append(args)
        return types.StopHookResult()

    binding = Binding(tmp_path / "history")
    router = LocalRouter()
    child = types.SubagentConfig(
        name="scoped-reader", description="Read scoped references",
        tools=[lookup],
        capabilities=types.SubagentCapabilities(enabled_tools=[]),
    )
    capabilities = CapabilitiesConfig(
        enable_subagents=True,
        allowed_subagents=["scoped-reader"],
        enabled_tools=[types.BuiltinTools.INVOKE_SUBAGENT],
        agent_behavior=types.AgentBehavior.AUTONOMOUS,
    )
    with RouterLLMBridge(router=router, model="router-maestro") as bridge:
        agent = MaestroAguiAgent(
            binding=binding, router_bridge=bridge,
            app_data_dir=str(tmp_path / "home"),
            system_instructions="Scoped domain instructions",
            capabilities=capabilities, tools=[lookup], subagents=[child],
            workspaces=[str(tmp_path)], skills_paths=[str(tmp_path / "skills")],
            product_hooks=[hooks.stop(stop)],
            enable_ask_question=False,
        )
        try:
            events = await collect(agent, request("cfg", "u1", "hello"))
            assert events[-1].type == "RUN_FINISHED", events
            assert len(router.calls) == 1
            assert stop_calls
            # Characterize the pinned SDK config injection seam.
            config = agent.session_manager.get("conv-a").agent._config
            assert config.app_data_dir == str(tmp_path / "home")
            assert config.compaction_config.token_threshold == 100000
            assert config.skills_paths == [str(tmp_path / "skills")]
            assert config.system_instructions == "Scoped domain instructions"
            assert config.capabilities.allowed_subagents == ["scoped-reader"]
            assert config.subagents[0].tools == ["lookup"]
            assert child.tools == [lookup]
            assert config.save_dir == str(tmp_path / "history")
            assert config.base_url == bridge.harness_base_url
        finally:
            await agent.close()


@pytest.mark.asyncio
async def test_disconnect_releases_request_lifetime_run(tmp_path):
    import asyncio
    import threading

    class PausedRouter(LocalRouter):
        def __init__(self):
            super().__init__()
            self.release = threading.Event()

        async def astream_raw(self, messages, **kwargs):
            self.calls.append(messages)
            while not self.release.is_set():
                await asyncio.sleep(0.02)
            yield {"choices": [{"delta": {"role": "assistant", "content": "detached reply"},
                                "finish_reason": "stop"}]}

    binding = Binding(tmp_path / "history")
    router = PausedRouter()
    with RouterLLMBridge(router=router, model="router-maestro") as bridge:
        agent = make_agent(binding, bridge, tmp_path)
        stream = agent.run(request("a", "u1", "first"))
        try:
            assert (await anext(stream)).type == "RUN_STARTED"
            pending = asyncio.create_task(anext(stream))
            await wait_until(lambda: len(router.calls) == 1)
            session = agent.session_manager.get("conv-a")
            assert session is not None
            original_cancel = session.conversation.cancel
            cancelled = []

            async def cancel():
                cancelled.append(True)
                await original_cancel()

            session.conversation.cancel = cancel
            pending.cancel()
            with pytest.raises(asyncio.CancelledError):
                await pending
            await stream.aclose()
            assert not cancelled
            assert not session.lock.locked()
            assert not agent.busy
            router.release.set()
            assert binding.load().sdk_conversation_id
            events = await collect(agent, request("b", "u2", "second"))
            assert events[-1].type == "RUN_FINISHED", events
            assert len(router.calls) == 2
            assert agent.session_manager.get("conv-a") is session
        finally:
            router.release.set()
            await stream.aclose()
            if "session" in locals() and "original_cancel" in locals():
                session.conversation.cancel = original_cancel
            await agent.close()


@pytest.mark.asyncio
async def test_real_agy_child_trajectory_emits_native_agui_subagent_events(tmp_path):
    from app.services.maestro_agui_bridge import MaestroAguiAgent

    binding = Binding(tmp_path / "history")
    router = SubagentRouter()
    child = types.SubagentConfig(
        name="deep-document-analysis",
        description="Read one scoped document",
        capabilities=types.SubagentCapabilities(enabled_tools=[]),
    )
    capabilities = CapabilitiesConfig(
        enable_subagents=True,
        allowed_subagents=["deep-document-analysis"],
        enabled_tools=[types.BuiltinTools.INVOKE_SUBAGENT],
        agent_behavior=types.AgentBehavior.AUTONOMOUS,
    )
    with RouterLLMBridge(router=router, model="router-maestro") as bridge:
        agent = MaestroAguiAgent(
            binding=binding,
            router_bridge=bridge,
            app_data_dir=str(tmp_path / "home"),
            system_instructions="Delegate when requested",
            capabilities=capabilities,
            subagents=[child],
            workspaces=[str(tmp_path)],
        )
        try:
            events = await collect(agent, request("child-run", "u-child", "delegate-child"))
        finally:
            await agent.close()

    starts = [event for event in events if event.type == "SUBAGENT_STARTED"]
    finishes = [event for event in events if event.type == "SUBAGENT_FINISHED"]
    assert len(starts) == 1, [event.type for event in events]
    assert len(finishes) == 1, [event.type for event in events]
    assert finishes[0].subagent_run_id == starts[0].subagent_run_id
    parent_calls = {
        event.tool_call_id
        for event in events
        if event.type == "TOOL_CALL_START" and event.tool_call_name == "invoke_subagent"
    }
    assert starts[0].parent_tool_call_id in parent_calls
    assert any(
        getattr(event, "subagent_run_id", None) == starts[0].subagent_run_id
        and event.type == "TEXT_MESSAGE_CONTENT"
        and "child result" in event.delta
        for event in events
    )
    assert not any(event.type in {"STEP_STARTED", "STEP_FINISHED"} for event in events)


def test_scoped_agui_router_delegates_and_rejects_wrong_thread():
    import json
    from ag_ui.core import RunStartedEvent, RunFinishedEvent
    from fastapi import FastAPI, HTTPException
    from fastapi.testclient import TestClient
    from app.api.agui_endpoints import create_agui_router

    resolved = []
    runs = []
    cancellations = []

    class Agent:
        thread_id = "conv-a"

        async def run(self, inp):
            runs.append(inp)
            yield RunStartedEvent(type="RUN_STARTED", thread_id=inp.thread_id, run_id=inp.run_id)
            yield RunFinishedEvent(type="RUN_FINISHED", thread_id=inp.thread_id, run_id=inp.run_id)

        async def cancel(self, run_id):
            cancellations.append(run_id)
            return run_id == "a"

    async def resolve(workspace_id, conversation_id, request):
        resolved.append((workspace_id, conversation_id))
        if workspace_id != "1" or conversation_id != "conv-a":
            raise HTTPException(404)
        return Agent()

    app = FastAPI()
    app.include_router(create_agui_router(resolve))
    client = TestClient(app)
    base = "/api/workspace/1/conversations/conv-a/agui"
    payload = request("a", "u1", "hello").model_dump(mode="json", by_alias=True)
    wrong = client.post(f"{base}/run", json={**payload, "threadId": "conv-b"})
    assert wrong.status_code == 400
    assert not resolved and not runs
    denied = client.post("/api/workspace/2/conversations/conv-a/agui/run", json=payload)
    assert denied.status_code == 404
    assert not runs
    response = client.post(f"{base}/run", json=payload)
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    events = [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")]
    assert [event["type"] for event in events] == ["RUN_STARTED", "RUN_FINISHED"]
    assert events[0]["threadId"] == "conv-a" and events[0]["runId"] == "a"
    assert isinstance(runs[0], RunAgentInput)
    assert not cancellations
    assert client.post(f"{base}/runs/a/cancel").status_code == 200
    assert client.post(f"{base}/runs/stale/cancel").status_code == 404
    assert cancellations == ["a", "stale"]
