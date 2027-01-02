from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import json
import logging
import threading
import time
from typing import Any, Callable, Protocol
import uuid

from sqlalchemy.orm import Session

from app.db.connectivity import transient_database_error
from app.db.workspace_models import EntryConfirmationReceipt, Workspace
from app.db.session import SessionLocal
from app.procurement.discovery import ProcurementDiscovery
from app.procurement.acquisition import ProcurementAcquisition, get_procurement_acquisition
from app.services.candidate_decision_service import CandidateDecisionService
from app.services.ingestion import IngestionService
from app.workspace_core import (
    AuthorizationPolicy,
    ExecutionContext,
    PermitAllAuthorizationPolicy,
)
from app.workspace_core.service import WorkspaceCoreService


logger = logging.getLogger(__name__)
DISCOVERY_PAGE_SIZE = 50
DISCOVERY_LEASE_SECONDS = 5 * 60


class InitialDiscoveryDatabaseUnavailable(RuntimeError):
    """Transient DB failure after this worker acquired a durable discovery lease."""

    def __init__(self, workspace_id: str, lease_token: str, *, made_progress: bool = False):
        super().__init__(f"Initial discovery database unavailable for {workspace_id}")
        self.workspace_id = workspace_id
        self.lease_token = lease_token
        self.made_progress = made_progress


@dataclass(frozen=True)
class InitialDiscoveryPage:
    records: list[dict[str, Any]]
    raw_count: int
    filtered_count: int | None = None
    item_positions: list[int] | None = None


class InitialDiscoveryGateway(Protocol):
    def fetch_page(
        self,
        *,
        source: str,
        term: str,
        page: int,
        page_size: int,
        only_current: bool,
    ) -> InitialDiscoveryPage:
        ...


class ProcurementInitialDiscoveryGateway:
    def __init__(
        self,
        discovery: ProcurementDiscovery,
        acquisition: ProcurementAcquisition | None = None,
    ) -> None:
        self._discovery = discovery
        self._acquisition = acquisition or get_procurement_acquisition()

    def fetch_page(
        self,
        *,
        source: str,
        term: str,
        page: int,
        page_size: int,
        only_current: bool,
    ) -> InitialDiscoveryPage:
        if source == "editais":
            with self._acquisition.background_operation():
                records, raw_count = self._discovery.search_contracts_page(
                    term=term,
                    page=page,
                    page_size=page_size,
                )
            filtered_count = raw_count
        elif source == "atas":
            with self._acquisition.background_operation():
                records, raw_count, filtered_count = self._discovery.search_atas_page(
                    term=term,
                    only_current=only_current,
                    page=page,
                    page_size=page_size,
                )
        else:
            raise ValueError(f"fonte de descoberta desconhecida: {source}")
        return InitialDiscoveryPage(
            records=records,
            raw_count=raw_count,
            filtered_count=filtered_count,
            item_positions=[
                record["discovery_occurrences"][0]["source_rank"]
                - (page - 1) * page_size
                for record in records
            ],
        )


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _aware(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


class InitialDiscoveryService:
    def __init__(
        self,
        workspace_core: WorkspaceCoreService,
        gateway: InitialDiscoveryGateway,
        *,
        hydration_notifier: Callable[[str], None] | None = None,
        clock: Callable[[], datetime] = _utcnow,
    ) -> None:
        self._workspace_core = workspace_core
        self._gateway = gateway
        self._hydration_notifier = hydration_notifier or (lambda _workspace_id: None)
        self._clock = clock

    @staticmethod
    def _receipt(db: Session, workspace_id: str) -> EntryConfirmationReceipt:
        receipt = (
            db.query(EntryConfirmationReceipt)
            .filter_by(workspace_id=workspace_id)
            .first()
        )
        if receipt is None:
            raise ValueError("Descoberta inicial não encontrada para este Workspace.")
        return receipt

    def snapshot(self, db: Session, workspace_id: str) -> dict[str, Any]:
        receipt = self._receipt(db, workspace_id)
        return {
            "workspace_id": workspace_id,
            "status": receipt.discovery_status,
            "source": receipt.discovery_source,
            "term_index": int(receipt.discovery_term_index or 0),
            "page": int(receipt.discovery_page or 1),
            "consumed": {
                "editais": int(receipt.discovery_consumed_editais or 0),
                "atas": int(receipt.discovery_consumed_atas or 0),
            },
            "error": receipt.discovery_error,
        }

    @staticmethod
    def _enabled_sources(plan: dict[str, Any]) -> list[str]:
        tipo_busca = str(plan.get("tipo_busca") or "")
        if tipo_busca == "atas":
            return ["atas"]
        if tipo_busca == "editais":
            return ["editais"]
        if tipo_busca == "ambos":
            return ["editais", "atas"]
        raise ValueError("Plano de descoberta possui tipo_busca inválido.")

    def _claim(self, db: Session, workspace_id: str) -> str | None:
        workspace = db.query(Workspace).filter_by(id=workspace_id).with_for_update().first()
        if workspace is None or workspace.deleted_at is not None:
            db.rollback()
            return None
        receipt = (
            db.query(EntryConfirmationReceipt)
            .filter_by(workspace_id=workspace_id)
            .with_for_update()
            .one()
        )
        if receipt.discovery_status in {"complete", "failed"}:
            db.rollback()
            return None
        now = self._clock()
        lease_expiry = _aware(receipt.discovery_lease_expires_at)
        if (
            receipt.discovery_status == "running"
            and lease_expiry is not None
            and lease_expiry > now
        ):
            db.rollback()
            return None
        token = uuid.uuid4().hex
        receipt.discovery_status = "running"
        receipt.discovery_lease_token = token
        receipt.discovery_lease_expires_at = now + timedelta(
            seconds=DISCOVERY_LEASE_SECONDS
        )
        receipt.discovery_error = None
        db.commit()
        return token

    def _resume_claim(self, db: Session, workspace_id: str, lease_token: str) -> bool:
        """Fence and renew a lease already owned by this admitted worker."""
        workspace = db.query(Workspace).filter_by(id=workspace_id).with_for_update().first()
        if workspace is None or workspace.deleted_at is not None:
            db.rollback()
            return False
        receipt = (
            db.query(EntryConfirmationReceipt)
            .filter_by(workspace_id=workspace_id)
            .with_for_update()
            .one()
        )
        if (
            receipt.discovery_status in {"complete", "failed"}
            or receipt.discovery_lease_token != lease_token
        ):
            db.rollback()
            return False
        receipt.discovery_status = "running"
        receipt.discovery_lease_expires_at = self._clock() + timedelta(
            seconds=DISCOVERY_LEASE_SECONDS
        )
        db.commit()
        return True

    @staticmethod
    def _consumed(receipt: EntryConfirmationReceipt, source: str) -> int:
        if source == "editais":
            return int(receipt.discovery_consumed_editais or 0)
        return int(receipt.discovery_consumed_atas or 0)

    @staticmethod
    def _set_consumed(
        receipt: EntryConfirmationReceipt,
        source: str,
        value: int,
    ) -> None:
        if source == "editais":
            receipt.discovery_consumed_editais = value
        else:
            receipt.discovery_consumed_atas = value

    def _advance_source(
        self,
        receipt: EntryConfirmationReceipt,
        sources: list[str],
        current: str,
    ) -> bool:
        index = sources.index(current)
        if index + 1 >= len(sources):
            return False
        receipt.discovery_source = sources[index + 1]
        receipt.discovery_term_index = 0
        receipt.discovery_page = 1
        return True

    def retry(self, db: Session, workspace_id: str) -> EntryConfirmationReceipt:
        workspace = db.query(Workspace).filter_by(id=workspace_id).with_for_update().first()
        if workspace is None or workspace.deleted_at is not None:
            db.rollback()
            raise ValueError("Workspace não encontrado.")
        receipt = (
            db.query(EntryConfirmationReceipt)
            .filter_by(workspace_id=workspace_id)
            .with_for_update()
            .first()
        )
        if receipt is None:
            db.rollback()
            raise ValueError("Descoberta inicial não encontrada para este Workspace.")
        if receipt.discovery_status == "complete":
            db.rollback()
            return receipt
        now = self._clock()
        lease_expiry = _aware(receipt.discovery_lease_expires_at)
        if (
            receipt.discovery_status == "running"
            and lease_expiry is not None
            and lease_expiry > now
        ):
            db.rollback()
            return receipt
        receipt.discovery_status = "pending"
        receipt.discovery_error = None
        receipt.discovery_lease_token = None
        receipt.discovery_lease_expires_at = None
        self._workspace_core.set_workspace_status(
            db,
            workspace_id,
            "fetching",
            commit=False,
        )
        db.commit()
        return receipt

    def drain_workspace(
        self,
        db: Session,
        workspace_id: str,
        *,
        lease_token: str | None = None,
    ) -> None:
        if lease_token is None:
            lease_token = self._claim(db, workspace_id)
            if lease_token is None:
                return
        elif not self._resume_claim(db, workspace_id, lease_token):
            return

        made_progress = False
        try:
            while True:
                receipt = self._receipt(db, workspace_id)
                if receipt.discovery_lease_token != lease_token:
                    db.rollback()
                    return
                plan = json.loads(receipt.discovery_plan_json)
                terms = [str(term).strip() for term in plan.get("termos_busca", []) if str(term).strip()]
                if not terms:
                    raise ValueError("Plano de descoberta sem termos de busca.")
                sources = self._enabled_sources(plan)
                source = receipt.discovery_source or sources[0]
                if source not in sources:
                    raise ValueError("Cursor da descoberta aponta para fonte inválida.")
                receipt.discovery_source = source
                budget = int(plan.get("max_hits_por_fonte") or 200)
                consumed = self._consumed(receipt, source)
                if consumed >= budget or receipt.discovery_term_index >= len(terms):
                    if self._advance_source(receipt, sources, source):
                        db.commit()
                        made_progress = True
                        continue
                    receipt.discovery_status = "complete"
                    receipt.discovery_error = None
                    receipt.discovery_lease_token = None
                    receipt.discovery_lease_expires_at = None
                    self._workspace_core.set_workspace_status(
                        db,
                        workspace_id,
                        "ready",
                        commit=False,
                    )
                    db.commit()
                    return

                term = terms[receipt.discovery_term_index]
                page = max(1, int(receipt.discovery_page or 1))
                remaining_budget = budget - consumed
                page_size = min(DISCOVERY_PAGE_SIZE, budget)
                only_current = bool(plan.get("somente_vigentes", False))
                db.rollback()

                page_result = self._gateway.fetch_page(
                    source=source,
                    term=term,
                    page=page,
                    page_size=page_size,
                    only_current=only_current,
                )
                batch = page_result.records
                raw_count = page_result.raw_count
                filtered_count = (
                    raw_count
                    if getattr(page_result, "filtered_count", None) is None
                    else page_result.filtered_count
                )
                if (
                    raw_count < 0
                    or raw_count > page_size
                    or filtered_count < 0
                    or filtered_count > raw_count
                    or len(batch) > filtered_count
                ):
                    raise ValueError("Gateway retornou cardinalidade inválida para a página solicitada.")
                if filtered_count > 0 and not batch:
                    raise ValueError(
                        "Gateway recebeu registros PNCP, mas nenhum pôde ser interpretado."
                    )
                positions = getattr(page_result, "item_positions", None)
                if positions is None:
                    positions = list(range(1, len(batch) + 1))
                if (
                    len(positions) != len(batch)
                    or any(not 1 <= position <= raw_count for position in positions)
                    or positions != sorted(set(positions))
                ):
                    raise ValueError("Gateway retornou posições brutas inválidas.")
                admitted_batch = [
                    record for record, position in zip(batch, positions)
                    if position <= remaining_budget
                ]
                admitted_raw_count = min(raw_count, remaining_budget)

                receipt = self._receipt(db, workspace_id)
                if receipt.discovery_lease_token != lease_token:
                    db.rollback()
                    return
                if raw_count:
                    if admitted_batch:
                        self._workspace_core.persist_discovered_candidates(
                            db,
                            workspace_id,
                            admitted_batch,
                            descricao_necessidade=term,
                            commit=False,
                            mark_ready=False,
                        )
                    self._set_consumed(
                        receipt,
                        source,
                        consumed + admitted_raw_count,
                    )
                    receipt.discovery_source = source
                    receipt.discovery_page = page + 1
                    receipt.discovery_lease_expires_at = self._clock() + timedelta(
                        seconds=DISCOVERY_LEASE_SECONDS
                    )
                    self._workspace_core.set_workspace_status(
                        db,
                        workspace_id,
                        "fetching",
                        commit=False,
                    )
                    db.commit()
                    made_progress = True
                    if admitted_batch:
                        self._hydration_notifier(workspace_id)
                    continue

                receipt.discovery_term_index += 1
                receipt.discovery_page = 1
                receipt.discovery_lease_expires_at = self._clock() + timedelta(
                    seconds=DISCOVERY_LEASE_SECONDS
                )
                db.commit()
                made_progress = True
        except Exception as exc:
            if transient_database_error(exc):
                try:
                    db.rollback()
                except Exception:
                    logger.debug(
                        "Initial discovery rollback also failed during DB outage",
                        exc_info=True,
                    )
                raise InitialDiscoveryDatabaseUnavailable(
                    workspace_id,
                    lease_token,
                    made_progress=made_progress,
                ) from exc
            logger.exception("Initial PNCP discovery failed for workspace %s", workspace_id)
            db.rollback()
            (
                db.query(EntryConfirmationReceipt)
                .filter(
                    EntryConfirmationReceipt.workspace_id == workspace_id,
                    EntryConfirmationReceipt.discovery_lease_token == lease_token,
                )
                .update(
                    {
                        EntryConfirmationReceipt.discovery_status: "failed",
                        EntryConfirmationReceipt.discovery_error: (
                            "Não foi possível concluir a descoberta inicial no PNCP."
                        ),
                        EntryConfirmationReceipt.discovery_lease_token: None,
                        EntryConfirmationReceipt.discovery_lease_expires_at: None,
                    },
                    synchronize_session=False,
                )
            )
            # The lease-token predicate is the stale-worker guard. If an explicit
            # retry already cleared/replaced the lease, this commits no failure
            # mutation and preserves the newer retry state.
            db.commit()


def notify_existing_hydration(workspace_id: str) -> None:
    """Signal committed candidates without changing the user's active priority."""
    try:
        from app.hydration_gateway import wake_after_candidate_commit

        wake_after_candidate_commit(workspace_id)
    except Exception:
        logger.exception("Failed to notify candidate hydration for workspace %s", workspace_id)


def build_initial_discovery_service() -> InitialDiscoveryService:
    from app.hydration_gateway import record_candidate_commit_wake

    decisions = CandidateDecisionService()
    core = WorkspaceCoreService(
        decision_service=decisions,
        candidate_commit_recorder=record_candidate_commit_wake,
    )
    gateway = ProcurementInitialDiscoveryGateway(
        ProcurementDiscovery(IngestionService())
    )
    return InitialDiscoveryService(
        core,
        gateway,
        hydration_notifier=notify_existing_hydration,
    )


class InitialDiscoveryWaker:
    """Short-lived wake/drain coordinator; reconstructible state stays in the DB."""

    def __init__(
        self,
        *,
        session_factory=SessionLocal,
        service_factory: Callable[[], InitialDiscoveryService] = build_initial_discovery_service,
        authorization_policy: AuthorizationPolicy | None = None,
    ) -> None:
        self._session_factory = session_factory
        self._service_factory = service_factory
        self._authorization_policy = (
            authorization_policy or PermitAllAuthorizationPolicy()
        )
        self._lock = threading.Lock()
        self._active: set[str] = set()
        self._pending: set[str] = set()
        self._recovery_seconds = 30.0
        self._recovery_delay = 0.5

    def wake(self, workspace_id: str) -> bool:
        context = ExecutionContext.system(
            workspace_id,
            subject="initial_discovery",
        )
        self._authorization_policy.authorize(
            context,
            action="workspace.initial_discovery.run",
            workspace_id=workspace_id,
        )
        with self._lock:
            if workspace_id in self._active:
                self._pending.add(workspace_id)
                return False
            self._active.add(workspace_id)
        try:
            worker = threading.Thread(
                target=self._drain,
                args=(workspace_id,),
                daemon=True,
                name=f"initial-discovery-{workspace_id[:8]}",
            )
            worker.start()
            return True
        except Exception:
            with self._lock:
                self._active.discard(workspace_id)
                self._pending.discard(workspace_id)
            raise

    def _drain(self, workspace_id: str) -> None:
        recovery_deadline: float | None = None
        resume_lease_token: str | None = None
        while True:
            db = None
            retry_infrastructure = False
            try:
                db = self._session_factory()
                service = self._service_factory()
                if resume_lease_token is None:
                    service.drain_workspace(db, workspace_id)
                else:
                    service.drain_workspace(
                        db,
                        workspace_id,
                        lease_token=resume_lease_token,
                    )
            except InitialDiscoveryDatabaseUnavailable as exc:
                resume_lease_token = exc.lease_token
                now = time.monotonic()
                if recovery_deadline is None or exc.made_progress:
                    recovery_deadline = now + self._recovery_seconds
                if now < recovery_deadline:
                    retry_infrastructure = True
                    logger.warning(
                        "Initial discovery database temporarily unavailable for workspace %s; "
                        "resuming owned lease",
                        workspace_id,
                    )
                else:
                    logger.exception(
                        "Initial discovery database recovery budget exhausted for workspace %s",
                        workspace_id,
                    )
            except Exception as exc:
                now = time.monotonic()
                if transient_database_error(exc) and recovery_deadline is None:
                    recovery_deadline = now + self._recovery_seconds
                if (
                    transient_database_error(exc)
                    and now < recovery_deadline
                ):
                    retry_infrastructure = True
                    logger.warning(
                        "Initial discovery database temporarily unavailable for workspace %s; "
                        "retrying admitted work",
                        workspace_id,
                    )
                else:
                    logger.exception(
                        "Initial discovery worker crashed for workspace %s", workspace_id
                    )
            finally:
                if db is not None:
                    try:
                        db.close()
                    except Exception:
                        logger.exception("Initial discovery session cleanup failed")
            if retry_infrastructure:
                time.sleep(self._recovery_delay)
                continue
            recovery_deadline = None
            # Consume a wake or release ownership atomically. A retry arriving
            # during drain/close must get a fresh session and claim attempt.
            with self._lock:
                if workspace_id in self._pending:
                    self._pending.remove(workspace_id)
                    continue
                self._active.discard(workspace_id)
                return

    def wake_pending(self) -> int:
        context = ExecutionContext.system(subject="initial_discovery")
        self._authorization_policy.authorize(
            context,
            action="workspace.initial_discovery.wake_pending",
        )
        db = self._session_factory()
        try:
            workspace_ids = [
                workspace_id
                for (workspace_id,) in (
                    db.query(EntryConfirmationReceipt.workspace_id)
                    .join(Workspace, Workspace.id == EntryConfirmationReceipt.workspace_id)
                    .filter(Workspace.deleted_at.is_(None))
                    .filter(
                        EntryConfirmationReceipt.discovery_status.in_(
                            ["pending", "running"]
                        )
                    )
                    .all()
                )
            ]
            db.rollback()
        finally:
            db.close()
        return sum(1 for workspace_id in workspace_ids if self.wake(workspace_id))


initial_discovery_waker = InitialDiscoveryWaker()
