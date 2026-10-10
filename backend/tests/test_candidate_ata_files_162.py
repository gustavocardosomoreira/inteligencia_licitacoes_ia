from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.api.execution_dependencies import get_execution_context
from app.api.workspace_endpoints import get_candidate_dossier_cases
from app.candidate_dossier import CandidateDossierCases
from app.db.session import get_db
from app.db.models import Base
from app.db.workspace_models import CandidateDiscoveryOccurrence, Workspace, WorkspaceCandidate
from app.candidate_dossier import CandidateDossierNotFound
from app.procurement import (
    ProcurementAcquisition,
    ProcurementFileService,
    ResourceKind,
)
from app.workspace_core import ExecutionContext


ROOT_NCP = "80881915000192-1-000044/2026"
ATA_A = "80881915000192-1-000044/2026-000001"
ATA_B = "80881915000192-1-000044/2026-000002"


class FakeTransport:
    def __init__(self, responses):
        self.responses = responses
        self.calls = []

    def fetch(self, _root_ncp, ref):
        self.calls.append(ref.key)
        response = self.responses[ref.key]
        if isinstance(response, Exception):
            raise response
        return response


def _database(tmp_path):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'ata-files-162.sqlite'}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)()


def _workspace_with_discovered_ata(db, *, add_occurrence=True):
    workspace = Workspace(
        id="ws-ata-files-162",
        descricao_necessidade="Aquisição de notebooks",
        criterios_json=json.dumps({"objeto": "notebooks"}),
        modo_operacao="pesquisa_precos",
    )
    candidate = WorkspaceCandidate(
        workspace_id=workspace.id,
        numero_controle_pncp=ROOT_NCP,
        es_rank=1,
        title="Notebooks",
    )
    db.add_all([workspace, candidate])
    db.flush()
    if add_occurrence:
        db.add(
            CandidateDiscoveryOccurrence(
                workspace_id=workspace.id,
                candidate_id=candidate.id,
                source_type="ata",
                source_entity_id=ATA_A,
                query_text="notebooks",
                source_rank=1,
                payload_json=json.dumps({"numeroControlePNCP": ATA_A}),
            )
        )
    db.commit()
    return workspace, candidate


def test_ata_files_page_uses_scoped_occurrence_and_fetches_only_requested_ata_files(tmp_path):
    db = _database(tmp_path)
    workspace, candidate = _workspace_with_discovered_ata(db)
    ata_files_key = f"{ResourceKind.ATA_FILES.value}:{ATA_A}"
    transport = FakeTransport(
        {
            ata_files_key: [
                {"sequencialDocumento": 7, "titulo": "ata.pdf", "tipoDocumentoId": 11},
                {"sequencialDocumento": 8, "titulo": "aditivo.pdf", "tipoDocumentoId": 14},
                {"sequencialDocumento": 9, "titulo": "prorrogacao.pdf", "tipoDocumentoId": 14},
            ],
        }
    )
    acquisition = ProcurementAcquisition(transport)
    cases = CandidateDossierCases(
        procurement_acquisition=acquisition,
        procurement_files=ProcurementFileService(acquisition),
    )

    page = cases.ata_files_page(
        db,
        ExecutionContext.http(workspace.id),
        workspace.id,
        candidate.id,
        ata_pncp_id=ATA_A,
        limit=2,
        cursor="0",
    )

    assert page["candidate_id"] == candidate.id
    assert page["ata_pncp_id"] == ATA_A
    assert [item["titulo"] for item in page["files"]] == ["ata.pdf", "aditivo.pdf"]
    assert [item["id"] for item in page["files"]] == ["ata__7", "ata__8"]
    assert page["state"] == "fresh"
    assert page["total_count"] == 3
    assert page["included_count"] == 2
    assert page["omitted_count"] == 1
    assert page["next_cursor"] == "2"
    assert page["errors"] == {}
    assert transport.calls == [ata_files_key]

    second_page = cases.ata_files_page(
        db,
        ExecutionContext.http(workspace.id),
        workspace.id,
        candidate.id,
        ata_pncp_id=ATA_A,
        limit=2,
        cursor=page["next_cursor"],
    )

    assert [item["titulo"] for item in second_page["files"]] == ["prorrogacao.pdf"]
    assert second_page["included_count"] == 1
    assert second_page["omitted_count"] == 2
    assert second_page["next_cursor"] is None
    assert transport.calls == [ata_files_key]


def test_ata_files_page_accepts_cached_membership_without_refetching_all_atas(tmp_path):
    db = _database(tmp_path)
    workspace, candidate = _workspace_with_discovered_ata(db, add_occurrence=False)
    ata_entities_key = ResourceKind.ATA_ENTITIES.value
    ata_files_key = f"{ResourceKind.ATA_FILES.value}:{ATA_A}"
    transport = FakeTransport(
        {
            ata_entities_key: [{"numeroControlePNCP": ATA_A}, {"numeroControlePNCP": ATA_B}],
            ata_files_key: [{"sequencialDocumento": 7, "titulo": "ata.pdf"}],
        }
    )
    acquisition = ProcurementAcquisition(transport)
    acquisition.hydrate(db, ROOT_NCP, [ResourceKind.ATA_ENTITIES])
    transport.calls.clear()
    cases = CandidateDossierCases(
        procurement_acquisition=acquisition,
        procurement_files=ProcurementFileService(acquisition),
    )

    page = cases.ata_files_page(
        db,
        ExecutionContext.http(workspace.id),
        workspace.id,
        candidate.id,
        ata_pncp_id=ATA_A,
    )

    assert page["total_count"] == 1
    assert transport.calls == [ata_files_key]


def test_ata_files_page_rejects_unscoped_ata_before_file_acquisition(tmp_path):
    db = _database(tmp_path)
    workspace, candidate = _workspace_with_discovered_ata(db)
    transport = FakeTransport({})
    acquisition = ProcurementAcquisition(transport)
    cases = CandidateDossierCases(
        procurement_acquisition=acquisition,
        procurement_files=ProcurementFileService(acquisition),
    )

    with pytest.raises(CandidateDossierNotFound):
        cases.ata_files_page(
            db,
            ExecutionContext.http(workspace.id),
            workspace.id,
            candidate.id,
            ata_pncp_id=ATA_B,
        )

    assert transport.calls == []


def test_ata_files_page_reports_target_file_failure_without_parent_fallback(tmp_path):
    db = _database(tmp_path)
    workspace, candidate = _workspace_with_discovered_ata(db)
    ata_files_key = f"{ResourceKind.ATA_FILES.value}:{ATA_A}"
    transport = FakeTransport({ata_files_key: RuntimeError("ata files unavailable")})
    acquisition = ProcurementAcquisition(transport)
    cases = CandidateDossierCases(
        procurement_acquisition=acquisition,
        procurement_files=ProcurementFileService(acquisition),
    )

    page = cases.ata_files_page(
        db,
        ExecutionContext.http(workspace.id),
        workspace.id,
        candidate.id,
        ata_pncp_id=ATA_A,
    )

    assert page["state"] == "failed"
    assert page["files"] == []
    assert page["total_count"] == 0
    assert page["errors"] == {ata_files_key: "ata files unavailable"}
    assert transport.calls == [ata_files_key]


def test_http_ata_files_contract_uses_dossier_seam_and_validates_scope(tmp_path):
    db = _database(tmp_path)
    workspace, candidate = _workspace_with_discovered_ata(db)
    ata_files_key = f"{ResourceKind.ATA_FILES.value}:{ATA_A}"
    transport = FakeTransport(
        {ata_files_key: [{"sequencialDocumento": 7, "titulo": "ata.pdf"}]}
    )
    acquisition = ProcurementAcquisition(transport)
    cases = CandidateDossierCases(
        procurement_acquisition=acquisition,
        procurement_files=ProcurementFileService(acquisition),
    )

    def override_db():
        yield db

    from main import app

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_execution_context] = lambda: ExecutionContext.http(workspace.id)
    app.dependency_overrides[get_candidate_dossier_cases] = lambda: cases
    try:
        client = TestClient(app)
        missing = client.get(
            f"/api/workspace/{workspace.id}/candidate/{candidate.id}/ata-files"
        )
        response = client.get(
            f"/api/workspace/{workspace.id}/candidate/{candidate.id}/ata-files",
            params={"ata_pncp_id": ATA_A, "limit": 1, "cursor": "0"},
        )
        foreign = client.get(
            f"/api/workspace/{workspace.id}/candidate/{candidate.id}/ata-files",
            params={"ata_pncp_id": ATA_B},
        )
    finally:
        app.dependency_overrides.clear()

    assert missing.status_code == 422
    assert response.status_code == 200
    assert response.json()["files"][0]["id"] == "ata__7"
    assert response.json()["next_cursor"] is None
    assert foreign.status_code == 404
