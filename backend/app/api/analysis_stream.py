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
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.db.workspace_models import Workspace, WorkspaceConversation
from app.domain.agent_contract import AgentEvent, AgentEventType, AgentInputContext
from app.services.maestro_agent import MaestroAgentService
from app.services.workspace_service import WorkspaceService
from app.services.conversation_lease import acquire_workspace_lease, leased_event_stream
from app.api.workspace_endpoints import get_workspace_service
from app.services.turn_activity import TurnActivityService, public_agent_event_payload
from app.services.workspace_trajectory import normalize_sdk_trajectory_id
from app.services.turn_control import turn_execution_registry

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


class IniciarAnaliseRequest(BaseModel):
    candidate_ids: Optional[List[int]] = None
    prompt_adicional: Optional[str] = None


async def _analysis_event_generator(
    workspace_id: str,
    db: Session,
    user_prompt: Optional[str] = None,
    resume_history: Optional[list] = None,
    turn_id: Optional[str] = None,
    workspace_context: Optional[object] = None,
    conversation_id: Optional[str] = None,
) -> AsyncGenerator[dict, None]:
    """
    Generator async que consome stream_run() do MaestroAgentService e formata eventos para SSE.
    """
    ws = db.query(Workspace).filter_by(id=workspace_id).first()
    if not ws:
        yield {"event": "error", "data": json.dumps({"mensagem": f"Workspace {workspace_id} não encontrado."})}
        return

    criterios = json.loads(ws.criterios_json) if ws.criterios_json else {}
    
    metadata = {}
    if conversation_id:
        metadata["conversation_id"] = conversation_id
    if workspace_context is not None:
        metadata["workspace_context"] = workspace_context

    context = AgentInputContext(
        workspace_id=ws.id,
        workspace_type=ws.modo_operacao or "pesquisa_precos",
        descricao_necessidade=ws.descricao_necessidade,
        criterios=criterios,
        maestro_instructions=ws.maestro_instructions or "",
        user_message=user_prompt or "Iniciar Pesquisa Completa de Preços conforme Art. 23.",
        chat_history=resume_history or [],
        metadata={**metadata, **({"turn_id": turn_id} if turn_id else {})},
    )

    agent_service = MaestroAgentService()

    activity = TurnActivityService(db) if turn_id else None
    turn_status = "completed"
    try:
        async for agent_event in agent_service.stream_run(context, db=db):
            activity_row = None
            if activity is not None:
                activity_row = activity.record_event(workspace_id, turn_id, agent_event)
            parent_event = activity_row is None or activity_row.turn_id == turn_id
            if parent_event and agent_event.event_type.value == "checkpoint":
                turn_status = "awaiting_input"
                if activity is not None:
                    activity.mark_awaiting_input(
                        workspace_id,
                        turn_id,
                    )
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
            payload = public_agent_event_payload(agent_event)
            if turn_id:
                if activity_row is not None:
                    target_turn = activity_row.turn
                    payload.update({
                        "trajectory_id": target_turn.trajectory_id,
                        "parent_turn_id": target_turn.parent_turn_id,
                        "trajectory_kind": target_turn.trajectory_kind,
                        "trajectory_label": target_turn.trajectory_label,
                    })
                payload.update({
                    "turn_id": activity_row.turn_id if activity_row is not None else turn_id,
                    "activity_id": activity_row.id if activity_row is not None else None,
                    "step_id": activity_row.step_id if activity_row is not None else None,
                    "sequence": activity_row.sequence if activity_row is not None else None,
                    "created_at": (
                        activity_row.created_at.isoformat()
                        if activity_row is not None and activity_row.created_at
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
        if activity is not None:
            control = turn_execution_registry.get(turn_id)
            if control is not None and control.cancel_requested:
                turn_status = "stopped"
            activity.finish_turn(workspace_id, turn_id, status=turn_status)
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
    db: Session = Depends(get_db),
    service: WorkspaceService = Depends(get_workspace_service),
):
    ws = service.get_workspace(db, workspace_id)
    if not ws:
        raise HTTPException(status_code=404, detail="Workspace não encontrado")
    conversation = service.get_conversation(db, workspace_id)
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversa não encontrada")
    try:
        lease = acquire_workspace_lease(service, db, workspace_id, conversation.id)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    activity = TurnActivityService(db)
    turn_id = activity.start_turn(workspace_id, conversation_id=conversation.id)
    turn_execution_registry.register(workspace_id, turn_id)
    return EventSourceResponse(
        leased_event_stream(
            lease,
            _analysis_event_generator(
                workspace_id,
                db,
                user_prompt=prompt,
                turn_id=turn_id,
                workspace_context=service.build_workspace_turn_context(
                    db, workspace_id
                ),
                conversation_id=conversation.id,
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
):
    stream_url = f"/api/workspace/{workspace_id}/deep_analysis/stream"
    if req.prompt_adicional:
        from urllib.parse import quote
        stream_url += f"?prompt={quote(req.prompt_adicional)}"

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
    service: WorkspaceService = Depends(get_workspace_service),
):
    agent_service = MaestroAgentService()
    ws = service.get_workspace(db, workspace_id)
    if not ws:
        raise HTTPException(status_code=404, detail="Workspace não encontrado")
    conversation = service.get_conversation(db, workspace_id)
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversa não encontrada")

    # A supported AGY interaction remains live on the original turn. Answering
    # it must not create a second session or expose AGY protocol fields.
    live_control = turn_execution_registry.find_for_workspace(
        workspace_id, req.checkpoint_id
    )
    if live_control is not None:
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
        lease = acquire_workspace_lease(service, db, workspace_id, conversation.id)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    try:
        history = agent_service.build_resume_history(
            db=db,
            workspace_id=workspace_id,
            user_answer=req.resposta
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
    return EventSourceResponse(
        leased_event_stream(
            lease,
            _analysis_event_generator(
                workspace_id,
                db,
                resume_history=history,
                turn_id=turn_id,
                workspace_context=service.build_workspace_turn_context(
                    db, workspace_id
                ),
                conversation_id=conversation.id,
            ),
        ),
        media_type="text/event-stream"
    )


# ── Deep Mode: Multi-Candidate Evaluation SSE ────────────────────────────

class DeepModeRequest(BaseModel):
    candidate_ids: List[int]
    criterios: Optional[dict] = None


async def _deep_mode_batch_event_generator(
    workspace_id: str,
    candidate_ids: List[int],
    db: Session,
    criterios: Optional[dict] = None,
    turn_id: Optional[str] = None,
) -> AsyncGenerator[dict, None]:
    """
    Generator async for deep mode multi-candidate evaluation.
    Streams individual candidate evaluations then aggregate report.
    """
    ws = db.query(Workspace).filter_by(id=workspace_id).first()
    if not ws:
        yield {"event": "error", "data": json.dumps({"mensagem": f"Workspace {workspace_id} não encontrado."})}
        return

    # Use provided criterios or workspace defaults
    if not criterios:
        criterios = json.loads(ws.criterios_json) if ws.criterios_json else {}

    agent_service = MaestroAgentService()
    activity = TurnActivityService(db) if turn_id else None
    turn_status = "completed"

    try:
        # Step 1: Notify start
        if activity is not None:
            activity.record_event(
                workspace_id,
                turn_id,
                AgentEvent(
                    AgentEventType.PIPELINE_STEP,
                    {"step": "deep_mode", "status": "started", "step_id": "deep_mode"},
                ),
            )
        yield {
            "event": "deep_mode_start",
            "data": _turn_event_data({
                "total_candidatos": len(candidate_ids),
                "candidatos": candidate_ids,
            }, turn_id)
        }
        await asyncio.sleep(0)

        # Step 2: Evaluate each candidate (streaming individual results)
        from app.domain.tools import create_domain_tools
        from app.services.hitl_aggregate import HITLAggregateStrategy

        tools = create_domain_tools(db=db, workspace_id=workspace_id)
        tool_dict = {fn.__name__: fn for fn in tools}
        comparar_fn = tool_dict.get("comparar_candidato")

        avaliacoes = []
        for i, cid in enumerate(candidate_ids, 1):
            control = turn_execution_registry.get(turn_id)
            if control is not None and control.cancel_requested:
                turn_status = "stopped"
                cancellation = AgentEvent(
                    AgentEventType.PIPELINE_STEP,
                    {"step": "turn", "status": "stopped"},
                )
                if activity is not None:
                    activity.record_event(workspace_id, turn_id, cancellation)
                yield {
                    "event": cancellation.event_type.value,
                    "data": _turn_event_data(public_agent_event_payload(cancellation), turn_id),
                }
                return
            if activity is not None:
                activity.record_event(
                    workspace_id,
                    turn_id,
                    AgentEvent(
                        AgentEventType.PIPELINE_STEP,
                        {"step": f"candidate:{cid}", "status": "evaluating", "step_id": f"candidate:{cid}"},
                    ),
                )
            yield {
                "event": "candidate_evaluating",
                "data": _turn_event_data({
                    "candidate_id": cid,
                    "progresso": f"{i}/{len(candidate_ids)}",
                    "status": "avaliando",
                }, turn_id)
            }
            await asyncio.sleep(0)

            if comparar_fn:
                try:
                    result = comparar_fn(candidate_id=cid, criterios=criterios)
                    avaliacao = {
                        "candidate_id": cid,
                        "title": result.get("candidate_title", f"Candidato {cid}"),
                        "similaridade": result.get("score", 0),
                        "conformidade": len(result.get("especificacoes_atendidas", [])) * 10,
                        "completude": 100 - len(result.get("especificacoes_nao_atendidas", [])) * 10,
                        "confianca": 0.8 if result.get("score", 0) > 50 else 0.5,
                        "tipo_objeto": "bem",
                        "especificacoes_atendidas": result.get("especificacoes_atendidas", []),
                        "especificacoes_nao_atendidas": result.get("especificacoes_nao_atendidas", []),
                        "justificativa": result.get("justificativa", ""),
                    }
                    avaliacoes.append(avaliacao)

                    yield {
                        "event": "candidate_evaluated",
                        "data": _turn_event_data({
                            "candidate_id": cid,
                            "score": result.get("score", 0),
                            "title": result.get("candidate_title", f"Candidato {cid}"),
                            "especificacoes_atendidas": result.get("especificacoes_atendidas", []),
                            "especificacoes_nao_atendidas": result.get("especificacoes_nao_atendidas", []),
                            "justificativa": result.get("justificativa", ""),
                        }, turn_id)
                    }
                    await asyncio.sleep(0)
                except Exception as e:
                    logger.warning(f"Erro ao avaliar candidato {cid}: {e}")
                    yield {
                        "event": "candidate_error",
                        "data": _turn_event_data({
                            "candidate_id": cid,
                            "erro": "A execução encontrou um erro.",
                        }, turn_id)
                    }
                    await asyncio.sleep(0)

        # Step 3: Aggregate report
        control = turn_execution_registry.get(turn_id)
        if control is not None and control.cancel_requested:
            turn_status = "stopped"
            cancellation = AgentEvent(
                AgentEventType.PIPELINE_STEP,
                {"step": "turn", "status": "stopped"},
            )
            if activity is not None:
                activity.record_event(workspace_id, turn_id, cancellation)
            yield {
                "event": cancellation.event_type.value,
                "data": _turn_event_data(public_agent_event_payload(cancellation), turn_id),
            }
            return
        strategy = HITLAggregateStrategy(llm=agent_service.llm)
        report = strategy.calcular_agregado(avaliacoes, criterios=criterios)

        yield {
            "event": "deep_mode_complete",
            "data": _turn_event_data({
                "total_avaliados": report.total_avaliados,
                "ranking": [
                    {
                        "candidate_id": r.candidate_id,
                        "title": r.title,
                        "score": r.score_sintetico,
                        "similaridade": r.similaridade_score,
                        "conformidade": r.conformidade_score,
                        "especificacoes_atendidas": r.especificacoes_atendidas,
                        "especificacoes_nao_atendidas": r.especificacoes_nao_atendidas,
                    }
                    for r in report.ranking
                ],
                "especificacoes_comuns": report.especificacoes_comuns,
                "outliers": report.outliers,
                "alertas": report.alertas,
                "resumo_executivo": report.resumo_executivo,
                "recomendacao": {
                    "candidate_id": report.recomendacao.candidate_id,
                    "title": report.recomendacao.title,
                    "score": report.recomendacao.score,
                    "justificativa": report.recomendacao.justificativa,
                } if report.recomendacao else None,
            }, turn_id)
        }
        await asyncio.sleep(0)

    except asyncio.CancelledError:
        turn_status = "stopped"
        raise
    except Exception as e:
        turn_status = "failed"
        logger.exception(f"Erro no deep mode SSE do workspace {workspace_id}: {e}")
        yield {
            "event": "error",
            "data": json.dumps({"mensagem": "A execução encontrou um erro."}, ensure_ascii=False)
        }
    finally:
        if activity is not None:
            control = turn_execution_registry.get(turn_id)
            if control is not None and control.cancel_requested:
                turn_status = "stopped"
            activity.finish_turn(workspace_id, turn_id, status=turn_status)
        turn_execution_registry.unregister(turn_id)


@router.post(
    "/{workspace_id}/deep_mode/stream",
    summary="Stream SSE de avaliação profunda multi-candidato"
)
async def deep_mode_stream(
    workspace_id: str,
    req: DeepModeRequest,
    db: Session = Depends(get_db),
):
    if not req.candidate_ids:
        raise HTTPException(status_code=400, detail="candidate_ids é obrigatório")
    if len(req.candidate_ids) > 15:
        raise HTTPException(status_code=400, detail="Máximo de 15 candidatos por avaliação")

    ws = db.query(Workspace).filter_by(id=workspace_id).first()
    if not ws:
        raise HTTPException(status_code=404, detail="Workspace não encontrado")
    conversation = db.query(WorkspaceConversation).filter_by(
        workspace_id=workspace_id
    ).order_by(WorkspaceConversation.created_at.asc(), WorkspaceConversation.id.asc()).first()
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversa não encontrada")
    activity = TurnActivityService(db)
    turn_id = activity.start_turn(workspace_id, conversation_id=conversation.id)
    turn_execution_registry.register(workspace_id, turn_id)

    return EventSourceResponse(
        _deep_mode_batch_event_generator(
            workspace_id=workspace_id,
            candidate_ids=req.candidate_ids,
            db=db,
            criterios=req.criterios,
            turn_id=turn_id,
        ),
        media_type="text/event-stream"
    )


@router.post("/{workspace_id}/candidato/{candidate_id}/analisar")
async def start_single_candidate_analysis(
    workspace_id: str,
    candidate_id: int,
    db: Session = Depends(get_db),
    service: WorkspaceService = Depends(get_workspace_service),
):
    """
    Inicia uma análise profunda para um único candidato (deep mode SSE streaming).
    Usado quando o usuário clica em "Iniciar Análise Profunda" num candidato específico.
    """
    ws = service.get_workspace(db, workspace_id)
    if not ws:
        raise HTTPException(status_code=404, detail="Workspace não encontrado")
    conversation = service.get_conversation(db, workspace_id)
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversa não encontrada")
    try:
        lease = acquire_workspace_lease(service, db, workspace_id, conversation.id)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    activity = TurnActivityService(db)
    turn_id = activity.start_turn(workspace_id, conversation_id=conversation.id)
    turn_execution_registry.register(workspace_id, turn_id)
    return EventSourceResponse(
        leased_event_stream(
            lease,
            _deep_mode_event_generator(
                workspace_id,
                candidate_id,
                db,
                turn_id=turn_id,
                workspace_context=service.build_workspace_turn_context(
                    db, workspace_id, selected_candidate_id=candidate_id
                ),
                conversation_id=conversation.id,
            ),
        ),
        media_type="text/event-stream",
        ping=15,
    )

def _coerce_legacy_agent_event(event: object) -> tuple[AgentEvent, Optional[str]]:
    """Turn legacy SDK event objects into the platform's safe event boundary."""
    raw_type = getattr(event, "event_type", AgentEventType.MESSAGE)
    try:
        event_type = raw_type if isinstance(raw_type, AgentEventType) else AgentEventType(raw_type)
    except (TypeError, ValueError):
        event_type = AgentEventType.MESSAGE

    raw_payload = getattr(event, "payload", {})
    payload = raw_payload if isinstance(raw_payload, dict) else {}
    safe_payload: dict[str, object] = {}
    trajectory_id = normalize_sdk_trajectory_id(
        getattr(event, "trajectory_id", None) or payload.get("trajectory_id")
    )
    tool_name = getattr(event, "tool_name", None) or payload.get("tool_name") or payload.get("name")
    if isinstance(tool_name, str):
        safe_payload["tool_name"] = tool_name
    if event_type is AgentEventType.TOOL_RESULT:
        status = getattr(event, "status", None) or payload.get("status")
        if isinstance(status, str):
            safe_payload["status"] = status
        if getattr(event, "error", None) or payload.get("error"):
            safe_payload["error"] = True
    elif event_type is AgentEventType.CHECKPOINT:
        args = getattr(event, "tool_args", None)
        args = args if isinstance(args, dict) else payload
        safe_payload = {
            "pergunta": (
                args.get("pergunta")
                or args.get("mensagem")
                or args.get("question")
            ),
            "opcoes": args.get("opcoes") or args.get("options"),
        }
        checkpoint_id = args.get("checkpoint_id")
        if isinstance(checkpoint_id, str) and len(checkpoint_id) <= 200:
            # The public activity/SSE projector applies the identifier
            # allow-list; this only carries the application-owned handle
            # forward from the live generic interaction.
            safe_payload["checkpoint_id"] = checkpoint_id
    elif event_type is AgentEventType.MESSAGE:
        text = payload.get("text") or payload.get("content")
        if isinstance(text, str):
            safe_payload["text"] = text
    elif event_type is AgentEventType.PIPELINE_STEP:
        for key in ("step", "status", "current", "total", "completed", "count"):
            if key in payload:
                safe_payload[key] = payload[key]

    if trajectory_id:
        safe_payload["trajectory_id"] = trajectory_id
    timestamp = getattr(event, "timestamp", None)
    agent_event = (
        AgentEvent(event_type, safe_payload, timestamp=timestamp)
        if timestamp
        else AgentEvent(event_type, safe_payload)
    )
    return agent_event, trajectory_id


async def _deep_mode_event_generator(
    workspace_id: str,
    candidate_id: int,
    db: Session,
    turn_id: Optional[str] = None,
    workspace_context: Optional[object] = None,
    conversation_id: Optional[str] = None,
):
    """Gera eventos SSE para análise de um único candidato, incluindo checkpoints e thoughts."""
    from app.services.maestro_agent import MaestroAgentService
    from app.domain.agent_contract import AgentInputContext
    
    ws = db.query(Workspace).filter_by(id=workspace_id).first()
    criterios = json.loads(ws.criterios_json) if ws.criterios_json else {}
    
    metadata = {}
    if conversation_id:
        metadata["conversation_id"] = conversation_id
    if workspace_context is not None:
        metadata["workspace_context"] = workspace_context
    context = AgentInputContext(
        workspace_id=workspace_id,
        workspace_type=ws.modo_operacao or "pesquisa_precos",
        descricao_necessidade=ws.descricao_necessidade,
        criterios=criterios,
        maestro_instructions=ws.maestro_instructions or "",
        user_message=(
            f"Como Maestro, delegue a análise profunda do candidato {candidate_id} "
            "ao subagente deep-document-analysis usando start_subagent. "
            "O Maestro deve apenas coordenar e apresentar o resultado seguro do filho."
        ),
        chat_history=[],
        metadata={**metadata, **({"turn_id": turn_id} if turn_id else {})},
    )
    
    agent = MaestroAgentService()
    activity = TurnActivityService(db) if turn_id else None
    turn_status = "completed"
    
    # AGY creates the child through start_subagent. Until it exposes a public
    # trajectory id, keep this initial parent event unattributed.
    initial_event = AgentEvent(AgentEventType.THOUGHT, {})
    if activity is not None:
        activity.record_event(workspace_id, turn_id, initial_event)
    yield {
        "event": "thought",
        "data": _turn_event_data({"summary": "O agente atualizou o raciocínio."}, turn_id),
    }
    
    try:
        async for raw_agent_event in agent.stream_run(context, db):
            safe_event, _ = _coerce_legacy_agent_event(raw_agent_event)
            activity_row = None
            if activity is not None:
                activity_row = activity.record_event(workspace_id, turn_id, safe_event)
            parent_event = activity_row is None or activity_row.turn_id == turn_id
            public_payload = public_agent_event_payload(safe_event)
            if activity_row is not None:
                target_turn = activity_row.turn
                public_payload.update({
                    "trajectory_id": target_turn.trajectory_id,
                    "parent_turn_id": target_turn.parent_turn_id,
                    "trajectory_kind": target_turn.trajectory_kind,
                    "trajectory_label": target_turn.trajectory_label,
                })
                if parent_event and safe_event.event_type is AgentEventType.CHECKPOINT:
                    turn_status = "awaiting_input"
                    activity.mark_awaiting_input(workspace_id, turn_id)
                elif parent_event and (
                    safe_event.event_type is AgentEventType.PIPELINE_STEP
                    and safe_event.payload.get("status") in {"cancelled", "stopped"}
                ):
                    turn_status = "stopped"
                elif parent_event and (
                    safe_event.event_type is AgentEventType.PIPELINE_STEP
                    and safe_event.payload.get("step") == "agent_run"
                    and safe_event.payload.get("status") == "completed"
                ):
                    turn_status = "completed"

            tool_name = safe_event.payload.get("tool_name")
            if safe_event.event_type is AgentEventType.TOOL_CALL and tool_name == "solicitar_decisao_usuario":
                # Legacy domain-tool HITL uses an exception rather than the
                # generic AGY interaction hook. Project the same safe
                # checkpoint and persist its awaiting lifecycle so reloads do
                # not turn this path into a completed turn.
                checkpoint_event = AgentEvent(
                    AgentEventType.CHECKPOINT,
                    {
                        **safe_event.payload,
                        "checkpoint_id": "checkpoint_" + str(candidate_id),
                    },
                )
                checkpoint_row = None
                if activity is not None:
                    checkpoint_row = activity.record_event(
                        workspace_id, turn_id, checkpoint_event
                    )
                    if checkpoint_row is not None:
                        turn_status = "awaiting_input"
                        activity.mark_awaiting_input(workspace_id, turn_id)
                checkpoint_payload = public_agent_event_payload(checkpoint_event)
                if checkpoint_row is not None:
                    checkpoint_target = checkpoint_row.turn
                    checkpoint_payload.update({
                        "trajectory_id": checkpoint_target.trajectory_id,
                        "parent_turn_id": checkpoint_target.parent_turn_id,
                        "trajectory_kind": checkpoint_target.trajectory_kind,
                        "trajectory_label": checkpoint_target.trajectory_label,
                    })
                yield {
                    "event": "checkpoint",
                    "data": _turn_event_data(
                        {
                            **checkpoint_payload,
                        },
                        turn_id,
                    )
                }
            elif safe_event.event_type is AgentEventType.TOOL_RESULT and tool_name == "extrair_tabela_de_precos":
                # Emit standard tool result first
                yield {
                    "event": safe_event.event_type.value,
                    "data": _turn_event_data(public_payload, turn_id)
                }
                # Item contents are tool results; expose only an ordinal marker.
                for idx in range(int(getattr(raw_agent_event, "item_count", 0) or 0)):
                    yield {
                        "event": "maestro:item_extraido",
                        "data": _turn_event_data({
                            **({"trajectory_id": public_payload["trajectory_id"]} if public_payload.get("trajectory_id") else {}),
                            "item_index": idx,
                        }, turn_id)
                    }
            else:
                yield {
                    "event": safe_event.event_type.value,
                    "data": _turn_event_data(public_payload, turn_id)
                }
    except asyncio.CancelledError:
        turn_status = "stopped"
        raise
    except Exception as e:
        logger.exception(f"Exception during subagent execution for candidate {candidate_id}: {e}")
        turn_status = "failed"
        safe_error = AgentEvent(AgentEventType.ERROR, {})
        if activity is not None:
            activity.record_event(workspace_id, turn_id, safe_error)
        yield {
            "event": "thought",
            "data": _turn_event_data({"summary": "A execução encontrou um erro."}, turn_id)
        }
        yield {
            "event": "error",
            "data": _turn_event_data({"mensagem": "A execução encontrou um erro."}, turn_id)
        }
    finally:
        if activity is not None:
            control = turn_execution_registry.get(turn_id)
            if control is not None and control.cancel_requested:
                turn_status = "stopped"
            activity.finish_turn(workspace_id, turn_id, status=turn_status)
        turn_execution_registry.unregister(turn_id)
