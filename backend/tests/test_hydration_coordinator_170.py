import threading
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.models import Base, CacheContratacao
from app.db.workspace_models import CandidateDiscoveryOccurrence, Workspace, WorkspaceCandidate
from app.procurement import (
    ExecutionClass,
    ProcurementAcquisition,
    ResourceKind,
    ResourceRef,
    ResourceState,
)
from app.procurement.cache_store import SQLAlchemyProcurementCacheStore
from app.services.scheduler import (
    HydrationCoordinator,
    HydrationLifecycle,
    HydrationWakeStatus,
    choose_weighted_track,
)
from app.workspace_core.service import WorkspaceCoreService


class FakeTransport:
    def __init__(self):
        self.calls = []

    def fetch(self, numero_controle_pncp, ref):
        self.calls.append((numero_controle_pncp, ref.key))
        return []


class BlockingTransport(FakeTransport):
    def __init__(self, *, block_call=1):
        super().__init__()
        self.block_call = block_call
        self.started = threading.Event()
        self.release = threading.Event()

    def fetch(self, numero_controle_pncp, ref):
        self.calls.append((numero_controle_pncp, ref.key))
        if len(self.calls) == self.block_call:
            self.started.set()
            assert self.release.wait(2)
        return []


class FailureBarrierTransport(FakeTransport):
    def __init__(self):
        super().__init__()
        self.fail_atas = True
        self.contrato_started = threading.Event()
        self.release_contrato = threading.Event()

    def fetch(self, numero_controle_pncp, ref):
        self.calls.append((numero_controle_pncp, ref.key))
        if ref.key == "ata_entities" and self.fail_atas:
            raise RuntimeError("pncp temporarily unavailable")
        if ref.key == "contrato_entities" and not self.release_contrato.is_set():
            self.contrato_started.set()
            assert self.release_contrato.wait(2)
        return []


class FinalScanBarrierAcquisition(ProcurementAcquisition):
    def __init__(self, transport):
        super().__init__(transport)
        self.final_scan_started = threading.Event()
        self.release_final_scan = threading.Event()
        self._blocked = False

    def read_state_batch(self, db, numeros_controle_pncp, resources):
        result = super().read_state_batch(db, numeros_controle_pncp, resources)
        if (
            not self._blocked
            and result
            and all(
                resource.state in {ResourceState.FRESH, ResourceState.EMPTY}
                for snapshot in result.values()
                for resource in snapshot.resources.values()
            )
        ):
            self._blocked = True
            self.final_scan_started.set()
            assert self.release_final_scan.wait(2)
        return result


class BatchObservedAcquisition(ProcurementAcquisition):
    def __init__(self, transport):
        super().__init__(transport)
        self.state_batches = []

    def read_state_batch(self, db, numeros_controle_pncp, resources):
        numeros = list(numeros_controle_pncp)
        self.state_batches.append(tuple(numeros))
        return super().read_state_batch(db, numeros, resources)


class ObservedWaitCondition(threading.Condition):
    def __init__(self):
        super().__init__()
        self.wait_started = threading.Event()

    def wait(self, timeout=None):
        self.wait_started.set()
        return super().wait(timeout)


@pytest.fixture
def sessions(tmp_path):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'scheduler-170.sqlite'}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(bind=engine)
    return sessionmaker(bind=engine)


def test_empty_wake_reaches_idle_complete_without_polling(sessions):
    sleeps = []
    transport = FakeTransport()
    coordinator = HydrationCoordinator(
        procurement_acquisition=ProcurementAcquisition(transport),
        session_factory=sessions,
        sleep_fn=sleeps.append,
    )

    acknowledgement = coordinator.wake(reason="startup")

    assert acknowledgement.status is HydrationWakeStatus.IDLE
    assert acknowledgement.state is HydrationLifecycle.IDLE_COMPLETE
    assert acknowledgement.session_id
    assert coordinator.wait_for_idle(timeout=2)
    idle = coordinator.snapshot()
    assert idle.state is HydrationLifecycle.IDLE_COMPLETE
    assert idle.session_id == acknowledgement.session_id
    assert transport.calls == []
    assert sleeps == []


def test_idle_complete_releases_reconstructible_session_state(sessions):
    _candidate(sessions)
    coordinator = HydrationCoordinator(
        procurement_acquisition=ProcurementAcquisition(FakeTransport()),
        session_factory=sessions,
        sleep_fn=lambda _seconds: None,
    )

    coordinator.wake(reason="startup")

    assert coordinator.wait_for_idle(timeout=2)
    assert coordinator.snapshot().state is HydrationLifecycle.IDLE_COMPLETE
    assert coordinator._thread is None
    assert coordinator._active_selection_index is None
    assert coordinator._global_selection_index is None
    assert coordinator._completed_resources == set()
    assert coordinator._deferred_resources == set()
    assert coordinator._excluded_candidates == set()
    assert coordinator._yielded_focused_candidates == set()


def test_idle_deferred_releases_reconstructible_session_state(sessions):
    _candidate(sessions)

    class AlwaysFailTransport(FakeTransport):
        def fetch(self, numero_controle_pncp, ref):
            self.calls.append((numero_controle_pncp, ref.key))
            raise RuntimeError("controlled PNCP outage")

    coordinator = HydrationCoordinator(
        procurement_acquisition=ProcurementAcquisition(AlwaysFailTransport()),
        session_factory=sessions,
        sleep_fn=lambda _seconds: None,
    )

    coordinator.wake(reason="startup")

    assert coordinator.wait_for_idle(timeout=2)
    assert coordinator.snapshot().state is HydrationLifecycle.IDLE_DEFERRED
    assert coordinator._thread is None
    assert coordinator._active_selection_index is None
    assert coordinator._global_selection_index is None
    assert coordinator._completed_resources == set()
    assert coordinator._deferred_resources == set()
    assert coordinator._excluded_candidates == set()
    assert coordinator._yielded_focused_candidates == set()


def test_wake_acknowledges_idle_without_starting_a_worker(sessions):
    coordinator = HydrationCoordinator(
        procurement_acquisition=ProcurementAcquisition(FakeTransport()),
        session_factory=sessions,
        sleep_fn=lambda _seconds: None,
    )

    acknowledgement = coordinator.wake(reason="frontend")

    assert acknowledgement.status is HydrationWakeStatus.IDLE
    assert acknowledgement.state is HydrationLifecycle.IDLE_COMPLETE
    assert acknowledgement.session_id
    assert coordinator.wait_for_idle(timeout=0)
    assert coordinator.snapshot().state is HydrationLifecycle.IDLE_COMPLETE


def test_worker_selection_failure_releases_lifecycle_for_a_later_wake(sessions):
    class FlakySelectionCoordinator(HydrationCoordinator):
        def __init__(self, **kwargs):
            super().__init__(**kwargs)
            self.selection_calls = 0
            self.selection_lock = threading.Lock()

        def _next_work_item(self, db):
            with self.selection_lock:
                self.selection_calls += 1
                call = self.selection_calls
            if call <= 2:
                raise RuntimeError("controlled selection failure")
            return None

    coordinator = FlakySelectionCoordinator(
        procurement_acquisition=ProcurementAcquisition(FakeTransport()),
        session_factory=sessions,
        sleep_fn=lambda _seconds: None,
    )

    first = coordinator.wake(reason="startup")
    assert first.status is HydrationWakeStatus.STARTED
    assert coordinator.wait_for_idle(timeout=2)
    assert coordinator.snapshot().state is HydrationLifecycle.IDLE_DEFERRED

    second = coordinator.wake(reason="retry")
    assert second.status is HydrationWakeStatus.IDLE
    assert second.session_id != first.session_id
    assert coordinator.wait_for_idle(timeout=0)
    assert coordinator.snapshot().state is HydrationLifecycle.IDLE_COMPLETE


def _candidate(
    sessions,
    workspace_id="ws-170",
    ncp="ncp-170",
    *,
    rank=1,
    tem_resultado=True,
):
    with sessions() as db:
        workspace = db.query(Workspace).filter_by(id=workspace_id).first()
        if workspace is None:
            workspace = Workspace(
                id=workspace_id,
                descricao_necessidade="notebook",
                criterios_json="{}",
            )
            db.add(workspace)
            db.flush()
        candidate = WorkspaceCandidate(
            workspace_id=workspace_id,
            numero_controle_pncp=ncp,
            tem_resultado=tem_resultado,
            es_rank=rank,
        )
        db.add(candidate)
        db.commit()
        return candidate.id


def _cache_success(sessions, ncp, resources, *, fetched_at=None):
    when = fetched_at or datetime.now(timezone.utc)
    with sessions() as db:
        store = SQLAlchemyProcurementCacheStore.from_session(db)
        for resource in resources:
            store.write_success(
                ncp,
                ResourceRef(resource),
                [],
                attempted_at=when,
                fetched_at=when,
            )


def _cache_failure(sessions, ncp, resources):
    when = datetime.now(timezone.utc)
    with sessions() as db:
        store = SQLAlchemyProcurementCacheStore.from_session(db)
        for resource in resources:
            store.write_failure(
                ncp,
                ResourceRef(resource),
                attempted_at=when,
                error="prior failure",
            )


def test_drain_reconstructs_cache_state_and_completes_every_track(sessions):
    _candidate(sessions)
    transport = FakeTransport()
    coordinator = HydrationCoordinator(
        procurement_acquisition=ProcurementAcquisition(transport),
        session_factory=sessions,
        sleep_fn=lambda _seconds: None,
    )

    coordinator.wake(reason="startup")

    assert coordinator.wait_for_idle(timeout=2)
    assert coordinator.snapshot().state is HydrationLifecycle.IDLE_COMPLETE
    assert [key for _ncp, key in transport.calls] == [
        "metadata",
        "items",
        "contratacao_files",
        "ata_entities",
        "contrato_entities",
    ]


def test_missing_metadata_for_all_candidates_precedes_complementary_families(sessions):
    _candidate(sessions, "ws-metadata-first", "ncp-metadata-1", rank=1)
    _candidate(sessions, "ws-metadata-first", "ncp-metadata-2", rank=2)
    transport = FakeTransport()
    coordinator = HydrationCoordinator(
        procurement_acquisition=ProcurementAcquisition(transport),
        session_factory=sessions,
        sleep_fn=lambda _seconds: None,
    )

    coordinator.wake(
        reason="workspace_opened",
        active_workspace_id="ws-metadata-first",
    )

    assert coordinator.wait_for_idle(timeout=2)
    assert transport.calls[:2] == [
        ("ncp-metadata-1", "metadata"),
        ("ncp-metadata-2", "metadata"),
    ]


def test_ata_only_candidate_without_result_remains_eligible_on_scheduler_wake(sessions):
    parent = "00394411000109-1-000049/2026"
    workspace_id = "ws-ata-only-162"
    candidate_id = _candidate(
        sessions,
        workspace_id,
        parent,
        rank=1,
        tem_resultado=False,
    )
    with sessions() as db:
        db.add(
            CandidateDiscoveryOccurrence(
                workspace_id=workspace_id,
                candidate_id=candidate_id,
                source_type="ata",
                source_entity_id=f"{parent}-000001",
                query_text="equipamentos",
                source_rank=1,
                criteria_json='{"document_type":"ata"}',
                payload_json="{}",
            )
        )
        db.commit()

    transport = FakeTransport()
    coordinator = HydrationCoordinator(
        procurement_acquisition=ProcurementAcquisition(transport),
        session_factory=sessions,
        sleep_fn=lambda _seconds: None,
    )

    acknowledgement = coordinator.wake(
        reason="candidate_committed",
        active_workspace_id=workspace_id,
    )

    assert acknowledgement.status is HydrationWakeStatus.STARTED
    assert coordinator.wait_for_idle(timeout=2)
    assert transport.calls[0] == (parent, "metadata")
    assert coordinator.snapshot().state is HydrationLifecycle.IDLE_COMPLETE


def test_rich_edital_search_snapshot_skips_redundant_initial_metadata_fetch(sessions):
    parent = "00394411000109-1-000050/2026"
    workspace_id = "ws-rich-edital-search"
    candidate_id = _candidate(sessions, workspace_id, parent, rank=1)
    with sessions() as db:
        db.add(
            CandidateDiscoveryOccurrence(
                workspace_id=workspace_id,
                candidate_id=candidate_id,
                source_type="edital",
                source_entity_id=parent,
                query_text="equipamentos",
                source_rank=1,
                criteria_json='{"document_type":"edital"}',
                payload_json=(
                    '{"local":"Maricá/RJ","modalidade":"Pregão - Eletrônico",'
                    '"srp":true,"data_atualizacao":"2026-11-10T10:00:00",'
                    '"valor_estimado":250000.0,"valor_homologado":240000.0,'
                    '"sigiloso":false}'
                ),
            )
        )
        db.commit()

    transport = FakeTransport()
    coordinator = HydrationCoordinator(
        procurement_acquisition=ProcurementAcquisition(transport),
        session_factory=sessions,
        sleep_fn=lambda _seconds: None,
    )

    coordinator.wake(reason="candidate_committed", active_workspace_id=workspace_id)

    assert coordinator.wait_for_idle(timeout=2)
    assert [key for _ncp, key in transport.calls] == [
        "items",
        "contratacao_files",
        "ata_entities",
        "contrato_entities",
    ]
    assert coordinator.snapshot().state is HydrationLifecycle.IDLE_COMPLETE


def test_sparse_legacy_edital_snapshot_still_fetches_metadata(sessions):
    parent = "00394411000109-1-000051/2026"
    workspace_id = "ws-legacy-edital-search"
    candidate_id = _candidate(sessions, workspace_id, parent, rank=1)
    with sessions() as db:
        db.add(
            CandidateDiscoveryOccurrence(
                workspace_id=workspace_id,
                candidate_id=candidate_id,
                source_type="edital",
                source_entity_id=parent,
                query_text="equipamentos",
                source_rank=1,
                criteria_json='{"document_type":"edital"}',
                payload_json='{"objeto":"snapshot antigo"}',
            )
        )
        db.commit()

    transport = FakeTransport()
    coordinator = HydrationCoordinator(
        procurement_acquisition=ProcurementAcquisition(transport),
        session_factory=sessions,
        sleep_fn=lambda _seconds: None,
    )

    coordinator.wake(reason="candidate_committed", active_workspace_id=workspace_id)

    assert coordinator.wait_for_idle(timeout=2)
    assert transport.calls[0] == (parent, "metadata")


def test_weighted_selector_is_deterministic_and_corrects_imbalance():
    assert choose_weighted_track(
        {"metadata": 0, "atas": 0, "contratos": 0},
        {"metadata", "atas", "contratos"},
    ) == "metadata"
    assert choose_weighted_track(
        {"metadata": 14, "atas": 3, "contratos": 3},
        {"metadata", "atas", "contratos"},
    ) == "metadata"
    assert choose_weighted_track(
        {"metadata": 7, "atas": 0, "contratos": 0},
        {"metadata", "atas", "contratos"},
    ) == "atas"
    assert choose_weighted_track(
        {"metadata": 100, "atas": 100, "contratos": 0},
        {"contratos"},
    ) == "contratos"


def test_repeated_wake_reuses_worker_and_later_wake_starts_new_session(sessions):
    _candidate(sessions)
    transport = BlockingTransport()
    coordinator = HydrationCoordinator(
        procurement_acquisition=ProcurementAcquisition(transport),
        session_factory=sessions,
        sleep_fn=lambda _seconds: None,
    )

    first = coordinator.wake(reason="startup")
    assert first.status is HydrationWakeStatus.STARTED
    assert transport.started.wait(2)
    repeated = coordinator.wake(reason="candidate_committed")
    assert repeated.status is HydrationWakeStatus.ALREADY_RUNNING
    assert repeated.session_id == first.session_id
    transport.release.set()
    assert coordinator.wait_for_idle(timeout=2)
    assert len(transport.calls) == 5

    later = coordinator.wake(reason="workspace_opened")
    assert later.session_id != first.session_id
    assert coordinator.wait_for_idle(timeout=2)
    assert coordinator.snapshot().state is HydrationLifecycle.IDLE_COMPLETE
    assert len(transport.calls) == 5


def test_foreground_interrupts_admission_then_background_resumes_to_idle(sessions):
    _candidate(sessions, "ws-priority-171", "ncp-priority-171")
    background_started = threading.Event()
    release_background = threading.Event()
    foreground_started = threading.Event()
    release_foreground = threading.Event()
    next_background_started = threading.Event()

    class PriorityTransport:
        def __init__(self):
            self.calls = []
            self._lock = threading.Lock()

        def fetch(self, numero_controle_pncp, ref):
            with self._lock:
                self.calls.append((numero_controle_pncp, ref.key))
            if ref.kind is ResourceKind.METADATA:
                background_started.set()
                assert release_background.wait(timeout=3)
                return {"objetoCompra": "priority"}
            if ref.kind is ResourceKind.ATA_ENTITIES:
                foreground_started.set()
                assert release_foreground.wait(timeout=3)
                return []
            if ref.kind is ResourceKind.ITEMS:
                next_background_started.set()
                return [{"numeroItem": 1}]
            return []

    transport = PriorityTransport()
    acquisition = ProcurementAcquisition(transport)
    observed_condition = ObservedWaitCondition()
    acquisition._admission._condition = observed_condition
    coordinator = HydrationCoordinator(
        procurement_acquisition=acquisition,
        session_factory=sessions,
        sleep_fn=lambda _seconds: None,
    )
    first = coordinator.wake(
        reason="startup",
        active_workspace_id="ws-priority-171",
    )
    assert first.status is HydrationWakeStatus.STARTED
    assert background_started.wait(timeout=3)

    foreground_errors = []

    def run_foreground():
        try:
            with sessions() as db:
                acquisition.hydrate(
                    db,
                    "ncp-priority-171",
                    [ResourceKind.ATA_ENTITIES],
                    execution_class=ExecutionClass.FOREGROUND,
                )
        except Exception as exc:
            foreground_errors.append(exc)

    foreground = threading.Thread(target=run_foreground)
    foreground.start()
    assert foreground_started.wait(timeout=3)

    repeated = coordinator.wake(
        reason="workspace_opened",
        active_workspace_id="ws-priority-171",
    )
    assert repeated.status is HydrationWakeStatus.ALREADY_RUNNING
    assert repeated.session_id == first.session_id

    release_background.set()
    assert observed_condition.wait_started.wait(timeout=3)
    assert not next_background_started.is_set()

    release_foreground.set()
    assert next_background_started.wait(timeout=3)
    foreground.join(timeout=3)
    assert not foreground.is_alive()
    assert foreground_errors == []
    assert coordinator.wait_for_idle(timeout=3)
    assert coordinator.snapshot().state is HydrationLifecycle.IDLE_COMPLETE

    assert [key for _ncp, key in transport.calls] == [
        "metadata",
        "ata_entities",
        "items",
        "contratacao_files",
        "contrato_entities",
    ]
    with sessions() as db:
        cached = (
            db.query(CacheContratacao)
            .filter_by(numero_controle_pncp="ncp-priority-171")
            .all()
        )
    assert len(cached) == 5
    assert len({row.source_type for row in cached}) == 5


def test_failed_resource_is_deferred_once_per_session_and_recovers_later(sessions):
    _candidate(sessions)
    transport = FailureBarrierTransport()
    coordinator = HydrationCoordinator(
        procurement_acquisition=ProcurementAcquisition(transport),
        session_factory=sessions,
        sleep_fn=lambda _seconds: None,
    )

    first = coordinator.wake(reason="startup")
    assert transport.contrato_started.wait(2)
    repeated = coordinator.wake(reason="workspace_opened")
    assert repeated.session_id == first.session_id
    transport.release_contrato.set()
    assert coordinator.wait_for_idle(timeout=2)
    assert coordinator.snapshot().state is HydrationLifecycle.IDLE_DEFERRED
    assert [key for _ncp, key in transport.calls].count("ata_entities") == 1
    assert "contrato_entities" in [key for _ncp, key in transport.calls]

    transport.fail_atas = False
    later = coordinator.wake(reason="natural_retry")
    assert later.session_id != first.session_id
    assert coordinator.wait_for_idle(timeout=2)
    assert coordinator.snapshot().state is HydrationLifecycle.IDLE_COMPLETE
    assert [key for _ncp, key in transport.calls].count("ata_entities") == 2


def test_active_workspace_change_affects_next_decision(sessions):
    _candidate(sessions, "ws-first", "ncp-first")
    _candidate(sessions, "ws-next", "ncp-next")
    transport = BlockingTransport()
    coordinator = HydrationCoordinator(
        procurement_acquisition=ProcurementAcquisition(transport),
        session_factory=sessions,
        sleep_fn=lambda _seconds: None,
    )

    coordinator.wake(reason="workspace_opened", active_workspace_id="ws-first")
    assert transport.started.wait(2)
    coordinator.wake(reason="workspace_opened", active_workspace_id="ws-next")
    transport.release.set()

    assert coordinator.wait_for_idle(timeout=2)
    assert transport.calls[0] == ("ncp-first", "metadata")
    assert transport.calls[1] == ("ncp-next", "metadata")


def test_new_candidate_committed_during_final_empty_check_is_not_lost(sessions):
    _candidate(sessions, "ws-race", "ncp-existing", rank=1)
    transport = FakeTransport()
    acquisition = FinalScanBarrierAcquisition(transport)
    coordinator = HydrationCoordinator(
        procurement_acquisition=acquisition,
        session_factory=sessions,
        sleep_fn=lambda _seconds: None,
    )

    coordinator.wake(reason="startup", active_workspace_id="ws-race")
    assert acquisition.final_scan_started.wait(2)
    _candidate(sessions, "ws-race", "ncp-arrived-during-idle", rank=2)
    coordinator.wake(reason="candidate_committed")
    acquisition.release_final_scan.set()

    assert coordinator.wait_for_idle(timeout=2)
    assert coordinator.snapshot().state is HydrationLifecycle.IDLE_COMPLETE
    assert "ncp-arrived-during-idle" in {ncp for ncp, _key in transport.calls}


def test_active_workspace_drains_before_inactive_workspace(sessions):
    _candidate(sessions, "ws-inactive", "ncp-inactive")
    _candidate(sessions, "ws-active", "ncp-active")
    transport = FakeTransport()
    coordinator = HydrationCoordinator(
        procurement_acquisition=ProcurementAcquisition(transport),
        session_factory=sessions,
        sleep_fn=lambda _seconds: None,
    )

    coordinator.wake(reason="workspace_opened", active_workspace_id="ws-active")

    assert coordinator.wait_for_idle(timeout=2)
    assert [ncp for ncp, _key in transport.calls[:5]] == ["ncp-active"] * 5
    assert [ncp for ncp, _key in transport.calls[5:]] == ["ncp-inactive"] * 5


def test_focused_candidate_drains_before_the_workspace_natural_order(sessions):
    workspace_id = "ws-focused"
    _candidate(sessions, workspace_id, "ncp-natural-first", rank=1)
    focused_candidate_id = _candidate(
        sessions,
        workspace_id,
        "ncp-focused",
        rank=2,
    )
    transport = FakeTransport()
    coordinator = HydrationCoordinator(
        procurement_acquisition=ProcurementAcquisition(transport),
        session_factory=sessions,
        sleep_fn=lambda _seconds: None,
    )

    coordinator.focus_candidate(workspace_id, focused_candidate_id)
    coordinator.wake(reason="workspace_opened", active_workspace_id=workspace_id)

    assert coordinator.wait_for_idle(timeout=2)
    assert [ncp for ncp, _key in transport.calls[:5]] == ["ncp-focused"] * 5
    assert [ncp for ncp, _key in transport.calls[5:]] == ["ncp-natural-first"] * 5


def test_failed_focused_candidate_yields_to_healthy_workspace_work(sessions):
    workspace_id = "ws-focused-failure"
    focused_candidate_id = _candidate(
        sessions,
        workspace_id,
        "ncp-focused-failure",
        rank=1,
    )
    _candidate(sessions, workspace_id, "ncp-healthy", rank=2)

    class CandidateSpecificFailureTransport(FakeTransport):
        def fetch(self, numero_controle_pncp, ref):
            self.calls.append((numero_controle_pncp, ref.key))
            if numero_controle_pncp == "ncp-focused-failure":
                raise RuntimeError("candidate-specific PNCP failure")
            return []

    transport = CandidateSpecificFailureTransport()
    coordinator = HydrationCoordinator(
        procurement_acquisition=ProcurementAcquisition(transport),
        session_factory=sessions,
        sleep_fn=lambda _seconds: None,
    )

    coordinator.focus_candidate(workspace_id, focused_candidate_id)
    coordinator.wake(reason="workspace_opened", active_workspace_id=workspace_id)

    assert coordinator.wait_for_idle(timeout=2)
    assert transport.calls[:2] == [
        ("ncp-focused-failure", "metadata"),
        ("ncp-healthy", "metadata"),
    ]
    assert [key for ncp, key in transport.calls if ncp == "ncp-healthy"] == [
        "metadata",
        "items",
        "contratacao_files",
        "ata_entities",
        "contrato_entities",
    ]
    assert len(transport.calls) == 10
    assert coordinator.snapshot().state is HydrationLifecycle.IDLE_DEFERRED


def test_focus_switch_affects_next_selection_and_old_close_cannot_clear_it(sessions):
    workspace_id = "ws-focus-switch"
    first_id = _candidate(sessions, workspace_id, "ncp-first", rank=1)
    next_id = _candidate(sessions, workspace_id, "ncp-next", rank=2)
    transport = BlockingTransport()
    coordinator = HydrationCoordinator(
        procurement_acquisition=ProcurementAcquisition(transport),
        session_factory=sessions,
        sleep_fn=lambda _seconds: None,
    )
    coordinator.focus_candidate(workspace_id, first_id)
    first = coordinator.wake(reason="workspace_opened", active_workspace_id=workspace_id)
    assert transport.started.wait(2)
    try:
        coordinator.focus_candidate(workspace_id, next_id)
        assert not coordinator.clear_candidate_focus(workspace_id, first_id)
        assert coordinator.snapshot().session_id == first.session_id
    finally:
        transport.release.set()

    assert coordinator.wait_for_idle(timeout=2)
    assert transport.calls[0] == ("ncp-first", "metadata")
    assert [ncp for ncp, _key in transport.calls[1:6]] == ["ncp-next"] * 5


def test_focus_updates_do_not_restart_idle_or_rearm_deferred_resources(sessions):
    candidate_id = _candidate(sessions)
    transport = FailureBarrierTransport()
    coordinator = HydrationCoordinator(
        procurement_acquisition=ProcurementAcquisition(transport),
        session_factory=sessions,
        sleep_fn=lambda _seconds: None,
    )
    first = coordinator.wake(reason="workspace_opened", active_workspace_id="ws-170")
    assert transport.contrato_started.wait(2)
    try:
        coordinator.focus_candidate("ws-170", candidate_id)
        coordinator.clear_candidate_focus("ws-170", candidate_id)
        coordinator.focus_candidate("ws-170", candidate_id)
    finally:
        transport.release_contrato.set()
    assert coordinator.wait_for_idle(timeout=2)
    assert [key for _ncp, key in transport.calls].count("ata_entities") == 1
    calls = list(transport.calls)
    coordinator.focus_candidate("ws-170", candidate_id)
    assert coordinator.snapshot().state is HydrationLifecycle.IDLE_DEFERRED
    assert coordinator.snapshot().session_id == first.session_id
    assert transport.calls == calls


def test_never_attempted_candidate_wins_tie_over_prior_failure(sessions):
    _candidate(sessions, "ws-tie", "ncp-failed", rank=1)
    _candidate(sessions, "ws-tie", "ncp-new", rank=2)
    metadata_resources = (
        ResourceKind.METADATA,
        ResourceKind.ITEMS,
        ResourceKind.CONTRATACAO_FILES,
    )
    _cache_failure(sessions, "ncp-failed", metadata_resources)
    transport = FakeTransport()
    coordinator = HydrationCoordinator(
        procurement_acquisition=ProcurementAcquisition(transport),
        session_factory=sessions,
        sleep_fn=lambda _seconds: None,
    )

    coordinator.wake(reason="startup", active_workspace_id="ws-tie")

    assert coordinator.wait_for_idle(timeout=2)
    assert transport.calls[0][0] == "ncp-new"


def test_staleness_waits_for_natural_wake_then_refreshes(sessions):
    _candidate(sessions, "ws-stale", "ncp-stale")
    all_resources = (
        ResourceKind.METADATA,
        ResourceKind.ITEMS,
        ResourceKind.CONTRATACAO_FILES,
        ResourceKind.ATA_ENTITIES,
        ResourceKind.CONTRATO_ENTITIES,
    )
    old = datetime.now(timezone.utc) - timedelta(days=91)
    _cache_success(sessions, "ncp-stale", all_resources, fetched_at=old)
    transport = FakeTransport()
    coordinator = HydrationCoordinator(
        procurement_acquisition=ProcurementAcquisition(transport),
        session_factory=sessions,
        sleep_fn=lambda _seconds: None,
    )

    assert coordinator.snapshot().state is HydrationLifecycle.IDLE_COMPLETE
    assert transport.calls == []

    coordinator.wake(reason="workspace_opened", active_workspace_id="ws-stale")

    assert coordinator.wait_for_idle(timeout=2)
    assert len(transport.calls) == 5
    assert coordinator.snapshot().state is HydrationLifecycle.IDLE_COMPLETE


def test_candidate_commit_notifier_runs_only_after_eligible_candidate_is_committed(sessions):
    observed = []

    def notify(workspace_id):
        with sessions() as verification:
            observed.append(
                (
                    workspace_id,
                    verification.query(WorkspaceCandidate)
                    .filter_by(workspace_id=workspace_id)
                    .count(),
                )
            )

    service = WorkspaceCoreService(candidate_commit_notifier=notify)
    with sessions() as db:
        service.create_workspace(
            db,
            descricao_necessidade="notebook",
            criterios={},
        )
        workspace_id = db.query(Workspace.id).scalar()
        service.upsert_candidate_discoveries(
            db,
            workspace_id,
            [
                {
                    "numero_controle_pncp": "ncp-eligible",
                    "tem_resultado": True,
                }
            ],
        )

    assert observed == [(workspace_id, 1)]


@pytest.mark.parametrize(
    ("already_satisfied", "expected_calls"),
    [
        (
            (
                ResourceKind.METADATA,
                ResourceKind.ITEMS,
                ResourceKind.CONTRATACAO_FILES,
            ),
            ["ata_entities", "contrato_entities"],
        ),
        (
            (ResourceKind.ATA_ENTITIES, ResourceKind.CONTRATO_ENTITIES),
            ["metadata", "items", "contratacao_files"],
        ),
    ],
)
def test_exhausted_track_never_blocks_remaining_tracks(
    sessions,
    already_satisfied,
    expected_calls,
):
    _candidate(sessions, "ws-exhausted", "ncp-exhausted")
    _cache_success(sessions, "ncp-exhausted", already_satisfied)
    transport = FakeTransport()
    coordinator = HydrationCoordinator(
        procurement_acquisition=ProcurementAcquisition(transport),
        session_factory=sessions,
        sleep_fn=lambda _seconds: None,
    )

    coordinator.wake(reason="startup")

    assert coordinator.wait_for_idle(timeout=2)
    assert [key for _ncp, key in transport.calls] == expected_calls
    assert coordinator.snapshot().state is HydrationLifecycle.IDLE_COMPLETE


def test_inactive_workspaces_keep_global_recency_order(sessions):
    _candidate(sessions, "ws-older", "ncp-older")
    _candidate(sessions, "ws-newer", "ncp-newer")
    now = datetime.now(timezone.utc)
    with sessions() as db:
        db.query(Workspace).filter_by(id="ws-older").update(
            {Workspace.updated_at: now - timedelta(days=1)}
        )
        db.query(Workspace).filter_by(id="ws-newer").update(
            {Workspace.updated_at: now}
        )
        db.commit()
    transport = FakeTransport()
    coordinator = HydrationCoordinator(
        procurement_acquisition=ProcurementAcquisition(transport),
        session_factory=sessions,
        sleep_fn=lambda _seconds: None,
    )

    coordinator.wake(reason="startup")

    assert coordinator.wait_for_idle(timeout=2)
    assert [ncp for ncp, _key in transport.calls[:5]] == ["ncp-newer"] * 5
    assert [ncp for ncp, _key in transport.calls[5:]] == ["ncp-older"] * 5


def test_global_selection_reads_candidate_and_cache_state_in_bounded_batches(sessions):
    with sessions() as db:
        workspace = Workspace(
            id="ws-batched",
            descricao_necessidade="notebook",
            criterios_json="{}",
        )
        db.add(workspace)
        db.flush()
        db.add_all(
            [
                WorkspaceCandidate(
                    workspace_id=workspace.id,
                    numero_controle_pncp=f"ncp-batched-{index:04d}",
                    tem_resultado=True,
                    es_rank=index,
                )
                for index in range(600)
            ]
        )
        db.commit()

    acquisition = BatchObservedAcquisition(FakeTransport())
    coordinator = HydrationCoordinator(
        procurement_acquisition=acquisition,
        session_factory=sessions,
        sleep_fn=lambda _seconds: None,
    )

    with sessions() as db:
        index = coordinator._ensure_global_selection_index(db)

    assert sum(len(batch) for batch in acquisition.state_batches) == 600
    assert [len(batch) for batch in acquisition.state_batches] == [256, 256, 88]
    assert len(index.groups["ws-batched"]) == 600


def test_candidate_commit_refreshes_only_affected_workspace_in_active_session(sessions):
    _candidate(sessions, "ws-stable", "ncp-stable", rank=1)
    _candidate(sessions, "ws-changed", "ncp-changed-1", rank=1)
    acquisition = BatchObservedAcquisition(FakeTransport())
    coordinator = HydrationCoordinator(
        procurement_acquisition=acquisition,
        session_factory=sessions,
        sleep_fn=lambda _seconds: None,
    )

    with sessions() as db:
        initial = coordinator._ensure_global_selection_index(db)
    assert set(initial.groups) == {"ws-stable", "ws-changed"}

    _candidate(sessions, "ws-changed", "ncp-changed-2", rank=2)
    acquisition.state_batches.clear()
    with coordinator._lock:
        coordinator._state = HydrationLifecycle.DRAINING
        coordinator._session_id = "active-test-session"

    acknowledgement = coordinator.wake(
        reason="candidate_committed",
        candidate_workspace_id="ws-changed",
    )
    assert acknowledgement.status is HydrationWakeStatus.ALREADY_RUNNING

    with sessions() as db:
        refreshed = coordinator._ensure_global_selection_index(db)

    refreshed_ncps = {ncp for batch in acquisition.state_batches for ncp in batch}
    assert refreshed_ncps == {"ncp-changed-1", "ncp-changed-2"}
    assert len(refreshed.groups["ws-stable"]) == 1
    assert len(refreshed.groups["ws-changed"]) == 2
