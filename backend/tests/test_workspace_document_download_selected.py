import importlib
import json
import zipfile

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import settings
from app.db.candidate_decision_models import CandidateDecisionState
from app.db.models import CacheArquivo
from app.db.session import Base
from app.db.workspace_document_export_models import WorkspaceDocumentExport
from app.db.workspace_models import Workspace, WorkspaceCandidate
from app.procurement import DocumentSizeLimitExceeded
from app.services.workspace_document_export import (
    DocumentExportLimitExceeded,
    DocumentExportSelectionInvalid,
    WorkspaceDocumentExportService,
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
