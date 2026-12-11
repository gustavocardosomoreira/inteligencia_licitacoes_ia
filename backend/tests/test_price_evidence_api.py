import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.models import Base
from app.db.session import get_db
from app.db.workspace_models import Workspace, WorkspaceCandidate
from app.services.candidate_decision_service import CandidateDecisionService
from app.services.price_evidence_service import PriceEvidenceService
from app.workspace_core.referential import ReferentialRevisionService


ENGINE = create_engine(
    "sqlite:///:memory:",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=ENGINE)


@pytest.fixture()
def api_client():
    from fastapi import FastAPI
    from app.api.price_evidence_endpoints import router

    app = FastAPI()
    app.include_router(router)

    Base.metadata.create_all(bind=ENGINE)
    db = SessionLocal()
    workspace = Workspace(
        descricao_necessidade="Aquisição de notebooks",
        criterios_json=json.dumps({
            "objeto": "notebook",
            "entry_reference": {"comparison_scope": "integrated_scope", "unidade": "UN", "quantidade": 1},
        }),
    )
    db.add(workspace)
    db.flush()
    candidate = WorkspaceCandidate(
        workspace_id=workspace.id,
        numero_controle_pncp="source-1",
        title="Candidate 1",
    )
    db.add(candidate)
    db.commit()

    def override_get_db():
        yield db

    app.dependency_overrides[get_db] = override_get_db
    try:
        yield TestClient(app), workspace, candidate, db
    finally:
        app.dependency_overrides.pop(get_db, None)
        db.close()
        Base.metadata.drop_all(bind=ENGINE)


def test_api_cannot_self_declare_price_observation_verified(api_client):
    client, workspace, candidate, _ = api_client
    response = client.post(
        f"/api/workspace/{workspace.id}/price-observations",
        json={
            "candidate_id": candidate.id,
            "source_identity": "authority-a",
            "item_key": "item-1",
            "description": "Notebook i7 16GB",
            "unit": "UN",
            "unit_price": 4500,
            "price_basis": "homologated",
            "evidence_quote": "Notebook i7 16GB — R$ 4.500,00",
            "verification_state": "verified",
        },
    )
    assert response.status_code == 422


def test_api_exposes_observation_assessment_and_current_summary(api_client, qualitative_assessment):
    client, workspace, candidate, db = api_client
    observation = PriceEvidenceService().create_observation(
        db,
        workspace.id,
        candidate.id,
        source_identity="authority-a",
        source_kind="pncp",
        item_key="item-1",
        description="Notebook i7 16GB",
        quantity=1,
        unit="UN",
        unit_price=4500,
        total_price=4500,
        price_basis="homologated",
        evidence_quote="Notebook i7 16GB — R$ 4.500,00",
        verification_state="verified",
    )
    observation_id = observation.id

    listed = client.get(f"/api/workspace/{workspace.id}/price-observations")
    assert listed.status_code == 200
    assert listed.json()["observations"][0]["source_identity"] == "authority-a"

    ReferentialRevisionService(CandidateDecisionService()).confirm_revision(
        db, workspace.id, "rev-1", actor="test",
    )
    assessment = qualitative_assessment(
        PriceEvidenceService(), db, workspace.id, observation_id, "rev-1", "rev-1:scope",
    )
    listed = client.get(
        f"/api/workspace/{workspace.id}/price-observations/{observation_id}/assessments",
        params={"referential_revision": "rev-1", "reference_target_key": "rev-1:scope"},
    )
    assert listed.status_code == 200
    assert [row["id"] for row in listed.json()["assessments"]] == [assessment.id]

    summary = client.get(
        f"/api/workspace/{workspace.id}/price-evidence/summary",
        params={
            "referential_revision": "rev-1",
            "reference_target_key": "rev-1:scope",
            "objective": "upper",
        },
    )
    assert summary.status_code == 200
    assert summary.json()["direct_observations"] == 1
    assert summary.json()["below_minimum"] is True
    assert summary.json()["objective"] == "upper"



def test_api_exposes_price_basis_transformation_without_separate_acceptance(
    api_client, qualitative_assessment, tmp_path, monkeypatch,
):
    from reportlab.pdfgen import canvas

    from app.procurement import document_sources
    from app.services.pdf_extraction import extrair_de_arquivo

    client, workspace, candidate, db = api_client
    path = tmp_path / "contrato.pdf"
    pdf = canvas.Canvas(str(path))
    pdf.drawString(40, 760, "Caixa com 100 unidades. Preco por caixa: R$ 500,00.")
    pdf.save()
    store = document_sources.DocumentSourceStore(tmp_path)
    extraction = extrair_de_arquivo(str(path))
    source = store.publish(
        workspace_id=workspace.id, candidate_id=candidate.id,
        source={"source_identity": "authority-a", "arquivo_id": 1,
                "source_type": "contrato", "numero_controle_pncp": candidate.numero_controle_pncp},
        extraction=extraction, pdf_path=str(path),
    )
    document = source["source_ref"]
    read = store.read(document, workspace_id=workspace.id)
    passages = [row["passage_id"] for row in read["trechos_selecionados"]]
    monkeypatch.setattr(document_sources, "DocumentSourceStore", lambda: store)
    observation = PriceEvidenceService().create_observation(
        db,
        workspace.id,
        candidate.id,
        source_identity="authority-a",
        source_reference="authority-a/item-1",
        item_key="item-1",
        description="Notebook i7 16GB",
        unit="CAIXA",
        unit_price=500,
        price_basis="homologated",
        evidence_quote=read["texto"],
        evidence_locator=json.dumps({"source_ref": document, "passage_ids": passages}),
        evidence_page=1,
        verification_state="verified",
    )
    observation_id = observation.id

    ReferentialRevisionService(CandidateDecisionService()).confirm_revision(
        db, workspace.id, "rev-box", actor="test",
    )
    assessment = qualitative_assessment(
        PriceEvidenceService(), db, workspace.id, observation_id, "rev-box", "rev-box:scope",
        relation="convertida",
    )
    assessment_id = assessment.id

    # Historical transformations remain readable after the split write is retired.
    transformation = PriceEvidenceService().create_price_basis_transformation(
        db, workspace.id, observation_id=observation_id, assessment_id=assessment_id,
        relation="converted_basis", source_basis="caixa", target_basis="unidade",
        source_value_field="unit_price",
        divisors=[{
            "name": "conteúdo da caixa", "value": 100, "unit": "unidades",
            "evidence": {"quote": read["texto"], "page": 1,
                         "pdf_path": str(path), "verification_state": "verified"},
        }],
        rationale="Converte caixa para unidade.", provenance="legacy-api-test",
    )
    transformation_id = transformation.id
    assert transformation.result == 5
    assert client.post(
        f"/api/workspace/{workspace.id}/price-observations/{observation_id}"
        f"/assessments/{assessment_id}/price-basis-transformations",
        json={},
    ).status_code in {404, 405}

    listed = client.get(
        f"/api/workspace/{workspace.id}/price-basis-transformations",
        params={"observation_id": observation_id},
    )
    assert listed.status_code == 200
    assert listed.json()["transformations"][0]["id"] == transformation_id

    report = client.get(
        f"/api/workspace/{workspace.id}/price-evidence/report",
        params={"referential_revision": "rev-box", "reference_target_key": "rev-box:scope"},
    )
    assert report.status_code == 200
    assert report.json()["primary_values"] == [5.0]
    assert report.json()["observations"][0]["unit_price"] == 500.0

    assert (
        client.post(f"/api/workspace/{workspace.id}/normalization-proposals").status_code
        == 404
    )
    assert (
        client.post(f"/api/workspace/{workspace.id}/derived-price-observations").status_code
        == 404
    )
