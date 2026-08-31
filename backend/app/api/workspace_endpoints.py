import logging
import json
import asyncio
from typing import List, Dict, Any, Optional, AsyncGenerator
from datetime import datetime
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session
from sse_starlette.sse import EventSourceResponse

from app.db.session import get_db
from app.domain.agent_contract import AgentEventType
from app.services.workspace_service import WorkspaceService
from app.services.conversation_lease import acquire_workspace_lease, leased_event_stream
from app.services.turn_activity import (
    TurnActivityService,
    public_agent_event_payload,
    public_runtime_error_message,
    serialize_activity,
    serialize_turn,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/workspace", tags=["Workspace"])

# Pydantic Schemas for Requests
class CreateWorkspaceRequest(BaseModel):
    descricao_necessidade: str
    criterios: Dict[str, Any]
    max_pncp_results: int = Field(default=200, ge=10, le=2000)
    tipo_busca: str = Field(default="editais", description="editais, atas, ou ambos")
    estimated_value_min: Optional[float] = None
    estimated_value_max: Optional[float] = None

class ToggleAutoTriageRequest(BaseModel):
    enabled: bool

class ToggleLlmBatchRequest(BaseModel):
    enabled: bool
    batch_size: Optional[int] = Field(default=None, ge=1, le=50)

class UpdateCriteriaRequest(BaseModel):
    criterios: Dict[str, Any]

class EvaluateBatchRequest(BaseModel):
    candidate_ids: Optional[List[int]] = None
    limit: int = Field(default=50, ge=1, le=200)

class FlagCandidateRequest(BaseModel):
    candidate_id: int
    user_flag: Optional[str] = Field(default=None, description="applicable, unapplicable, or null")

class WorkspaceChatSchema(BaseModel):
    id: Optional[int] = None
    candidate_id: Optional[int] = None
    role: str
    content: str
    reasoning: Optional[str] = None
    turn_id: Optional[str] = Field(default=None, max_length=120)
    created_at: Optional[datetime] = None

    class Config:
        from_attributes = True

class SaveWorkspaceChatRequest(BaseModel):
    conversation_id: Optional[str] = None
    sdk_conversation_id: Optional[str] = None
    messages: List[WorkspaceChatSchema] = Field(default_factory=list)

    @field_validator("sdk_conversation_id")
    @classmethod
    def validate_sdk_conversation_id(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return value
        from app.services.maestro_agent import validate_saved_agent_conversation_id

        try:
            validate_saved_agent_conversation_id(value)
        except ValueError as exc:
            raise ValueError(str(exc)) from exc
        return value


class ConversationTitleRequest(BaseModel):
    title: str = Field(..., min_length=1, max_length=120)

    @field_validator("title")
    @classmethod
    def validate_title(cls, value: str) -> str:
        # Keep the API error as a normal 422 while sharing the same title
        # normalization rules as direct service callers.
        return WorkspaceService.validate_conversation_title(value)

# Dependency
def get_workspace_service(db: Session = Depends(get_db)) -> WorkspaceService:
    from app.services.ingestion import IngestionService
    ingestion = IngestionService(db_session=db)
    return WorkspaceService(ingestion_service=ingestion)


@router.post("", summary="Criar um novo Workspace")
def create_workspace(
    req: CreateWorkspaceRequest,
    db: Session = Depends(get_db),
    service: WorkspaceService = Depends(get_workspace_service)
):
    ws = service.create_workspace(
        db=db,
        descricao_necessidade=req.descricao_necessidade,
        criterios=req.criterios,
        max_pncp_results=req.max_pncp_results,
        tipo_busca=req.tipo_busca,
        estimated_value_min=req.estimated_value_min,
        estimated_value_max=req.estimated_value_max
    )
    return ws

@router.patch("/{workspace_id}/auto-triage", summary="Alternar auto-triagem contínua via SLM")
def toggle_auto_triage(
    workspace_id: str,
    req: ToggleAutoTriageRequest,
    db: Session = Depends(get_db),
    service: WorkspaceService = Depends(get_workspace_service)
):
    ws = service.get_workspace(db, workspace_id)
    if not ws:
        raise HTTPException(status_code=404, detail="Workspace não encontrado")
    ws.auto_triage_enabled = req.enabled
    db.commit()
    db.refresh(ws)
    return {"workspace_id": workspace_id, "auto_triage_enabled": ws.auto_triage_enabled}

@router.patch("/{workspace_id}/llm-batch", summary="Alternar agrupamento de chamadas LLM por lote na triagem")
def toggle_llm_batch(
    workspace_id: str,
    req: ToggleLlmBatchRequest,
    db: Session = Depends(get_db),
    service: WorkspaceService = Depends(get_workspace_service)
):
    ws = service.get_workspace(db, workspace_id)
    if not ws:
        raise HTTPException(status_code=404, detail="Workspace não encontrado")
    ws.llm_batch_enabled = req.enabled
    if req.batch_size is not None:
        ws.llm_batch_size = req.batch_size
    db.commit()
    db.refresh(ws)
    return {
        "workspace_id": workspace_id,
        "llm_batch_enabled": ws.llm_batch_enabled,
        "llm_batch_size": ws.llm_batch_size
    }


@router.get("s", summary="Listar todos os Workspaces")
def list_workspaces(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    service: WorkspaceService = Depends(get_workspace_service)
):
    from app.db.workspace_models import Workspace
    workspaces = db.query(Workspace).order_by(Workspace.created_at.desc()).offset(offset).limit(limit).all()
    return workspaces

@router.get("/{workspace_id}", summary="Obter um Workspace pelo ID")
def get_workspace(
    workspace_id: str,
    db: Session = Depends(get_db),
    service: WorkspaceService = Depends(get_workspace_service)
):
    from app.services.scheduler import scheduler
    scheduler.set_active_workspace_id(workspace_id)
    ws = service.get_workspace(db, workspace_id)
    if not ws:
        raise HTTPException(status_code=404, detail="Workspace não encontrado")
    return ws


def _conversation_payload(conversation):
    """Expose only the durable conversation resource fields to the UI."""
    return {
        "id": conversation.id,
        "workspace_id": conversation.workspace_id,
        "title": conversation.title,
        "sdk_conversation_id": conversation.sdk_conversation_id,
        "created_at": conversation.created_at,
        "updated_at": conversation.updated_at,
    }


@router.get("/{workspace_id}/conversations", summary="Listar conversas duráveis do workspace")
def list_workspace_conversations(
    workspace_id: str,
    db: Session = Depends(get_db),
    service: WorkspaceService = Depends(get_workspace_service),
):
    if not service.get_workspace(db, workspace_id):
        raise HTTPException(status_code=404, detail="Workspace não encontrado")
    return [_conversation_payload(item) for item in service.list_conversations(db, workspace_id)]


@router.post(
    "/{workspace_id}/conversations",
    status_code=201,
    summary="Criar conversa durável no workspace",
)
def create_workspace_conversation(
    workspace_id: str,
    req: ConversationTitleRequest,
    db: Session = Depends(get_db),
    service: WorkspaceService = Depends(get_workspace_service),
):
    conversation = service.create_conversation(db, workspace_id, req.title)
    if conversation is None:
        raise HTTPException(status_code=404, detail="Workspace não encontrado")
    return _conversation_payload(conversation)


@router.get(
    "/{workspace_id}/conversations/{conversation_id}",
    summary="Obter uma conversa durável",
)
def get_workspace_conversation(
    workspace_id: str,
    conversation_id: str,
    db: Session = Depends(get_db),
    service: WorkspaceService = Depends(get_workspace_service),
):
    conversation = service.get_conversation(
        db, workspace_id, conversation_id, create_default=False
    )
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversa não encontrada")
    return _conversation_payload(conversation)


@router.patch(
    "/{workspace_id}/conversations/{conversation_id}",
    summary="Renomear conversa durável",
)
def rename_workspace_conversation(
    workspace_id: str,
    conversation_id: str,
    req: ConversationTitleRequest,
    db: Session = Depends(get_db),
    service: WorkspaceService = Depends(get_workspace_service),
):
    try:
        conversation = service.rename_conversation(
            db, workspace_id, conversation_id, req.title
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversa não encontrada")
    return _conversation_payload(conversation)


@router.delete(
    "/{workspace_id}/conversations/{conversation_id}",
    summary="Excluir conversa durável",
)
def delete_workspace_conversation(
    workspace_id: str,
    conversation_id: str,
    db: Session = Depends(get_db),
    service: WorkspaceService = Depends(get_workspace_service),
):
    try:
        result = service.delete_conversation(db, workspace_id, conversation_id)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if result is None:
        raise HTTPException(status_code=404, detail="Conversa não encontrada")
    return {
        "deleted_conversation_id": result["deleted_conversation_id"],
        "replacement_conversation": _conversation_payload(
            result["replacement_conversation"]
        ),
    }

@router.get("/{workspace_id}/candidates", summary="Listar candidatos ordenados por Blended Rank")
def get_workspace_candidates(
    workspace_id: str,
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    triagem_resultado: Optional[str] = Query(default=None, description="Filtra por MATCH, COMPLETO, PARCIAL, DISCARD"),
    slm_tier: Optional[str] = Query(default=None, description="Deprecated alias para triagem_resultado"),
    user_flag: Optional[str] = Query(default=None, description="Filtra por applicable, unapplicable"),
    exclude_discarded: bool = Query(default=False, description="Excluir candidatos descartados pelo Quick Discard"),
    db: Session = Depends(get_db),
    service: WorkspaceService = Depends(get_workspace_service)
):
    ws = service.get_workspace(db, workspace_id)
    if not ws:
        raise HTTPException(status_code=404, detail="Workspace não encontrado")

    candidates = service.get_candidates(
        db=db,
        workspace_id=workspace_id,
        limit=limit,
        offset=offset,
        triagem_resultado=triagem_resultado or slm_tier,
        user_flag=user_flag,
        exclude_discarded=exclude_discarded
    )
    return candidates

@router.patch("/{workspace_id}/criteria", summary="Editar critérios de busca do Workspace")
def update_criteria(
    workspace_id: str,
    req: UpdateCriteriaRequest,
    db: Session = Depends(get_db),
    service: WorkspaceService = Depends(get_workspace_service)
):
    ws = service.update_criteria(db, workspace_id, req.criterios)
    if not ws:
        raise HTTPException(status_code=404, detail="Workspace não encontrado")
    return ws

@router.post("/{workspace_id}/evaluate-batch", summary="Executar triagem IA em bloco")
def evaluate_batch(
    workspace_id: str,
    req: EvaluateBatchRequest,
    db: Session = Depends(get_db),
    service: WorkspaceService = Depends(get_workspace_service)
):
    ws = service.get_workspace(db, workspace_id)
    if not ws:
        raise HTTPException(status_code=404, detail="Workspace não encontrado")

    evaluated = service.evaluate_batch(
        db=db,
        workspace_id=workspace_id,
        candidate_ids=req.candidate_ids,
        limit=req.limit
    )
    return evaluated

@router.post("/{workspace_id}/flag", summary="Sinalizar candidato (👍 / 👎)")
def flag_candidate(
    workspace_id: str,
    req: FlagCandidateRequest,
    db: Session = Depends(get_db),
    service: WorkspaceService = Depends(get_workspace_service)
):
    cand = service.flag_candidate(
        db=db,
        workspace_id=workspace_id,
        candidate_id=req.candidate_id,
        user_flag=req.user_flag
    )
    if not cand:
        raise HTTPException(status_code=404, detail="Candidato não encontrado")
    return cand

@router.post("/{workspace_id}/rerank", summary="Obter candidatos na ordem natural de busca PNCP")
def rerank_workspace(
    workspace_id: str,
    db: Session = Depends(get_db),
    service: WorkspaceService = Depends(get_workspace_service)
):
    ws = service.get_workspace(db, workspace_id)
    if not ws:
        raise HTTPException(status_code=404, detail="Workspace não encontrado")

    reranked = service.rerank_workspace(db, workspace_id)
    return reranked

class AgentTaskRequest(BaseModel):
    instruction: str

class WorkspaceChatRequest(BaseModel):
    candidate_id: Optional[int] = None
    message: str
    conversation_id: Optional[str] = None

@router.post("/{workspace_id}/agent-task", summary="Executar instrução em linguagem natural pelo Agente")
def run_agent_task(
    workspace_id: str,
    req: AgentTaskRequest,
    db: Session = Depends(get_db),
    service: WorkspaceService = Depends(get_workspace_service)
):
    from app.services.workspace_agent import WorkspaceAgent
    agent = WorkspaceAgent(workspace_service=service)
    
    events = []
    for event in agent.run_task(db, workspace_id, req.instruction):
        events.append(event)
    return {"events": events}

def _workspace_agent_context(ws, message: str, candidate_id: Optional[int] = None, conversation=None):
    from app.domain.agent_contract import AgentInputContext

    try:
        criterios = json.loads(ws.criterios_json) if ws.criterios_json else {}
    except (TypeError, json.JSONDecodeError):
        criterios = {}
    return AgentInputContext(
        workspace_id=ws.id,
        workspace_type=ws.modo_operacao or "pesquisa_precos",
        descricao_necessidade=ws.descricao_necessidade,
        criterios=criterios,
        maestro_instructions=ws.maestro_instructions or "",
        user_message=(
            f"{message}\n\nFoque no candidato selecionado: {candidate_id}."
            if candidate_id is not None else message
        ),
        session_id=conversation.sdk_conversation_id if conversation else ws.sdk_conversation_id,
        metadata={"conversation_id": conversation.id} if conversation else {},
    )


def _validate_workspace_agent_conversation(ws, conversation) -> None:
    from app.services.maestro_agent import validate_saved_agent_conversation_id

    saved_id = conversation.sdk_conversation_id if conversation else ws.sdk_conversation_id
    try:
        validate_saved_agent_conversation_id(saved_id)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/{workspace_id}/chat", summary="Chat com o agente do workspace")
async def workspace_chat(
    workspace_id: str,
    req: WorkspaceChatRequest,
    db: Session = Depends(get_db),
    service: WorkspaceService = Depends(get_workspace_service)
):
    ws = service.get_workspace(db, workspace_id)
    if not ws:
        raise HTTPException(status_code=404, detail="Workspace não encontrado")
    if ws.sdk_conversation_id:
        from app.services.maestro_agent import validate_saved_agent_conversation_id
        try:
            validate_saved_agent_conversation_id(ws.sdk_conversation_id)
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    conversation = service.get_conversation(db, workspace_id, req.conversation_id)
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversa não encontrada")
    _validate_workspace_agent_conversation(ws, conversation)

    from app.domain.agent_contract import AgentEventType
    from app.services.maestro_agent import MaestroAgentService

    try:
        lease = acquire_workspace_lease(service, db, workspace_id, conversation.id)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    activity = TurnActivityService(db)
    turn_id = activity.start_turn(
        workspace_id,
        conversation_id=conversation.id,
    )
    turn_status = "completed"
    text = []
    try:
        await lease.start()
        async for event in MaestroAgentService().stream_run(
            _workspace_agent_context(ws, req.message, req.candidate_id, conversation), db=db
        ):
            activity.record_event(workspace_id, turn_id, event)
            if event.event_type is AgentEventType.ERROR:
                turn_status = "failed"
                raise HTTPException(
                    status_code=502,
                    detail=public_runtime_error_message(event.payload.get("mensagem")),
                )
            if event.event_type is AgentEventType.MESSAGE:
                text.append(event.payload.get("text", ""))
        return {"response": "".join(text)}
    finally:
        activity.finish_turn(workspace_id, turn_id, status=turn_status)
        await lease.close()

@router.post("/{workspace_id}/chat/stream", summary="Chat streaming via SSE")
async def workspace_chat_stream(
    workspace_id: str,
    req: WorkspaceChatRequest,
    db: Session = Depends(get_db),
    service: WorkspaceService = Depends(get_workspace_service)
):
    """
    SSE streaming version of the chat endpoint.
    Streams thought, tool_call, tool_result, pipeline_step, message, and error events.
    """
    ws = service.get_workspace(db, workspace_id)
    if not ws:
        raise HTTPException(status_code=404, detail="Workspace não encontrado")
    if ws.sdk_conversation_id:
        from app.services.maestro_agent import validate_saved_agent_conversation_id
        try:
            validate_saved_agent_conversation_id(ws.sdk_conversation_id)
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    conversation = service.get_conversation(db, workspace_id, req.conversation_id)
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversa não encontrada")
    _validate_workspace_agent_conversation(ws, conversation)

    try:
        lease = acquire_workspace_lease(service, db, workspace_id, conversation.id)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    activity = TurnActivityService(db)
    turn_id = activity.start_turn(
        workspace_id,
        conversation_id=conversation.id,
    )

    async def chat_event_generator() -> AsyncGenerator[dict, None]:
        from app.services.maestro_agent import MaestroAgentService

        turn_status = "completed"
        try:
            async for event in MaestroAgentService().stream_run(
                _workspace_agent_context(ws, req.message, req.candidate_id, conversation), db=db
            ):
                activity_row = activity.record_event(workspace_id, turn_id, event)
                if event.event_type is AgentEventType.ERROR:
                    turn_status = "failed"
                payload = public_agent_event_payload(event)
                payload.update({
                    "turn_id": turn_id,
                    "activity_id": activity_row.id,
                    "step_id": activity_row.step_id,
                    "sequence": activity_row.sequence,
                    "created_at": activity_row.created_at.isoformat() if activity_row.created_at else None,
                })
                yield {"event": event.event_type.value,
                       "data": json.dumps(payload, ensure_ascii=False)}
        except asyncio.CancelledError:
            turn_status = "cancelled"
            raise
        finally:
            activity.finish_turn(workspace_id, turn_id, status=turn_status)

    return EventSourceResponse(
        leased_event_stream(lease, chat_event_generator()),
        media_type="text/event-stream",
    )


@router.get(
    "/{workspace_id}/activity",
    summary="Obter atividade segura persistida dos turns do workspace",
)
def get_workspace_activity(
    workspace_id: str,
    turn_id: Optional[str] = Query(default=None),
    conversation_id: Optional[str] = Query(default=None),
    limit: int = Query(default=500, ge=1, le=1000),
    db: Session = Depends(get_db),
    service: WorkspaceService = Depends(get_workspace_service),
):
    ws = service.get_workspace(db, workspace_id)
    if not ws:
        raise HTTPException(status_code=404, detail="Workspace não encontrado")
    conversation = service.get_conversation(
        db, workspace_id, conversation_id, create_default=False
    ) if conversation_id else service.get_conversation(
        db, workspace_id, None, create_default=False
    )
    if conversation_id and conversation is None:
        raise HTTPException(status_code=404, detail="Conversa não encontrada")
    resolved_conversation_id = conversation.id if conversation is not None else conversation_id
    activity_service = TurnActivityService(db)
    rows = activity_service.list_activity(
        workspace_id,
        turn_id=turn_id,
        conversation_id=resolved_conversation_id,
        limit=limit,
    )
    turns = activity_service.list_turns(
        workspace_id,
        turn_id=turn_id,
        conversation_id=resolved_conversation_id,
        limit=limit,
    )
    return {
        "workspace_id": workspace_id,
        "conversation_id": resolved_conversation_id or ws.sdk_conversation_id,
        "turn_id": turn_id,
        "turns": [serialize_turn(turn) for turn in turns],
        "activity": [serialize_activity(row) for row in rows],
    }

@router.get("/{workspace_id}/chat", summary="Obter histórico de mensagens e sdk_conversation_id do chat do workspace")
def get_workspace_chat(
    workspace_id: str,
    conversation_id: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
    service: WorkspaceService = Depends(get_workspace_service)
):
    ws = service.get_workspace(db, workspace_id)
    if not ws:
        raise HTTPException(status_code=404, detail="Workspace não encontrado")
    
    conversation = service.get_conversation(db, workspace_id, conversation_id)
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversa não encontrada")
    chats = service.get_workspace_chat_history(db, workspace_id, conversation.id)
    return {
        "conversation_id": conversation.id,
        "sdk_conversation_id": conversation.sdk_conversation_id,
        "messages": chats
    }

@router.put("/{workspace_id}/chat", summary="Salvar ou substituir o histórico de mensagens e atualizar sdk_conversation_id")
def save_workspace_chat(
    workspace_id: str,
    req: SaveWorkspaceChatRequest,
    db: Session = Depends(get_db),
    service: WorkspaceService = Depends(get_workspace_service)
):
    ws = service.get_workspace(db, workspace_id)
    if not ws:
        raise HTTPException(status_code=404, detail="Workspace não encontrado")

    saved_chats = service.save_workspace_chat_history(
        db=db,
        workspace_id=workspace_id,
        messages=req.messages,
        sdk_conversation_id=req.sdk_conversation_id,
        conversation_id=req.conversation_id,
    )

    if saved_chats is None:
        raise HTTPException(status_code=404, detail="Conversa não encontrada")

    conversation = service.get_conversation(db, workspace_id, req.conversation_id)

    return {
        "conversation_id": conversation.id,
        "sdk_conversation_id": conversation.sdk_conversation_id,
        "messages": saved_chats
    }


@router.get(
    "/{workspace_id}/conversations/{conversation_id}/chat",
    summary="Obter o histórico de uma conversa",
)
def get_conversation_chat(
    workspace_id: str,
    conversation_id: str,
    db: Session = Depends(get_db),
    service: WorkspaceService = Depends(get_workspace_service),
):
    conversation = service.get_conversation(
        db, workspace_id, conversation_id, create_default=False
    )
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversa não encontrada")
    return {
        "conversation_id": conversation.id,
        "sdk_conversation_id": conversation.sdk_conversation_id,
        "messages": service.get_workspace_chat_history(
            db, workspace_id, conversation.id
        ),
    }


@router.put(
    "/{workspace_id}/conversations/{conversation_id}/chat",
    summary="Salvar o histórico de uma conversa",
)
def save_conversation_chat(
    workspace_id: str,
    conversation_id: str,
    req: SaveWorkspaceChatRequest,
    db: Session = Depends(get_db),
    service: WorkspaceService = Depends(get_workspace_service),
):
    conversation = service.get_conversation(
        db, workspace_id, conversation_id, create_default=False
    )
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversa não encontrada")
    saved_chats = service.save_workspace_chat_history(
        db=db,
        workspace_id=workspace_id,
        messages=req.messages,
        sdk_conversation_id=req.sdk_conversation_id,
        conversation_id=conversation_id,
    )
    conversation = service.get_conversation(
        db, workspace_id, conversation_id, create_default=False
    )
    return {
        "conversation_id": conversation.id,
        "sdk_conversation_id": conversation.sdk_conversation_id,
        "messages": saved_chats,
    }


@router.get("/{workspace_id}/candidate/{candidate_id}", summary="Obter detalhes de metadados e arquivos de um candidato")
def get_candidate_detail(
    workspace_id: str,
    candidate_id: int,
    fetch_files: bool = Query(default=False, description="Se true, inclui listagem de anexos"),
    db: Session = Depends(get_db),
    service: WorkspaceService = Depends(get_workspace_service)
):
    detail = service.get_candidate_detail(db, workspace_id, candidate_id, fetch_files=fetch_files)
    if not detail:
        raise HTTPException(status_code=404, detail="Candidato ou metadados não encontrados")
    return detail

@router.get("/{workspace_id}/download-all-files", summary="Baixar e compactar (ZIP) todos os arquivos anexos dos candidatos")
def download_all_files_zip(
    workspace_id: str,
    db: Session = Depends(get_db),
    service: WorkspaceService = Depends(get_workspace_service)
):
    result = service.download_all_files_zip(db, workspace_id)
    if not result:
        raise HTTPException(status_code=404, detail="Nenhum arquivo encontrado para os candidatos deste workspace")
    
    zip_bytes, filename = result
    return Response(
        content=zip_bytes,
        media_type="application/zip",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"'
        }
    )

@router.get("/{workspace_id}/candidate/{candidate_id}/download-files", summary="Baixar e compactar (ZIP) todos os arquivos anexos de uma contratação")
def download_candidate_files_zip(
    workspace_id: str,
    candidate_id: int,
    db: Session = Depends(get_db),
    service: WorkspaceService = Depends(get_workspace_service)
):
    result = service.download_candidate_files_zip(db, workspace_id, candidate_id)
    if not result:
        raise HTTPException(status_code=404, detail="Nenhum arquivo encontrado para esta contratação")
    
    zip_bytes, filename = result
    return Response(
        content=zip_bytes,
        media_type="application/zip",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"'
        }
    )


class DeepAnalysisSampleRequest(BaseModel):
    limit: int = Field(default=10, ge=1, le=50)
    potencial: Optional[str] = Field(default="ALTO", description="ALTO, MÉDIO, BAIXO ou null")

@router.post("/{workspace_id}/deep_analysis/scan", summary="Executar Fase 1: Varredura Rápida de documentos do workspace")
def deep_analysis_scan(
    workspace_id: str,
    db: Session = Depends(get_db)
):
    from app.services.maestro_agent import MaestroAgentService
    agent = MaestroAgentService()
    res = agent.executar_varredura_rapida(db, workspace_id)
    return res

@router.post("/{workspace_id}/deep_analysis/sample", summary="Executar Fase 2: Análise Profunda em lote/amostra dos PDFs")
async def deep_analysis_sample(
    workspace_id: str,
    req: DeepAnalysisSampleRequest,
    db: Session = Depends(get_db)
):
    from app.services.maestro_agent import MaestroAgentService
    from app.services.notebooklm_service import NotebookLMService
    agent = MaestroAgentService(notebooklm_service=NotebookLMService(db))
    resultados = await agent.executar_analise_profunda_amostra(
        db=db,
        workspace_id=workspace_id,
        limit=req.limit,
        apenas_potencial=req.potencial
    )
    return {
        "workspace_id": workspace_id,
        "analisados": len(resultados),
        "resultados": resultados
    }


# Schemas para Relatório de Síntese Consolidado (Fase 3 - Art. 23)
class ReportPreviewRequest(BaseModel):
    candidate_ids: Optional[List[int]] = None
    metrica_referencia: str = Field(default="mediana", description="mediana ou media")
    observacoes_usuario: Optional[str] = None

class ReportExportRequest(BaseModel):
    candidate_ids: Optional[List[int]] = None
    metrica_referencia: str = Field(default="mediana", description="mediana ou media")
    observacoes_usuario: Optional[str] = None
    format: str = Field(default="excel", description="excel, pdf, ou json")

@router.post("/{workspace_id}/relatorio/preview", summary="Gerar prévia do Relatório Consolidado de Pesquisa de Mercado (Art. 23)")
async def report_preview(
    workspace_id: str,
    req: ReportPreviewRequest,
    db: Session = Depends(get_db)
):
    from app.services.report_service import ReportService
    service = ReportService()
    try:
        data = await service.obter_dados_relatorio_consolidado(
            db=db,
            workspace_id=workspace_id,
            candidate_ids=req.candidate_ids,
            metrica_ref=req.metrica_referencia,
            observacoes_usuario=req.observacoes_usuario
        )
        return data
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Erro ao gerar prévia do relatório: {e}")

@router.post("/{workspace_id}/relatorio/export", summary="Exportar o Relatório Consolidado (Excel .xlsx 3 abas, PDF ou JSON)")
async def report_export(
    workspace_id: str,
    req: ReportExportRequest,
    db: Session = Depends(get_db)
):
    from app.services.report_service import ReportService
    service = ReportService()
    try:
        data = await service.obter_dados_relatorio_consolidado(
            db=db,
            workspace_id=workspace_id,
            candidate_ids=req.candidate_ids,
            metrica_ref=req.metrica_referencia,
            observacoes_usuario=req.observacoes_usuario
        )
        fmt = (req.format or "excel").lower()

        if fmt == "excel":
            excel_stream = service.gerar_planilha_excel(data)
            filename = f"Relatorio_Pesquisa_Mercado_{workspace_id[:8]}.xlsx"
            return Response(
                content=excel_stream.getvalue(),
                media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                headers={"Content-Disposition": f'attachment; filename="{filename}"'}
            )
        elif fmt == "pdf":
            pdf_stream = service.gerar_relatorio_pdf(data)
            filename = f"Relatorio_Pesquisa_Mercado_{workspace_id[:8]}.pdf"
            return Response(
                content=pdf_stream.getvalue(),
                media_type="application/pdf",
                headers={"Content-Disposition": f'attachment; filename="{filename}"'}
            )
        elif fmt == "json":
            json_bytes = json.dumps(data, ensure_ascii=False, indent=2, default=str).encode("utf-8")
            filename = f"Relatorio_Pesquisa_Mercado_{workspace_id[:8]}.json"
            return Response(
                content=json_bytes,
                media_type="application/json",
                headers={"Content-Disposition": f'attachment; filename="{filename}"'}
            )
        else:
            raise HTTPException(status_code=400, detail=f"Formato de exportação '{req.format}' inválido. Use excel, pdf ou json.")
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        logger.exception("Erro ao exportar relatorio:")
        raise HTTPException(status_code=500, detail=f"Erro ao exportar relatório: {e}")

