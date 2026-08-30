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
from app.db.workspace_models import Workspace
from app.domain.agent_contract import AgentInputContext
from app.services.maestro_agent import MaestroAgentService
from app.services.workspace_service import WorkspaceService
from app.services.conversation_lease import acquire_workspace_lease, leased_event_stream
from app.api.workspace_endpoints import get_workspace_service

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
    resume_history: Optional[list] = None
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

    try:
        async for agent_event in agent_service.stream_run(context, db=db):
            yield {
                "event": agent_event.event_type.value,
                "data": json.dumps(agent_event.payload, ensure_ascii=False)
            }
            await asyncio.sleep(0)
    except Exception as e:
        logger.exception(f"Erro no streaming SSE do workspace {workspace_id}: {e}")
        yield {
            "event": "error",
            "data": json.dumps({"mensagem": str(e)}, ensure_ascii=False)
        }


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
    try:
        lease = acquire_workspace_lease(service, db, workspace_id, ws.sdk_conversation_id)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return EventSourceResponse(
        leased_event_stream(lease, _analysis_event_generator(workspace_id, db, user_prompt=prompt)),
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
    try:
        lease = acquire_workspace_lease(service, db, workspace_id, ws.sdk_conversation_id)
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

    return EventSourceResponse(
        leased_event_stream(lease, _analysis_event_generator(workspace_id, db, resume_history=history)),
        media_type="text/event-stream"
    )


# ── Deep Mode: Multi-Candidate Evaluation SSE ────────────────────────────

class DeepModeRequest(BaseModel):
    candidate_ids: List[int]
    criterios: Optional[dict] = None


async def _deep_mode_event_generator(
    workspace_id: str,
    candidate_ids: List[int],
    db: Session,
    criterios: Optional[dict] = None,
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

    try:
        # Step 1: Notify start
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
                            "erro": str(e),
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
        logger.exception(f"Erro no deep mode SSE do workspace {workspace_id}: {e}")
        yield {
            "event": "error",
            "data": json.dumps({"mensagem": str(e)}, ensure_ascii=False)
        }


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

    return EventSourceResponse(
        _deep_mode_event_generator(
            workspace_id=workspace_id,
            candidate_ids=req.candidate_ids,
            db=db,
            criterios=req.criterios,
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
        
    try:
        lease = acquire_workspace_lease(service, db, workspace_id, ws.sdk_conversation_id)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return EventSourceResponse(
        leased_event_stream(lease, _deep_mode_event_generator(workspace_id, candidate_id, db)),
        media_type="text/event-stream",
        ping=15,
    )

async def _deep_mode_event_generator(workspace_id: str, candidate_id: int, db: Session):
    """Gera eventos SSE para análise de um único candidato, incluindo checkpoints e thoughts."""
    from app.services.maestro_agent import MaestroAgentService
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
    
    # Notifica frontend que o subagente iniciou
    subagent_id = f"deep_analyzer_{candidate_id}"
    yield {"event": "thought", "data": json.dumps({"tipo": "thought", "mensagem": f"[{subagent_id}] Inicializando análise profunda...", "subagent_id": subagent_id})}
    
    try:
        async for agent_event in agent.stream_run(context, db):
            # Extract dynamic subagent_id if present
            current_subagent_id = getattr(agent_event, "run_id", subagent_id) or subagent_id
            
            # Inject subagent_id into payload
            payload = agent_event.model_dump()
            if "payload" not in payload:
                payload["payload"] = {}
            payload["payload"]["subagent_id"] = current_subagent_id
            
            if agent_event.event_type == "tool_call" and agent_event.tool_name == "solicitar_decisao_usuario":
                # Emite evento checkpoint
                yield {
                    "event": "checkpoint",
                    "data": json.dumps({
                        "tipo": "checkpoint",
                        "checkpoint_id": "checkpoint_" + str(candidate_id),
                        "mensagem": agent_event.tool_args.get("pergunta", "Decisão necessária"),
                        "opcoes": agent_event.tool_args.get("opcoes", []),
                        "subagent_id": current_subagent_id
                    })
                }
            elif agent_event.event_type == "tool_result" and agent_event.tool_name == "extrair_tabela_de_precos":
                # Emit standard tool result first
                yield {
                    "event": agent_event.event_type,
                    "data": json.dumps(payload)
                }
                
                # Intercept and emit maestro:item_extraido for each item
                tool_data = agent_event.payload or {}
                items = tool_data.get("itens", [])
                for idx, item in enumerate(items):
                    yield {
                        "event": "maestro:item_extraido",
                        "data": json.dumps({
                            "subagent_id": current_subagent_id,
                            "candidate_id": candidate_id,
                            "item_index": idx,
                            "item_data": item
                        })
                    }
            else:
                yield {
                    "event": agent_event.event_type,
                    "data": json.dumps(payload)
                }
    except Exception as e:
        logger.exception(f"Exception during subagent execution for candidate {candidate_id}: {e}")
        error_msg = f"Erro de execução do agente: {e}"
        # Emit thought error
        yield {
            "event": "thought",
            "data": json.dumps({
                "tipo": "thought",
                "mensagem": f"[{subagent_id}] ❌ Falha crítica: {error_msg}",
                "subagent_id": subagent_id
            })
        }
        # Emit tool_result error fallback
        yield {
            "event": "tool_result",
            "data": json.dumps({
                "tool_name": "unknown",
                "error": error_msg,
                "payload": {"status": "erro", "erro": error_msg, "subagent_id": subagent_id}
            })
        }
