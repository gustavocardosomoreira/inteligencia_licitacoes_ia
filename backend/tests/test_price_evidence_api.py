import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.models import Base
from app.db.session import get_db
from app.db.workspace_models import Workspace, WorkspaceCandidate
from app.services.price_evidence_service import PriceEvidenceService


ENGINE = create_engine(
    "sqlite:///:memory:",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=ENGINE)


@pytest.fixture()
def api_client():
    from main import app

    Base.metadata.create_all(bind=ENGINE)
    db = SessionLocal()
    workspace = Workspace(
        descricao_necessidade="Aquisição de notebooks",
        criterios_json=json.dumps({"objeto": "notebook"}),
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


def test_api_exposes_observation_assessment_summary_and_freeze(api_client):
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

    assessment = client.post(
        f"/api/workspace/{workspace.id}/price-observations/{observation_id}/assessments",
        json={
            "referential_revision": "rev-1",
            "reference_target_key": "rev-1:scope",
            "score": 90,
            "rationale": "Escopo conferido",
            "dimension_scores": {"scope": 90},
        },
    )
    assert assessment.status_code == 200
    assessment_id = assessment.json()["id"]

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

    frozen = client.post(
        f"/api/workspace/{workspace.id}/price-evidence/freeze",
        json={
            "assessment_ids": [assessment_id],
            "referential_revision": "rev-1",
            "reference_target_key": "rev-1:scope",
            "objective": "upper",
            "objective_threshold": 5000,
        },
    )
    assert frozen.status_code == 200
    assert frozen.json()["entries"][0]["observation"]["id"] == observation_id
    assert frozen.json()["objective"] == "upper"
    assert frozen.json()["objective_threshold"] == 5000


def test_api_exposes_price_basis_transformation_and_explicit_acceptance(api_client):
    client, workspace, candidate, db = api_client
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
        evidence_quote="Caixa com 100 unidades — R$ 500,00",
        evidence_page=4,
        verification_state="verified",
    )
    observation_id = observation.id

    assessment = client.post(
        f"/api/workspace/{workspace.id}/price-observations/{observation_id}/assessments",
        json={
            "referential_revision": "rev-box",
            "reference_target_key": "rev-box:scope",
            "score": 92,
            "rationale": "A fonte publica preço por caixa.",
            "price_basis_relation": "converted_basis",
        },
    )
    assert assessment.status_code == 200
    assessment_id = assessment.json()["id"]

    transformed = client.post(
        (
            f"/api/workspace/{workspace.id}/price-observations/{observation_id}"
            f"/assessments/{assessment_id}/price-basis-transformations"
        ),
        json={
            "relation": "converted_basis",
            "source_basis": "caixa",
            "target_basis": "unidade",
            "source_value_field": "unit_price",
            "divisors": [
                {
                    "name": "conteúdo da caixa",
                    "value": 100,
                    "unit": "unidades",
                    "evidence": {
                        "quote": "Caixa com 100 unidades — R$ 500,00",
                        "page": 4,
                    },
                }
            ],
            "rationale": "Converte caixa para unidade.",
            "provenance": "api-test",
        },
    )
    assert transformed.status_code == 200
    transformation_id = transformed.json()["id"]
    assert transformed.json()["result"] == 5
    assert transformed.json()["statistical_admission_state"] == "pending"

    listed = client.get(
        f"/api/workspace/{workspace.id}/price-basis-transformations",
        params={"observation_id": observation_id},
    )
    assert listed.status_code == 200
    assert listed.json()["transformations"][0]["id"] == transformation_id

    before = client.get(
        f"/api/workspace/{workspace.id}/price-evidence/report",
        params={
            "referential_revision": "rev-box",
            "reference_target_key": "rev-box:scope",
        },
    )
    assert before.status_code == 200
    assert before.json()["primary_values"] == []

    accepted = client.post(
        f"/api/workspace/{workspace.id}/price-basis-transformations/{transformation_id}/accept",
        json={"actor": "user-1", "rationale": "Conversão conferida."},
    )
    assert accepted.status_code == 200
    assert accepted.json()["statistical_admission_state"] == "accepted"

    after = client.get(
        f"/api/workspace/{workspace.id}/price-evidence/report",
        params={
            "referential_revision": "rev-box",
            "reference_target_key": "rev-box:scope",
        },
    )
    assert after.status_code == 200
    assert after.json()["primary_values"] == [5.0]

    assert (
        client.post(f"/api/workspace/{workspace.id}/normalization-proposals").status_code
        == 404
    )
    assert (
        client.post(f"/api/workspace/{workspace.id}/derived-price-observations").status_code
        == 404
    )
