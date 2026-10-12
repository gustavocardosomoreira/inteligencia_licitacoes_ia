import json
import logging
from datetime import datetime, timezone
from typing import Literal

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    Header,
    HTTPException,
    Response,
    UploadFile,
    status,
)
from pydantic import BaseModel
from sqlalchemy.orm import Session
from starlette.responses import StreamingResponse

from app.entry_preparation import (
    EntryPreparationStore,
    PreparationAccessDenied,
    PreparationExpired,
    PreparationNotFound,
    PreparationUnsupportedFormat,
    PreparationUploadLimitError,
    entry_preparation_store,
)
from app.entry_preparation.agent import (
    EntryPreparationAgent,
    EntryPreparationAgentError,
    entry_preparation_agent,
)
from app.entry_preparation.confirmation import (
    EntryConfirmationError,
    EntryConfirmationService,
)
from app.entry_preparation.initial_discovery import (
    InitialDiscoveryWaker,
    initial_discovery_waker,
)
from app.entry_preparation.proposal import (
    EntryProposalValidationError,
    validate_entry_proposal,
)
from app.db.session import get_db
from app.services.candidate_decision_service import CandidateDecisionService
from app.workspace_core.referential import ReferentialRevisionService
from app.workspace_core.service import WorkspaceCoreService


router = APIRouter(prefix="/api/entry-preparations", tags=["Entry Preparation"])
logger = logging.getLogger(__name__)


class CreateEntryPreparationRequest(BaseModel):
    modo_operacao: Literal["pesquisa_precos", "benchmarking"]
    texto: str = ""


class EntryPreparationTurnRequest(BaseModel):
    expected_version: int
    mensagem: str = ""


class ConfirmEntryPreparationRequest(BaseModel):
    expected_version: int
    escopo_pesquisa: Literal["ampla", "economicidade_atas"] = "ampla"


def get_entry_preparation_store() -> EntryPreparationStore:
    return entry_preparation_store


def get_entry_preparation_agent() -> EntryPreparationAgent:
    return entry_preparation_agent


def get_entry_confirmation_service() -> EntryConfirmationService:
    decisions = CandidateDecisionService()
    return EntryConfirmationService(
        WorkspaceCoreService(decision_service=decisions),
        ReferentialRevisionService(decisions),
    )


def get_initial_discovery_waker() -> InitialDiscoveryWaker:
    return initial_discovery_waker


def _cleanup_confirmed_preparation(
    store: EntryPreparationStore,
    preparation_id: str,
) -> None:
    try:
        store.discard(preparation_id)
    except Exception:
        logger.warning("Failed to clean confirmed entry preparation temporary state")


def _get_preparation(
    preparation_id: str,
    token: str,
    store: EntryPreparationStore,
):
    try:
        return store.get(preparation_id, token)
    except PreparationNotFound as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "code": "preparation_not_found",
                "message": "Preparação não encontrada.",
                "retryable": False,
            },
        ) from exc
    except PreparationAccessDenied as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "code": "preparation_access_denied",
                "message": "Token da preparação inválido.",
                "retryable": False,
            },
        ) from exc
    except PreparationExpired as exc:
        raise HTTPException(
            status_code=status.HTTP_410_GONE,
            detail={
                "code": "preparation_expired",
                "message": "A preparação expirou; reenvie a entrada para continuar.",
                "retryable": False,
            },
        ) from exc


@router.post("", status_code=status.HTTP_201_CREATED)
def create_entry_preparation(
    request: CreateEntryPreparationRequest,
    store: EntryPreparationStore = Depends(get_entry_preparation_store),
):
    preparation, token = store.create(
        mode=request.modo_operacao,
        text=request.texto,
    )
    return {**preparation.public_snapshot(), "token": token}


@router.get("/{preparation_id}")
def get_entry_preparation(
    preparation_id: str,
    preparation_token: str = Header(alias="X-Preparation-Token"),
    store: EntryPreparationStore = Depends(get_entry_preparation_store),
):
    preparation = _get_preparation(preparation_id, preparation_token, store)
    return preparation.public_snapshot()


@router.post("/{preparation_id}/files", status_code=status.HTTP_201_CREATED)
def upload_entry_preparation_files(
    preparation_id: str,
    files: list[UploadFile] = File(...),
    preparation_token: str = Header(alias="X-Preparation-Token"),
    store: EntryPreparationStore = Depends(get_entry_preparation_store),
):
    preparation = _get_preparation(preparation_id, preparation_token, store)
    try:
        sources = store.add_files(
            preparation,
            files=[(upload.filename, upload.file) for upload in files],
        )
    except PreparationUploadLimitError as exc:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail={
                "code": exc.code,
                "message": str(exc),
                "retryable": False,
            },
        ) from exc
    except PreparationUnsupportedFormat as exc:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail={
                "code": "unsupported_format",
                "message": str(exc),
                "retryable": False,
            },
        ) from exc
    finally:
        for upload in files:
            upload.file.close()

    return {
        "schema_version": 1,
        "preparation_id": preparation.preparation_id,
        "version": preparation.version,
        "sources": [source.public_snapshot() for source in sources],
    }


def _sse(event: str, payload: dict) -> str:
    return (
        f"event: {event}\n"
        f"data: {json.dumps(payload, ensure_ascii=False, separators=(',', ':'))}\n\n"
    )


@router.post("/{preparation_id}/turns")
async def run_entry_preparation_turn(
    preparation_id: str,
    request: EntryPreparationTurnRequest,
    preparation_token: str = Header(alias="X-Preparation-Token"),
    store: EntryPreparationStore = Depends(get_entry_preparation_store),
    agent: EntryPreparationAgent = Depends(get_entry_preparation_agent),
):
    preparation = _get_preparation(preparation_id, preparation_token, store)
    if request.expected_version != preparation.version:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "code": "stale_version",
                "message": "A preparação mudou; recarregue o snapshot atual.",
                "retryable": True,
            },
        )
    if preparation.state == "running":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "code": "preparation_busy",
                "message": "Já existe um turno em execução nesta preparação.",
                "retryable": True,
            },
        )
    preparation.state = "running"
    preparation.updated_at = datetime.now(timezone.utc)

    async def event_stream():
        yield _sse(
            "status",
            {
                "schema_version": 1,
                "preparation_id": preparation.preparation_id,
                "status": "running",
                "version": preparation.version,
            },
        )

        latest_valid: dict | None = None
        last_publication_valid = False

        def publish_proposal(payload: dict) -> dict:
            nonlocal latest_valid, last_publication_valid
            try:
                validated = validate_entry_proposal(preparation, payload)
            except EntryProposalValidationError as exc:
                latest_valid = None
                last_publication_valid = False
                return {
                    "status": "erro",
                    "code": "invalid_proposal",
                    "message": str(exc),
                    "field_errors": exc.field_errors,
                }
            latest_valid = validated
            last_publication_valid = True
            return {"status": "ok"}

        try:
            if preparation.sdk_conversation_id is None:
                conversation_id = await agent.run_initial(
                    preparation,
                    publish_proposal,
                    message=request.mensagem,
                )
            else:
                conversation_id = await agent.run_resume(
                    preparation,
                    publish_proposal,
                    message=request.mensagem,
                )
            if not last_publication_valid or latest_valid is None:
                raise EntryPreparationAgentError(
                    "O turno terminou sem uma proposta JSON válida."
                )
            preparation.proposal = latest_valid
            preparation.sdk_conversation_id = conversation_id
            preparation.version += 1
            preparation.state = "ready"
            proposal = preparation.public_proposal()
            assert proposal is not None
            yield _sse(
                "proposal",
                {
                    "schema_version": 1,
                    "preparation_id": preparation.preparation_id,
                    "version": preparation.version,
                    "proposal": proposal,
                },
            )
            yield _sse(
                "terminal",
                {
                    "schema_version": 1,
                    "preparation_id": preparation.preparation_id,
                    "status": "completed",
                    "version": preparation.version,
                },
            )
        except EntryPreparationAgentError as exc:
            preparation.state = "ready"
            yield _sse(
                "error",
                {
                    "code": "preparation_agent_failed",
                    "message": str(exc),
                    "retryable": True,
                },
            )
            yield _sse(
                "terminal",
                {
                    "schema_version": 1,
                    "preparation_id": preparation.preparation_id,
                    "status": "failed",
                    "version": preparation.version,
                },
            )
        except Exception:
            preparation.state = "ready"
            yield _sse(
                "error",
                {
                    "code": "preparation_agent_failed",
                    "message": "O agente de preparação não conseguiu concluir a interpretação.",
                    "retryable": True,
                },
            )
            yield _sse(
                "terminal",
                {
                    "schema_version": 1,
                    "preparation_id": preparation.preparation_id,
                    "status": "failed",
                    "version": preparation.version,
                },
            )
        finally:
            if preparation.state == "running":
                preparation.state = "ready"

    return StreamingResponse(event_stream(), media_type="text/event-stream")


@router.post("/{preparation_id}/confirm")
def confirm_entry_preparation(
    preparation_id: str,
    request: ConfirmEntryPreparationRequest,
    response: Response,
    background_tasks: BackgroundTasks,
    preparation_token: str = Header(alias="X-Preparation-Token"),
    idempotency_key: str = Header(alias="Idempotency-Key"),
    db: Session = Depends(get_db),
    store: EntryPreparationStore = Depends(get_entry_preparation_store),
    service: EntryConfirmationService = Depends(get_entry_confirmation_service),
    discovery_waker: InitialDiscoveryWaker = Depends(get_initial_discovery_waker),
):
    command = {
        "expected_version": request.expected_version,
        "escopo_pesquisa": request.escopo_pesquisa,
    }
    try:
        replay = service.replay(
            db,
            preparation_id=preparation_id,
            token=preparation_token,
            idempotency_key=idempotency_key,
            command=command,
        )
        if replay is not None:
            _cleanup_confirmed_preparation(store, preparation_id)
            response.status_code = status.HTTP_200_OK
            return {
                "workspace_id": replay.workspace_id,
                "referential_revision": replay.referential_revision,
                "modo_operacao": replay.modo_operacao,
                "discovery_status": replay.discovery_status,
            }
        preparation = _get_preparation(preparation_id, preparation_token, store)
        result = service.confirm(
            db,
            preparation,
            token=preparation_token,
            idempotency_key=idempotency_key,
            expected_version=request.expected_version,
            search_scope=request.escopo_pesquisa,
        )
    except EntryConfirmationError as exc:
        http_status = (
            status.HTTP_409_CONFLICT
            if exc.code in {"stale_version", "preparation_busy", "idempotency_conflict"}
            else status.HTTP_422_UNPROCESSABLE_CONTENT
        )
        raise HTTPException(
            status_code=http_status,
            detail={
                "code": exc.code,
                "message": str(exc),
                "field_errors": exc.field_errors or None,
                "retryable": exc.retryable,
            },
        ) from exc

    _cleanup_confirmed_preparation(store, preparation_id)
    background_tasks.add_task(discovery_waker.wake, result.workspace_id)
    response.status_code = status.HTTP_201_CREATED
    return {
        "workspace_id": result.workspace_id,
        "referential_revision": result.referential_revision,
        "modo_operacao": result.modo_operacao,
        "discovery_status": result.discovery_status,
    }
