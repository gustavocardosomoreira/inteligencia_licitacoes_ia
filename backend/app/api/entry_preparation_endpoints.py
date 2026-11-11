import asyncio
import json
import logging
from typing import Literal

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    Form,
    Header,
    HTTPException,
    Response,
    UploadFile,
    status,
)
from pydantic import BaseModel
from sqlalchemy.orm import Session
from starlette.responses import StreamingResponse

from app.api.execution_dependencies import get_authorization_policy, get_execution_context
from app.entry_preparation import (
    EntryPreparationStore,
    PreparationSourceNotFailed,
    PreparationSourceNotFound,
    PreparationUnsupportedFormat,
    PreparationUploadLimitError,
    entry_preparation_store,
)
from app.entry_preparation.cases import EntryPreparationCaseError, EntryPreparationCases
from app.entry_preparation.item_table import ItemTableError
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
)
from app.db.session import get_db
from app.services.candidate_decision_service import CandidateDecisionService
from app.workspace_core.referential import ReferentialRevisionService
from app.workspace_core.service import WorkspaceCoreService
from app.workspace_core import (
    AuthorizationDenied,
    AuthorizationPolicy,
    ExecutionContext,
    PermitAllAuthorizationPolicy,
)


router = APIRouter(prefix="/api/entry-preparations", tags=["Entry Preparation"])
logger = logging.getLogger(__name__)


class CreateEntryPreparationRequest(BaseModel):
    modo_operacao: Literal["pesquisa_precos", "benchmarking"]
    texto: str = ""


class EntryPreparationTurnRequest(BaseModel):
    expected_version: int
    mensagem: str = ""
    proposal: dict | None = None
    search_terms_only: bool = False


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


def _entry_cases(
    store: EntryPreparationStore,
    context: ExecutionContext | object,
    policy: AuthorizationPolicy | object,
) -> tuple[EntryPreparationCases, ExecutionContext]:
    """Resolve FastAPI dependencies while preserving direct handler test compatibility."""
    resolved_context = (
        context if isinstance(context, ExecutionContext) else ExecutionContext.http()
    )
    resolved_policy = (
        policy if hasattr(policy, "authorize") else PermitAllAuthorizationPolicy()
    )
    return EntryPreparationCases(store, resolved_policy), resolved_context


def _raise_entry_application_error(exc: Exception) -> None:
    if isinstance(exc, AuthorizationDenied):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(exc),
        ) from exc
    if not isinstance(exc, EntryPreparationCaseError):
        raise exc
    http_status = {
        "preparation_not_found": status.HTTP_404_NOT_FOUND,
        "preparation_access_denied": status.HTTP_403_FORBIDDEN,
        "preparation_expired": status.HTTP_410_GONE,
        "preparation_busy": status.HTTP_409_CONFLICT,
        "stale_version": status.HTTP_409_CONFLICT,
    }.get(exc.code, status.HTTP_422_UNPROCESSABLE_ENTITY)
    detail = {
        "code": exc.code,
        "message": str(exc),
        "retryable": exc.retryable,
    }
    if exc.field_errors:
        detail["field_errors"] = exc.field_errors
    raise HTTPException(status_code=http_status, detail=detail) from exc


@router.post("", status_code=status.HTTP_201_CREATED)
def create_entry_preparation(
    request: CreateEntryPreparationRequest,
    store: EntryPreparationStore = Depends(get_entry_preparation_store),
    context: ExecutionContext = Depends(get_execution_context),
    policy: AuthorizationPolicy = Depends(get_authorization_policy),
):
    cases, context = _entry_cases(store, context, policy)
    try:
        preparation, token = cases.create(
            context,
            mode=request.modo_operacao,
            text=request.texto,
        )
    except (AuthorizationDenied, EntryPreparationCaseError) as exc:
        _raise_entry_application_error(exc)
    return {**preparation.public_snapshot(), "token": token}


@router.get("/{preparation_id}")
def get_entry_preparation(
    preparation_id: str,
    preparation_token: str = Header(alias="X-Preparation-Token"),
    store: EntryPreparationStore = Depends(get_entry_preparation_store),
    context: ExecutionContext = Depends(get_execution_context),
    policy: AuthorizationPolicy = Depends(get_authorization_policy),
):
    cases, context = _entry_cases(store, context, policy)
    try:
        return cases.snapshot(context, preparation_id, preparation_token)
    except (AuthorizationDenied, EntryPreparationCaseError) as exc:
        _raise_entry_application_error(exc)


@router.patch("/{preparation_id}")
def update_entry_preparation(
    preparation_id: str,
    request: UpdateEntryPreparationRequest,
    preparation_token: str = Header(alias="X-Preparation-Token"),
    store: EntryPreparationStore = Depends(get_entry_preparation_store),
    context: ExecutionContext = Depends(get_execution_context),
    policy: AuthorizationPolicy = Depends(get_authorization_policy),
):
    cases, context = _entry_cases(store, context, policy)
    try:
        return cases.update(
            context,
            preparation_id,
            preparation_token,
            expected_version=request.expected_version,
            mode=request.modo_operacao,
            text=request.texto,
        )
    except (AuthorizationDenied, EntryPreparationCaseError) as exc:
        _raise_entry_application_error(exc)


@router.post("/{preparation_id}/files", status_code=status.HTTP_201_CREATED)
def upload_entry_preparation_files(
    preparation_id: str,
    files: list[UploadFile] = File(...),
    role: Literal["document", "items"] = Form("document"),
    preparation_token: str = Header(alias="X-Preparation-Token"),
    store: EntryPreparationStore = Depends(get_entry_preparation_store),
    context: ExecutionContext = Depends(get_execution_context),
    policy: AuthorizationPolicy = Depends(get_authorization_policy),
):
    cases, context = _entry_cases(store, context, policy)
    try:
        preparation, sources = cases.add_files(
            context,
            preparation_id,
            preparation_token,
            files=[(upload.filename, upload.file) for upload in files],
            role=role,
        )
        return {
            "schema_version": 1,
            "preparation_id": preparation.preparation_id,
            "version": preparation.version,
            "sources": [source.public_snapshot() for source in sources],
        }
    except (AuthorizationDenied, EntryPreparationCaseError) as exc:
        _raise_entry_application_error(exc)
    except ItemTableError as exc:
        raise HTTPException(status_code=422, detail={
            "code": "invalid_item_table", "message": str(exc),
            "field_errors": exc.field_errors, "retryable": False,
        }) from exc
    except PreparationUploadLimitError as exc:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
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
    context: ExecutionContext = Depends(get_execution_context),
    policy: AuthorizationPolicy = Depends(get_authorization_policy),
):
    cases, context = _entry_cases(store, context, policy)
    try:
        return cases.remove_source(
            context,
            preparation_id,
            preparation_token,
            source_id,
        )
    except (AuthorizationDenied, EntryPreparationCaseError) as exc:
        _raise_entry_application_error(exc)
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
    context: ExecutionContext = Depends(get_execution_context),
    policy: AuthorizationPolicy = Depends(get_authorization_policy),
):
    cases, context = _entry_cases(store, context, policy)
    try:
        preparation, source = cases.retry_source(
            context,
            preparation_id,
            preparation_token,
            source_id,
        )
        return {
            "schema_version": 1,
            "preparation_id": preparation.preparation_id,
            "version": preparation.version,
            "source": source.public_snapshot(),
        }
    except (AuthorizationDenied, EntryPreparationCaseError) as exc:
        _raise_entry_application_error(exc)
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
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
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
    context: ExecutionContext = Depends(get_execution_context),
    policy: AuthorizationPolicy = Depends(get_authorization_policy),
):
    cases, context = _entry_cases(store, context, policy)
    try:
        return cases.edit_proposal(
            context,
            preparation_id,
            preparation_token,
            expected_version=request.expected_version,
            proposal=request.proposal,
            search_terms_reviewed=request.termos_busca_revisados,
        )
    except (AuthorizationDenied, EntryPreparationCaseError) as exc:
        _raise_entry_application_error(exc)


@router.delete("/{preparation_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_entry_preparation(
    preparation_id: str,
    preparation_token: str = Header(alias="X-Preparation-Token"),
    store: EntryPreparationStore = Depends(get_entry_preparation_store),
    context: ExecutionContext = Depends(get_execution_context),
    policy: AuthorizationPolicy = Depends(get_authorization_policy),
):
    cases, context = _entry_cases(store, context, policy)
    try:
        preparation, was_running, active_task = cases.abandon(
            context,
            preparation_id,
            preparation_token,
        )
    except (AuthorizationDenied, EntryPreparationCaseError) as exc:
        _raise_entry_application_error(exc)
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
    context: ExecutionContext = Depends(get_execution_context),
    policy: AuthorizationPolicy = Depends(get_authorization_policy),
):
    cases, context = _entry_cases(store, context, policy)
    try:
        claim = cases.claim_turn(
            context,
            preparation_id,
            preparation_token,
            expected_version=request.expected_version,
            message=request.mensagem,
            proposal=request.proposal,
            search_terms_only=request.search_terms_only,
        )
    except (AuthorizationDenied, EntryPreparationCaseError) as exc:
        _raise_entry_application_error(exc)
    preparation = claim.preparation

    async def event_stream():
        if not cases.attach_turn_task(claim, asyncio.current_task()):
            cases.release_turn(claim)
            return
        latest_valid: dict | None = None
        last_publication_valid = False

        def publish_proposal(payload: dict) -> dict:
            nonlocal latest_valid, last_publication_valid
            try:
                validated = cases.validate_turn_proposal(claim, payload)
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
                    claim.agent_preparation,
                    publish_proposal,
                    message=request.mensagem,
                )
            else:
                conversation_id = await agent.run_resume(
                    claim.agent_preparation,
                    publish_proposal,
                    message=request.mensagem,
                )
            cases.record_turn_conversation(claim, conversation_id)
            if preparation.state == "discarded":
                return
            if claim.agent_preparation.table_required:
                if request.search_terms_only:
                    raise EntryPreparationAgentError(
                        "Não foi possível atualizar os termos de busca. "
                        "Tente novamente ou revise-os manualmente."
                    )
                cases.require_item_table(claim, conversation_id)
                yield _sse("table_required", {
                    "version": preparation.version,
                    "message": "Esta relação tem mais de 15 itens. Envie a tabela de itens em .xlsx ou .csv.",
                })
                yield _sse("terminal", {
                    "status": "completed", "version": preparation.version,
                    "preparation_id": preparation.preparation_id,
                })
                return
            if not last_publication_valid or latest_valid is None:
                raise EntryPreparationAgentError(
                    "O turno terminou sem uma proposta JSON válida."
                )
            cases.complete_turn(
                claim,
                conversation_id=conversation_id,
                proposal=latest_valid,
            )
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
            cases.fail_turn(claim)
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
            cases.fail_turn(claim)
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
            cases.release_turn(claim)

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
    context: ExecutionContext = Depends(get_execution_context),
    policy: AuthorizationPolicy = Depends(get_authorization_policy),
):
    cases, context = _entry_cases(store, context, policy)
    try:
        result = cases.confirm(
            db,
            context,
            preparation_id,
            preparation_token,
            idempotency_key=idempotency_key,
            expected_version=request.expected_version,
            search_scope=request.escopo_pesquisa,
            confirmation_service=service,
        )
    except (AuthorizationDenied, EntryPreparationCaseError) as exc:
        _raise_entry_application_error(exc)
    except EntryConfirmationError as exc:
        http_status = (
            status.HTTP_409_CONFLICT
            if exc.code in {
                "stale_version",
                "stale_proposal",
                "preparation_busy",
                "idempotency_conflict",
            }
            else status.HTTP_422_UNPROCESSABLE_ENTITY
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

    if getattr(result, "created", True):
        background_tasks.add_task(discovery_waker.wake, result.workspace_id)
        response.status_code = status.HTTP_201_CREATED
    else:
        response.status_code = status.HTTP_200_OK
    return {
        "workspace_id": result.workspace_id,
        "referential_revision": result.referential_revision,
        "modo_operacao": result.modo_operacao,
        "discovery_status": result.discovery_status,
    }
