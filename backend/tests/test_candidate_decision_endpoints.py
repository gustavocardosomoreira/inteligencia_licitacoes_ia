import json

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.models import Base
from app.db.session import get_db
from app.db.workspace_models import Workspace, WorkspaceCandidate


def test_candidate_decisions_and_cohort_endpoints():
    from main import app

    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    session_factory = sessionmaker(bind=engine)

    def override_get_db():
        db = session_factory()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    db = session_factory()
    db.add(
        Workspace(
            id="api-decisions-workspace",
            descricao_necessidade="Servidores",
            criterios_json=json.dumps({"objeto": "servidores"}),
        )
    )
    db.add(
        WorkspaceCandidate(
            id=101,
            workspace_id="api-decisions-workspace",
            numero_controle_pncp="api-101",
            title="Servidor A",
        )
    )
    db.commit()
    db.close()

    try:
        client = TestClient(app)
        response = client.post(
            "/api/workspace/api-decisions-workspace/candidate-decisions/disposition",
            json={
                "candidate_id": 101,
                "disposition": "prioritized",
                "reason": "Escopo confirmado",
                "actor": "user-1",
                "referential_revision": "rev-1",
            },
        )
        assert response.status_code == 200
        assert response.json()["user_disposition"] == "prioritized"

        decisions = client.get(
            "/api/workspace/api-decisions-workspace/candidate/101/decisions"
        )
        assert decisions.status_code == 200
        assert decisions.json()["events"][0]["dimension"] == "user_disposition"

        cohort = client.post(
            "/api/workspace/api-decisions-workspace/cohorts",
            json={"name": "Revisão", "candidate_ids": [101]},
        )
        assert cohort.status_code == 200
        assert cohort.json()["candidate_ids"] == [101]

    finally:
        app.dependency_overrides.pop(get_db, None)
        Base.metadata.drop_all(bind=engine)
