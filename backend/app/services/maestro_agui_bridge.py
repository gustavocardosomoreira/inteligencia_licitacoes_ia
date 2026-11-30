"""Scoped product configuration and persistence for the official AG-UI adapter.

The caller owns the RouterLLMBridge lifetime and supplies a server-authorized
binding and configuration. AG-UI still owns run dispatch, tools and translation.
"""
from __future__ import annotations

import asyncio
from contextlib import aclosing
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field

from ag_ui.core import BaseEvent, RunAgentInput, RunErrorEvent
from ag_ui_antigravity import AntigravityAgent
from google.antigravity import types

from app.llm.router_bridge import RouterLLMBridge
from app.services.agent_runtime_binding import ScopedAgentRuntimeBinding
from app.services.maestro_agui_history import StructuredToolHistory


@dataclass
class _RunTransport:
    """Transient HTTP event delivery; AG-UI still serializes native sessions."""

    events: asyncio.Queue[BaseEvent | None] = field(default_factory=asyncio.Queue)
    task: asyncio.Task | None = None
    detached: bool = False
    active: bool = False
    cancel_requested: bool = False
    cancelled_cleanly: bool = False


class MaestroAguiAgent(AntigravityAgent):
    """One adapter for one authorized product conversation."""

    def __init__(
        self,
        *,
        binding: ScopedAgentRuntimeBinding,
        router_bridge: RouterLLMBridge,
        app_data_dir: str,
        forwarded_prompt_ids: Callable[[], Iterable[str]],
        product_hooks: Sequence = (),
        skills_paths: Sequence[str] = (),
        structured_sessions=None,
        completion_pending=lambda: False,
        show_reasoning=True,
        on_settled=None,
        **config,
    ):
        state = binding.load()
        if state is None or not state.conversation_record_id or not state.sdk_storage_path:
            raise ValueError("A scoped conversation and storage binding are required")
        self.thread_id = state.conversation_record_id
        self._binding = binding
        self._app_data_dir = app_data_dir
        self._forwarded_prompt_ids = forwarded_prompt_ids
        self._product_hooks = tuple(product_hooks)
        self._skills_paths = list(skills_paths)
        self._structured_sessions = structured_sessions
        self._completion_pending = completion_pending
        self._show_reasoning = show_reasoning
        self._on_settled = on_settled
        self._tool_events = {}
        self._parked_run_id = None
        self._runs: dict[str, _RunTransport] = {}
        # AGY registers custom functions globally; children reference the same
        # registered root tool by name instead of registering it a second time.
        root_tools = {tool.__name__: tool for tool in config.get("tools") or () if callable(tool)}
        if config.get("subagents"):
            config["subagents"] = [
                child.model_copy(update={"tools": [
                    tool.__name__ if callable(tool) and root_tools.get(tool.__name__) is tool else tool
                    for tool in child.tools or ()
                ]}) if child.tools is not None else child
                for child in config["subagents"]
            ]
        super().__init__(
            model=router_bridge.model,
            base_url=router_bridge.harness_base_url,
            save_dir=state.sdk_storage_path,
            **config,
        )

    def _build_agent(self, bridge, input_data, previous_conversation_id):
        # Adapter 0.2.1 has no public config extension hook. Extend the SDK
        # config before entry, retaining its pooled strategy and bridge hooks.
        state = self._binding.load()
        if state is None or state.conversation_record_id != self.thread_id:
            raise RuntimeError("Conversation binding disappeared")
        if previous_conversation_id and previous_conversation_id != state.sdk_conversation_id:
            raise RuntimeError("AGY conversation binding changed")
        agent = super()._build_agent(bridge, input_data, state.sdk_conversation_id)
        agent._config.app_data_dir = self._app_data_dir
        agent._config.compaction_config = types.CompactionConfig(token_threshold=100000)
        agent._config.skills_paths = self._skills_paths
        agent._config.session_continuation_mode = (
            types.SessionContinuationMode.RESUME
            if state.sdk_conversation_id
            else types.SessionContinuationMode.CREATE_ONLY
        )
        # Agent 0.1.24 snapshots hooks on construction, before __aenter__.
        agent._pending_hooks.extend(self._product_hooks)
        return agent

    @property
    def busy(self):
        return bool(self._runs)

    @property
    def parked(self):
        session = self.session_manager.get(self.thread_id)
        return bool(session and session.is_parked)

    async def run(self, input_data: RunAgentInput):
        async with aclosing(self.start_run(input_data)) as stream:
            async for event in stream:
                yield event

    def start_run(self, input_data: RunAgentInput):
        if input_data.thread_id != self.thread_id:
            raise ValueError("AG-UI thread does not match the scoped conversation")
        if input_data.run_id in self._runs:
            raise ValueError("AG-UI run ID is already active")

        transport = _RunTransport()
        self._runs[input_data.run_id] = transport
        # HTTP disconnect only detaches delivery. Explicit cancel is a separate
        # scoped request; the producer is not owned by the SSE cancel scope.
        self._parked_run_id = None
        transport.task = asyncio.create_task(self._produce(input_data, transport))
        return self._deliver(transport)

    async def _deliver(self, transport):
        try:
            while (event := await transport.events.get()) is not None:
                yield event
        finally:
            transport.detached = True
            while not transport.events.empty():
                transport.events.get_nowait()

    async def _produce(self, input_data, transport):
        terminal = None
        try:
            async for event in super().run(input_data):
                if event.type in {"RUN_FINISHED", "RUN_ERROR"}:
                    terminal = event
                elif not transport.detached:
                    transport.events.put_nowait(event)
        except asyncio.CancelledError:
            if not transport.cancelled_cleanly:
                raise
            terminal = RunErrorEvent(type="RUN_ERROR", code="CANCELLED", message="Run cancelled")
        except Exception as exc:
            terminal = RunErrorEvent(type="RUN_ERROR", code="AGENT_ERROR", message=f"{type(exc).__name__}: {exc}")
        finally:
            self._parked_run_id = input_data.run_id if self.parked else None
            self._runs.pop(input_data.run_id, None)
            try:
                if self._on_settled is not None and not self.parked:
                    await self._on_settled(self)
            except Exception as exc:
                terminal = RunErrorEvent(type="RUN_ERROR", code="AGENT_ERROR", message=f"{type(exc).__name__}: {exc}")
            finally:
                if not transport.detached:
                    if terminal is not None:
                        transport.events.put_nowait(terminal)
                    transport.events.put_nowait(None)

    async def cancel(self, run_id: str) -> bool:
        """Cancel exactly this run; wait for AGY idle before acknowledging."""
        transport = self._runs.get(run_id)
        if transport is None or transport.task is None or transport.task.done():
            session = self.session_manager.get(self.thread_id)
            if not session or self._parked_run_id != run_id:
                return False
            async with session.lock:
                if not session.is_parked or self._parked_run_id != run_id:
                    return False
                await self._cancel_session(session)
                self._parked_run_id = None
                return True
        if not transport.cancel_requested:
            transport.cancel_requested = True
            if transport.active:
                transport.task.cancel()
        await asyncio.shield(transport.task)
        return transport.cancelled_cleanly

    @staticmethod
    async def _cancel_session(session):
        try:
            session.bridge.abandon_pending()
            await session.conversation.cancel()
            await session.reset_stream()
            await session.conversation.wait_for_idle()
        except Exception:
            session.harness_lost = True
            raise

    def _record(self, method, **kwargs):
        if self._structured_sessions is not None:
            with self._structured_sessions() as db:
                getattr(StructuredToolHistory(db, self.thread_id), method)(**kwargs)
                db.commit()

    def _observe(self, event, bridge):
        if self._structured_sessions is None:
            return
        kind = event.type
        call_id = getattr(event, "tool_call_id", None)
        if kind == "TOOL_CALL_START":
            name = event.tool_call_name
            if name in bridge.server_tool_names or name in bridge.frontend_tool_names:
                self._tool_events[call_id] = [name, "frontend" if name in bridge.frontend_tool_names else "server", ""]
        elif call_id in self._tool_events:
            record = self._tool_events[call_id]
            if kind == "TOOL_CALL_ARGS":
                record[2] += event.delta
            elif kind == "TOOL_CALL_END":
                self._record("record_call", tool_call_id=call_id, name=record[0], kind=record[1], arguments=record[2] or "{}")
            elif kind == "TOOL_CALL_RESULT":
                self._record("record_result", tool_call_id=call_id, message_id=event.message_id, content=event.content)
                self._tool_events.pop(call_id, None)

    def _apply_client_answers(self, bridge, input_data):
        pending = bridge.pending_ids() - bridge.pending_interrupt_ids()
        result = super()._apply_client_answers(bridge, input_data)
        accepted = pending - bridge.pending_ids()
        for message in reversed(input_data.messages):
            call_id = getattr(message, "tool_call_id", None)
            if message.role == "tool" and call_id in accepted and call_id in self._tool_events:
                self._record("record_result", tool_call_id=call_id, message_id=message.id, content=message.content)
                self._tool_events.pop(call_id, None)
                accepted.remove(call_id)
        return result

    async def close(self):
        tasks = [run.task for run in self._runs.values() if run.task is not None]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        await super().close()

    async def _run_locked(self, session, input_data):
        state = self._binding.load()
        if state is None or state.conversation_record_id != self.thread_id:
            raise RuntimeError("Conversation binding disappeared")
        identity = session.agent.conversation_id
        if state.sdk_conversation_id and identity and identity != state.sdk_conversation_id:
            raise RuntimeError("AGY did not resume the bound conversation")
        session.forwarded_prompts.update(self._forwarded_prompt_ids())

        saved_id = state.sdk_conversation_id

        def persist():
            nonlocal saved_id
            identity = session.agent.conversation_id
            if identity and saved_id and identity != saved_id:
                raise RuntimeError('AGY did not resume the bound conversation')
            if identity and not saved_id:
                if not self._binding.persist_identity(identity):
                    raise RuntimeError('Cannot persist AGY conversation identity')
                saved_id = identity

        transport = self._runs[input_data.run_id]
        if transport.cancel_requested:
            transport.cancelled_cleanly = True
            yield RunErrorEvent(type="RUN_ERROR", code="CANCELLED", message="Run cancelled")
            return

        transport.active = True
        try:
            async for event in super()._run_locked(session, input_data):
                persist()
                self._observe(event, session.bridge)
                if self._structured_sessions is not None and event.type in {"TOOL_CALL_RESULT", "RUN_FINISHED", "RUN_ERROR"}:
                    with self._structured_sessions() as db:
                        StructuredToolHistory(db, self.thread_id).bind_available(session.conversation)
                        db.commit()
                if event.type == "RUN_FINISHED" and not session.is_parked and self._completion_pending():
                    yield RunErrorEvent(type="RUN_ERROR", code="AGENT_ERROR", message="Required synthesis was not registered")
                elif self._show_reasoning or not getattr(event.type, "value", event.type).startswith(("REASONING", "THINKING")):
                    yield event
        except asyncio.CancelledError:
            if transport.cancel_requested:
                # This override runs inside the official session lock. Do
                # not release it until the SDK can accept the next prompt.
                try:
                    await self._cancel_session(session)
                    transport.cancelled_cleanly = True
                except Exception:
                    session.harness_lost = True
                    raise
            raise
        finally:
            transport.active = False
            persist()
