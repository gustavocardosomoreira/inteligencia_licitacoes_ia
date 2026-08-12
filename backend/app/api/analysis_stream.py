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
    db: Session = Depends(get_db)
):
    return EventSourceResponse(
        _analysis_event_generator(workspace_id, db, user_prompt=prompt),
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
    db: Session = Depends(get_db)
):
    agent_service = MaestroAgentService()
    try:
        history = agent_service.build_resume_history(
            db=db,
            workspace_id=workspace_id,
            user_answer=req.resposta
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    return EventSourceResponse(
        _analysis_event_generator(workspace_id, db, resume_history=history),
        media_type="text/event-stream"
    )
