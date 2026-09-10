"""
SSE (Server-Sent Events) endpoint para análise profunda progressiva via SDK Antigravity Agent.
"""
import asyncio
import json
import logging
from typing import AsyncGenerator, Optional, List
from pydantic import BaseModel

from fastapi import APIRouter, Depends, HTTPException
from sse_starlette.sse import EventSourceResponse
from sqlalchemy.orm import Session, sessionmaker

from app.db.session import get_db
from app.domain.agent_contract import AgentEvent, AgentEventType, AgentInputContext
from app.services.maestro_agent import MaestroAgentService
from app.services.workspace_context_service import WorkspaceContextService
from app.services.conversation_lease import acquire_workspace_lease, leased_event_stream
from app.api.execution_dependencies import get_authorization_policy, get_execution_context
from app.api.workspace_endpoints import (
    _candidate_reference_from_message,
    get_conversation_cases,
    get_workspace_context_service,
    get_workspace_cases,
)
from app.services.turn_activity import TurnActivityService, public_agent_event_payload
from app.services.turn_control import turn_execution_registry
from app.workspace_core import (
    AuthorizationDenied,
    AuthorizationPolicy,
    ConversationCases,
    ExecutionContext,
    WorkspaceLifecycleCases,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/workspace", tags=["Análise Profunda SSE"])


def _turn_event_data(payload: dict, turn_id: Optional[str]) -> str:
    """Attach the application turn handle to an already-safe SSE payload."""
    safe_payload = dict(payload)
    if turn_id:
        safe_payload["turn_id"] = turn_id
    return json.dumps(safe_payload, ensure_ascii=False)


class ResumeCheckpointRequest(BaseModel):
    checkpoint_id: str
    resposta: str  # Decisão ou instrução fornecida pelo usuário no frontend
    conversation_id: Optional[str] = None


class IniciarAnaliseRequest(BaseModel):
    candidate_ids: Optional[List[int]] = None
    prompt_adicional: Optional[str] = None
    conversation_id: Optional[str] = None


def _build_deep_analysis_workspace_context(
    context_service: WorkspaceContextService,
    db: Session,
    workspace_id: str,
    *,
    user_prompt: Optional[str] = None,
    resume_history: Optional[list] = None,
):
    """Resolve deep-analysis focus before the Maestro stream starts.

    Deep analysis is an explicit focus surface. A prompt ``@`` reference wins;
    resumed history may carry the same user intent. Otherwise the service's
    bounded autonomous queue selection supplies the candidate. The ordinary
    chat route keeps its own lazy, directory-only behavior.
    """
    at_reference = (
        _candidate_reference_from_message(user_prompt)
        if isinstance(user_prompt, str)
        else None
    )
    if at_reference is None:
        for entry in reversed(resume_history or []):
            if not isinstance(entry, dict):
                continue
            content = entry.get("content")
            if not isinstance(content, str):
                continue
            at_reference = _candidate_reference_from_message(content)
            if at_reference is not None:
                break
    autonomous_candidate_id = (
        None
        if at_reference is not None
        else context_service.choose_autonomous_candidate_id(db, workspace_id)
    )
    return context_service.build_workspace_turn_context(
        db,
        workspace_id,
        at_reference=at_reference,
        autonomous_candidate_id=autonomous_candidate_id,
    )


def _build_agent_input_context(
    ws,
    *,
    user_prompt: Optional[str] = None,
    resume_history: Optional[list] = None,
    turn_id: Optional[str] = None,
    workspace_context: Optional[object] = None,
    conversation_id: Optional[str] = None,
) -> AgentInputContext:
    criterios = json.loads(ws.criterios_json) if ws.criterios_json else {}
    metadata = {}
    if conversation_id:
        metadata["conversation_id"] = conversation_id
    if workspace_context is not None:
        metadata["workspace_context"] = workspace_context
    if turn_id:
        metadata["turn_id"] = turn_id
    return AgentInputContext(
        workspace_id=ws.id,
        workspace_type=ws.modo_operacao or "pesquisa_precos",
        descricao_necessidade=ws.descricao_necessidade,
        criterios=criterios,
        maestro_instructions=ws.maestro_instructions or "",
        user_message=user_prompt
        or "Iniciar Pesquisa Completa de Preços conforme Art. 23.",
        chat_history=resume_history or [],
        metadata=metadata,
    )


async def _analysis_event_generator(
    workspace_id: str,
    db: Session,
    agent_context: AgentInputContext,
    turn_id: Optional[str] = None,
    execution_context: Optional[ExecutionContext] = None,
    authorization_policy: Optional[AuthorizationPolicy] = None,
) -> AsyncGenerator[dict, None]:
    """
    Generator async que consome stream_run() do MaestroAgentService e formata eventos para SSE.
    """
    if db.in_transaction():
        db.rollback()
    activity_sessions = sessionmaker(bind=db.get_bind(), expire_on_commit=False)
    agent_service = MaestroAgentService(
        session_factory=activity_sessions,
        authorization_policy=authorization_policy,
    )

    turn_status = "completed"
    try:
        stream_kwargs = {"db": None}
        if execution_context is not None:
            stream_kwargs["execution_context"] = execution_context
        async for agent_event in agent_service.stream_run(agent_context, **stream_kwargs):
            activity_row = None
            payload = public_agent_event_payload(agent_event)
            if turn_id:
                with activity_sessions() as activity_db:
                    activity = TurnActivityService(activity_db)
                    activity_row = activity.record_event(workspace_id, turn_id, agent_event)
                    parent_event = activity_row.turn_id == turn_id
                    if parent_event and agent_event.event_type.value == "checkpoint":
                        turn_status = "awaiting_input"
                        activity.mark_awaiting_input(workspace_id, turn_id)
                    elif parent_event and agent_event.event_type.value == "error":
                        turn_status = "failed"
                    elif parent_event and (
                        agent_event.event_type.value == "pipeline_step"
                        and agent_event.payload.get("status") in {"cancelled", "stopped"}
                    ):
                        turn_status = "stopped"
                    elif parent_event and (
                        agent_event.event_type.value == "pipeline_step"
                        and agent_event.payload.get("step") == "agent_run"
                        and agent_event.payload.get("status") == "completed"
                    ):
                        turn_status = "completed"
                    target_turn = activity_row.turn
                    payload.update({
                        "trajectory_id": target_turn.trajectory_id,
                        "parent_turn_id": target_turn.parent_turn_id,
                        "trajectory_kind": target_turn.trajectory_kind,
                        "trajectory_label": target_turn.trajectory_label,
                        "turn_id": activity_row.turn_id,
                        "activity_id": activity_row.id,
                        "step_id": activity_row.step_id,
                        "sequence": activity_row.sequence,
                        "created_at": (
                            activity_row.created_at.isoformat()
                            if activity_row.created_at
                            else None
                        ),
                    })
            yield {
                "event": agent_event.event_type.value,
                "data": json.dumps(payload, ensure_ascii=False)
            }
            await asyncio.sleep(0)
    except asyncio.CancelledError:
        turn_status = "stopped"
        raise
    except Exception as e:
        turn_status = "failed"
        logger.exception(f"Erro no streaming SSE do workspace {workspace_id}: {e}")
        yield {
            "event": "error",
            "data": json.dumps({"mensagem": "A execução encontrou um erro."}, ensure_ascii=False)
        }
    finally:
        if turn_id:
            control = turn_execution_registry.get(turn_id)
            if control is not None and control.cancel_requested:
                turn_status = "stopped"
            with activity_sessions() as activity_db:
                TurnActivityService(activity_db).finish_turn(
                    workspace_id, turn_id, status=turn_status
                )
        turn_execution_registry.unregister(turn_id)

# ─────────────────────────────────────────────
# Endpoints
# ─────────────────────────────────────────────

@router.get(
    "/{workspace_id}/deep_analysis/stream",
    summary="Stream SSE do Agent Loop Maestro"
)
async def deep_analysis_stream(
    workspace_id: str,
    prompt: Optional[str] = None,
    conversation_id: Optional[str] = None,
    db: Session = Depends(get_db),
    context_service: WorkspaceContextService = Depends(get_workspace_context_service),
    workspace_cases: WorkspaceLifecycleCases = Depends(get_workspace_cases),
    conversation_cases: ConversationCases = Depends(get_conversation_cases),
    execution_context: ExecutionContext = Depends(get_execution_context),
    authorization_policy: AuthorizationPolicy = Depends(get_authorization_policy),
):
    try:
        ws = workspace_cases.get(db, execution_context, workspace_id)
    except AuthorizationDenied as exc:
        raise HTTPException(status_code=403, detail=str(exc) or "Acesso negado") from exc
    if not ws:
        raise HTTPException(status_code=404, detail="Workspace não encontrado")
    try:
        conversation = conversation_cases.get(
            db, execution_context, workspace_id, conversation_id
        )
    except AuthorizationDenied as exc:
        raise HTTPException(status_code=403, detail=str(exc) or "Acesso negado") from exc
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversa não encontrada")
    try:
        lease = acquire_workspace_lease(
            conversation_cases,
            execution_context,
            db,
            workspace_id,
            conversation.id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    activity = TurnActivityService(db)
    turn_id = activity.start_turn(workspace_id, conversation_id=conversation.id)
    turn_execution_registry.register(workspace_id, turn_id)
    workspace_context = _build_deep_analysis_workspace_context(
        context_service,
        db,
        workspace_id,
        user_prompt=prompt,
    )
    agent_context = _build_agent_input_context(
        ws,
        user_prompt=prompt,
        turn_id=turn_id,
        workspace_context=workspace_context,
        conversation_id=conversation.id,
    )
    return EventSourceResponse(
        leased_event_stream(
            lease,
            _analysis_event_generator(
                workspace_id,
                db,
                agent_context,
                turn_id=turn_id,
                execution_context=execution_context,
                authorization_policy=authorization_policy,
            ),
        ),
        media_type="text/event-stream"
    )

@router.post(
    "/{workspace_id}/deep_analysis/iniciar",
    summary="Iniciar Análise Profunda via SDK Agent"
)
async def iniciar_analise(
    workspace_id: str,
    req: IniciarAnaliseRequest,
    db: Session = Depends(get_db),
    workspace_cases: WorkspaceLifecycleCases = Depends(get_workspace_cases),
    conversation_cases: ConversationCases = Depends(get_conversation_cases),
    execution_context: ExecutionContext = Depends(get_execution_context),
):
    try:
        ws = workspace_cases.get(db, execution_context, workspace_id)
    except AuthorizationDenied as exc:
        raise HTTPException(status_code=403, detail=str(exc) or "Acesso negado") from exc
    if not ws:
        raise HTTPException(status_code=404, detail="Workspace não encontrado")
    try:
        conversation = conversation_cases.get(
            db, execution_context, workspace_id, req.conversation_id
        )
    except AuthorizationDenied as exc:
        raise HTTPException(status_code=403, detail=str(exc) or "Acesso negado") from exc
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversa não encontrada")

    stream_url = f"/api/workspace/{workspace_id}/deep_analysis/stream"
    if req.prompt_adicional:
        from urllib.parse import quote
        stream_url += f"?prompt={quote(req.prompt_adicional)}"
    from urllib.parse import quote
    separator = "&" if "?" in stream_url else "?"
    stream_url += f"{separator}conversation_id={quote(conversation.id)}"

    return {
        "workspace_id": workspace_id,
        "stream_url": stream_url,
        "modo": "agent_loop"
    }


@router.post(
    "/{workspace_id}/deep_analysis/resume",
    summary="Retomar agente após HITL Checkpoint (Stateless Suspension)"
)
async def resume_analise(
    workspace_id: str,
    req: ResumeCheckpointRequest,
    db: Session = Depends(get_db),
    context_service: WorkspaceContextService = Depends(get_workspace_context_service),
    workspace_cases: WorkspaceLifecycleCases = Depends(get_workspace_cases),
    conversation_cases: ConversationCases = Depends(get_conversation_cases),
    execution_context: ExecutionContext = Depends(get_execution_context),
    authorization_policy: AuthorizationPolicy = Depends(get_authorization_policy),
):
    agent_service = MaestroAgentService(
        authorization_policy=authorization_policy
    )
    try:
        ws = workspace_cases.get(db, execution_context, workspace_id)
    except AuthorizationDenied as exc:
        raise HTTPException(status_code=403, detail=str(exc) or "Acesso negado") from exc
    if not ws:
        raise HTTPException(status_code=404, detail="Workspace não encontrado")
    try:
        conversation = conversation_cases.get(
            db, execution_context, workspace_id, req.conversation_id
        )
    except AuthorizationDenied as exc:
        raise HTTPException(status_code=403, detail=str(exc) or "Acesso negado") from exc
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversa não encontrada")

    # A supported AGY interaction remains live on the original turn. Answering
    # it must not create a second session or expose AGY protocol fields.
    live_control = turn_execution_registry.find_for_workspace(
        workspace_id, req.checkpoint_id
    )
    if live_control is not None:
        if db.in_transaction():
            db.rollback()
        accepted = await live_control.answer(req.checkpoint_id, req.resposta)
        if not accepted:
            raise HTTPException(
                status_code=409,
                detail="A interação não está mais aguardando esta resposta.",
            )
        return {"turn_id": live_control.turn_id, "status": "accepted"}

    # Persisted checkpoints are intentionally not resumed after a process
    # restart: the installed AGY SDK has no supported answer-injection API.
    if ws.hitl_state_json:
        raise HTTPException(
            status_code=409,
            detail=(
                "Esta interação não pode ser retomada após o reinício do processo; "
                "o estado vivo do agente não está disponível. Inicie um novo turno."
            ),
        )
    if any(
        turn.outcome_status == "awaiting_input"
        for turn in TurnActivityService(db).list_turns(
            workspace_id,
            conversation_id=conversation.id,
        )
    ):
        raise HTTPException(
            status_code=409,
            detail=(
                "Esta interação não pode ser retomada após o reinício do processo; "
                "o estado vivo do agente não está disponível. Inicie um novo turno."
            ),
        )

    try:
        lease = acquire_workspace_lease(
            conversation_cases,
            execution_context,
            db,
            workspace_id,
            conversation.id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    try:
        history = agent_service.build_resume_history(
            db=db,
            workspace_id=workspace_id,
            user_answer=req.resposta,
            execution_context=execution_context,
        )
    except ValueError as e:
        await lease.close()
        raise HTTPException(status_code=400, detail=str(e))
    except Exception:
        await lease.close()
        raise

    activity = TurnActivityService(db)
    turn_id = activity.start_turn(workspace_id, conversation_id=conversation.id)
    turn_execution_registry.register(workspace_id, turn_id)
    workspace_context = _build_deep_analysis_workspace_context(
        context_service,
        db,
        workspace_id,
        resume_history=history,
    )
    agent_context = _build_agent_input_context(
        ws,
        resume_history=history,
        turn_id=turn_id,
        workspace_context=workspace_context,
        conversation_id=conversation.id,
    )
    return EventSourceResponse(
        leased_event_stream(
            lease,
            _analysis_event_generator(
                workspace_id,
                db,
                agent_context,
                turn_id=turn_id,
                execution_context=execution_context,
                authorization_policy=authorization_policy,
            ),
        ),
        media_type="text/event-stream"
    )
