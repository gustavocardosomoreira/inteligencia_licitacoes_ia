"""Isolated AG-UI routes; the application supplies the authorized agent resolver."""
from __future__ import annotations

from collections.abc import Awaitable, Callable
from contextlib import aclosing
from typing import TYPE_CHECKING, Any

from ag_ui.core import RunAgentInput
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session, sessionmaker
from sse_starlette.sse import EventSourceResponse

from app.api.execution_dependencies import get_authorization_policy, get_execution_context, require_active_workspace
from app.api.workspace_endpoints import (
    get_agent_turn_cases, get_conversation_cases, get_workspace_cases, get_workspace_context_service,
)
from app.db.session import get_db
from app.workspace_core import AuthorizationPolicy, ExecutionContext

if TYPE_CHECKING:
    from app.services.maestro_agui_bridge import MaestroAguiAgent
    from app.services.maestro_agui_runtime import MaestroAguiRuntime, ProductScope
    from app.services.workspace_context_service import WorkspaceContextService
    from app.workspace_core import AgentTurnCases, ConversationCases, WorkspaceLifecycleCases
else:
    MaestroAguiAgent = MaestroAguiRuntime = ProductScope = Any
    WorkspaceContextService = AgentTurnCases = ConversationCases = WorkspaceLifecycleCases = Any


AgentResolver = Callable[[str, str, Request], Awaitable[MaestroAguiAgent]]


def create_agui_router(resolve_agent: AgentResolver) -> APIRouter:
    """Resolve an authorized, reusable agent for this workspace/conversation.

    The resolver must enforce product scope and own agent/provider lifetime;
    the request body is never a source of authorization or configuration.
    """
    router = APIRouter(prefix="/api/workspace", tags=["Maestro AG-UI"])
    base = "/{workspace_id}/conversations/{conversation_id}/agui"

    async def scoped_agent(workspace_id: str, conversation_id: str, request: Request):
        agent = await resolve_agent(workspace_id, conversation_id, request)
        if agent.thread_id != conversation_id:
            raise HTTPException(404, "Conversation not found")
        return agent

    @router.post(base + "/run")
    async def run(workspace_id: str, conversation_id: str, input_data: RunAgentInput, request: Request):
        if input_data.thread_id != conversation_id:
            raise HTTPException(400, "AG-UI thread does not match conversation")
        agent = await scoped_agent(workspace_id, conversation_id, request)

        async def events():
            async with aclosing(agent.run(input_data)) as stream:
                async for event in stream:
                    yield {"data": event.model_dump_json(by_alias=True, exclude_none=True)}

        return EventSourceResponse(events(), sep="\n")

    @router.post(base + "/runs/{run_id}/cancel")
    async def cancel(workspace_id: str, conversation_id: str, run_id: str, request: Request):
        agent = await scoped_agent(workspace_id, conversation_id, request)
        if not await agent.cancel(run_id):
            raise HTTPException(404, "Active run not found")
        return {"cancelled": True}

    return router


def get_product_scope(
    workspace_id: str, conversation_id: str,
    db: Session = Depends(get_db),
    context: ExecutionContext = Depends(get_execution_context),
    policy: AuthorizationPolicy = Depends(get_authorization_policy),
    workspaces: WorkspaceLifecycleCases = Depends(get_workspace_cases),
    conversations: ConversationCases = Depends(get_conversation_cases),
    turns: AgentTurnCases = Depends(get_agent_turn_cases),
    context_service: WorkspaceContextService = Depends(get_workspace_context_service),
) -> ProductScope:
    from app.services.maestro_agui_runtime import ProductScope

    return ProductScope(workspace_id, conversation_id, context, policy,
                        sessionmaker(bind=db.get_bind(), expire_on_commit=False),
                        workspaces, conversations, turns, context_service)


def get_product_runtime(request: Request) -> MaestroAguiRuntime:
    runtime = getattr(request.app.state, "maestro_agui_runtime", None)
    if runtime is None:
        from app.services.maestro_agui_runtime import MaestroAguiRuntime

        runtime = MaestroAguiRuntime()
        request.app.state.maestro_agui_runtime = runtime
    return runtime


def create_product_agui_router(runtime: MaestroAguiRuntime | None = None) -> APIRouter:
    router = APIRouter(prefix="/api/workspace", tags=["Maestro AG-UI"], dependencies=[Depends(require_active_workspace)])
    base = "/{workspace_id}/conversations/{conversation_id}/agui"

    @router.post(base + "/run")
    async def run(input_data: RunAgentInput, request: Request, scope: ProductScope = Depends(get_product_scope)):
        stream = await (runtime or get_product_runtime(request)).open_run(scope, input_data)

        async def events():
            async with aclosing(stream):
                async for event in stream:
                    yield {"data": event.model_dump_json(by_alias=True, exclude_none=True)}

        return EventSourceResponse(events(), sep="\n")

    @router.get(base + "/history")
    async def history(request: Request, scope: ProductScope = Depends(get_product_scope)):
        return await (runtime or get_product_runtime(request)).history(scope)

    @router.post(base + "/runs/{run_id}/cancel")
    async def cancel(run_id: str, request: Request, scope: ProductScope = Depends(get_product_scope)):
        if not await (runtime or get_product_runtime(request)).cancel(scope, run_id):
            raise HTTPException(404, "Active run not found")
        return {"cancelled": True}

    return router
