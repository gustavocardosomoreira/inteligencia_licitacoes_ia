import pytest
from datetime import datetime, timedelta, timezone

from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.models import Base
from app.db.workspace_models import EntryConfirmationReceipt, Workspace
from app.entry_preparation.initial_discovery import (
    DISCOVERY_LEASE_SECONDS,
    InitialDiscoveryService,
    InitialDiscoveryWaker,
)
from app.services.candidate_decision_service import CandidateDecisionService
from app.workspace_core import AuthorizationDenied, ExecutionOrigin
from app.workspace_core.service import WorkspaceCoreService


class _DenyPolicy:
    def __init__(self):
        self.calls = []

    def authorize(self, context, **kwargs):
        self.calls.append((context, kwargs))
        raise AuthorizationDenied("denied for regression")


def test_background_wake_denial_happens_before_scoped_session_or_work():
    opened_sessions = []
    drained = []
    policy = _DenyPolicy()

    def session_factory():
        opened_sessions.append(True)
        raise AssertionError("denied background work must not open a session")

    class Service:
        def drain_workspace(self, db, workspace_id):
            drained.append(workspace_id)

    waker = InitialDiscoveryWaker(
        session_factory=session_factory,
        service_factory=Service,
        authorization_policy=policy,
    )

    with pytest.raises(AuthorizationDenied):
        waker.wake("workspace-denied")

    assert opened_sessions == []
    assert drained == []
    assert len(policy.calls) == 1
    context, kwargs = policy.calls[0]
    assert context.origin is ExecutionOrigin.SYSTEM
    assert context.principal.kind == "system"
    assert context.principal.authenticated is True
    assert context.workspace_id == "workspace-denied"
    assert kwargs == {
        "action": "workspace.initial_discovery.run",
        "workspace_id": "workspace-denied",
    }


def test_startup_wake_pending_denial_happens_before_receipt_scan():
    opened_sessions = []
    policy = _DenyPolicy()

    def session_factory():
        opened_sessions.append(True)
        raise AssertionError("denied startup scan must not open a session")

    waker = InitialDiscoveryWaker(
        session_factory=session_factory,
        authorization_policy=policy,
    )

    with pytest.raises(AuthorizationDenied):
        waker.wake_pending()

    assert opened_sessions == []
    assert len(policy.calls) == 1
    context, kwargs = policy.calls[0]
    assert context.origin is ExecutionOrigin.SYSTEM
    assert context.principal.kind == "system"
    assert context.principal.authenticated is True
    assert context.workspace_id is None
    assert kwargs == {"action": "workspace.initial_discovery.wake_pending"}


def test_discovery_completion_delegates_ready_transition_to_workspace_core():
    engine = create_engine("sqlite://", poolclass=StaticPool)
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine, expire_on_commit=False)
    transitions = []

    with sessions() as db:
        workspace = Workspace(
            descricao_necessidade="Água",
            criterios_json='{"objeto":"Água"}',
            status="fetching",
        )
        db.add(workspace)
        db.flush()
        db.add(
            EntryConfirmationReceipt(
                preparation_id="p" * 32,
                idempotency_key_hash="a" * 64,
                token_hash="b" * 64,
                command_hash="c" * 64,
                snapshot_hash="d" * 64,
                workspace_id=workspace.id,
                referential_revision="rev-1",
                source_manifest_json="[]",
                discovery_plan_json=(
                    '{"termos_busca":["água"],"tipo_busca":"editais",'
                    '"max_hits_por_fonte":200}'
                ),
                discovery_status="pending",
            )
        )
        db.commit()
        workspace_id = workspace.id

    class Core:
        def set_workspace_status(self, db, workspace_id, status, *, commit=True):
            transitions.append((workspace_id, status, commit))
            workspace = db.query(Workspace).filter_by(id=workspace_id).one()
            workspace.status = status
            if commit:
                db.commit()
            else:
                db.flush()
            return workspace

    class EmptyGateway:
        def fetch_page(self, **kwargs):
            return type("Page", (), {"records": [], "raw_count": 0, "filtered_count": 0})()

    service = InitialDiscoveryService(Core(), EmptyGateway())
    with sessions() as db:
        service.drain_workspace(db, workspace_id)

    assert transitions == [(workspace_id, "ready", False)]
    engine.dispose()


def test_discovery_retry_delegates_fetching_transition_to_workspace_core():
    engine = create_engine("sqlite://", poolclass=StaticPool)
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine, expire_on_commit=False)
    transitions = []

    with sessions() as db:
        workspace = Workspace(
            descricao_necessidade="Água",
            criterios_json='{"objeto":"Água"}',
            status="ready",
        )
        db.add(workspace)
        db.flush()
        db.add(
            EntryConfirmationReceipt(
                preparation_id="r" * 32,
                idempotency_key_hash="1" * 64,
                token_hash="2" * 64,
                command_hash="3" * 64,
                snapshot_hash="4" * 64,
                workspace_id=workspace.id,
                referential_revision="rev-1",
                source_manifest_json="[]",
                discovery_plan_json=(
                    '{"termos_busca":["água"],"tipo_busca":"editais",'
                    '"max_hits_por_fonte":200}'
                ),
                discovery_status="failed",
                discovery_error="falha pública",
            )
        )
        db.commit()
        workspace_id = workspace.id

    class Core:
        def set_workspace_status(self, db, workspace_id, status, *, commit=True):
            transitions.append((workspace_id, status, commit))
            workspace = db.query(Workspace).filter_by(id=workspace_id).one()
            workspace.status = status
            if commit:
                db.commit()
            else:
                db.flush()
            return workspace

    service = InitialDiscoveryService(Core(), object())
    with sessions() as db:
        receipt = service.retry(db, workspace_id)
        assert receipt.discovery_status == "pending"

    assert transitions == [(workspace_id, "fetching", False)]
    engine.dispose()


def test_discovery_batch_delegates_fetching_transition_to_workspace_core():
    engine = create_engine("sqlite://", poolclass=StaticPool)
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine, expire_on_commit=False)
    transitions = []

    with sessions() as db:
        workspace = Workspace(
            descricao_necessidade="Água",
            criterios_json='{"objeto":"Água"}',
            status="fetching",
        )
        db.add(workspace)
        db.flush()
        db.add(
            EntryConfirmationReceipt(
                preparation_id="b" * 32,
                idempotency_key_hash="5" * 64,
                token_hash="6" * 64,
                command_hash="7" * 64,
                snapshot_hash="8" * 64,
                workspace_id=workspace.id,
                referential_revision="rev-1",
                source_manifest_json="[]",
                discovery_plan_json=(
                    '{"termos_busca":["água"],"tipo_busca":"editais",'
                    '"max_hits_por_fonte":200}'
                ),
                discovery_status="pending",
            )
        )
        db.commit()
        workspace_id = workspace.id

    class Core:
        def persist_discovered_candidates(self, db, workspace_id, candidates, **kwargs):
            return db.query(Workspace).filter_by(id=workspace_id).one()

        def set_workspace_status(self, db, workspace_id, status, *, commit=True):
            transitions.append((workspace_id, status, commit))
            workspace = db.query(Workspace).filter_by(id=workspace_id).one()
            workspace.status = status
            if commit:
                db.commit()
            else:
                db.flush()
            return workspace

    class Gateway:
        def __init__(self):
            self.calls = 0

        def fetch_page(self, **kwargs):
            self.calls += 1
            if self.calls == 1:
                return type(
                    "Page",
                    (),
                    {
                        "records": [{"numero_controle_pncp": "candidate-1"}],
                        "raw_count": 1,
                        "filtered_count": 1,
                    },
                )()
            return type(
                "Page",
                (),
                {"records": [], "raw_count": 0, "filtered_count": 0},
            )()

    service = InitialDiscoveryService(Core(), Gateway())
    with sessions() as db:
        service.drain_workspace(db, workspace_id)

    assert transitions == [
        (workspace_id, "fetching", False),
        (workspace_id, "ready", False),
    ]
    engine.dispose()


def test_stale_worker_failure_cannot_overwrite_retry_transition():
    engine = create_engine("sqlite://", poolclass=StaticPool)
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine, expire_on_commit=False)
    core = WorkspaceCoreService(decision_service=CandidateDecisionService())
    now = {"value": datetime(2026, 10, 16, 20, 0, tzinfo=timezone.utc)}

    with sessions() as db:
        workspace = core.create_workspace(
            db,
            descricao_necessidade="Água",
            criterios={"objeto": "Água"},
            tipo_busca="editais",
            commit=False,
        )
        db.add(
            EntryConfirmationReceipt(
                preparation_id="x" * 32,
                idempotency_key_hash="9" * 64,
                token_hash="8" * 64,
                command_hash="7" * 64,
                snapshot_hash="6" * 64,
                workspace_id=workspace.id,
                referential_revision="rev-1",
                source_manifest_json="[]",
                discovery_plan_json=(
                    '{"termos_busca":["água"],"tipo_busca":"editais",'
                    '"max_hits_por_fonte":200}'
                ),
                discovery_status="pending",
            )
        )
        db.commit()
        workspace_id = workspace.id

    class FailingGateway:
        def fetch_page(self, **kwargs):
            now["value"] += timedelta(seconds=DISCOVERY_LEASE_SECONDS + 1)
            raise RuntimeError("forced provider failure")

    injected_retry = {"done": False}

    def inject_retry_before_failure_update(
        conn, cursor, statement, parameters, context, executemany
    ):
        if injected_retry["done"]:
            return
        if not statement.lstrip().upper().startswith("UPDATE ENTRY_CONFIRMATION_RECEIPTS"):
            return
        if "failed" not in repr(parameters):
            return
        injected_retry["done"] = True
        cursor.execute(
            "UPDATE entry_confirmation_receipts "
            "SET discovery_status = ?, discovery_error = NULL, "
            "discovery_lease_token = NULL, discovery_lease_expires_at = NULL "
            "WHERE workspace_id = ?",
            ("pending", workspace_id),
        )

    event.listen(engine, "before_cursor_execute", inject_retry_before_failure_update)
    try:
        service = InitialDiscoveryService(
            core,
            FailingGateway(),
            clock=lambda: now["value"],
        )
        with sessions() as db:
            service.drain_workspace(db, workspace_id)
    finally:
        event.remove(engine, "before_cursor_execute", inject_retry_before_failure_update)

    assert injected_retry["done"] is True
    with sessions() as db:
        receipt = db.query(EntryConfirmationReceipt).filter_by(
            workspace_id=workspace_id
        ).one()
        assert receipt.discovery_status == "pending"
        assert receipt.discovery_error is None
        assert receipt.discovery_lease_token is None
        assert receipt.discovery_lease_expires_at is None
    engine.dispose()
