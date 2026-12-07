import importlib
import json
import os
import threading
import time
import zipfile
from datetime import datetime, timedelta, timezone

import pytest
from huey.contrib.sql_huey import SqlHuey
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import Settings, settings
from app.db.candidate_decision_models import CandidateDecisionState
from app.db.models import CacheArquivo
from app.db.session import Base
from app.db.workspace_document_export_models import WorkspaceDocumentExport
from app.db.workspace_models import Workspace, WorkspaceCandidate
from app.procurement import DocumentSizeLimitExceeded
from app.services.workspace_document_export import (
    DocumentExportQueueUnavailable,
    DocumentExportLimitExceeded,
    DocumentExportSelectionInvalid,
    WorkspaceDocumentExportService,
    dispatch_pending_export,
)


def test_download_export_default_retention_is_one_week(monkeypatch):
    monkeypatch.delenv("DOWNLOAD_EXPORT_ARTIFACT_TTL_SECONDS", raising=False)
    assert Settings(_env_file=None).DOWNLOAD_EXPORT_ARTIFACT_TTL_SECONDS == 604800
    assert WorkspaceDocumentExportService.DEFAULT_ARTIFACT_TTL_SECONDS == 604800


def test_download_export_settings_accept_overrides_and_validate_relations(monkeypatch):
    monkeypatch.setenv("DOWNLOAD_EXPORT_MAX_CANDIDATES", "7")
    monkeypatch.setenv("DOWNLOAD_EXPORT_MAX_DOCUMENT_BYTES", "100")
    monkeypatch.setenv("DOWNLOAD_EXPORT_MAX_PACKAGE_BYTES", "250")
    monkeypatch.setenv("DOWNLOAD_EXPORT_ARTIFACT_TTL_SECONDS", "17")
    monkeypatch.setenv("DOWNLOAD_EXPORT_LEASE_SECONDS", "9")
    monkeypatch.setenv("DOWNLOAD_EXPORT_CLEANUP_INTERVAL_SECONDS", "4")
    configured = Settings(_env_file=None)

    assert configured.DOWNLOAD_EXPORT_MAX_CANDIDATES == 7
    assert configured.DOWNLOAD_EXPORT_MAX_DOCUMENT_BYTES == 100
    assert configured.DOWNLOAD_EXPORT_MAX_PACKAGE_BYTES == 250
    assert configured.DOWNLOAD_EXPORT_ARTIFACT_TTL_SECONDS == 17
    assert configured.DOWNLOAD_EXPORT_LEASE_SECONDS == 9
    assert configured.DOWNLOAD_EXPORT_CLEANUP_INTERVAL_SECONDS == 4

    with pytest.raises(ValueError):
        Settings(_env_file=None, DOWNLOAD_EXPORT_LEASE_SECONDS=0)
    with pytest.raises(ValueError):
        Settings(
            _env_file=None,
            DOWNLOAD_EXPORT_MAX_DOCUMENT_BYTES=200,
            DOWNLOAD_EXPORT_MAX_PACKAGE_BYTES=100,
        )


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


def test_create_export_enqueue_failure_keeps_pending_delivery_recoverable():
    Session = _session_factory()
    db = Session()
    workspace, first, _second = _seed_workspace(db)

    def fail_enqueue(_job_id):
        raise RuntimeError("queue unavailable")

    service = WorkspaceDocumentExportService(enqueue=fail_enqueue)
    with pytest.raises(DocumentExportQueueUnavailable):
        service.create_export(
            db,
            workspace.id,
            scope="selected",
            candidate_ids=[first.id],
        )

    pending = db.query(WorkspaceDocumentExport).one()
    assert pending.status == "queued"
    assert pending.last_enqueued_at is None
    assert pending.lease_expires_at is None
    assert pending.recovery_count == 0


def test_dispatch_ack_does_not_overwrite_consumer_that_finishes_first():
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
    assert finished.last_enqueued_at is None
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


class _FilesResult:
    def __init__(self, files, *, state="fresh", errors=None):
        self.files = files
        self.state = state
        self.errors = errors or {}


class _FileService:
    def __init__(self, results):
        self.results = results

    def list_files(self, _db, numero_controle_pncp, **_kwargs):
        return self.results[numero_controle_pncp]

    @staticmethod
    def document_ref(numero_controle_pncp, item):
        return numero_controle_pncp, item["id"]


class _Stager:
    def __init__(self, payloads, *, fail_refs=()):
        self.payloads = payloads
        self.fail_refs = set(fail_refs)

    def materialize(self, ref, *, directory, max_bytes):
        if ref in self.fail_refs:
            raise RuntimeError("PNCP unavailable")
        payload = self.payloads[ref]
        if len(payload) > max_bytes:
            raise DocumentSizeLimitExceeded("too large")
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / f"{ref[1]}.source"
        path.write_bytes(payload)
        return path, len(payload)


def _load_worker_module(monkeypatch):
    monkeypatch.setattr(settings, "DATABASE_URL", "sqlite:///:memory:")
    return importlib.import_module("app.workers.document_export_tasks")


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


def test_worker_builds_one_flat_folder_zip_without_touching_procurement_cache(tmp_path, monkeypatch):
    worker = _load_worker_module(monkeypatch)
    Session = _session_factory()
    job_id, rows = _seed_export_job(Session)
    monkeypatch.setattr(worker, "SessionLocal", Session)
    files = _FileService({
        row.numero_controle_pncp: _FilesResult([
            {
                "id": index,
                "titulo": f"documento-{index}.pdf",
                "source_type": "compra",
                "source_entity_id": row.numero_controle_pncp,
                "pncp_document_id": index,
            }
        ])
        for index, row in enumerate(rows, start=1)
    })
    stager = _Stager({
        (row.numero_controle_pncp, index): f"payload-{index}".encode()
        for index, row in enumerate(rows, start=1)
    })

    worker.process_document_export(
        job_id,
        file_service=files,
        stager=stager,
        storage_root=tmp_path,
    )

    db = Session()
    job = db.get(WorkspaceDocumentExport, job_id)
    assert job.status == "completed"
    assert job.candidate_completed == 2
    assert job.file_completed == 2
    assert db.query(CacheArquivo).count() == 0
    archive_path = worker.artifact_path(job.artifact_key, storage_root=tmp_path)
    with zipfile.ZipFile(archive_path) as archive:
        names = archive.namelist()
        assert names == [
            "cand_1_pncp-1/1_documento-1.pdf",
            "cand_2_pncp-2/2_documento-2.pdf",
        ]
        assert not any(name.endswith(".zip") for name in names)
    assert not (tmp_path / "staging" / job_id).exists()


def test_worker_keeps_successful_files_and_marks_partial_with_manifest(tmp_path, monkeypatch):
    worker = _load_worker_module(monkeypatch)
    Session = _session_factory()
    job_id, rows = _seed_export_job(Session, candidates=1)
    monkeypatch.setattr(worker, "SessionLocal", Session)
    ncp = rows[0].numero_controle_pncp
    files = _FileService({
        ncp: _FilesResult([
            {"id": 1, "titulo": "falha.pdf"},
            {"id": 2, "titulo": "ok.pdf"},
        ])
    })
    stager = _Stager(
        {(ncp, 2): b"ok"},
        fail_refs={(ncp, 1)},
    )

    worker.process_document_export(
        job_id,
        file_service=files,
        stager=stager,
        storage_root=tmp_path,
    )

    db = Session()
    job = db.get(WorkspaceDocumentExport, job_id)
    assert job.status == "completed_partial"
    assert job.omitted_count == 1
    with zipfile.ZipFile(worker.artifact_path(job.artifact_key, storage_root=tmp_path)) as archive:
        assert "cand_1_pncp-1/2_ok.pdf" in archive.namelist()
        assert "omitted_files.json" in archive.namelist()
        omitted = json.loads(archive.read("omitted_files.json"))["omitted_files"]
        assert len(omitted) == 1
        assert omitted[0]["id"] == 1
        assert "PNCP" in omitted[0]["reason"]


def test_worker_fails_when_document_discovery_exhausts_pncp_retries(tmp_path, monkeypatch):
    worker = _load_worker_module(monkeypatch)
    Session = _session_factory()
    job_id, rows = _seed_export_job(Session, candidates=1)
    monkeypatch.setattr(worker, "SessionLocal", Session)
    files = _FileService({
        rows[0].numero_controle_pncp: _FilesResult(
            [],
            state="failed",
            errors={"contratacao_files": "timeout"},
        )
    })

    worker.process_document_export(
        job_id,
        file_service=files,
        stager=_Stager({}),
        storage_root=tmp_path,
    )

    db = Session()
    job = db.get(WorkspaceDocumentExport, job_id)
    assert job.status == "failed"
    assert "PNCP" in job.error
    assert job.artifact_key is None


def test_worker_fails_explicitly_when_package_budget_is_exceeded(tmp_path, monkeypatch):
    worker = _load_worker_module(monkeypatch)
    Session = _session_factory()
    job_id, rows = _seed_export_job(Session, candidates=1)
    monkeypatch.setattr(worker, "SessionLocal", Session)
    ncp = rows[0].numero_controle_pncp
    files = _FileService({ncp: _FilesResult([{"id": 1, "titulo": "grande.pdf"}])})
    stager = _Stager({(ncp, 1): b"0123456789"})

    worker.process_document_export(
        job_id,
        file_service=files,
        stager=stager,
        storage_root=tmp_path,
        max_document_bytes=10,
        max_package_bytes=5,
    )

    db = Session()
    job = db.get(WorkspaceDocumentExport, job_id)
    assert job.status == "failed"
    assert "limite" in job.error.lower()
    assert job.artifact_key is None


def test_duplicate_worker_task_only_one_attempt_can_claim(monkeypatch):
    worker = _load_worker_module(monkeypatch)
    Session = _session_factory()
    job_id, _rows = _seed_export_job(Session, candidates=1)
    monkeypatch.setattr(worker, "SessionLocal", Session)

    first = worker._claim_job(job_id, lease_seconds=30)
    second = worker._claim_job(job_id, lease_seconds=30)

    assert first is not None
    assert second is None


def test_stale_running_job_is_requeued_once_and_old_attempt_is_fenced(monkeypatch):
    worker = _load_worker_module(monkeypatch)
    Session = _session_factory()
    job_id, rows = _seed_export_job(Session, candidates=1)
    monkeypatch.setattr(worker, "SessionLocal", Session)
    enqueued = []
    monkeypatch.setattr(worker, "enqueue_document_export", enqueued.append)
    old_token = "11111111-1111-1111-1111-111111111111"
    db = Session()
    job = db.get(WorkspaceDocumentExport, job_id)
    job.status = "running"
    job.run_token = old_token
    job.lease_expires_at = worker._utcnow() - timedelta(seconds=1)
    db.commit()
    db.close()

    assert worker.reconcile_document_exports() == 1
    assert enqueued == [job_id]
    assert worker.reconcile_document_exports() == 0
    assert enqueued == [job_id]

    db = Session()
    recovered = db.get(WorkspaceDocumentExport, job_id)
    assert recovered.status == "queued"
    assert recovered.run_token is None
    assert recovered.recovery_count == 1
    db.close()

    assert worker._mark_failed(job_id, old_token, "late failure") is False
    stale_attempt = worker.ExportAttempt(
        job_id=job_id,
        run_token=old_token,
        workspace_id="workspace-worker",
        scope="selected",
        candidate_ids=(rows[0].id,),
        candidates={rows[0].id: rows[0].numero_controle_pncp},
    )
    assert worker._publish_ready(
        stale_attempt,
        partial=False,
        artifact_key=f"{job_id}_{old_token}.zip",
        filename="late.zip",
        source_bytes=1,
        omitted_count=0,
        artifact_ttl_seconds=30,
    ) is False


def test_running_job_without_lease_is_recovered_as_stale(monkeypatch):
    worker = _load_worker_module(monkeypatch)
    Session = _session_factory()
    job_id, _rows = _seed_export_job(Session, candidates=1)
    monkeypatch.setattr(worker, "SessionLocal", Session)
    enqueued = []
    monkeypatch.setattr(worker, "enqueue_document_export", enqueued.append)
    db = Session()
    job = db.get(WorkspaceDocumentExport, job_id)
    job.status = "running"
    job.run_token = None
    job.lease_expires_at = None
    db.commit()
    db.close()

    assert worker.reconcile_document_exports() == 1
    assert enqueued == [job_id]
    db = Session()
    recovered = db.get(WorkspaceDocumentExport, job_id)
    assert recovered.status == "queued"
    assert recovered.recovery_count == 1
    db.close()


def test_queued_job_without_message_is_reconciled_idempotently(monkeypatch):
    worker = _load_worker_module(monkeypatch)
    Session = _session_factory()
    job_id, _rows = _seed_export_job(Session, candidates=1)
    monkeypatch.setattr(worker, "SessionLocal", Session)
    enqueued = []
    monkeypatch.setattr(worker, "enqueue_document_export", enqueued.append)

    assert worker.reconcile_document_exports() == 1
    assert worker.reconcile_document_exports() == 0
    assert enqueued == [job_id]
    db = Session()
    pending = db.get(WorkspaceDocumentExport, job_id)
    assert pending.last_enqueued_at is not None
    assert pending.recovery_count == 0
    db.close()


def test_confirmed_queued_job_waits_across_old_leases_and_repeated_startups(monkeypatch):
    worker = _load_worker_module(monkeypatch)
    Session = _session_factory()
    job_id, _rows = _seed_export_job(Session, candidates=1)
    monkeypatch.setattr(worker, "SessionLocal", Session)
    enqueued = []
    monkeypatch.setattr(worker, "enqueue_document_export", enqueued.append)
    db = Session()
    job = db.get(WorkspaceDocumentExport, job_id)
    job.last_enqueued_at = worker._utcnow() - timedelta(
        seconds=settings.DOWNLOAD_EXPORT_LEASE_SECONDS * 20
    )
    job.recovery_count = worker.MAX_RECOVERY_ATTEMPTS - 1
    db.commit()
    db.close()

    for _ in range(worker.MAX_RECOVERY_ATTEMPTS + 3):
        assert worker.reconcile_document_exports(startup=True) == 0
        assert worker.reconcile_document_exports() == 0

    assert enqueued == []
    db = Session()
    waiting = db.get(WorkspaceDocumentExport, job_id)
    assert waiting.status == "queued"
    assert waiting.recovery_count == worker.MAX_RECOVERY_ATTEMPTS - 1
    db.close()


def test_confirmed_queued_job_can_execute_normally_after_long_wait(tmp_path, monkeypatch):
    worker = _load_worker_module(monkeypatch)
    Session = _session_factory()
    job_id, rows = _seed_export_job(Session, candidates=1)
    monkeypatch.setattr(worker, "SessionLocal", Session)
    ncp = rows[0].numero_controle_pncp
    db = Session()
    job = db.get(WorkspaceDocumentExport, job_id)
    job.last_enqueued_at = worker._utcnow() - timedelta(
        seconds=settings.DOWNLOAD_EXPORT_LEASE_SECONDS * 20
    )
    db.commit()
    db.close()

    worker.process_document_export(
        job_id,
        file_service=_FileService({ncp: _FilesResult([{"id": 1, "titulo": "ok.pdf"}])}),
        stager=_Stager({(ncp, 1): b"ok"}),
        storage_root=tmp_path,
    )

    db = Session()
    finished = db.get(WorkspaceDocumentExport, job_id)
    assert finished.status == "completed"
    assert finished.recovery_count == 0
    db.close()


def test_pending_delivery_recovers_after_dispatcher_crash_before_enqueue(monkeypatch):
    worker = _load_worker_module(monkeypatch)
    Session = _session_factory()
    job_id, _rows = _seed_export_job(Session, candidates=1)
    monkeypatch.setattr(worker, "SessionLocal", Session)
    enqueued = []
    monkeypatch.setattr(worker, "enqueue_document_export", enqueued.append)
    db = Session()
    job = db.get(WorkspaceDocumentExport, job_id)
    job.lease_expires_at = worker._utcnow() - timedelta(seconds=1)
    db.commit()
    db.close()

    assert worker.reconcile_document_exports(startup=True) == 1
    assert enqueued == [job_id]
    db = Session()
    recovered = db.get(WorkspaceDocumentExport, job_id)
    assert recovered.last_enqueued_at is not None
    assert recovered.lease_expires_at is None
    assert recovered.recovery_count == 0
    db.close()


def test_pending_delivery_after_enqueue_before_ack_allows_one_bounded_duplicate(monkeypatch):
    worker = _load_worker_module(monkeypatch)
    Session = _session_factory()
    job_id, _rows = _seed_export_job(Session, candidates=1)
    monkeypatch.setattr(worker, "SessionLocal", Session)
    enqueued = [job_id]  # original message reached Huey before the producer crashed.
    monkeypatch.setattr(worker, "enqueue_document_export", enqueued.append)
    db = Session()
    job = db.get(WorkspaceDocumentExport, job_id)
    job.lease_expires_at = worker._utcnow() + timedelta(seconds=30)
    db.commit()
    db.close()

    assert worker.reconcile_document_exports(startup=True) == 0
    assert enqueued == [job_id]

    db = Session()
    job = db.get(WorkspaceDocumentExport, job_id)
    job.lease_expires_at = worker._utcnow() - timedelta(seconds=1)
    db.commit()
    db.close()

    assert worker.reconcile_document_exports() == 1
    assert enqueued == [job_id, job_id]
    for _ in range(3):
        assert worker.reconcile_document_exports(startup=True) == 0
    assert enqueued == [job_id, job_id]


def test_failed_pending_delivery_releases_claim_without_spending_recovery(monkeypatch):
    worker = _load_worker_module(monkeypatch)
    Session = _session_factory()
    job_id, _rows = _seed_export_job(Session, candidates=1)
    monkeypatch.setattr(worker, "SessionLocal", Session)

    def fail_enqueue(_job_id):
        raise RuntimeError("queue unavailable")

    monkeypatch.setattr(worker, "enqueue_document_export", fail_enqueue)
    assert worker.reconcile_document_exports() == 0
    db = Session()
    pending = db.get(WorkspaceDocumentExport, job_id)
    assert pending.status == "queued"
    assert pending.last_enqueued_at is None
    assert pending.lease_expires_at is None
    assert pending.recovery_count == 0
    db.close()

    enqueued = []
    monkeypatch.setattr(worker, "enqueue_document_export", enqueued.append)
    assert worker.reconcile_document_exports() == 1
    assert enqueued == [job_id]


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


def test_sqlhuey_keeps_message_pending_until_dequeue(tmp_path):
    database_path = tmp_path / "huey.db"
    huey = SqlHuey(
        "document-export-p1",
        database="sqlite:///" + database_path.as_posix(),
        results=False,
    )

    @huey.task()
    def queued_task(job_id):
        return job_id

    try:
        queued_task("job-1")
        assert huey.pending_count() == 1
        task = huey.dequeue()
        assert task.args == ("job-1",)
        assert huey.pending_count() == 0
    finally:
        huey.storage.close()


def test_recovery_is_bounded_and_eventually_fails(monkeypatch):
    worker = _load_worker_module(monkeypatch)
    Session = _session_factory()
    job_id, _rows = _seed_export_job(Session, candidates=1)
    monkeypatch.setattr(worker, "SessionLocal", Session)
    db = Session()
    job = db.get(WorkspaceDocumentExport, job_id)
    job.status = "running"
    job.run_token = "22222222-2222-2222-2222-222222222222"
    job.lease_expires_at = worker._utcnow() - timedelta(seconds=1)
    job.recovery_count = worker.MAX_RECOVERY_ATTEMPTS
    db.commit()
    db.close()

    assert worker.reconcile_document_exports() == 0
    db = Session()
    failed = db.get(WorkspaceDocumentExport, job_id)
    assert failed.status == "failed"
    assert "recuperação" in failed.error
    db.close()


def test_periodic_cleanup_removes_artifact_even_when_row_is_already_expired(tmp_path, monkeypatch):
    worker = _load_worker_module(monkeypatch)
    Session = _session_factory()
    job_id, _rows = _seed_export_job(Session, candidates=1)
    monkeypatch.setattr(worker, "SessionLocal", Session)
    token = "33333333-3333-3333-3333-333333333333"
    key = f"{job_id}_{token}.zip"
    path = worker.artifact_path(key, storage_root=tmp_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"zip")
    db = Session()
    job = db.get(WorkspaceDocumentExport, job_id)
    job.status = "expired"
    job.artifact_key = key
    job.expires_at = worker._utcnow() - timedelta(seconds=1)
    db.commit()
    db.close()

    assert worker.cleanup_expired_artifacts(storage_root=tmp_path) == 1
    assert not path.exists()
    db = Session()
    assert db.get(WorkspaceDocumentExport, job_id).status == "expired"
    db.close()


def test_cleanup_removes_old_orphaned_attempts_and_preserves_current_attempt(tmp_path, monkeypatch):
    worker = _load_worker_module(monkeypatch)
    Session = _session_factory()
    job_id, _rows = _seed_export_job(Session, candidates=1)
    monkeypatch.setattr(worker, "SessionLocal", Session)
    attempt = worker._claim_job(job_id, lease_seconds=30)
    stale_token = "33333333-3333-3333-3333-333333333333"
    stale = tmp_path / "staging" / job_id / stale_token
    active = tmp_path / "staging" / job_id / attempt.run_token
    stale.mkdir(parents=True)
    active.mkdir(parents=True)
    (stale / "source").write_bytes(b"stale")
    (active / "source").write_bytes(b"active")
    orphan = worker.artifact_path(f"{job_id}_{stale_token}.zip", storage_root=tmp_path)
    orphan.parent.mkdir(parents=True)
    orphan.write_bytes(b"orphan")
    partial = orphan.with_suffix(".zip.partial")
    partial.write_bytes(b"partial")
    current = worker.artifact_path(f"{job_id}_{attempt.run_token}.zip", storage_root=tmp_path)
    current.write_bytes(b"current")
    old = worker._utcnow().timestamp() - worker.settings.DOWNLOAD_EXPORT_ARTIFACT_TTL_SECONDS - 60
    for path in (stale, active, orphan, partial, current):
        os.utime(path, (old, old))

    assert worker.cleanup_expired_artifacts(storage_root=tmp_path) == 3
    assert not stale.exists()
    assert not orphan.exists()
    assert not partial.exists()
    assert active.exists()
    assert current.exists()


def test_ready_publication_uses_effective_ttl(monkeypatch):
    worker = _load_worker_module(monkeypatch)
    Session = _session_factory()
    job_id, _rows = _seed_export_job(Session, candidates=1)
    monkeypatch.setattr(worker, "SessionLocal", Session)
    attempt = worker._claim_job(job_id, lease_seconds=30)
    assert attempt is not None

    assert worker._publish_ready(
        attempt,
        partial=False,
        artifact_key=f"{job_id}_{attempt.run_token}.zip",
        filename="workspace_documentos.zip",
        source_bytes=12,
        omitted_count=0,
        artifact_ttl_seconds=17,
    ) is True
    db = Session()
    ready = db.get(WorkspaceDocumentExport, job_id)
    assert ready.status == "completed"
    assert (ready.expires_at - ready.completed_at).total_seconds() == pytest.approx(17)
    db.close()


def test_worker_process_consumes_configured_artifact_ttl(tmp_path, monkeypatch):
    worker = _load_worker_module(monkeypatch)
    Session = _session_factory()
    job_id, rows = _seed_export_job(Session, candidates=1)
    monkeypatch.setattr(worker, "SessionLocal", Session)
    monkeypatch.setattr(worker.settings, "DOWNLOAD_EXPORT_ARTIFACT_TTL_SECONDS", 17)
    ncp = rows[0].numero_controle_pncp

    worker.process_document_export(
        job_id,
        file_service=_FileService({ncp: _FilesResult([{"id": 1, "titulo": "ok.pdf"}])}),
        stager=_Stager({(ncp, 1): b"ok"}),
        storage_root=tmp_path,
    )

    db = Session()
    ready = db.get(WorkspaceDocumentExport, job_id)
    assert ready.status == "completed"
    assert (ready.expires_at - ready.completed_at).total_seconds() == pytest.approx(17)
    db.close()


def test_real_procurement_discovery_releases_cache_connection_before_transport(tmp_path):
    from app.procurement import ProcurementAcquisition, ProcurementFileService
    from app.procurement.acquisition import ExecutionClass

    engine = create_engine(f"sqlite:///{tmp_path / 'discovery.db'}")
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    calls = []

    class Transport:
        def fetch(self, ncp, ref):
            calls.append(ref.key)
            assert engine.pool.checkedout() == 0
            return []

    service = ProcurementFileService(ProcurementAcquisition(Transport()))
    with Session() as db:
        result = service.list_files(
            db, "80881915000192-1-000044/2026",
            execution_class=ExecutionClass.BACKGROUND,
        )
        assert not db.in_transaction()
    assert len(calls) == 3
    assert not result.errors
    assert engine.pool.checkedout() == 0
    engine.dispose()


def test_worker_remote_discovery_starts_with_idle_caller_session(tmp_path, monkeypatch):
    worker = _load_worker_module(monkeypatch)
    Session = _session_factory()
    job_id, rows = _seed_export_job(Session, candidates=1)
    monkeypatch.setattr(worker, "SessionLocal", Session)
    ncp = rows[0].numero_controle_pncp

    class _TransactionCheckingFiles(_FileService):
        def list_files(self, db, numero_controle_pncp, **kwargs):
            assert db.in_transaction() is False
            return super().list_files(db, numero_controle_pncp, **kwargs)

    worker.process_document_export(
        job_id,
        file_service=_TransactionCheckingFiles({
            ncp: _FilesResult([{"id": 1, "titulo": "ok.pdf"}]),
        }),
        stager=_Stager({(ncp, 1): b"ok"}),
        storage_root=tmp_path,
    )

    db = Session()
    assert db.get(WorkspaceDocumentExport, job_id).status == "completed"
    db.close()


def test_heartbeat_keeps_attempt_alive_during_io_longer_than_lease(tmp_path, monkeypatch):
    worker = _load_worker_module(monkeypatch)
    engine = create_engine(
        f"sqlite:///{tmp_path / 'heartbeat.db'}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine, expire_on_commit=False)
    job_id, rows = _seed_export_job(Session, candidates=1)
    monkeypatch.setattr(worker, "SessionLocal", Session)
    ncp = rows[0].numero_controle_pncp

    class _SlowStager(_Stager):
        def materialize(self, *args, **kwargs):
            time.sleep(1.25)
            return super().materialize(*args, **kwargs)

    worker.process_document_export(
        job_id,
        file_service=_FileService({ncp: _FilesResult([{"id": 1, "titulo": "slow.pdf"}])}),
        stager=_SlowStager({(ncp, 1): b"slow"}),
        storage_root=tmp_path,
        lease_seconds=1,
        heartbeat_max_seconds=10,
    )

    db = Session()
    assert db.get(WorkspaceDocumentExport, job_id).status == "completed"
    db.close()


def test_cleanup_does_not_touch_current_running_attempt_artifact(tmp_path, monkeypatch):
    worker = _load_worker_module(monkeypatch)
    Session = _session_factory()
    job_id, _rows = _seed_export_job(Session, candidates=1)
    monkeypatch.setattr(worker, "SessionLocal", Session)
    token = "44444444-4444-4444-4444-444444444444"
    key = f"{job_id}_{token}.zip"
    path = worker.artifact_path(key, storage_root=tmp_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"active")
    db = Session()
    job = db.get(WorkspaceDocumentExport, job_id)
    job.status = "running"
    job.run_token = token
    job.lease_expires_at = worker._utcnow() + timedelta(seconds=30)
    job.artifact_key = key
    job.expires_at = worker._utcnow() - timedelta(seconds=1)
    db.commit()
    db.close()

    assert worker.cleanup_expired_artifacts(storage_root=tmp_path) == 0
    assert path.exists()


def test_huey_periodic_maintenance_is_registered_and_honors_interval(monkeypatch):
    worker = _load_worker_module(monkeypatch)
    registered = worker.huey._registry._periodic_tasks
    assert any(task.__name__ == "maintain_document_exports" for task in registered)
    assert all(callable(task.validate_datetime) for task in registered)

    monkeypatch.setattr(worker.settings, "DOWNLOAD_EXPORT_CLEANUP_INTERVAL_SECONDS", 10)
    assert worker._maintenance_due(datetime.fromtimestamp(120, tz=timezone.utc)) is True
    assert worker._maintenance_due(datetime.fromtimestamp(121, tz=timezone.utc)) is False


def test_worker_entrypoint_keeps_huey_periodic_scheduler_enabled(monkeypatch):
    worker = _load_worker_module(monkeypatch)
    entrypoint = importlib.import_module("app.workers.document_export_entrypoint")
    monkeypatch.setattr(entrypoint, "reconcile_document_exports", lambda **_kwargs: 0)
    monkeypatch.setattr(entrypoint, "cleanup_expired_artifacts", lambda: 0)
    monkeypatch.setattr(entrypoint.signal, "signal", lambda *_args: None)

    commands = []

    class _Process:
        def __init__(self, command):
            self.command = command
            self._returncode = 0

        def poll(self):
            return self._returncode

        def terminate(self):
            self._returncode = 0

        def kill(self):
            self._returncode = 0

    def fake_popen(command):
        commands.append(command)
        return _Process(command)

    monkeypatch.setattr(entrypoint.subprocess, "Popen", fake_popen)
    assert entrypoint.main() == 0
    huey_command = next(command for command in commands if "huey.bin.huey_consumer" in command)
    assert "-n" not in huey_command
