from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api import workspace_endpoints
from app.db.models import Base
from app.db.session import get_db
from app.db.workspace_models import Workspace


def test_workspace_trash_routes_hide_and_restore(monkeypatch):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine)
    with sessions() as db:
        db.add(Workspace(id="w", descricao_necessidade="Pesquisa", criterios_json="{}"))
        db.commit()
    app = FastAPI()
    app.include_router(workspace_endpoints.router)
    def get_test_db():
        with sessions() as db:
            yield db
    app.dependency_overrides[get_db] = get_test_db
    monkeypatch.setattr(workspace_endpoints, "_purge_workspace_trash", lambda: None)
    client = TestClient(app)
    assert client.delete("/api/workspace/w").status_code == 204
    assert client.get("/api/workspace/w").status_code == 404
    assert [item["id"] for item in client.get("/api/workspaces/trash").json()] == ["w"]
    assert client.post("/api/workspace/w/restore").status_code == 204
    assert client.get("/api/workspaces/trash").json() == []
