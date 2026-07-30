"""
SSE (Server-Sent Events) endpoint para análise profunda progressiva de workspaces.

Fluxo:
  1. POST /iniciar     → dispara a análise em background, retorna stream_url
  2. GET  /stream      → EventSourceResponse que emite eventos por candidato analisado
  3. POST /checkpoint  → usuário responde a um checkpoint (expandir/redirecionar/parar)
"""
import asyncio
import json
import logging
from datetime import datetime, timezone
from typing import AsyncGenerator, Optional, List

from fastapi import APIRouter, Depends
from sse_starlette.sse import EventSourceResponse
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.services.maestro_agent import MaestroAgentService
from app.services.notebooklm_service import NotebookLMService
from app.db.workspace_models import WorkspaceCandidate, Workspace

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/workspace", tags=["Análise Profunda SSE"])

# Per-workspace asyncio queues used for HITL checkpoint coordination.
# Key: workspace_id  Value: asyncio.Queue with user decision strings
_checkpoint_queues: dict[str, asyncio.Queue] = {}

# Per-workspace flags to cancel ongoing analysis
_cancel_flags: dict[str, asyncio.Event] = {}


def _get_or_create_queue(workspace_id: str) -> asyncio.Queue:
    if workspace_id not in _checkpoint_queues:
        _checkpoint_queues[workspace_id] = asyncio.Queue(maxsize=1)
    return _checkpoint_queues[workspace_id]


def _get_or_create_cancel(workspace_id: str) -> asyncio.Event:
    if workspace_id not in _cancel_flags:
        _cancel_flags[workspace_id] = asyncio.Event()
    return _cancel_flags[workspace_id]


async def _analysis_event_generator(
    workspace_id: str,
    db: Session,
    candidate_ids: Optional[List[int]] = None,
) -> AsyncGenerator[dict, None]:
    """
    Generator async que adapta eventos de domínio do MaestroAgentService para mensagens SSE.
    Mapeia eventos de raciocínio (thoughts -> raciocinio) e acionamento de ferramentas (tool_call)
    para o formato EventSourceResponse.
    """
    cancel_event = _get_or_create_cancel(workspace_id)
    cancel_event.clear()
    checkpoint_queue = _get_or_create_queue(workspace_id)

    # Drain any stale decisions from a previous run
    while not checkpoint_queue.empty():
        try:
            checkpoint_queue.get_nowait()
        except asyncio.QueueEmpty:
            break

    agent = MaestroAgentService(notebooklm_service=NotebookLMService(db))
    try:
        async for event in agent.run_analysis(
            db=db,
            workspace_id=workspace_id,
            candidate_ids=candidate_ids,
            checkpoint_queue=checkpoint_queue,
            cancel_event=cancel_event,
        ):
            event_type = event.get("type", "message")
            payload = event.get("payload", {})

            # Normalização e roteamento dos eventos SSE raciocinio e tool_call
            if event_type in ("thoughts", "raciocinio"):
                event_type = "raciocinio"
                if isinstance(payload, str):
                    payload = {"thoughts": payload}
            elif event_type == "tool_call":
                if isinstance(payload, dict):
                    payload = {
                        "tool_name": payload.get("tool_name", payload.get("name", "unknown_tool")),
                        "arguments": payload.get("arguments", payload.get("args", {}))
                    }

            yield {
                "event": event_type,
                "data": json.dumps(payload, ensure_ascii=False)
            }
            await asyncio.sleep(0)
    finally:
        _checkpoint_queues.pop(workspace_id, None)
        _cancel_flags.pop(workspace_id, None)



# ─────────────────────────────────────────────
# Endpoints
# ─────────────────────────────────────────────

@router.get(
    "/{workspace_id}/deep_analysis/stream",
    summary="Stream SSE de Análise Profunda — resultados em tempo real por candidato"
)
async def deep_analysis_stream(
    workspace_id: str,
    candidate_ids: Optional[str] = None,  # comma-separated IDs for individual analysis
    db: Session = Depends(get_db)
):
    ids = [int(x) for x in candidate_ids.split(",") if x.strip().isdigit()] if candidate_ids else None

    return EventSourceResponse(
        _analysis_event_generator(workspace_id, db, candidate_ids=ids),
        media_type="text/event-stream"
    )


from pydantic import BaseModel

class CheckpointResponseRequest(BaseModel):
    acao: str  # "expandir" | "redirecionar" | "parar"
    apenas_potencial: Optional[str] = "ALTO"
    filtro_uf: Optional[str] = None
    limite: Optional[int] = 10
    mensagem_livre: Optional[str] = None  # texto do usuário para redirecionamento

class IniciarAnaliseRequest(BaseModel):
    candidate_ids: Optional[List[int]] = None  # None = lote completo
    apenas_potencial: Optional[str] = "ALTO"
    limite: Optional[int] = 10


@router.post(
    "/{workspace_id}/deep_analysis/iniciar",
    summary="Iniciar Análise Profunda (individual ou em lote) — retorna stream_url para SSE"
)
async def iniciar_analise(
    workspace_id: str,
    req: IniciarAnaliseRequest,
):
    """
    Retorna a URL do stream SSE. O frontend conecta-se ao stream_url via EventSource.
    A análise real começa quando o frontend se conectar ao stream.
    """
    ids_param = ",".join(str(i) for i in req.candidate_ids) if req.candidate_ids else None
    stream_url = f"/api/workspace/{workspace_id}/deep_analysis/stream"
    if ids_param:
        stream_url += f"?candidate_ids={ids_param}"

    return {
        "workspace_id": workspace_id,
        "stream_url": stream_url,
        "modo": "individual" if req.candidate_ids else "lote"
    }


@router.post(
    "/{workspace_id}/deep_analysis/checkpoint",
    summary="Responder a um checkpoint do Maestro (Expandir / Redirecionar / Parar)"
)
async def responder_checkpoint(
    workspace_id: str,
    req: CheckpointResponseRequest,
):
    """
    Desbloqueia o gerador SSE que está aguardando a decisão do usuário.
    """
    if req.acao == "parar":
        cancel = _get_or_create_cancel(workspace_id)
        cancel.set()

    queue = _get_or_create_queue(workspace_id)
    try:
        queue.put_nowait(req.model_dump())
    except asyncio.QueueFull:
        # Replace the stale decision
        try:
            queue.get_nowait()
        except asyncio.QueueEmpty:
            pass
        queue.put_nowait(req.model_dump())

    return {"status": "ok", "acao_recebida": req.acao}
