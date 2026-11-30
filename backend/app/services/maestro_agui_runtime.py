"""Product composition for the official AGY/AG-UI runtime.

Only active/parked adapters are retained. AGY owns the conversation, AG-UI
owns dispatch, and assistant-ui owns the queue. No durable run scheduler.
"""
from __future__ import annotations

import asyncio
from contextlib import aclosing, asynccontextmanager
from dataclasses import dataclass
from uuid import uuid4

from ag_ui.core import RunAgentInput
from ag_ui_antigravity.session_manager import tool_signature
from fastapi import HTTPException
from google.antigravity import CapabilitiesConfig, types
from google.antigravity.hooks import hooks
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.api.workspace_endpoints import _validated_chat_reference_ids, _workspace_turn_context
from app.core.config import settings
from app.investigation import InvestigationCases
from app.llm.router_bridge import RouterLLMBridge
from app.services.agent_runtime_binding import ScopedAgentRuntimeBinding
from app.services.maestro_agent import (
    MaestroAgentService, ResearchCapability, SYNTHESIS_CONTINUATION_LIMIT,
    _investigation_capability, default_agent_skills_path, default_agy_app_data_dir,
)
from app.services.maestro_agui_bridge import MaestroAguiAgent
from app.services.maestro_agui_history import HistoryMismatch, completed_final_answer, project_completed_history
from app.workspace_core import AuthorizationDenied


class SendContext(BaseModel):
    """Client selection is data, never the caller's authorization scope."""
    model_config = ConfigDict(frozen=True, coerce_numbers_to_str=True, extra="forbid")
    workspace_id: str
    conversation_id: str
    client_message_id: str = Field(min_length=1)
    candidate_ids: tuple[int, ...] = ()
    candidate_id: int | None = None
    autonomous_candidate_id: int | None = None
    investigation_id: str | None = None


@dataclass(frozen=True)
class ProductScope:
    workspace_id: str
    conversation_id: str
    execution_context: object
    policy: object
    sessions: object
    workspace_cases: object
    conversation_cases: object
    turn_cases: object
    context_service: object

    def authorize(self, action: str):
        if self.execution_context.workspace_id != self.workspace_id:
            raise HTTPException(403, "Workspace scope mismatch")
        try:
            with self.sessions() as db:
                workspace = self.workspace_cases.get(db, self.execution_context, self.workspace_id)
                conversation = self.conversation_cases.get(db, self.execution_context, self.workspace_id, self.conversation_id)
                if workspace is None or conversation is None:
                    raise HTTPException(404, "Conversation not found")
                self.policy.authorize(self.execution_context, action=action, workspace_id=self.workspace_id,
                                      resource_kind="conversation", resource_id=self.conversation_id)
                return conversation.sdk_conversation_id
        except AuthorizationDenied as exc:
            raise HTTPException(403, str(exc)) from exc

    def binding(self):
        return ScopedAgentRuntimeBinding(self.sessions, self.turn_cases, self.execution_context,
                                         self.workspace_id, self.conversation_id)

    def context(self, envelope, message):
        try:
            with self.sessions() as db:
                ws = self.workspace_cases.get(db, self.execution_context, self.workspace_id)
                conv = self.conversation_cases.get(db, self.execution_context, self.workspace_id, self.conversation_id)
                if ws is None or conv is None:
                    raise HTTPException(404, "Conversation not found")
                ids = (*envelope.candidate_ids, *(i for i in (envelope.candidate_id, envelope.autonomous_candidate_id) if i is not None))
                _validated_chat_reference_ids(self.context_service, db, self.workspace_id, ids)
                if envelope.investigation_id and InvestigationCases(self.policy).get(
                    db, self.execution_context, self.workspace_id, envelope.investigation_id,
                ) is None:
                    raise HTTPException(404, "Investigation not found")
                context = _workspace_turn_context(
                    ws, message, envelope.candidate_id, conv, f"{self.conversation_id}:{envelope.client_message_id}",
                    db=db, context_service=self.context_service, execution_context=self.execution_context,
                    autonomous_candidate_id=envelope.autonomous_candidate_id,
                    investigation_id=envelope.investigation_id, referenced_candidate_ids=envelope.candidate_ids,
                    authorization_policy=self.policy,
                )
                return context
        except AuthorizationDenied as exc:
            raise HTTPException(403, str(exc)) from exc


class SynthesisRule:
    """The existing price-research admission rule, driven by live domain metadata."""
    def __init__(self, context, tools):
        self.context = context
        self.available = any(t.__name__ == "registrar_sintese_pesquisa_precos" for t in tools)

    def pending(self):
        return (self.available and bool(self.context.metadata.get("investigation_id"))
                and _investigation_capability(self.context) is ResearchCapability.PRICE_RESEARCH
                and not (self.context.metadata.get("investigation_synthesis_record") or {}).get("checkpoint_id"))

    async def stop(self, args):
        if (not args.error_message and args.stop_reason == types.StopReason.UNSPECIFIED
                and self.pending() and args.continuation_count < SYNTHESIS_CONTINUATION_LIMIT):
            return types.StopHookResult(decision=types.StopDecision.CONTINUE, reason=(
                "The required price research synthesis has not been admitted. Complete the original request "
                "and register the supported findings with registrar_sintese_pesquisa_precos "
                "(achados=[] only if warranted). Preserve accepted decisions and completed work before answering."
            ))
        return types.StopHookResult()


@dataclass
class _LiveAdapter:
    agent: MaestroAguiAgent
    provider: RouterLLMBridge
    principal: object
    envelope: SendContext
    user_ids: set[str]
    tool_signature: str


class MaestroAguiRuntime:
    def __init__(self, *, service_factory=MaestroAgentService, app_data_dir=None):
        self._service_factory = service_factory
        self._app_data_dir = app_data_dir
        self._live: dict[tuple[str, str], _LiveAdapter] = {}
        self._lock = asyncio.Lock()

    @staticmethod
    def _key(scope):
        return scope.workspace_id, scope.conversation_id

    def conversation_active(self, workspace_id: str, conversation_id: str) -> bool:
        live = self._live.get((workspace_id, conversation_id))
        return bool(live and (live.agent.busy or live.agent.parked))

    @asynccontextmanager
    async def deletion_guard(self):
        """Serialize deletion with run admission and completed-history loading."""
        async with self._lock:
            yield

    @staticmethod
    def _envelope(scope, input_data, *, required=True):
        forwarded = input_data.forwarded_props or {}
        raw = forwarded.get("runConfig") if isinstance(forwarded, dict) else None
        if raw is None and not required:
            return None
        try:
            envelope = SendContext.model_validate(raw)
        except ValidationError as exc:
            raise HTTPException(422, "Invalid AG-UI runConfig") from exc
        if (envelope.workspace_id, envelope.conversation_id) != MaestroAguiRuntime._key(scope):
            raise HTTPException(400, "AG-UI runConfig scope mismatch")
        return envelope

    def _service(self, scope):
        return self._service_factory(session_factory=scope.sessions, authorization_policy=scope.policy)

    def _build(self, scope, service, **kwargs):
        provider = RouterLLMBridge(router=service.llm, model="router-maestro").start()
        try:
            agent = MaestroAguiAgent(binding=scope.binding(), router_bridge=provider,
                app_data_dir=self._app_data_dir or default_agy_app_data_dir(),
                skills_paths=[default_agent_skills_path()], **kwargs)
        except BaseException:
            provider.stop()
            raise
        return agent, provider

    async def _dispose(self, live):
        try:
            await live.agent.close()
        finally:
            live.provider.stop()

    async def _settled(self, key, agent):
        async with self._lock:
            live = self._live.get(key)
            if live is not None and live.agent is agent and not agent.busy and not agent.parked:
                self._live.pop(key)
                await self._dispose(live)

    async def _stream(self, key, agent, stream):
        try:
            async with aclosing(stream):
                async for event in stream:
                    yield event
        finally:
            await self._settled(key, agent)

    async def open_run(self, scope: ProductScope, input_data: RunAgentInput):
        if input_data.thread_id != scope.conversation_id:
            raise HTTPException(400, "AG-UI thread does not match conversation")
        key = self._key(scope)
        user_messages = [m for m in input_data.messages if m.role == "user"]
        async with self._lock:
            scope.authorize("agent_turn.begin")
            live = self._live.get(key)
            if live is not None:
                if live.agent.busy:
                    raise HTTPException(409, "Conversation already running")
                if live.agent.parked:
                    if live.principal != scope.execution_context.principal:
                        raise HTTPException(403, "Parked turn belongs to another principal")
                    envelope = self._envelope(scope, input_data, required=False)
                    if envelope is not None and envelope != live.envelope:
                        raise HTTPException(409, "Parked turn cannot change its run context")
                    if any(m.id not in live.user_ids for m in user_messages):
                        raise HTTPException(409, "Resolve or cancel the parked turn before sending a new message")
                    if tool_signature(input_data.tools or []) != live.tool_signature:
                        raise HTTPException(409, "Parked turn cannot change its tool configuration")
                    stream = live.agent.start_run(input_data.model_copy(
                        update={"messages": [m for m in input_data.messages if m.role == "tool"]},
                    ))
                    return self._stream(key, live.agent, stream)
                self._live.pop(key)
                await self._dispose(live)

            envelope = self._envelope(scope, input_data)
            if not user_messages or input_data.resume or (input_data.forwarded_props or {}).get("command"):
                raise HTTPException(409, "No live turn to resume" if input_data.resume else "A new user message is required")
            message = user_messages[-1]
            if not isinstance(message.content, str):
                raise HTTPException(422, "Maestro requires a text message")
            context = scope.context(envelope, message.content)
            service = self._service(scope)
            plan = service._prepare_investigation_plan(scope.sessions, scope.execution_context, context)
            tools = service._create_isolated_domain_tools(scope.sessions, context, scope.execution_context)
            if {t.name for t in input_data.tools or []} & {t.__name__ for t in tools}:
                raise HTTPException(400, "Frontend tools cannot replace scoped domain tools")
            rule = SynthesisRule(context, tools)
            deep = settings.DEEP_ANALYSIS_ENABLED
            children = [service.runtime._deep_analysis_subagent(tools,
                trajectory_plan=plan,
                capability=context.workspace_type, question=context.user_message,
                workspace_context=context.metadata.get("workspace_context"))] if deep else []
            agent, provider = self._build(scope, service,
                system_instructions=service.build_system_prompt(context), tools=tools, subagents=children,
                capabilities=CapabilitiesConfig(enable_subagents=deep, agent_behavior=types.AgentBehavior.INTERACTIVE,
                    enabled_tools=[types.BuiltinTools.ASK_QUESTION] + ([types.BuiltinTools.INVOKE_SUBAGENT] if deep else [])),
                product_hooks=[hooks.stop(rule.stop)] if rule.available else [],
            )
            live = _LiveAdapter(agent, provider, scope.execution_context.principal, envelope,
                                {m.id for m in user_messages}, tool_signature(input_data.tools or []))
            self._live[key] = live
            # Only the new prompt goes to AGY. Its own history is authoritative.
            stream = agent.start_run(input_data.model_copy(
                update={"messages": [message.model_copy(update={"content": context.user_message})]},
            ))
            return self._stream(key, agent, stream)

    async def cancel(self, scope, run_id):
        scope.authorize("agent_turn.control.cancel")
        live = self._live.get(self._key(scope))
        if live is None:
            return False
        if live.principal != scope.execution_context.principal:
            raise HTTPException(403, "Run belongs to another principal")
        cancelled = await live.agent.cancel(run_id)
        if cancelled:
            await self._settled(self._key(scope), live.agent)
        return cancelled

    async def history(self, scope):
        def project(conversation, db):
            return project_completed_history(conversation, scope.conversation_id)

        return await self._read_completed(scope, project,
            empty={"threadId": scope.conversation_id, "messages": [], "running": False})

    async def final_answer(self, scope, user_message_id=None):
        return await self._read_completed(
            scope, lambda conversation, db: completed_final_answer(conversation, user_message_id),
            empty=None,
        )

    async def _read_completed(self, scope, project, *, empty):
        key = self._key(scope)
        async with self._lock:
            identity = scope.authorize("conversation.read")
            live = self._live.get(key)
            if live is not None:
                if live.agent.busy or live.agent.parked:
                    raise HTTPException(409, "Conversation is not complete")
                self._live.pop(key)
                await self._dispose(live)
            if not identity:
                return empty
            agent, provider = self._build(scope, self._service(scope))
            try:
                inp = RunAgentInput(threadId=scope.conversation_id, runId=str(uuid4()), messages=[], tools=[])
                session = await agent.session_manager.get_or_create(scope.conversation_id,
                    signature=tool_signature([]), factory=lambda bridge, prev: agent._build_agent(bridge, inp, prev))
                with scope.sessions() as db:
                    return project(session.conversation, db)
            except HistoryMismatch as exc:
                raise HTTPException(409, str(exc)) from exc
            finally:
                try:
                    await agent.close()
                finally:
                    provider.stop()

    async def trajectory_history(self, scope):
        """Read authoritative SDK steps for the scoped Investigation projection."""
        return await self._read_completed(
            scope, lambda conversation, db: conversation.history, empty=[],
        )

    async def close(self):
        async with self._lock:
            live, self._live = list(self._live.values()), {}
        await asyncio.gather(*(self._dispose(item) for item in live))
