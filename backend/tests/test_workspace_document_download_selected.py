import json
import threading
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import Settings
from app.db.candidate_decision_models import CandidateDecisionState
from app.db.session import Base
from app.db.workspace_document_export_models import WorkspaceDocumentExport
from app.db.workspace_models import Workspace, WorkspaceCandidate
from app.services.workspace_document_export import (
    DocumentExportLimitExceeded,
    DocumentExportSelectionInvalid,
    WorkspaceDocumentExportService,
    dispatch_pending_export,
)


def test_download_export_default_retention_is_one_week(monkeypatch):
    monkeypatch.delenv("DOWNLOAD_EXPORT_ARTIFACT_TTL_SECONDS", raising=False)
    assert Settings(_env_file=None).DOWNLOAD_EXPORT_ARTIFACT_TTL_SECONDS == 604800
    assert WorkspaceDocumentExportService.DEFAULT_ARTIFACT_TTL_SECONDS == 604800


def test_download_export_backend_settings_accept_overrides(monkeypatch):
    monkeypatch.setenv("DOWNLOAD_EXPORT_MAX_CANDIDATES", "7")
    monkeypatch.setenv("DOWNLOAD_EXPORT_ARTIFACT_TTL_SECONDS", "17")
    monkeypatch.setenv("DOWNLOAD_EXPORT_LEASE_SECONDS", "9")
    configured = Settings(_env_file=None)

    assert configured.DOWNLOAD_EXPORT_MAX_CANDIDATES == 7
    assert configured.DOWNLOAD_EXPORT_ARTIFACT_TTL_SECONDS == 17
    assert configured.DOWNLOAD_EXPORT_LEASE_SECONDS == 9

    with pytest.raises(ValueError):
        Settings(_env_file=None, DOWNLOAD_EXPORT_LEASE_SECONDS=0)


def _session_factory():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    return sessionmaker(bind=engine, expire_on_commit=False)


def _seed_workspace(db, *, workspace_id="workspace-export"):
    workspace = Workspace(
        id=workspace_id,
        descricao_necessidade="Equipamentos",
        criterios_json="{}",
    )
    first = WorkspaceCandidate(
        workspace_id=workspace_id,
        numero_controle_pncp="pncp-1",
        title="Primeiro",
    )
    second = WorkspaceCandidate(
        workspace_id=workspace_id,
        numero_controle_pncp="pncp-2",
        title="Segundo",
    )
    db.add_all([workspace, first, second])
    db.commit()
    return workspace, first, second


def test_selected_export_preserves_explicit_order_deduplicates_and_rejects_noncanonical():
    Session = _session_factory()
    db = Session()
    workspace, first, second = _seed_workspace(db)
    merged = WorkspaceCandidate(
        workspace_id=workspace.id,
        numero_controle_pncp="pncp-merged",
        title="Mesclado",
        merged_into_candidate_id=first.id,
    )
    db.add(merged)
    db.commit()
    service = WorkspaceDocumentExportService(max_candidates=3, enqueue=lambda _job_id: None)

    assert service.resolve_candidate_ids(
        db,
        workspace.id,
        "selected",
        [second.id, first.id, second.id],
    ) == [second.id, first.id]

    with pytest.raises(DocumentExportSelectionInvalid):
        service.resolve_candidate_ids(db, workspace.id, "selected", [merged.id])
    with pytest.raises(DocumentExportLimitExceeded):
        service.resolve_candidate_ids(db, workspace.id, "selected", [1, 2, 3, 4])


def test_analyzed_export_includes_only_completed_canonical_candidates():
    Session = _session_factory()
    db = Session()
    workspace, first, second = _seed_workspace(db)
    merged = WorkspaceCandidate(
        workspace_id=workspace.id,
        numero_controle_pncp="pncp-merged",
        title="Mesclado",
        merged_into_candidate_id=first.id,
    )
    db.add(merged)
    db.commit()
    db.add_all([
        CandidateDecisionState(
            workspace_id=workspace.id,
            candidate_id=first.id,
            analysis_lifecycle="completed",
        ),
        CandidateDecisionState(
            workspace_id=workspace.id,
            candidate_id=second.id,
            analysis_lifecycle="running",
        ),
        CandidateDecisionState(
            workspace_id=workspace.id,
            candidate_id=merged.id,
            analysis_lifecycle="completed",
        ),
    ])
    db.commit()

    service = WorkspaceDocumentExportService(enqueue=lambda _job_id: None)

    assert service.resolve_candidate_ids(db, workspace.id, "analyzed") == [first.id]


def test_active_export_is_reused_and_enqueued_once():
    Session = _session_factory()
    db = Session()
    workspace, first, second = _seed_workspace(db)
    enqueued = []
    service = WorkspaceDocumentExportService(enqueue=enqueued.append)

    first_job, created = service.create_export(
        db,
        workspace.id,
        scope="selected",
        candidate_ids=[first.id, second.id],
    )
    reused_job, reused_created = service.create_export(
        db,
        workspace.id,
        scope="selected",
        candidate_ids=[second.id, first.id],
    )

    assert created is True
    assert reused_created is False
    assert reused_job.id == first_job.id
    assert enqueued == [first_job.id]


def test_active_export_is_reused_across_requested_scopes_for_same_candidates():
    Session = _session_factory()
    db = Session()
    workspace, first, second = _seed_workspace(db)
    db.add_all([
        CandidateDecisionState(
            workspace_id=workspace.id,
            candidate_id=first.id,
            analysis_lifecycle="completed",
        ),
        CandidateDecisionState(
            workspace_id=workspace.id,
            candidate_id=second.id,
            analysis_lifecycle="completed",
        ),
    ])
    db.commit()
    enqueued = []
    service = WorkspaceDocumentExportService(enqueue=enqueued.append)

    selected, created = service.create_export(
        db,
        workspace.id,
        scope="selected",
        candidate_ids=[first.id, second.id],
    )
    analyzed, analyzed_created = service.create_export(db, workspace.id, scope="analyzed")

    assert created is True
    assert analyzed_created is False
    assert analyzed.id == selected.id
    assert analyzed.scope == "selected"
    assert enqueued == [selected.id]


def test_create_export_wake_failure_keeps_pending_job_visible_and_recoverable():
    Session = _session_factory()
    db = Session()
    workspace, first, _second = _seed_workspace(db)
    attempts = []

    def fail_enqueue(job_id):
        attempts.append(job_id)
        raise RuntimeError("queue unavailable")

    service = WorkspaceDocumentExportService(enqueue=fail_enqueue)
    job, created = service.create_export(
        db,
        workspace.id,
        scope="selected",
        candidate_ids=[first.id],
    )

    pending = db.query(WorkspaceDocumentExport).one()
    db.refresh(pending)
    assert created is True
    assert job.id == pending.id
    assert pending.status == "queued"
    assert pending.last_enqueued_at is not None
    assert pending.lease_expires_at is None
    assert pending.recovery_count == 0
    assert attempts == [job.id]

    service.get_export(db, workspace.id, job.id)
    assert pending.status == "queued"
    assert pending.last_enqueued_at is not None
    assert attempts == [job.id]


def test_queued_export_is_rewoken_after_bounded_retry_window():
    Session = _session_factory()
    db = Session()
    workspace, first, _second = _seed_workspace(db)
    enqueued = []
    service = WorkspaceDocumentExportService(
        enqueue=enqueued.append,
        dispatch_claim_seconds=1,
    )
    job, created = service.create_export(
        db,
        workspace.id,
        scope="selected",
        candidate_ids=[first.id],
    )
    assert created is True
    assert enqueued == [job.id]

    persisted = db.get(WorkspaceDocumentExport, job.id)
    persisted.last_enqueued_at = datetime.now(timezone.utc) - timedelta(seconds=2)
    db.commit()

    recovered = service.get_export(db, workspace.id, job.id)
    assert recovered is not None
    assert enqueued == [job.id, job.id]


def test_expired_running_export_status_read_wakes_worker_for_recovery():
    Session = _session_factory()
    db = Session()
    workspace, first, _second = _seed_workspace(db)
    enqueued = []
    service = WorkspaceDocumentExportService(
        enqueue=enqueued.append,
        dispatch_claim_seconds=1,
    )
    job, created = service.create_export(
        db,
        workspace.id,
        scope="selected",
        candidate_ids=[first.id],
    )
    assert created is True
    enqueued.clear()

    persisted = db.get(WorkspaceDocumentExport, job.id)
    persisted.status = "running"
    persisted.run_token = "11111111-2222-3333-4444-555555555555"
    persisted.lease_expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    persisted.last_enqueued_at = datetime.now(timezone.utc) - timedelta(seconds=2)
    db.commit()

    recovered = service.get_export(db, workspace.id, job.id)

    assert recovered is not None
    assert recovered.status == "running"
    assert enqueued == [job.id]
    db.refresh(persisted)
    assert persisted.last_enqueued_at > datetime.now() - timedelta(seconds=1)


def test_dispatch_does_not_overwrite_consumer_that_finishes_first():
    Session = _session_factory()
    job_id, _rows = _seed_export_job(Session, candidates=1)

    def enqueue_and_finish(_job_id):
        consumer_db = Session()
        try:
            job = consumer_db.get(WorkspaceDocumentExport, job_id)
            job.status = "completed"
            job.completed_at = datetime.now(timezone.utc)
            job.lease_expires_at = None
            consumer_db.commit()
        finally:
            consumer_db.close()

    db = Session()
    assert dispatch_pending_export(
        db,
        job_id,
        enqueue=enqueue_and_finish,
        claim_seconds=30,
    ) is True
    db.close()

    verify = Session()
    finished = verify.get(WorkspaceDocumentExport, job_id)
    assert finished.status == "completed"
    assert finished.last_enqueued_at is not None
    assert finished.lease_expires_at is None
    verify.close()


def test_dispatch_does_not_hold_sqlalchemy_transaction_during_enqueue():
    Session = _session_factory()
    job_id, _rows = _seed_export_job(Session, candidates=1)
    db = Session()

    def assert_idle_transaction(_job_id):
        assert db.in_transaction() is False

    try:
        assert dispatch_pending_export(
            db,
            job_id,
            enqueue=assert_idle_transaction,
            claim_seconds=30,
        ) is True
    finally:
        db.close()


def _seed_export_job(Session, *, scope="selected", candidates=2):
    db = Session()
    workspace = Workspace(
        id="workspace-worker",
        descricao_necessidade="Equipamentos",
        criterios_json="{}",
    )
    rows = [
        WorkspaceCandidate(
            workspace_id=workspace.id,
            numero_controle_pncp=f"pncp-{index}",
            title=f"Candidato {index}",
        )
        for index in range(1, candidates + 1)
    ]
    db.add_all([workspace, *rows])
    db.commit()
    job = WorkspaceDocumentExport(
        workspace_id=workspace.id,
        scope=scope,
        candidate_ids_json=json.dumps([row.id for row in rows]),
        candidate_signature="test-signature",
        status="queued",
        candidate_total=len(rows),
    )
    db.add(job)
    db.commit()
    job_id = job.id
    db.close()
    return job_id, rows


def test_concurrent_pending_dispatchers_send_once(tmp_path):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'dispatch.db'}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine, expire_on_commit=False)
    job_id, _rows = _seed_export_job(Session, candidates=1)
    entered = threading.Event()
    release = threading.Event()
    enqueued = []
    results = []

    def slow_enqueue(_job_id):
        enqueued.append(_job_id)
        entered.set()
        assert release.wait(timeout=3)

    def first_dispatch():
        db = Session()
        try:
            results.append(dispatch_pending_export(
                db,
                job_id,
                enqueue=slow_enqueue,
                claim_seconds=30,
            ))
        finally:
            db.close()

    thread = threading.Thread(target=first_dispatch)
    thread.start()
    assert entered.wait(timeout=3)
    db = Session()
    try:
        second = dispatch_pending_export(
            db,
            job_id,
            enqueue=enqueued.append,
            claim_seconds=30,
        )
    finally:
        db.close()
    release.set()
    thread.join(timeout=3)

    assert second is False
    assert results == [True]
    assert enqueued == [job_id]
