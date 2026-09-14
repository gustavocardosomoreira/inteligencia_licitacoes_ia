from fastapi.testclient import TestClient

from app.api.execution_dependencies import get_execution_context
from app.api.workspace_endpoints import get_investigation_projection_service
from app.db.session import get_db
from app.workspace_core import ExecutionContext


class _ProjectionServiceFake:
    def __init__(self) -> None:
        self.calls = []

    def list_investigations(self, _db, context, *, workspace_id):
        self.calls.append(("list", context, workspace_id))
        return [
            {
                "id": "investigation-150",
                "question": "Qual contratação sustenta a conclusão?",
                "status": "active",
                "candidate_count": 2,
            }
        ]

    def trajectory_inspection_by_id(self, _db, context, *, workspace_id, trajectory_id):
        self.calls.append(("trajectory", context, workspace_id, trajectory_id))
        if trajectory_id == "missing":
            raise ValueError("Trajetória não encontrada")
        return {
            "investigation_id": "investigation-150",
            "question": "Qual contratação sustenta a conclusão?",
            "trajectory": {"id": trajectory_id},
            "activity": [],
        }

    def research_artifact(
        self,
        _db,
        context,
        *,
        workspace_id,
        investigation_id,
        scope_snapshot_id=None,
    ):
        self.calls.append(
            (
                "artifact",
                context,
                workspace_id,
                investigation_id,
                scope_snapshot_id,
            )
        )
        if investigation_id == "missing":
            raise ValueError("Investigation não encontrada")
        return {
            "investigation_id": investigation_id,
            "selected_scope_id": scope_snapshot_id,
            "question": "Qual contratação sustenta a conclusão?",
            "syntheses": [],
        }


def _client(fake):
    from main import app

    app.dependency_overrides[get_db] = lambda: object()
    app.dependency_overrides[get_execution_context] = lambda: ExecutionContext.http("ws-150")
    app.dependency_overrides[get_investigation_projection_service] = lambda: fake
    return app, TestClient(app)


def test_read_only_investigation_projection_routes_use_workspace_execution_context():
    fake = _ProjectionServiceFake()
    app, client = _client(fake)
    try:
        investigations = client.get("/api/workspace/ws-150/investigations")
        trajectory = client.get(
            "/api/workspace/ws-150/investigation-trajectories/trajectory-public-150"
        )
        artifact = client.get(
            "/api/workspace/ws-150/investigations/investigation-150/artifact",
            params={"scope_snapshot_id": "scope-historical-150"},
        )
    finally:
        app.dependency_overrides.clear()

    assert investigations.status_code == 200
    assert investigations.json()[0]["id"] == "investigation-150"
    assert trajectory.status_code == 200
    assert trajectory.json()["trajectory"]["id"] == "trajectory-public-150"
    assert artifact.status_code == 200
    assert artifact.json()["selected_scope_id"] == "scope-historical-150"
    assert all(call[2] == "ws-150" for call in fake.calls)
    assert all(call[1].origin.value == "http" for call in fake.calls)


def test_read_only_investigation_projection_routes_map_missing_resources_to_404():
    fake = _ProjectionServiceFake()
    app, client = _client(fake)
    try:
        trajectory = client.get(
            "/api/workspace/ws-150/investigation-trajectories/missing"
        )
        artifact = client.get(
            "/api/workspace/ws-150/investigations/missing/artifact"
        )
    finally:
        app.dependency_overrides.clear()

    assert trajectory.status_code == 404
    assert artifact.status_code == 404
