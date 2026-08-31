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
from app.services.turn_activity import TurnActivityService, public_agent_event_payload, CheckpointDTO, TurnStateError

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/workspace", tags=["Análise Profunda SSE"])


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
) -> AsyncGenerator[dict, None]:
    """
    Generator async que consome stream_run() do MaestroAgentService e formata eventos para SSE.
    """
    ws = db.query(Workspace).filter_by(id=workspace_id).first()
    if not ws:
        yield {"event": "error", "data": json.dumps({"mensagem": f"Workspace {workspace_id} não encontrado."})}
        return

    criterios = json.loads(ws.criterios_json) if ws.criterios_json else {}
    
    context = AgentInputContext(
        workspace_id=ws.id,
        workspace_type=ws.modo_operacao or "pesquisa_precos",
        descricao_necessidade=ws.descricao_necessidade,
        criterios=criterios,
        maestro_instructions=ws.maestro_instructions or "",
        user_message=user_prompt or "Iniciar Pesquisa Completa de Preços conforme Art. 23.",
        chat_history=resume_history or []
    )

    agent_service = MaestroAgentService()

    activity = TurnActivityService(db) if turn_id else None
    turn_status = "completed"
    checkpoint_kwargs = {}
    try:
        async for agent_event in agent_service.stream_run(context, db=db):
            if agent_event.event_type.value == "checkpoint":
                payload_dict = agent_event.payload if isinstance(agent_event.payload, dict) else {}
                dto = CheckpointDTO.from_payload(payload_dict)
                if dto.checkpoint_id is None:
                    turn_status = "failed"
                    safe_error = AgentEvent(AgentEventType.ERROR, {})
                    activity_row = (
                        activity.record_event(workspace_id, turn_id, safe_error)
                        if activity is not None else None
                    )
                    error_payload = public_agent_event_payload(safe_error)
                    if turn_id:
                        error_payload.update({
                            "turn_id": turn_id,
                            "activity_id": _safe_activity_field(activity_row, "id"),
                            "step_id": _safe_activity_field(activity_row, "step_id"),
                            "sequence": _safe_activity_field(activity_row, "sequence"),
                            "created_at": (
                                activity_row.created_at.isoformat()
                                if activity_row is not None and activity_row.created_at else None
                            ),
                        })
                    yield {
                        "event": "error",
                        "data": json.dumps({
                            **error_payload,
                            "mensagem": "O checkpoint não possui um identificador seguro para retomar.",
                        }, ensure_ascii=False),
                    }
                    break
                checkpoint_event = AgentEvent(AgentEventType.CHECKPOINT, dto.public_payload())
                activity_row = (
                    activity.record_event(workspace_id, turn_id, checkpoint_event)
                    if activity is not None else None
                )
                turn_status = "waiting_for_input"
                checkpoint_kwargs["checkpoint_id"] = dto.checkpoint_id
                checkpoint_kwargs["checkpoint_question"] = dto.pergunta
                checkpoint_kwargs["checkpoint_options"] = dto.opcoes
                payload = public_agent_event_payload(checkpoint_event)
            else:
                activity_row = (
                    activity.record_event(workspace_id, turn_id, agent_event)
                    if activity is not None else None
                )
                if agent_event.event_type.value == "error":
                    turn_status = "failed"
                payload = public_agent_event_payload(agent_event)
            if turn_id:
                payload.update({
                    "turn_id": turn_id,
                    "activity_id": _safe_activity_field(activity_row, "id"),
                    "step_id": _safe_activity_field(activity_row, "step_id"),
                    "sequence": _safe_activity_field(activity_row, "sequence"),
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
            if turn_status == "waiting_for_input":
                break
            await asyncio.sleep(0)
    except Exception as e:
        turn_status = "failed"
        logger.exception(f"Erro no streaming SSE do workspace {workspace_id}: {e}")
        yield {
            "event": "error",
            "data": json.dumps({"mensagem": "A execução encontrou um erro."}, ensure_ascii=False)
        }
    finally:
        if activity is not None:
            activity.finish_turn(workspace_id, turn_id, status=turn_status, **checkpoint_kwargs)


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
    return EventSourceResponse(
        leased_event_stream(
            lease,
            _analysis_event_generator(workspace_id, db, user_prompt=prompt, turn_id=turn_id),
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
    try:
        lease = acquire_workspace_lease(service, db, workspace_id, conversation.id)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    try:
        activity = TurnActivityService(db)
        # build_resume_history updates persisted HITL state, so checkpoint
        # identity and ownership must be established before invoking it.
        activity.validate_resume_checkpoint(
            workspace_id,
            req.checkpoint_id,
            conversation_id=conversation.id,
        )
        history = agent_service.build_resume_history(
            db=db,
            workspace_id=workspace_id,
            user_answer=req.resposta
        )
    except TurnStateError as e:
        await lease.close()
        raise HTTPException(status_code=400, detail=str(e))
    except Exception:
        await lease.close()
        raise

    try:
        turn_id = activity.resume_turn(
            workspace_id,
            req.checkpoint_id,
            conversation_id=conversation.id,
        )
    except TurnStateError as e:
        await lease.close()
        raise HTTPException(status_code=400, detail=str(e))
        
    return EventSourceResponse(
        leased_event_stream(
            lease,
            _analysis_event_generator(workspace_id, db, resume_history=history, turn_id=turn_id),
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
            "data": json.dumps({
                "total_candidatos": len(candidate_ids),
                "candidatos": candidate_ids,
            }, ensure_ascii=False)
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
                "data": json.dumps({
                    "candidate_id": cid,
                    "progresso": f"{i}/{len(candidate_ids)}",
                    "status": "avaliando",
                }, ensure_ascii=False)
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
                        "data": json.dumps({
                            "candidate_id": cid,
                            "score": result.get("score", 0),
                            "title": result.get("candidate_title", f"Candidato {cid}"),
                            "especificacoes_atendidas": result.get("especificacoes_atendidas", []),
                            "especificacoes_nao_atendidas": result.get("especificacoes_nao_atendidas", []),
                            "justificativa": result.get("justificativa", ""),
                        }, ensure_ascii=False)
                    }
                    await asyncio.sleep(0)
                except Exception as e:
                    logger.warning(f"Erro ao avaliar candidato {cid}: {e}")
                    yield {
                        "event": "candidate_error",
                        "data": json.dumps({
                            "candidate_id": cid,
                            "erro": "A execução encontrou um erro.",
                        }, ensure_ascii=False)
                    }
                    await asyncio.sleep(0)

        # Step 3: Aggregate report
        strategy = HITLAggregateStrategy(llm=agent_service.llm)
        report = strategy.calcular_agregado(avaliacoes, criterios=criterios)

        yield {
            "event": "deep_mode_complete",
            "data": json.dumps({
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
            }, ensure_ascii=False)
        }
        await asyncio.sleep(0)

    except Exception as e:
        turn_status = "failed"
        logger.exception(f"Erro no deep mode SSE do workspace {workspace_id}: {e}")
        yield {
            "event": "error",
            "data": json.dumps({"mensagem": "A execução encontrou um erro."}, ensure_ascii=False)
        }
    finally:
        if activity is not None:
            activity.finish_turn(workspace_id, turn_id, status=turn_status)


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
    return EventSourceResponse(
        leased_event_stream(lease, _deep_mode_event_generator(workspace_id, candidate_id, db, turn_id=turn_id)),
        media_type="text/event-stream",
        ping=15,
    )

def _safe_subagent_identifier(value: object, fallback: str) -> str:
    value = value if isinstance(value, str) else fallback
    value = value.strip()
    if not value or len(value) > 120 or any(char not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_.:-" for char in value):
        return fallback
    return value


def _safe_activity_field(row: object, name: str) -> object:
    """Keep optional activity identifiers JSON-safe in mocked and live streams."""
    value = getattr(row, name, None) if row is not None else None
    return value if isinstance(value, (str, int, float)) or value is None else None


def _coerce_legacy_agent_event(event: object) -> tuple[AgentEvent, str]:
    """Turn legacy SDK event objects into the platform's safe event boundary."""
    raw_type = getattr(event, "event_type", AgentEventType.MESSAGE)
    try:
        event_type = raw_type if isinstance(raw_type, AgentEventType) else AgentEventType(raw_type)
    except (TypeError, ValueError):
        event_type = AgentEventType.MESSAGE

    raw_payload = getattr(event, "payload", {})
    payload = raw_payload if isinstance(raw_payload, dict) else {}
    safe_payload: dict[str, object] = {}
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
            "pergunta": args.get("pergunta") or args.get("mensagem"),
            "opcoes": args.get("opcoes"),
            "checkpoint_id": args.get("checkpoint_id") or args.get("id"),
        }
    elif event_type is AgentEventType.TOOL_CALL and tool_name == "solicitar_decisao_usuario":
        # Some older SDK adapters surface the interruption as the tool call
        # itself. Retain only its user-facing checkpoint fields; all other
        # tool arguments remain excluded from this boundary.
        args = getattr(event, "tool_args", None)
        args = args if isinstance(args, dict) else payload
        safe_payload = {
            "pergunta": args.get("pergunta") or args.get("mensagem"),
            "opcoes": args.get("opcoes"),
        }
        checkpoint_id = args.get("checkpoint_id") or args.get("id")
        if checkpoint_id is not None:
            safe_payload["checkpoint_id"] = checkpoint_id
        event_type = AgentEventType.CHECKPOINT
    elif event_type is AgentEventType.MESSAGE:
        text = payload.get("text") or payload.get("content")
        if isinstance(text, str):
            safe_payload["text"] = text
    elif event_type is AgentEventType.PIPELINE_STEP:
        for key in ("step", "status", "current", "total", "completed", "count"):
            if key in payload:
                safe_payload[key] = payload[key]

    timestamp = getattr(event, "timestamp", None)
    return AgentEvent(event_type, safe_payload, timestamp=timestamp) if timestamp else AgentEvent(event_type, safe_payload), _safe_subagent_identifier(getattr(event, "run_id", None), "deep-analyzer")


async def _deep_mode_event_generator(workspace_id: str, candidate_id: int, db: Session, turn_id: Optional[str] = None):
    """Gera eventos SSE para análise de um único candidato, incluindo checkpoints e thoughts."""
    from app.domain.agent_contract import AgentInputContext
    
    ws = db.query(Workspace).filter_by(id=workspace_id).first()
    criterios = json.loads(ws.criterios_json) if ws.criterios_json else {}
    
    context = AgentInputContext(
        workspace_id=workspace_id,
        workspace_type=ws.modo_operacao or "pesquisa_precos",
        descricao_necessidade=ws.descricao_necessidade,
        criterios=criterios,
        maestro_instructions=ws.maestro_instructions or "",
        user_message=f"Realize a análise profunda do candidato {candidate_id}.",
        chat_history=[]
    )
    
    agent = MaestroAgentService()
    activity = TurnActivityService(db) if turn_id else None
    turn_status = "completed"
    
    # Notifica frontend que o subagente iniciou
    subagent_id = f"deep_analyzer_{candidate_id}"
    initial_event = AgentEvent(AgentEventType.THOUGHT, {})
    if activity is not None:
        activity.record_event(workspace_id, turn_id, initial_event, subagent_id=subagent_id)
    yield {"event": "thought", "data": json.dumps({"summary": "O agente atualizou o raciocínio.", "subagent_id": subagent_id})}
    
    checkpoint_kwargs = {}
    
    try:
        async for raw_agent_event in agent.stream_run(context, db):
            safe_event, current_subagent_id = _coerce_legacy_agent_event(raw_agent_event)
            current_subagent_id = _safe_subagent_identifier(current_subagent_id, subagent_id)
            tool_name = safe_event.payload.get("tool_name")
            is_checkpoint = (
                safe_event.event_type is AgentEventType.CHECKPOINT
                or (
                    safe_event.event_type is AgentEventType.TOOL_CALL
                    and tool_name == "solicitar_decisao_usuario"
                )
            )
            if is_checkpoint:
                dto = CheckpointDTO.from_payload(safe_event.payload)
                if dto.checkpoint_id is None:
                    # A legacy nullable checkpoint cannot be resumed safely.
                    # Do not persist a waiting state or invent an ID for it.
                    turn_status = "failed"
                    safe_error = AgentEvent(AgentEventType.ERROR, {})
                    activity_row = None
                    if activity is not None:
                        activity_row = activity.record_event(workspace_id, turn_id, safe_error, subagent_id=current_subagent_id)
                    error_payload = public_agent_event_payload(safe_error)
                    if turn_id:
                        error_payload.update({
                            "turn_id": turn_id,
                            "activity_id": _safe_activity_field(activity_row, "id"),
                            "step_id": _safe_activity_field(activity_row, "step_id"),
                            "sequence": _safe_activity_field(activity_row, "sequence"),
                        })
                    yield {
                        "event": "error",
                        "data": json.dumps({**error_payload, **{
                            "mensagem": "O checkpoint não possui um identificador seguro para retomar.",
                            "subagent_id": current_subagent_id,
                        }}),
                    }
                    break

                checkpoint_event = AgentEvent(AgentEventType.CHECKPOINT, dto.public_payload())
                activity_row = None
                if activity is not None:
                    activity_row = activity.record_event(workspace_id, turn_id, checkpoint_event, subagent_id=current_subagent_id)
                turn_status = "waiting_for_input"
                checkpoint_kwargs["checkpoint_id"] = dto.checkpoint_id
                checkpoint_kwargs["checkpoint_question"] = dto.pergunta
                checkpoint_kwargs["checkpoint_options"] = dto.opcoes
                checkpoint_payload = public_agent_event_payload(checkpoint_event)
                if turn_id:
                    checkpoint_payload.update({
                        "turn_id": turn_id,
                        "activity_id": _safe_activity_field(activity_row, "id"),
                        "step_id": _safe_activity_field(activity_row, "step_id"),
                        "sequence": _safe_activity_field(activity_row, "sequence"),
                    })
                yield {
                    "event": "checkpoint",
                    "data": json.dumps({**checkpoint_payload, "subagent_id": current_subagent_id})
                }
                break
            activity_row = None
            if activity is not None:
                activity_row = activity.record_event(workspace_id, turn_id, safe_event, subagent_id=current_subagent_id)
            payload = public_agent_event_payload(safe_event)
            if turn_id:
                payload.update({
                    "turn_id": turn_id,
                    "activity_id": _safe_activity_field(activity_row, "id"),
                    "step_id": _safe_activity_field(activity_row, "step_id"),
                    "sequence": _safe_activity_field(activity_row, "sequence"),
                })
            if safe_event.event_type is AgentEventType.TOOL_RESULT and tool_name == "extrair_tabela_de_precos":
                # Emit standard tool result first
                yield {
                    "event": safe_event.event_type.value,
                    "data": json.dumps({**payload, "subagent_id": current_subagent_id})
                }
                # Item contents are tool results; expose only an ordinal marker.
                for idx in range(int(getattr(raw_agent_event, "item_count", 0) or 0)):
                    yield {
                        "event": "maestro:item_extraido",
                        "data": json.dumps({
                            "subagent_id": current_subagent_id,
                            "item_index": idx,
                        })
                    }
            else:
                yield {
                    "event": safe_event.event_type.value,
                    "data": json.dumps({**payload, "subagent_id": current_subagent_id})
                }
    except Exception as e:
        logger.exception(f"Exception during subagent execution for candidate {candidate_id}: {e}")
        turn_status = "failed"
        safe_error = AgentEvent(AgentEventType.ERROR, {})
        activity_row = None
        if activity is not None:
            activity_row = activity.record_event(workspace_id, turn_id, safe_error, subagent_id=subagent_id)
        error_payload = public_agent_event_payload(safe_error)
        if turn_id:
            error_payload.update({
                "turn_id": turn_id,
                "activity_id": _safe_activity_field(activity_row, "id"),
                "step_id": _safe_activity_field(activity_row, "step_id"),
                "sequence": _safe_activity_field(activity_row, "sequence"),
            })
        yield {
            "event": "thought",
            "data": json.dumps({
                "summary": "A execução encontrou um erro.",
                "subagent_id": subagent_id,
            })
        }
        yield {
            "event": "error",
            "data": json.dumps({**error_payload, "subagent_id": subagent_id})
        }
    finally:
        if activity is not None:
            activity.finish_turn(workspace_id, turn_id, status=turn_status, **checkpoint_kwargs)
