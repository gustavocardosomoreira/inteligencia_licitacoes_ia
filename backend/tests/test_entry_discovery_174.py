import json
import threading
from types import SimpleNamespace

import pytest
import psycopg
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.models import Base
from app.db.workspace_models import (
    EntryConfirmationReceipt,
    ResearchReferentialRevision,
    WorkspaceCandidate,
)
from app.entry_preparation.initial_discovery import (
    InitialDiscoveryDatabaseUnavailable,
    InitialDiscoveryService,
    InitialDiscoveryWaker,
    ProcurementInitialDiscoveryGateway,
    notify_existing_hydration,
)
from app.procurement.discovery import ProcurementDiscovery
from app.procurement import ProcurementAcquisition, ResourceKind
from app.services.candidate_decision_service import CandidateDecisionService
from app.services.ingestion import IngestionService
from app.workspace_core.service import WorkspaceCoreService


def test_retry_wake_during_worker_teardown_drains_without_another_external_wake():
    closing, release, retried = threading.Event(), threading.Event(), threading.Event()
    drains = []
    sessions = []

    class Session:
        def __init__(self):
            self.first = not sessions
            sessions.append(self)

        def close(self):
            if self.first:
                closing.set()
                assert release.wait(5)

    class Service:
        def drain_workspace(self, db, workspace_id):
            drains.append(workspace_id)
            if len(drains) == 2:
                retried.set()

    waker = InitialDiscoveryWaker(session_factory=Session, service_factory=Service)
    try:
        assert waker.wake("retry-workspace")
        assert closing.wait(5)
        assert not waker.wake("retry-workspace")
        release.set()
        assert retried.wait(5), "Retry wake was lost while the previous worker closed"
        assert drains == ["retry-workspace", "retry-workspace"]
    finally:
        release.set()


def test_initial_discovery_waker_resumes_same_lease_after_transient_db_failure():
    resumed = threading.Event()
    calls = []

    class Session:
        def close(self):
            return None

    class Service:
        def drain_workspace(self, db, workspace_id, *, lease_token=None):
            calls.append(lease_token)
            if lease_token is None:
                raise InitialDiscoveryDatabaseUnavailable(workspace_id, "owned-token")
            assert lease_token == "owned-token"
            resumed.set()

    waker = InitialDiscoveryWaker(session_factory=Session, service_factory=Service)
    waker._recovery_delay = 0.0

    assert waker.wake("recover-workspace")
    assert resumed.wait(5)
    assert calls == [None, "owned-token"]


def test_initial_discovery_recovery_budget_starts_when_outage_begins(monkeypatch):
    clock = {"now": 0.0}
    calls = []

    class Session:
        def close(self):
            return None

    class Service:
        def drain_workspace(self, db, workspace_id, *, lease_token=None):
            calls.append(lease_token)
            if len(calls) == 1:
                clock["now"] = 31.0
                raise InitialDiscoveryDatabaseUnavailable(workspace_id, "owned-token")

    monkeypatch.setattr(
        "app.entry_preparation.initial_discovery.time.monotonic",
        lambda: clock["now"],
    )
    waker = InitialDiscoveryWaker(session_factory=Session, service_factory=Service)
    waker._recovery_delay = 0.0

    waker._drain("late-outage-workspace")

    assert calls == [None, "owned-token"]


def test_discovery_continuous_outage_without_progress_has_a_finite_budget(monkeypatch):
    clock = {"now": 0.0}
    monkeypatch.setattr("app.entry_preparation.initial_discovery.time.monotonic", lambda: clock["now"])
    calls = []

    class Session:
        def close(self):
            pass

    class Service:
        def drain_workspace(self, db, workspace_id, *, lease_token=None):
            calls.append(lease_token)
            if len(calls) > 1:
                clock["now"] += 10.0
            raise InitialDiscoveryDatabaseUnavailable(workspace_id, "owned-token")

    waker = InitialDiscoveryWaker(session_factory=Session, service_factory=Service)
    waker._recovery_delay = 0.0
    waker._drain("unavailable-workspace")

    assert clock["now"] == 30.0
    assert calls == [None, "owned-token", "owned-token", "owned-token"]


def test_discovery_recovers_two_outages_separated_by_committed_progress(monkeypatch):
    clock = {"now": 0.0}
    fault = {"armed": False}
    monkeypatch.setattr("app.entry_preparation.initial_discovery.time.monotonic", lambda: clock["now"])
    engine = create_engine("sqlite://", poolclass=StaticPool)
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine, expire_on_commit=False)
    core = WorkspaceCoreService(decision_service=CandidateDecisionService())
    with sessions() as db:
        workspace = core.create_workspace(
            db, descricao_necessidade="Água", criterios={"objeto": "Água"},
            tipo_busca="editais", commit=False,
        )
        workspace_id = workspace.id
        db.add(EntryConfirmationReceipt(
            preparation_id="p" * 32, idempotency_key_hash="a" * 64,
            token_hash="b" * 64, command_hash="c" * 64, snapshot_hash="d" * 64,
            workspace_id=workspace_id, referential_revision="rev-1", source_manifest_json="[]",
            discovery_plan_json=json.dumps({
                "termos_busca": ["água"], "tipo_busca": "editais", "max_hits_por_fonte": 100,
            }),
            discovery_status="pending",
        ))
        db.commit()

    @event.listens_for(engine, "before_cursor_execute")
    def interrupt_database(conn, cursor, statement, parameters, context, executemany):
        if fault["armed"] and statement.lstrip().upper().startswith("SELECT"):
            fault["armed"] = False
            raise psycopg.OperationalError("brief database outage")

    class Gateway:
        def __init__(self):
            self.pages = []
            self.failed_pages = set()

        def fetch_page(self, *, page, **kwargs):
            self.pages.append(page)
            if page not in self.failed_pages:
                self.failed_pages.add(page)
                # The second outage happens after a committed page and long
                # healthy PNCP work, well beyond the first incident's deadline.
                clock["now"] = 0.0 if page == 1 else 60.0
                fault["armed"] = True
            records = [_candidate(NCP, kind="edital")] if page == 1 else []
            return SimpleNamespace(records=records, raw_count=len(records))

    NCP = "00000000000191-1-000001/2026"
    gateway = Gateway()
    service = InitialDiscoveryService(core, gateway)
    waker = InitialDiscoveryWaker(session_factory=sessions, service_factory=lambda: service)
    waker._recovery_delay = 0.0
    try:
        waker._drain(workspace_id)
        with sessions() as db:
            result = service.snapshot(db, workspace_id)
            assert result["status"] == "complete"
            assert result["consumed"]["editais"] == 1
            assert db.query(WorkspaceCandidate).filter_by(workspace_id=workspace_id).count() == 1
        assert gateway.pages == [1, 1, 2, 2]
    finally:
        engine.dispose()


@pytest.mark.parametrize("source", ["editais", "atas"])
@pytest.mark.parametrize("pages_before_foreground", [0, 1])
def test_initial_discovery_pages_wait_for_shared_foreground_admission(
    monkeypatch, tmp_path, source, pages_before_foreground,
):
    from app.procurement import acquisition as acquisition_module

    foreground_started = threading.Event()
    release_foreground = threading.Event()
    background_waiting = threading.Event()
    page_started = threading.Event()
    errors = []

    class ObservedCondition(threading.Condition):
        def wait(self, timeout=None):
            background_waiting.set()
            return super().wait(timeout)

    class Transport:
        def fetch(self, identity, ref):
            foreground_started.set()
            assert release_foreground.wait(5)
            return {"objetoCompra": "Foreground"}

    acquisition = ProcurementAcquisition(Transport())
    acquisition._admission._condition = ObservedCondition()
    monkeypatch.setattr(acquisition_module, "_default_acquisition", acquisition)

    class Client:
        def buscar_contratacoes_por_texto(self, **kwargs):
            page_started.set()
            return {"items": []}

        def search_atas_rp(self, **kwargs):
            page_started.set()
            return {"items": [], "raw_count": 0}

    gateway = ProcurementInitialDiscoveryGateway(
        ProcurementDiscovery(IngestionService(pncp_client=Client())))
    engine = create_engine(f"sqlite:///{(tmp_path / 'admission.db').as_posix()}")
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine)

    def fetch_page(page):
        return gateway.fetch_page(source=source, term="água", page=page,
                                  page_size=50, only_current=True)

    def foreground():
        try:
            with sessions() as db:
                acquisition.hydrate(db, "12345678000199-1-000001/2026", [ResourceKind.METADATA])
        except Exception as exc:
            errors.append(exc)

    def background():
        try:
            fetch_page(pages_before_foreground + 1)
        except Exception as exc:
            errors.append(exc)

    if pages_before_foreground:
        fetch_page(1)
        assert page_started.is_set()
        page_started.clear()
    fg = threading.Thread(target=foreground)
    bg = threading.Thread(target=background)
    try:
        fg.start()
        assert foreground_started.wait(5)
        bg.start()
        assert background_waiting.wait(2), "discovery bypassed shared admission"
        assert not page_started.is_set()
    finally:
        release_foreground.set()
        fg.join(5)
        if bg.ident is not None:
            bg.join(5)
        engine.dispose()
    assert not fg.is_alive() and not bg.is_alive()
    assert errors == []
    assert page_started.is_set()


def test_discovery_candidate_wake_preserves_opened_workspace_priority(monkeypatch):
    from app.services.scheduler import scheduler

    active = {"workspace_id": "opened-a"}
    wakes = []

    def wake(*, reason, active_workspace_id=None, candidate_workspace_id=None):
        wakes.append((reason, candidate_workspace_id))
        if active_workspace_id is not None:
            active["workspace_id"] = active_workspace_id

    monkeypatch.setattr(scheduler, "wake", wake)
    notify_existing_hydration("background-b")
    assert active["workspace_id"] == "opened-a"
    assert wakes == [("candidate_committed", "background-b")]


@pytest.mark.parametrize("source", ["editais", "atas"])
def test_initial_discovery_cutoff_uses_raw_positions_after_190_hits(source):
    engine = create_engine("sqlite://", poolclass=StaticPool)
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine, expire_on_commit=False)
    core = WorkspaceCoreService(decision_service=CandidateDecisionService())
    with sessions() as db:
        workspace = core.create_workspace(
            db, descricao_necessidade="Água", criterios={"objeto": "Água"},
            tipo_busca=source, commit=False,
        )
        receipt = EntryConfirmationReceipt(
            preparation_id="p" * 32, idempotency_key_hash="a" * 64,
            token_hash="b" * 64, command_hash="c" * 64, snapshot_hash="d" * 64,
            workspace_id=workspace.id, referential_revision="rev-1",
            source_manifest_json="[]", discovery_status="pending",
            discovery_source=source, discovery_page=2,
            discovery_consumed_editais=190 if source == "editais" else 0,
            discovery_consumed_atas=190 if source == "atas" else 0,
            discovery_plan_json=json.dumps({"termos_busca": ["água"],
                "tipo_busca": source, "max_hits_por_fonte": 200}),
        )
        db.add(receipt)
        db.commit()
        workspace_id = workspace.id

    positions = [5, *range(41, 51)]

    def hit(position, *, ata=False):
        identity = f"12345678000199-1-{position:06d}/2026"
        return {"numero_controle_pncp": identity + ("-000007" if ata else ""),
                "title": "Água", "description": "Água mineral", "modalidade_id": 1}

    class Client:
        def buscar_contratacoes_por_texto(self, **kwargs):
            assert kwargs["pagina"] == 2
            return {"items": [hit(p) if p in positions else {"modalidade_id": "invalid"}
                              for p in range(1, 51)]}

        def search_atas_rp(self, **kwargs):
            assert kwargs["pagina"] == 2
            return {"items": [hit(p, ata=True) for p in positions],
                    "item_positions": positions, "raw_count": 50}

    service = InitialDiscoveryService(core, ProcurementInitialDiscoveryGateway(
        ProcurementDiscovery(IngestionService(pncp_client=Client()))))
    try:
        with sessions() as db:
            service.drain_workspace(db, workspace_id)
            assert service.snapshot(db, workspace_id)["status"] == "complete"
            assert service.snapshot(db, workspace_id)["consumed"][source] == 200
            candidates = db.query(WorkspaceCandidate).filter_by(workspace_id=workspace_id).all()
            assert [c.numero_controle_pncp for c in candidates] == ["12345678000199-1-000005/2026"]
            occurrence = candidates[0].discovery_occurrences[0]
            assert occurrence.source_rank == 55
            assert occurrence.query_text == "água"
    finally:
        engine.dispose()


def _candidate(identity: str, *, kind: str) -> dict:
    return {
        "numero_controle_pncp": identity,
        "title": f"{kind} {identity}",
        "description": "Objeto compatível",
        "valor_estimado": None,
        "valor_homologado": None,
        "sigiloso": False,
        "orgao_nome": "Órgão",
        "uf": "RJ",
        "data_publicacao": "2026-10-01",
        "tipo_documento": kind,
        "permite_adesao": None,
        "data_encerramento_proposta": None,
        "tem_resultado": kind == "ata",
        "situacao": "ATIVA",
    }


class _PagedGateway:
    def __init__(self):
        self.calls = []

    def fetch_page(self, *, source, term, page, page_size, only_current):
        self.calls.append((source, term, page, page_size, only_current))
        if source == "editais" and page == 1:
            records = [
                _candidate("pncp-a", kind="edital"),
                _candidate("pncp-b", kind="edital"),
            ]
            return SimpleNamespace(records=records, raw_count=len(records))
        if source == "atas" and page == 1:
            records = [
                _candidate("pncp-b", kind="ata"),
                _candidate("pncp-c", kind="ata"),
            ]
            return SimpleNamespace(records=records, raw_count=len(records))
        return SimpleNamespace(records=[], raw_count=0)


class _FailingAtaGateway(_PagedGateway):
    def __init__(self):
        super().__init__()
        self.fail_atas = True

    def fetch_page(self, *, source, term, page, page_size, only_current):
        if source == "atas" and self.fail_atas:
            self.calls.append((source, term, page, page_size, only_current))
            raise RuntimeError("provider details must not leak")
        return super().fetch_page(
            source=source,
            term=term,
            page=page,
            page_size=page_size,
            only_current=only_current,
        )


@pytest.mark.parametrize("dispatch_unavailable", [False, True])
def test_initial_discovery_drains_editais_before_atas_and_deduplicates_candidates(
    monkeypatch, dispatch_unavailable,
):
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine, expire_on_commit=False)
    decisions = CandidateDecisionService()
    recorded_batches = []

    def record_wake(db, workspace_id):
        recorded_batches.append(
            db.query(WorkspaceCandidate).filter_by(workspace_id=workspace_id).count()
        )
        return True

    core = WorkspaceCoreService(
        decision_service=decisions, candidate_commit_recorder=record_wake,
    )

    with sessions() as db:
        workspace = core.create_workspace(
            db,
            descricao_necessidade="Água mineral",
            criterios={"objeto": "Água mineral"},
            tipo_busca="ambos",
            commit=False,
        )
        receipt = EntryConfirmationReceipt(
            preparation_id="p" * 32,
            idempotency_key_hash="a" * 64,
            token_hash="b" * 64,
            command_hash="c" * 64,
            snapshot_hash="d" * 64,
            workspace_id=workspace.id,
            referential_revision="rev-1",
            source_manifest_json="[]",
            discovery_plan_json=json.dumps(
                {
                    "schema_version": 1,
                    "termos_busca": ["água mineral"],
                    "tipo_busca": "ambos",
                    "somente_vigentes": False,
                    "max_hits_por_fonte": 200,
                }
            ),
            discovery_status="pending",
        )
        db.add(receipt)
        db.commit()
        workspace_id = workspace.id

    gateway = _PagedGateway()
    hydrated = []

    def dispatch(workspace_id):
        assert recorded_batches, "The wake must be recorded before dispatch"
        hydrated.append(workspace_id)
        if dispatch_unavailable:
            raise RuntimeError("hydrator unavailable")

    monkeypatch.setattr("app.hydration_gateway.wake_after_candidate_commit", dispatch)
    service = InitialDiscoveryService(
        core,
        gateway,
        hydration_notifier=notify_existing_hydration,
    )
    with sessions() as db:
        service.drain_workspace(db, workspace_id)

    with sessions() as db:
        receipt = db.query(EntryConfirmationReceipt).filter_by(
            workspace_id=workspace_id
        ).one()
        candidates = (
            db.query(WorkspaceCandidate)
            .filter_by(workspace_id=workspace_id)
            .order_by(WorkspaceCandidate.es_rank.asc())
            .all()
        )
        assert receipt.discovery_status == "complete"
        assert receipt.discovery_consumed_editais == 2
        assert receipt.discovery_consumed_atas == 2
        assert receipt.workspace.status == "ready"
        assert [candidate.numero_controle_pncp for candidate in candidates] == [
            "pncp-a",
            "pncp-b",
            "pncp-c",
        ]
        assert [candidate.es_rank for candidate in candidates] == [1, 2, 3]

    assert [call[0] for call in gateway.calls] == [
        "editais",
        "editais",
        "atas",
        "atas",
    ]
    assert hydrated == [workspace_id, workspace_id]
    assert recorded_batches == [2, 3]
    engine.dispose()


def test_initial_discovery_failure_preserves_partial_and_retries_same_workspace():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine, expire_on_commit=False)
    decisions = CandidateDecisionService()
    core = WorkspaceCoreService(decision_service=decisions)

    with sessions() as db:
        workspace = core.create_workspace(
            db,
            descricao_necessidade="Água mineral",
            criterios={"objeto": "Água mineral"},
            tipo_busca="ambos",
            commit=False,
        )
        revision = ResearchReferentialRevision(
            workspace_id=workspace.id,
            revision_id="rev-1",
            sequence=1,
            descricao_necessidade="Água mineral",
            criterios_json=workspace.criterios_json,
            confirmed_by="test",
        )
        workspace.active_referential_revision = "rev-1"
        db.add(revision)
        db.add(
            EntryConfirmationReceipt(
                preparation_id="q" * 32,
                idempotency_key_hash="1" * 64,
                token_hash="2" * 64,
                command_hash="3" * 64,
                snapshot_hash="4" * 64,
                workspace_id=workspace.id,
                referential_revision="rev-1",
                source_manifest_json="[]",
                discovery_plan_json=json.dumps(
                    {
                        "schema_version": 1,
                        "termos_busca": ["água mineral"],
                        "tipo_busca": "ambos",
                        "somente_vigentes": False,
                        "max_hits_por_fonte": 200,
                    }
                ),
                discovery_status="pending",
            )
        )
        db.commit()
        workspace_id = workspace.id

    gateway = _FailingAtaGateway()
    service = InitialDiscoveryService(core, gateway)
    with sessions() as db:
        service.drain_workspace(db, workspace_id)

    with sessions() as db:
        receipt = db.query(EntryConfirmationReceipt).filter_by(
            workspace_id=workspace_id
        ).one()
        assert receipt.discovery_status == "failed"
        assert receipt.discovery_error == "Não foi possível concluir a descoberta inicial no PNCP."
        assert "provider details" not in receipt.discovery_error
        assert receipt.workspace.status == "fetching"
        assert db.query(WorkspaceCandidate).filter_by(workspace_id=workspace_id).count() == 2
        assert (
            db.query(ResearchReferentialRevision)
            .filter_by(workspace_id=workspace_id)
            .count()
            == 1
        )

        service.retry(db, workspace_id)
        assert receipt.discovery_status == "pending"

    gateway.fail_atas = False
    with sessions() as db:
        service.drain_workspace(db, workspace_id)

    with sessions() as db:
        receipt = db.query(EntryConfirmationReceipt).filter_by(
            workspace_id=workspace_id
        ).one()
        assert receipt.discovery_status == "complete"
        assert receipt.workspace.status == "ready"
        assert db.query(WorkspaceCandidate).filter_by(workspace_id=workspace_id).count() == 3
        assert (
            db.query(ResearchReferentialRevision)
            .filter_by(workspace_id=workspace_id)
            .count()
            == 1
        )
    engine.dispose()


def test_initial_discovery_economicidade_uses_only_current_atas_without_editais():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine, expire_on_commit=False)
    decisions = CandidateDecisionService()
    core = WorkspaceCoreService(decision_service=decisions)

    with sessions() as db:
        workspace = core.create_workspace(
            db,
            descricao_necessidade="Água mineral",
            criterios={"objeto": "Água mineral"},
            tipo_busca="atas",
            commit=False,
        )
        db.add(
            EntryConfirmationReceipt(
                preparation_id="e" * 32,
                idempotency_key_hash="9" * 64,
                token_hash="8" * 64,
                command_hash="7" * 64,
                snapshot_hash="6" * 64,
                workspace_id=workspace.id,
                referential_revision="rev-1",
                source_manifest_json="[]",
                discovery_plan_json=json.dumps(
                    {
                        "schema_version": 1,
                        "termos_busca": ["água mineral"],
                        "tipo_busca": "atas",
                        "somente_vigentes": True,
                        "max_hits_por_fonte": 200,
                    }
                ),
                discovery_status="pending",
            )
        )
        db.commit()
        workspace_id = workspace.id

    gateway = _PagedGateway()
    service = InitialDiscoveryService(core, gateway)
    with sessions() as db:
        service.drain_workspace(db, workspace_id)

    assert gateway.calls == [
        ("atas", "água mineral", 1, 50, True),
        ("atas", "água mineral", 2, 50, True),
    ]
    with sessions() as db:
        receipt = db.query(EntryConfirmationReceipt).filter_by(
            workspace_id=workspace_id
        ).one()
        assert receipt.discovery_status == "complete"
        assert receipt.discovery_consumed_editais == 0
        assert receipt.discovery_consumed_atas == 2
        assert db.query(WorkspaceCandidate).filter_by(workspace_id=workspace_id).count() == 2
    engine.dispose()


def test_initial_discovery_counts_raw_hits_before_parse_and_stops_at_budget():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine, expire_on_commit=False)
    decisions = CandidateDecisionService()
    core = WorkspaceCoreService(decision_service=decisions)

    with sessions() as db:
        workspace = core.create_workspace(
            db,
            descricao_necessidade="Água mineral",
            criterios={"objeto": "Água mineral"},
            tipo_busca="editais",
            commit=False,
        )
        db.add(
            EntryConfirmationReceipt(
                preparation_id="b" * 32,
                idempotency_key_hash="0" * 64,
                token_hash="1" * 64,
                command_hash="2" * 64,
                snapshot_hash="3" * 64,
                workspace_id=workspace.id,
                referential_revision="rev-1",
                source_manifest_json="[]",
                discovery_plan_json=json.dumps(
                    {
                        "schema_version": 1,
                        "termos_busca": ["água mineral"],
                        "tipo_busca": "editais",
                        "somente_vigentes": False,
                        "max_hits_por_fonte": 200,
                    }
                ),
                discovery_status="pending",
            )
        )
        db.commit()
        workspace_id = workspace.id

    class _RawBudgetGateway:
        def __init__(self):
            self.calls = []

        def fetch_page(self, *, source, term, page, page_size, only_current):
            self.calls.append((source, term, page, page_size, only_current))
            records = [_candidate(f"raw-{page}", kind="edital")]
            return SimpleNamespace(records=records, raw_count=50)

    gateway = _RawBudgetGateway()
    service = InitialDiscoveryService(core, gateway)
    with sessions() as db:
        service.drain_workspace(db, workspace_id)

    assert [call[2] for call in gateway.calls] == [1, 2, 3, 4]
    with sessions() as db:
        receipt = db.query(EntryConfirmationReceipt).filter_by(
            workspace_id=workspace_id
        ).one()
        assert receipt.discovery_status == "complete"
        assert receipt.discovery_consumed_editais == 200
        assert db.query(WorkspaceCandidate).filter_by(workspace_id=workspace_id).count() == 4
    engine.dispose()


def test_initial_discovery_keeps_page_size_stable_when_remaining_budget_shrinks():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine, expire_on_commit=False)
    decisions = CandidateDecisionService()
    core = WorkspaceCoreService(decision_service=decisions)

    with sessions() as db:
        workspace = core.create_workspace(
            db,
            descricao_necessidade="Água mineral",
            criterios={"objeto": "Água mineral"},
            tipo_busca="editais",
            commit=False,
        )
        db.add(
            EntryConfirmationReceipt(
                preparation_id="s" * 32,
                idempotency_key_hash="5" * 64,
                token_hash="6" * 64,
                command_hash="7" * 64,
                snapshot_hash="8" * 64,
                workspace_id=workspace.id,
                referential_revision="rev-1",
                source_manifest_json="[]",
                discovery_plan_json=json.dumps(
                    {
                        "schema_version": 1,
                        "termos_busca": ["água mineral"],
                        "tipo_busca": "editais",
                        "somente_vigentes": False,
                        "max_hits_por_fonte": 75,
                    }
                ),
                discovery_status="pending",
            )
        )
        db.commit()
        workspace_id = workspace.id

    class _StableOffsetGateway:
        def __init__(self):
            self.calls = []

        def fetch_page(self, *, source, term, page, page_size, only_current):
            self.calls.append((page, page_size))
            start = (page - 1) * page_size
            records = [
                _candidate(f"stable-{start + index}", kind="edital")
                for index in range(page_size)
            ]
            return SimpleNamespace(
                records=records,
                raw_count=page_size,
                filtered_count=page_size,
            )

    gateway = _StableOffsetGateway()
    service = InitialDiscoveryService(core, gateway)
    with sessions() as db:
        service.drain_workspace(db, workspace_id)

    assert gateway.calls == [(1, 50), (2, 50)]
    with sessions() as db:
        receipt = db.query(EntryConfirmationReceipt).filter_by(
            workspace_id=workspace_id
        ).one()
        candidates = db.query(WorkspaceCandidate).filter_by(
            workspace_id=workspace_id
        ).all()
        assert receipt.discovery_status == "complete"
        assert receipt.discovery_consumed_editais == 75
        assert len(candidates) == 75
    engine.dispose()


def test_procurement_initial_discovery_fetches_one_raw_page_and_preserves_raw_count():
    class _FakePncpClient:
        def __init__(self):
            self.calls = []

        def buscar_contratacoes_por_texto(self, **kwargs):
            self.calls.append(kwargs)
            return {
                "items": [
                    {
                        "numero_controle_pncp": "valid-1",
                        "title": "Água mineral",
                        "description": "Galão 20 litros",
                        "modalidade_id": 1,
                    },
                    {
                        "numero_controle_pncp": "invalid-2",
                        "title": "Registro inválido",
                        "modalidade_id": "não-numérico",
                    },
                ]
            }

    client = _FakePncpClient()
    gateway = ProcurementInitialDiscoveryGateway(
        ProcurementDiscovery(IngestionService(pncp_client=client))
    )

    result = gateway.fetch_page(
        source="editais",
        term="água mineral",
        page=3,
        page_size=50,
        only_current=False,
    )

    assert result.raw_count == 2
    assert [record["numero_controle_pncp"] for record in result.records] == ["valid-1"]
    assert len(client.calls) == 1
    assert client.calls[0]["pagina"] == 3
    assert client.calls[0]["tamanho_pagina"] == 50


@pytest.mark.parametrize("only_current", [True, False])
def test_initial_discovery_persists_ata_occurrence_on_canonical_parent_candidate(only_current):
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine, expire_on_commit=False)
    core = WorkspaceCoreService(decision_service=CandidateDecisionService())

    with sessions() as db:
        workspace = core.create_workspace(
            db,
            descricao_necessidade="Água mineral",
            criterios={"objeto": "Água mineral"},
            tipo_busca="atas",
            commit=False,
        )
        db.add(
            EntryConfirmationReceipt(
                preparation_id="o" * 32,
                idempotency_key_hash="1" * 64,
                token_hash="2" * 64,
                command_hash="3" * 64,
                snapshot_hash="4" * 64,
                workspace_id=workspace.id,
                referential_revision="rev-1",
                source_manifest_json="[]",
                discovery_plan_json=json.dumps(
                    {
                        "schema_version": 1,
                        "termos_busca": ["água mineral"],
                        "tipo_busca": "atas",
                        "somente_vigentes": only_current,
                        "max_hits_por_fonte": 200,
                    }
                ),
                discovery_status="pending",
            )
        )
        db.commit()
        workspace_id = workspace.id

    ata_id = "12345678000199-1-000112/2026-000007"

    class _AtaPncpClient:
        def search_atas_rp(self, **kwargs):
            assert kwargs["somente_vigentes"] is only_current
            if kwargs["pagina"] > 1:
                return {"items": [], "raw_count": 0, "total": 1}
            return {
                "items": [
                    {
                        "numero_controle_pncp": ata_id,
                        "title": "Ata 7",
                        "description": "Água mineral 20 litros",
                        "orgao_nome": "Órgão Ata",
                        "uf": "RJ",
                        "cancelado": False,
                        "data_fim_vigencia": "2099-12-31",
                    }
                ],
                "raw_count": 1,
                "total": 1,
            }

    service = InitialDiscoveryService(
        core,
        ProcurementInitialDiscoveryGateway(
            ProcurementDiscovery(IngestionService(pncp_client=_AtaPncpClient()))
        ),
    )
    with sessions() as db:
        service.drain_workspace(db, workspace_id)

    with sessions() as db:
        candidate = db.query(WorkspaceCandidate).filter_by(workspace_id=workspace_id).one()
        assert candidate.numero_controle_pncp == "12345678000199-1-000112/2026"
        assert len(candidate.discovery_occurrences) == 1
        occurrence = candidate.discovery_occurrences[0]
        assert occurrence.source_type == "ata"
        assert occurrence.source_entity_id == ata_id
        assert occurrence.query_text == "água mineral"
        assert occurrence.source_rank == 1
        assert json.loads(occurrence.payload_json)["ata_pncp_id"] == ata_id
        assert json.loads(occurrence.criteria_json) == {
            "document_type": "ata", "status": "vigentes" if only_current else "todos",
        }

    engine.dispose()


def test_procurement_initial_discovery_propagates_pncp_transport_error_envelope():
    class _FailingPncpClient:
        def buscar_contratacoes_por_texto(self, **kwargs):
            return {"items": [], "total": 0, "error": "pncp_request_failed"}

        def search_atas_rp(self, **kwargs):
            return {"items": [], "total": 0, "error": "pncp_request_failed"}

    gateway = ProcurementInitialDiscoveryGateway(
        ProcurementDiscovery(IngestionService(pncp_client=_FailingPncpClient()))
    )

    for source in ("editais", "atas"):
        with pytest.raises(RuntimeError, match="PNCP"):
            gateway.fetch_page(
                source=source,
                term="água mineral",
                page=1,
                page_size=50,
                only_current=True,
            )


def test_initial_discovery_ata_filtered_page_is_not_exhaustion_or_parse_failure():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine, expire_on_commit=False)
    decisions = CandidateDecisionService()
    core = WorkspaceCoreService(decision_service=decisions)

    with sessions() as db:
        workspace = core.create_workspace(
            db,
            descricao_necessidade="Água mineral",
            criterios={"objeto": "Água mineral"},
            tipo_busca="atas",
            commit=False,
        )
        db.add(
            EntryConfirmationReceipt(
                preparation_id="f" * 32,
                idempotency_key_hash="1" * 64,
                token_hash="2" * 64,
                command_hash="3" * 64,
                snapshot_hash="4" * 64,
                workspace_id=workspace.id,
                referential_revision="rev-1",
                source_manifest_json="[]",
                discovery_plan_json=json.dumps(
                    {
                        "schema_version": 1,
                        "termos_busca": ["água mineral"],
                        "tipo_busca": "atas",
                        "somente_vigentes": True,
                        "max_hits_por_fonte": 200,
                    }
                ),
                discovery_status="pending",
            )
        )
        db.commit()
        workspace_id = workspace.id

    class _FilteredThenValidPncpClient:
        def __init__(self):
            self.pages = []

        def search_atas_rp(self, **kwargs):
            page = kwargs["pagina"]
            self.pages.append(page)
            if page == 1:
                return {"items": [], "raw_count": 50, "total": 51}
            if page == 2:
                return {
                    "items": [
                        {
                                "numero_controle_pncp": "12345678000199-1-000112/2026-000001",
                            "title": "Ata 2",
                            "description": "Água mineral 20 litros",
                            "orgao_nome": "Órgão",
                            "uf": "RJ",
                            "cancelado": False,
                            "data_fim_vigencia": "2099-12-31",
                        }
                    ],
                    "raw_count": 1,
                    "total": 51,
                }
            return {"items": [], "raw_count": 0, "total": 51}

    pncp = _FilteredThenValidPncpClient()
    gateway = ProcurementInitialDiscoveryGateway(
        ProcurementDiscovery(IngestionService(pncp_client=pncp))
    )
    service = InitialDiscoveryService(core, gateway)

    with sessions() as db:
        service.drain_workspace(db, workspace_id)
        snapshot = service.snapshot(db, workspace_id)

    assert pncp.pages == [1, 2, 3]
    assert snapshot["status"] == "complete"
    assert snapshot["consumed"]["atas"] == 51
    with sessions() as db:
        candidates = db.query(WorkspaceCandidate).filter_by(workspace_id=workspace_id).all()
        assert [candidate.numero_controle_pncp for candidate in candidates] == [
            "12345678000199-1-000112/2026"
        ]
    engine.dispose()


def test_initial_discovery_raw_parse_failure_is_failed_not_complete_empty():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine, expire_on_commit=False)
    decisions = CandidateDecisionService()
    core = WorkspaceCoreService(decision_service=decisions)

    with sessions() as db:
        workspace = core.create_workspace(
            db,
            descricao_necessidade="Água mineral",
            criterios={"objeto": "Água mineral"},
            tipo_busca="editais",
            commit=False,
        )
        db.add(
            EntryConfirmationReceipt(
                preparation_id="x" * 32,
                idempotency_key_hash="a" * 64,
                token_hash="b" * 64,
                command_hash="c" * 64,
                snapshot_hash="d" * 64,
                workspace_id=workspace.id,
                referential_revision="rev-1",
                source_manifest_json="[]",
                discovery_plan_json=json.dumps(
                    {
                        "schema_version": 1,
                        "termos_busca": ["água mineral"],
                        "tipo_busca": "editais",
                        "somente_vigentes": False,
                        "max_hits_por_fonte": 200,
                    }
                ),
                discovery_status="pending",
            )
        )
        db.commit()
        workspace_id = workspace.id

    class _ParseFailureGateway:
        def fetch_page(self, *, source, term, page, page_size, only_current):
            return SimpleNamespace(records=[], raw_count=2)

    service = InitialDiscoveryService(core, _ParseFailureGateway())
    with sessions() as db:
        service.drain_workspace(db, workspace_id)
        snapshot = service.snapshot(db, workspace_id)

    assert snapshot["status"] == "failed"
    assert snapshot["error"] == "Não foi possível concluir a descoberta inicial no PNCP."
    assert snapshot["consumed"]["editais"] == 0
    with sessions() as db:
        assert db.query(WorkspaceCandidate).filter_by(workspace_id=workspace_id).count() == 0
    engine.dispose()
