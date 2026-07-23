import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from main import app
from app.db.session import get_db
from app.db.models import Base
from app.db.workspace_models import Workspace, WorkspaceCandidate

engine = create_engine("sqlite:///:memory:")
TestingSessionLocal = sessionmaker(bind=engine)
Base.metadata.create_all(bind=engine)


def override_get_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()


app.dependency_overrides[get_db] = override_get_db
client = TestClient(app)


def test_iniciar_analise_endpoint():
    response = client.post(
        "/api/workspace/ws_test_123/deep_analysis/iniciar",
        json={"candidate_ids": [1, 2], "apenas_potencial": "ALTO"}
    )
    assert response.status_code == 200
    data = response.json()
    assert data["workspace_id"] == "ws_test_123"
    assert "candidate_ids=1,2" in data["stream_url"]
    assert data["modo"] == "individual"


def test_responder_checkpoint_endpoint():
    response = client.post(
        "/api/workspace/ws_test_123/deep_analysis/checkpoint",
        json={"acao": "expandir", "apenas_potencial": "ALTO", "limite": 10}
    )
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert data["acao_recebida"] == "expandir"
