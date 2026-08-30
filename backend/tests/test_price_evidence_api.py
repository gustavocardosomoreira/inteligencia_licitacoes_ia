import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.models import Base
from app.db.session import get_db
from app.db.workspace_models import Workspace, WorkspaceCandidate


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
        yield TestClient(app), workspace, candidate
    finally:
        app.dependency_overrides.pop(get_db, None)
        db.close()
        Base.metadata.drop_all(bind=ENGINE)


def test_api_exposes_observation_assessment_summary_and_freeze(api_client):
    client, workspace, candidate = api_client
    response = client.post(
        f"/api/workspace/{workspace.id}/price-observations",
        json={
            "candidate_id": candidate.id,
            "source_identity": "authority-a",
            "source_kind": "pncp",
            "item_key": "item-1",
            "description": "Notebook i7 16GB",
            "quantity": 1,
            "unit": "UN",
            "unit_price": 4500,
            "total_price": 4500,
            "price_basis": "homologated",
            "evidence_quote": "Notebook i7 16GB — R$ 4.500,00",
            "verification_state": "verified",
        },
    )
    assert response.status_code == 200
    observation_id = response.json()["id"]

    listed = client.get(f"/api/workspace/{workspace.id}/price-observations")
    assert listed.status_code == 200
    assert listed.json()["observations"][0]["source_identity"] == "authority-a"

    assessment = client.post(
        f"/api/workspace/{workspace.id}/price-observations/{observation_id}/assessments",
        json={
            "referential_revision": "rev-1",
            "score": 90,
            "rationale": "Escopo conferido",
            "dimension_scores": {"scope": 90},
        },
    )
    assert assessment.status_code == 200
    assessment_id = assessment.json()["id"]

    summary = client.get(
        f"/api/workspace/{workspace.id}/price-evidence/summary",
        params={"referential_revision": "rev-1", "objective": "upper"},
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
            "objective": "upper",
            "objective_threshold": 5000,
        },
    )
    assert frozen.status_code == 200
    assert frozen.json()["entries"][0]["observation"]["id"] == observation_id
    assert frozen.json()["objective"] == "upper"
    assert frozen.json()["objective_threshold"] == 5000


def test_api_keeps_normalization_proposal_future_only_and_derived_isolated(api_client):
    client, workspace, candidate = api_client
    response = client.post(
        f"/api/workspace/{workspace.id}/price-observations",
        json={
            "candidate_id": candidate.id,
            "source_identity": "authority-a",
            "source_reference": "authority-a/item-1",
            "item_key": "item-1",
            "description": "Notebook i7 16GB",
            "unit": "UN",
            "unit_price": 4500,
            "total_price": 4500,
            "price_basis": "homologated",
            "evidence_quote": "Notebook i7 16GB — R$ 4.500,00",
            "verification_state": "verified",
        },
    )
    observation_id = response.json()["id"]
    proposal = client.post(
        f"/api/workspace/{workspace.id}/normalization-proposals",
        json={
            "input_observation_ids": [observation_id],
            "description": "Anual para mensal",
            "source_unit": "YEAR",
            "target_unit": "MONTH",
            "formula": "4500 / 12",
            "assumptions": "Doze meses iguais",
            "policy_scope": "ETP-only",
            "before_score": 65,
            "after_score": 88,
            "provenance": "doc:annex/page-1",
        },
    )
    assert proposal.status_code == 200
    proposal_id = proposal.json()["id"]
    approved = client.post(
        f"/api/workspace/{workspace.id}/normalization-proposals/{proposal_id}/approve",
        json={"actor": "user-1", "rationale": "Permitido no ETP"},
    )
    assert approved.status_code == 200
    assert approved.json()["approval_state"] == "approved"
    derived = client.post(
        f"/api/workspace/{workspace.id}/derived-price-observations",
        json={
            "input_observation_ids": [observation_id],
            "description": "Mensal derivado",
            "unit": "MONTH",
            "price": 375,
            "formula": "4500 / 12",
            "assumptions": "Doze meses iguais",
            "policy_scope": "ETP-only",
            "approved_by": "user-1",
            "normalization_proposal_id": approved.json()["id"],
        },
    )
    assert derived.status_code == 200
    assert derived.json()["before_score"] == 65
    assert derived.json()["after_score"] == 88
