"""Scoped product configuration and persistence for the official AG-UI adapter.

The caller owns the RouterLLMBridge lifetime and supplies a server-authorized
binding and configuration. AG-UI still owns run dispatch, tools and translation.
"""
from __future__ import annotations

from collections.abc import Sequence

from ag_ui.core import RunAgentInput
from ag_ui_antigravity import AntigravityAgent
from google.antigravity import types
from google.antigravity.tools.tool_runner import ToolWithSchema

from app.llm.router_bridge import RouterLLMBridge
from app.services.agent_runtime_binding import ScopedAgentRuntimeBinding
from app.services.maestro_agui_subagents import (
    MaestroSubagentEventTranslator,
    MaestroSubagentLifecycleHook,
)

class MaestroAguiAgent(AntigravityAgent):
    """One adapter for one authorized product conversation."""

    def __init__(
        self,
        *,
        binding: ScopedAgentRuntimeBinding,
        router_bridge: RouterLLMBridge,
        app_data_dir: str,
        product_hooks: Sequence = (),
        skills_paths: Sequence[str] = (),
        admitted_referential_revision: str | None = None,
        **config,
    ):
        state = binding.load()
        if state is None or not state.conversation_record_id or not state.sdk_storage_path:
            raise ValueError("A scoped conversation and storage binding are required")
        self.thread_id = state.conversation_record_id
        self._binding = binding
        self._admitted_referential_revision = admitted_referential_revision
        self._app_data_dir = app_data_dir
        self._product_hooks = tuple(product_hooks)
        self._skills_paths = list(skills_paths)
        self._parked_run_id = None
        self._active_run_ids: set[str] = set()
        self._translator_reset_originals = {}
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
        # AG-UI 0.2.1 wraps server tools in an event-emitting callable, losing
        # the SDK's explicit schema wrapper. Restore that wrapper around the
        # adapter's callable, preserving native dispatch and result events.
        schemas = {
            tool.__name__: tool.input_schema
            for tool in self._static_tools if isinstance(tool, ToolWithSchema)
        }
        agent._config.tools = [
            ToolWithSchema(tool, schemas[tool.__name__])
            if getattr(tool, "__name__", None) in schemas
            and not isinstance(tool, ToolWithSchema) else tool
            for tool in agent._config.tools
        ]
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
        agent._pending_hooks.append(
            MaestroSubagentLifecycleHook(
                lambda: getattr(bridge, "_maestro_subagent_translator", None),
                bridge.emit,
            )
        )
        return agent

    async def _steps_with_bridge(self, session, bridge):
        # AntigravityAgent creates/captures the translator immediately before
        # entering this iterator.  Any later reset must use the adapter's normal
        # lifecycle again, otherwise a terminal reset would accidentally leave
        # a fresh translator attached to the next turn.
        self._restore_reset_stream(session)
        async for step in super()._steps_with_bridge(session, bridge):
            # AntigravityAgent checks step_failure() before calling translate(),
            # so a failing child would otherwise skip SUBAGENT_ERROR entirely.
            if (
                step.status == types.StepStatus.ERROR
                and isinstance(session.translator, MaestroSubagentEventTranslator)
            ):
                async for event in session.translator.translate_subagent_failure(step):
                    bridge.emit(event)
            yield step

    def _install_subagent_translator(self, session) -> None:
        if session.translator is not None:
            return
        session.translator = MaestroSubagentEventTranslator(
            structured_output_as=self._structured_output_as,
            emit_builtin_tool_calls=self._emit_builtin_tool_calls,
        )
        session.bridge._maestro_subagent_translator = session.translator
        for name in session.bridge.frontend_tool_names | session.bridge.server_tool_names:
            session.translator.suppress_tool(name)

    def _arm_subagent_translator(self, session) -> None:
        """Keep our translator across the adapter's new-turn preflight reset.

        Adapter 0.2.1 exposes ``session.translator`` publicly but no translator
        factory.  Its new-prompt path calls ``reset_stream()`` before creating
        the translator, so simply pre-populating that slot is insufficient.
        Wrap only that preflight window; ``_steps_with_bridge`` restores the
        adapter method before stream consumption and terminal cleanup.
        """
        self._install_subagent_translator(session)
        key = id(session)
        if key in self._translator_reset_originals:
            return
        original = session.reset_stream

        async def reset_stream_with_native_subagents():
            failure = await original()
            self._install_subagent_translator(session)
            return failure

        self._translator_reset_originals[key] = original
        session.reset_stream = reset_stream_with_native_subagents

    def _restore_reset_stream(self, session, *, clear_translator: bool = False) -> None:
        original = self._translator_reset_originals.pop(id(session), None)
        if original is None:
            return
        session.reset_stream = original
        # If the base iterator never started (for example, stale-harness early
        # return), the temporary translator was never captured for a turn.
        if clear_translator:
            session.translator = None

    @property
    def busy(self):
        return bool(self._active_run_ids)

    @property
    def parked(self):
        session = self.session_manager.get(self.thread_id)
        return bool(session and session.is_parked)

    async def run(self, input_data: RunAgentInput):
        async for event in self.start_run(input_data):
            yield event

    def start_run(self, input_data: RunAgentInput):
        if input_data.thread_id != self.thread_id:
            raise ValueError("AG-UI thread does not match the scoped conversation")
        if self._active_run_ids:
            raise ValueError("Conversation already has an active AG-UI run")
        self._active_run_ids.add(input_data.run_id)
        self._parked_run_id = None
        return self._run_request(input_data)

    async def _run_request(self, input_data):
        try:
            async for event in super().run(input_data):
                yield event
        finally:
            self._parked_run_id = input_data.run_id if self.parked else None
            self._active_run_ids.discard(input_data.run_id)

    async def cancel(self, run_id: str) -> bool:
        """Cancel exactly this run using AGY's conversation lifecycle."""
        if run_id not in self._active_run_ids:
            session = self.session_manager.get(self.thread_id)
            if not session or self._parked_run_id != run_id:
                return False
            async with session.lock:
                if not session.is_parked or self._parked_run_id != run_id:
                    return False
                await self._cancel_session(session)
                self._parked_run_id = None
                return True
        session = self.session_manager.get(self.thread_id)
        if session is None:
            return False
        await session.conversation.cancel()
        # The upstream adapter owns the per-thread lock for the whole run.
        # Waiting for it is enough to know cancellation cleanup completed,
        # without creating a second task/queue lifecycle in Maestro.
        async with session.lock:
            pass
        return True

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

    async def _run_locked(self, session, input_data):
        state = self._binding.load()
        if state is None or state.conversation_record_id != self.thread_id:
            raise RuntimeError("Conversation binding disappeared")
        identity = session.agent.conversation_id
        if state.sdk_conversation_id and identity and identity != state.sdk_conversation_id:
            raise RuntimeError("AGY did not resume the bound conversation")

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

        # New root admission only. Native continuation messages contain tool results,
        # not users; they keep the original snapshot and must not update the marker.
        revision = self._admitted_referential_revision
        if revision and any(message.role == "user" for message in input_data.messages):
            if not self._binding.remember_referential_revision(revision):
                raise RuntimeError("Cannot record admitted referential revision")
        self._arm_subagent_translator(session)
        try:
            async for event in super()._run_locked(session, input_data):
                persist()
                yield event
        finally:
            self._restore_reset_stream(session, clear_translator=True)
            persist()
