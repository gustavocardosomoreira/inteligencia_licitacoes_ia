import json
from unittest.mock import MagicMock, patch

from sqlalchemy.exc import OperationalError

from app.services.maestro_agent import AgentStorageConfigurationError
from main import health_check


def test_health_check_reports_database_ready():
    connection = MagicMock()
    context_manager = MagicMock()
    context_manager.__enter__.return_value = connection

    with (
        patch("main.check_agy_storage_readiness", return_value="/durable/agy"),
        patch("main.engine.connect", return_value=context_manager),
        patch.dict("main.os.environ", {"RAILWAY_GIT_COMMIT_SHA": "abc123"}, clear=False),
    ):
        response = health_check()

    assert response == {
        "status": "ok",
        "version": "0.3.0",
        "sha": "abc123",
        "database": "ready",
        "agy_storage": "ready",
    }
    connection.execute.assert_called_once()


def test_health_check_returns_503_when_database_is_unavailable():
    error = OperationalError("SELECT 1", {}, Exception("connection refused"))

    with (
        patch("main.check_agy_storage_readiness", return_value="/durable/agy"),
        patch("main.engine.connect", side_effect=error),
    ):
        response = health_check()

    assert response.status_code == 503
    payload = json.loads(response.body)
    assert payload["status"] == "unavailable"
    assert payload["database"] == "unavailable"
    assert payload["agy_storage"] == "ready"


def test_health_check_returns_503_when_agy_storage_is_unavailable():
    with (
        patch(
            "main.check_agy_storage_readiness",
            side_effect=AgentStorageConfigurationError("secret storage path"),
        ),
        patch("main.engine.connect") as connect,
    ):
        response = health_check()

    assert response.status_code == 503
    payload = json.loads(response.body)
    assert payload["status"] == "unavailable"
    assert payload["database"] == "unknown"
    assert payload["agy_storage"] == "unavailable"
    assert b"secret storage path" not in response.body
    connect.assert_not_called()
