import asyncio
import json
import logging
from contextlib import contextmanager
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
    PreparationSourceNotFailed,
    PreparationSourceNotFound,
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
    exception_confirmation_keys,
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


class UpdateEntryPreparationRequest(BaseModel):
    expected_version: int
    modo_operacao: Literal["pesquisa_precos", "benchmarking"] | None = None
    texto: str | None = None


class EditEntryProposalRequest(BaseModel):
    expected_version: int
    proposal: dict
    termos_busca_revisados: bool = False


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


def _require_editable(preparation, *, expected_version: int | None = None) -> None:
    if preparation.state == "running":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "code": "preparation_busy",
                "message": "Já existe um turno em execução nesta preparação.",
                "retryable": True,
            },
        )
    if preparation.state == "confirming":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "code": "preparation_busy",
                "message": "A confirmação desta preparação já está em andamento.",
                "retryable": True,
            },
        )
    if expected_version is not None and expected_version != preparation.version:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "code": "stale_version",
                "message": "A preparação mudou; recarregue o snapshot atual.",
                "retryable": True,
            },
        )


def _normalized_review_text(value: object) -> str:
    return " ".join(str(value or "").split()).casefold()


@contextmanager
def _async_mutation(preparation):
    """Try on the event-loop thread; never wait there for upload extraction."""
    if not preparation.mutation_lock.acquire(blocking=False):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"code": "preparation_busy", "message": "Preparação em edição.",
                    "retryable": True},
        )
    try:
        yield
    finally:
        preparation.mutation_lock.release()


@contextmanager
def _editable_preparation(preparation_id, token, store, *, expected_version=None):
    preparation = _get_preparation(preparation_id, token, store)
    with preparation.mutation_lock:
        preparation = _get_preparation(preparation_id, token, store)
        _require_editable(preparation, expected_version=expected_version)
        yield preparation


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


@router.patch("/{preparation_id}")
def update_entry_preparation(
    preparation_id: str,
    request: UpdateEntryPreparationRequest,
    preparation_token: str = Header(alias="X-Preparation-Token"),
    store: EntryPreparationStore = Depends(get_entry_preparation_store),
):
    with _editable_preparation(
        preparation_id, preparation_token, store,
        expected_version=request.expected_version,
    ) as preparation:
        store.update(
            preparation,
            mode=request.modo_operacao,
            text=request.texto,
        )
        return preparation.public_snapshot()


@router.post("/{preparation_id}/files", status_code=status.HTTP_201_CREATED)
def upload_entry_preparation_files(
    preparation_id: str,
    files: list[UploadFile] = File(...),
    preparation_token: str = Header(alias="X-Preparation-Token"),
    store: EntryPreparationStore = Depends(get_entry_preparation_store),
):
    try:
        with _editable_preparation(preparation_id, preparation_token, store) as preparation:
            # Limits, processing and rollback all belong to this mutation. A turn
            # or confirmation may claim the preparation only after it completes.
            sources = store.add_files(
                preparation,
                files=[(upload.filename, upload.file) for upload in files],
            )
            return {
                "schema_version": 1,
                "preparation_id": preparation.preparation_id,
                "version": preparation.version,
                "sources": [source.public_snapshot() for source in sources],
            }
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


@router.delete("/{preparation_id}/files/{source_id}")
def delete_entry_preparation_source(
    preparation_id: str,
    source_id: str,
    preparation_token: str = Header(alias="X-Preparation-Token"),
    store: EntryPreparationStore = Depends(get_entry_preparation_store),
):
    try:
        with _editable_preparation(preparation_id, preparation_token, store) as preparation:
            store.remove_source(preparation, source_id)
            return preparation.public_snapshot()
    except PreparationSourceNotFound as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "code": "source_not_found",
                "message": "Fonte não encontrada nesta preparação.",
                "retryable": False,
            },
        ) from exc


@router.post("/{preparation_id}/files/{source_id}/retry")
def retry_entry_preparation_source(
    preparation_id: str,
    source_id: str,
    preparation_token: str = Header(alias="X-Preparation-Token"),
    store: EntryPreparationStore = Depends(get_entry_preparation_store),
):
    try:
        with _editable_preparation(preparation_id, preparation_token, store) as preparation:
            source = store.retry_source(preparation, source_id)
            return {
                "schema_version": 1,
                "preparation_id": preparation.preparation_id,
                "version": preparation.version,
                "source": source.public_snapshot(),
            }
    except PreparationSourceNotFound as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "code": "source_not_found",
                "message": "Fonte não encontrada nesta preparação.",
                "retryable": False,
            },
        ) from exc
    except PreparationSourceNotFailed as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={
                "code": "source_not_failed",
                "message": "Somente uma fonte com falha pode ser reprocessada.",
                "retryable": False,
            },
        ) from exc


@router.put("/{preparation_id}/proposal")
def edit_entry_preparation_proposal(
    preparation_id: str,
    request: EditEntryProposalRequest,
    preparation_token: str = Header(alias="X-Preparation-Token"),
    store: EntryPreparationStore = Depends(get_entry_preparation_store),
):
    preparation = _get_preparation(preparation_id, preparation_token, store)
    with preparation.mutation_lock:
        preparation = _get_preparation(preparation_id, preparation_token, store)
        _require_editable(preparation, expected_version=request.expected_version)
        try:
            proposal = validate_entry_proposal(
                preparation,
                request.proposal,
                allow_exception_confirmation=True,
            )
        except EntryProposalValidationError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail={
                    "code": "invalid_proposal",
                    "message": str(exc),
                    "field_errors": exc.field_errors or None,
                    "retryable": False,
                },
            ) from exc
        previous = preparation.proposal
        if previous is not None:
            object_changed = _normalized_review_text(previous.get("objeto")) != (
                _normalized_review_text(proposal.get("objeto"))
            )
            previous_terms = [
                _normalized_review_text(term)
                for term in previous.get("termos_busca", [])
            ]
            proposed_terms = [
                _normalized_review_text(term)
                for term in proposal.get("termos_busca", [])
            ]
            if (
                object_changed
                and previous_terms == proposed_terms
                and not request.termos_busca_revisados
            ):
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail={
                        "code": "stale_search_terms",
                        "message": (
                            "A alteração material do objeto exige nova interpretação "
                            "ou revisão explícita dos termos de busca."
                        ),
                        "field_errors": [
                            {
                                "field": "termos_busca",
                                "message": (
                                    "revise explicitamente os termos após alterar "
                                    "materialmente o objeto"
                                ),
                            }
                        ],
                        "retryable": False,
                    },
                )
        preparation.proposal = proposal
        preparation.proposal_confirmable = True
        preparation.version += 1
        preparation.updated_at = datetime.now(timezone.utc)
        return preparation.public_snapshot()


@router.delete("/{preparation_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_entry_preparation(
    preparation_id: str,
    preparation_token: str = Header(alias="X-Preparation-Token"),
    store: EntryPreparationStore = Depends(get_entry_preparation_store),
):
    preparation = _get_preparation(preparation_id, preparation_token, store)
    with _async_mutation(preparation):
        preparation = _get_preparation(preparation_id, preparation_token, store)
        if preparation.state == "confirming":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail={"code": "preparation_busy", "message": "Confirmação em execução.",
                        "retryable": True},
            )
        active_task = preparation.active_task
        was_running = store.abandon(preparation)
    if was_running and active_task is not None and active_task is not asyncio.current_task():
        active_task.cancel()
    elif was_running:
        store.cleanup(preparation)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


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
    with _async_mutation(preparation):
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
        if preparation.state in {"running", "confirming"}:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail={
                    "code": "preparation_busy",
                    "message": "Já existe uma operação em execução nesta preparação.",
                    "retryable": True,
                },
            )
        preparation.state = "running"
        preparation.updated_at = datetime.now(timezone.utc)
        if preparation.proposal is not None and str(request.mensagem or "").strip():
            preparation.proposal_confirmable = False
        preserved_exception_confirmations = exception_confirmation_keys(preparation.proposal)

    async def event_stream():
        with preparation.mutation_lock:
            preparation.active_task = asyncio.current_task()
            if preparation.state == "discarded":
                preparation.active_task = None
                store.cleanup(preparation)
                return
        latest_valid: dict | None = None
        last_publication_valid = False

        def publish_proposal(payload: dict) -> dict:
            nonlocal latest_valid, last_publication_valid
            try:
                validated = validate_entry_proposal(
                    preparation,
                    payload,
                    preserved_exception_confirmations=preserved_exception_confirmations,
                )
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
            yield _sse(
                "status",
                {
                    "schema_version": 1,
                    "preparation_id": preparation.preparation_id,
                    "status": "running",
                    "version": preparation.version,
                },
            )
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
            with preparation.mutation_lock:
                if preparation.state == "discarded":
                    return
                preparation.sdk_conversation_id = conversation_id
                if not last_publication_valid or latest_valid is None:
                    raise EntryPreparationAgentError(
                        "O turno terminou sem uma proposta JSON válida."
                    )
                preparation.proposal = latest_valid
                preparation.proposal_confirmable = True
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
            with preparation.mutation_lock:
                if preparation.state != "discarded":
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
            with preparation.mutation_lock:
                if preparation.state != "discarded":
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
            with preparation.mutation_lock:
                preparation.active_task = None
                if preparation.state == "discarded":
                    store.cleanup(preparation)
                elif preparation.state == "running":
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
    preparation = None
    confirmation_claimed = False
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
        with preparation.mutation_lock:
            preparation = _get_preparation(preparation_id, preparation_token, store)
            _require_editable(preparation, expected_version=request.expected_version)
            if preparation.proposal is not None and not preparation.proposal_confirmable:
                raise EntryConfirmationError(
                    "stale_proposal",
                    "Conclua uma nova interpretação ou edite a proposta antes de confirmar.",
                    retryable=True,
                )
            preparation.state = "confirming"
            preparation.updated_at = datetime.now(timezone.utc)
            confirmation_claimed = True
        result = service.confirm(
            db,
            preparation,
            token=preparation_token,
            idempotency_key=idempotency_key,
            expected_version=request.expected_version,
            search_scope=request.escopo_pesquisa,
        )
    except EntryConfirmationError as exc:
        if confirmation_claimed and preparation is not None:
            with preparation.mutation_lock:
                if preparation.state == "confirming":
                    preparation.state = "ready"
                    preparation.updated_at = datetime.now(timezone.utc)
        http_status = (
            status.HTTP_409_CONFLICT
            if exc.code in {
                "stale_version",
                "stale_proposal",
                "preparation_busy",
                "idempotency_conflict",
            }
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
    except Exception:
        if confirmation_claimed and preparation is not None:
            with preparation.mutation_lock:
                if preparation.state == "confirming":
                    preparation.state = "ready"
                    preparation.updated_at = datetime.now(timezone.utc)
        raise

    assert preparation is not None
    with preparation.mutation_lock:
        _cleanup_confirmed_preparation(store, preparation_id)
    background_tasks.add_task(discovery_waker.wake, result.workspace_id)
    response.status_code = status.HTTP_201_CREATED
    return {
        "workspace_id": result.workspace_id,
        "referential_revision": result.referential_revision,
        "modo_operacao": result.modo_operacao,
        "discovery_status": result.discovery_status,
    }
