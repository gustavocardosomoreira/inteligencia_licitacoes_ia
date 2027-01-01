"""Application cases for the volatile Entry Preparation lifecycle."""

from __future__ import annotations

from dataclasses import dataclass, replace
from copy import deepcopy
from datetime import datetime, timezone
import logging
from typing import Any, BinaryIO

from sqlalchemy.orm import Session

from app.entry_preparation import (
    EntryPreparation,
    EntryPreparationStore,
    PreparationAccessDenied,
    PreparationExpired,
    PreparationNotFound,
)
from app.entry_preparation.confirmation import (
    EntryConfirmationResult,
    EntryConfirmationService,
    SearchScope,
)
from app.entry_preparation.errors import EntryConfirmationError, EntryPreparationCaseError
from app.entry_preparation.proposal import (
    EntryProposalValidationError,
    ExceptionConfirmationKey,
    exception_confirmation_keys,
    search_basis,
    search_terms,
    validate_entry_proposal,
)
from app.workspace_core import AuthorizationPolicy, ExecutionContext


logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class EntryPreparationTurnClaim:
    preparation: EntryPreparation
    agent_preparation: EntryPreparation
    preserved_exception_confirmations: frozenset[ExceptionConfirmationKey]
    search_terms_only: bool = False


class EntryPreparationCases:
    """Own preparation mutation claims and proposal/version invariants."""

    def __init__(
        self,
        store: EntryPreparationStore,
        authorization_policy: AuthorizationPolicy,
    ) -> None:
        self._store = store
        self._policy = authorization_policy

    def _authorize(
        self,
        context: ExecutionContext,
        *,
        action: str,
        preparation_id: str | None = None,
    ) -> None:
        self._policy.authorize(
            context,
            action=action,
            resource_kind="entry_preparation",
            resource_id=preparation_id,
        )

    def _cleanup_confirmed_preparation(self, preparation_id: str) -> None:
        try:
            self._store.discard(preparation_id)
        except Exception:
            logger.warning(
                "Failed to clean confirmed entry preparation temporary state",
                exc_info=True,
            )

    def get(
        self,
        context: ExecutionContext,
        preparation_id: str,
        token: str,
        *,
        action: str = "entry_preparation.read",
    ) -> EntryPreparation:
        self._authorize(context, action=action, preparation_id=preparation_id)
        try:
            return self._store.get(preparation_id, token)
        except PreparationNotFound as exc:
            raise EntryPreparationCaseError(
                "preparation_not_found",
                "Preparação não encontrada.",
            ) from exc
        except PreparationAccessDenied as exc:
            raise EntryPreparationCaseError(
                "preparation_access_denied",
                "Token da preparação inválido.",
            ) from exc
        except PreparationExpired as exc:
            raise EntryPreparationCaseError(
                "preparation_expired",
                "A preparação expirou; reenvie a entrada para continuar.",
            ) from exc

    def create(
        self,
        context: ExecutionContext,
        *,
        mode: str,
        text: str,
    ) -> tuple[EntryPreparation, str]:
        self._authorize(context, action="entry_preparation.create")
        return self._store.create(mode=mode, text=text)

    def snapshot(
        self,
        context: ExecutionContext,
        preparation_id: str,
        token: str,
    ) -> dict[str, Any]:
        return self.get(context, preparation_id, token).public_snapshot()

    def update(
        self,
        context: ExecutionContext,
        preparation_id: str,
        token: str,
        *,
        expected_version: int,
        mode: str | None,
        text: str | None,
    ) -> dict[str, Any]:
        preparation = self.get(
            context,
            preparation_id,
            token,
            action="entry_preparation.update",
        )
        with preparation.mutation_lock:
            preparation = self._store.get(preparation_id, token)
            self._require_editable(preparation, expected_version=expected_version)
            self._store.update(preparation, mode=mode, text=text)
            return preparation.public_snapshot()

    def add_files(
        self,
        context: ExecutionContext,
        preparation_id: str,
        token: str,
        *,
        files: list[tuple[str | None, BinaryIO]],
        role: str = "document",
    ) -> dict[str, Any]:
        preparation = self.get(
            context,
            preparation_id,
            token,
            action="entry_preparation.source.add",
        )
        with preparation.mutation_lock:
            preparation = self._store.get(preparation_id, token)
            self._require_editable(preparation)
            sources = self._store.add_files(preparation, files=files, role=role)
            result: dict[str, Any] = {
                "schema_version": 1,
                "preparation_id": preparation.preparation_id,
                "version": preparation.version,
                "sources": [source.public_snapshot() for source in sources],
            }
            if role == "items":
                result["proposal"] = preparation.public_proposal()
                if result["proposal"] is None:
                    result["table_items"] = preparation.table_items
            return deepcopy(result)

    def remove_source(
        self,
        context: ExecutionContext,
        preparation_id: str,
        token: str,
        source_id: str,
    ) -> dict[str, Any]:
        preparation = self.get(
            context,
            preparation_id,
            token,
            action="entry_preparation.source.remove",
        )
        with preparation.mutation_lock:
            preparation = self._store.get(preparation_id, token)
            self._require_editable(preparation)
            self._store.remove_source(preparation, source_id)
            return preparation.public_snapshot()

    def retry_source(
        self,
        context: ExecutionContext,
        preparation_id: str,
        token: str,
        source_id: str,
    ) -> tuple[EntryPreparation, Any]:
        preparation = self.get(
            context,
            preparation_id,
            token,
            action="entry_preparation.source.retry",
        )
        with preparation.mutation_lock:
            preparation = self._store.get(preparation_id, token)
            self._require_editable(preparation)
            source = self._store.retry_source(preparation, source_id)
            return preparation, source

    def abandon(
        self,
        context: ExecutionContext,
        preparation_id: str,
        token: str,
    ) -> tuple[EntryPreparation, bool, Any | None]:
        preparation = self.get(
            context,
            preparation_id,
            token,
            action="entry_preparation.discard",
        )
        if not preparation.mutation_lock.acquire(blocking=False):
            raise EntryPreparationCaseError(
                "preparation_busy",
                "Preparação em edição.",
                retryable=True,
            )
        try:
            preparation = self._store.get(preparation_id, token)
            if preparation.state == "confirming":
                raise EntryPreparationCaseError(
                    "preparation_busy",
                    "Confirmação em execução.",
                    retryable=True,
                )
            active_task = preparation.active_task
            was_running = self._store.abandon(preparation)
            return preparation, was_running, active_task
        finally:
            preparation.mutation_lock.release()

    @staticmethod
    def _require_editable(
        preparation: EntryPreparation,
        *,
        expected_version: int | None = None,
    ) -> None:
        if preparation.state in {"running", "confirming"}:
            raise EntryPreparationCaseError(
                "preparation_busy",
                "Já existe uma operação em execução nesta preparação.",
                retryable=True,
            )
        if expected_version is not None and expected_version != preparation.version:
            raise EntryPreparationCaseError(
                "stale_version",
                "A preparação mudou; recarregue o snapshot atual.",
                retryable=True,
            )

    def edit_proposal(
        self,
        context: ExecutionContext,
        preparation_id: str,
        token: str,
        *,
        expected_version: int,
        proposal: dict[str, Any],
        search_terms_reviewed: bool,
    ) -> dict[str, Any]:
        preparation = self.get(
            context,
            preparation_id,
            token,
            action="entry_preparation.proposal.update",
        )
        with preparation.mutation_lock:
            preparation = self._store.get(preparation_id, token)
            self._require_editable(preparation, expected_version=expected_version)
            if preparation.table_required:
                raise EntryPreparationCaseError(
                    "table_required", "Envie a tabela de itens antes de salvar a proposta."
                )
            previous = preparation.review_context
            if preparation.proposal is None and previous is not None:
                raise EntryPreparationCaseError(
                    "stale_proposal", "Reinterprete a entrada antes de salvar a proposta."
                )
            try:
                validated = validate_entry_proposal(
                    preparation,
                    proposal,
                    allow_exception_confirmation=True,
                )
            except EntryProposalValidationError as exc:
                raise EntryPreparationCaseError(
                    "invalid_proposal",
                    str(exc),
                    field_errors=exc.field_errors,
                ) from exc

            if previous is not None:
                object_changed = search_basis(previous) != search_basis(validated)
                previous_terms = search_terms(previous)
                proposed_terms = search_terms(validated)
                if (
                    object_changed
                    and previous_terms == proposed_terms
                    and not search_terms_reviewed
                ):
                    raise EntryPreparationCaseError(
                        "stale_search_terms",
                        "A alteração material do objeto ou dos itens exige revisão explícita dos termos de busca.",
                        field_errors=[
                            {
                                "field": "termos_busca",
                                "message": (
                                    "revise explicitamente os termos após alterar materialmente o objeto"
                                ),
                            }
                        ],
                    )

            preparation.set_review_context(validated, visible=True)
            if search_terms_reviewed or (previous is not None and search_terms(previous) != search_terms(validated)):
                preparation.terms_need_review = False
            if preparation.item_table is not None:
                preparation.item_table.reviewed_items = deepcopy(validated["itens"])
            preparation.proposal_confirmable = True
            preparation.version += 1
            preparation.updated_at = datetime.now(timezone.utc)
            return preparation.public_snapshot()

    def claim_turn(
        self,
        context: ExecutionContext,
        preparation_id: str,
        token: str,
        *,
        expected_version: int,
        message: str,
        proposal: dict[str, Any] | None = None,
        search_terms_only: bool = False,
    ) -> EntryPreparationTurnClaim:
        preparation = self.get(
            context,
            preparation_id,
            token,
            action="entry_preparation.turn",
        )
        if not preparation.mutation_lock.acquire(blocking=False):
            raise EntryPreparationCaseError(
                "preparation_busy",
                "Preparação em edição.",
                retryable=True,
            )
        try:
            preparation = self._store.get(preparation_id, token)
            self._require_editable(preparation, expected_version=expected_version)
            if search_terms_only and preparation.table_required:
                raise EntryPreparationCaseError(
                    "table_required", "Envie a tabela de itens antes de atualizar os termos."
                )
            if search_terms_only and preparation.proposal is None:
                raise EntryPreparationCaseError(
                    "missing_proposal", "Interprete a entrada antes de atualizar os termos de busca."
                )
            edited_proposal = None
            if proposal is not None:
                try:
                    edited_proposal = validate_entry_proposal(
                        preparation, proposal, allow_exception_confirmation=True,
                        allow_empty_price_items=not search_terms_only,
                    )
                except EntryProposalValidationError as exc:
                    raise EntryPreparationCaseError(
                        "invalid_proposal", str(exc), field_errors=exc.field_errors,
                    ) from exc
            preparation.state = "running"
            preparation.updated_at = datetime.now(timezone.utc)
            if preparation.proposal is not None and (edited_proposal is not None or str(message or "").strip()):
                preparation.proposal_confirmable = False
            # A turn may consume human edits with stale search terms. Keep that
            # input separate from the current proposal until publication succeeds.
            # The agent's table request is a turn-local outcome; a failed turn
            # cannot erase the last committed requirement on the preparation.
            agent_preparation = replace(
                preparation,
                proposal=edited_proposal if edited_proposal is not None else preparation.review_context,
                _retained_proposal=None,
                table_required=False,
            )
            return EntryPreparationTurnClaim(
                preparation=preparation,
                agent_preparation=agent_preparation,
                preserved_exception_confirmations=exception_confirmation_keys(
                    {"itens": agent_preparation.table_items}
                    if agent_preparation.item_table is not None else agent_preparation.proposal
                ),
                search_terms_only=search_terms_only,
            )
        finally:
            preparation.mutation_lock.release()

    @staticmethod
    def attach_turn_task(claim: EntryPreparationTurnClaim, task: Any) -> bool:
        preparation = claim.preparation
        with preparation.mutation_lock:
            preparation.active_task = task
            if preparation.state == "discarded":
                preparation.active_task = None
                return False
            return True

    @staticmethod
    def validate_turn_proposal(
        claim: EntryPreparationTurnClaim,
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        if not isinstance(payload, dict):
            return validate_entry_proposal(claim.preparation, payload)
        if claim.search_terms_only:
            # The current human-reviewed proposal owns every field except terms.
            updated = deepcopy(claim.agent_preparation.proposal)
            updated["termos_busca"] = payload.get("termos_busca")
            return validate_entry_proposal(
                claim.agent_preparation,
                updated,
                preserved_exception_confirmations=claim.preserved_exception_confirmations,
            )
        table = claim.agent_preparation.item_table
        if table is not None:
            # The model publishes metadata only. The application owns the rows.
            payload = dict(payload)
            payload["itens"] = deepcopy(claim.agent_preparation.table_items)
            if isinstance(payload.get("fontes", []), list):
                payload["fontes"] = [*payload.get("fontes", []), table.source_id]
                # Keep malformed source entries for the schema validator to report.
                if all(isinstance(source_id, str) for source_id in payload["fontes"]):
                    payload["fontes"] = list(dict.fromkeys(payload["fontes"]))
        elif isinstance(payload.get("itens"), list) and len(payload["itens"]) > 15:
            current = claim.agent_preparation.proposal or {}
            current_keys = {item["item_key"] for item in current.get("itens", [])}
            if any(
                not isinstance(item, dict)
                or not isinstance(item.get("item_key"), str)
                or item["item_key"] not in current_keys
                for item in payload["itens"]
            ):
                raise EntryProposalValidationError(
                    "Relações com mais de 15 itens não devem ser transcritas pelo agente.",
                    field_errors=[{"field": "itens", "message": (
                        "solicite a tabela de itens" if claim.preparation.mode == "pesquisa_precos"
                        else "publique sem itens e informe a limitação em lacunas"
                    )}],
                )
        return validate_entry_proposal(
            claim.agent_preparation,
            payload,
            preserved_exception_confirmations=claim.preserved_exception_confirmations,
        )

    def complete_turn(
        self,
        claim: EntryPreparationTurnClaim,
        *,
        conversation_id: str,
        proposal: dict[str, Any],
    ) -> dict[str, Any]:
        preparation = claim.preparation
        validated = self.validate_turn_proposal(claim, proposal)
        with preparation.mutation_lock:
            if preparation.state == "discarded":
                return preparation.public_snapshot()
            previous = preparation.proposal
            if claim.search_terms_only:
                preparation.terms_need_review = False
            elif previous is not None:
                same_terms = search_terms(previous) == search_terms(validated)
                preparation.terms_need_review = same_terms and (
                    preparation.terms_need_review or search_basis(previous) != search_basis(validated)
                )
            else:
                # Text replacement can discard the server proposal. A carried
                # local draft is context, not evidence of a reviewed term basis.
                carried = claim.agent_preparation.proposal
                preparation.terms_need_review = (
                    carried is not None and search_terms(carried) == search_terms(validated)
                )
            preparation.sdk_conversation_id = conversation_id
            preparation.set_review_context(validated, visible=True)
            if preparation.item_table is not None:
                preparation.item_table.reviewed_items = deepcopy(validated["itens"])
            preparation.table_required = False
            preparation.proposal_confirmable = True
            preparation.version += 1
            preparation.state = "ready"
            preparation.updated_at = datetime.now(timezone.utc)
            return preparation.public_snapshot()

    @staticmethod
    def require_item_table(claim: EntryPreparationTurnClaim, conversation_id: str) -> None:
        preparation = claim.preparation
        with preparation.mutation_lock:
            if preparation.state == "discarded":
                return
            preparation.sdk_conversation_id = conversation_id
            preparation.table_required = True
            # Retain reviewed context, not a new model publication. The next
            # table import replaces its rows; the stale draft cannot be confirmed.
            preparation.set_review_context(
                deepcopy(claim.agent_preparation.proposal), visible=preparation.proposal is not None,
            )
            preparation.proposal_confirmable = False
            preparation.terms_need_review = preparation.proposal is not None
            preparation.version += 1
            preparation.state = "ready"
            preparation.updated_at = datetime.now(timezone.utc)

    @staticmethod
    def record_turn_conversation(
        claim: EntryPreparationTurnClaim,
        conversation_id: str,
    ) -> None:
        """Persist the resumable agent conversation even if its proposal is invalid."""
        preparation = claim.preparation
        with preparation.mutation_lock:
            if preparation.state != "discarded":
                preparation.sdk_conversation_id = conversation_id
                preparation.updated_at = datetime.now(timezone.utc)

    @staticmethod
    def fail_turn(claim: EntryPreparationTurnClaim) -> None:
        preparation = claim.preparation
        with preparation.mutation_lock:
            if preparation.state != "discarded":
                preparation.state = "ready"
                preparation.updated_at = datetime.now(timezone.utc)

    def release_turn(self, claim: EntryPreparationTurnClaim) -> None:
        preparation = claim.preparation
        with preparation.mutation_lock:
            preparation.active_task = None
            if preparation.state == "discarded":
                self._store.cleanup(preparation)
            elif preparation.state == "running":
                preparation.state = "ready"
                preparation.updated_at = datetime.now(timezone.utc)

    def confirm(
        self,
        db: Session,
        context: ExecutionContext,
        preparation_id: str,
        token: str,
        *,
        idempotency_key: str,
        expected_version: int,
        search_scope: SearchScope,
        confirmation_service: EntryConfirmationService,
    ) -> EntryConfirmationResult:
        self._authorize(
            context,
            action="entry_preparation.confirm",
            preparation_id=preparation_id,
        )
        command = {
            "expected_version": expected_version,
            "escopo_pesquisa": search_scope,
        }
        replay = confirmation_service.replay(
            db,
            preparation_id=preparation_id,
            token=token,
            idempotency_key=idempotency_key,
            command=command,
        )
        if replay is not None:
            self._cleanup_confirmed_preparation(preparation_id)
            return replay

        preparation = self.get(
            context,
            preparation_id,
            token,
            action="entry_preparation.confirm",
        )
        confirmation_claimed = False
        try:
            with preparation.mutation_lock:
                preparation = self._store.get(preparation_id, token)
                self._require_editable(
                    preparation,
                    expected_version=expected_version,
                )
                if preparation.table_required:
                    raise EntryConfirmationError(
                        "table_required", "Envie a tabela de itens antes de confirmar a proposta.",
                    )
                if preparation.proposal is not None and not preparation.proposal_confirmable:
                    raise EntryConfirmationError(
                        "stale_proposal",
                        "Conclua uma nova interpretação ou edite a proposta antes de confirmar.",
                        retryable=True,
                    )
                preparation.state = "confirming"
                preparation.updated_at = datetime.now(timezone.utc)
                confirmation_claimed = True

            result = confirmation_service.confirm(
                db,
                preparation,
                token=token,
                idempotency_key=idempotency_key,
                expected_version=expected_version,
                search_scope=search_scope,
            )
        except Exception:
            if confirmation_claimed:
                with preparation.mutation_lock:
                    if preparation.state == "confirming":
                        preparation.state = "ready"
                        preparation.updated_at = datetime.now(timezone.utc)
            raise

        with preparation.mutation_lock:
            self._cleanup_confirmed_preparation(preparation_id)
        return result


__all__ = [
    "EntryPreparationCaseError",
    "EntryPreparationCases",
    "EntryPreparationTurnClaim",
]
