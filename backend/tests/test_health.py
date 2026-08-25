from unittest.mock import MagicMock, patch

from sqlalchemy.exc import OperationalError

from main import health_check


def test_health_check_reports_database_ready():
    connection = MagicMock()
    context_manager = MagicMock()
    context_manager.__enter__.return_value = connection

    with patch("main.engine.connect", return_value=context_manager):
        response = health_check()

    assert response == {"status": "ok", "version": "0.3.0", "database": "ready"}
    connection.execute.assert_called_once()


def test_health_check_returns_503_when_database_is_unavailable():
    error = OperationalError("SELECT 1", {}, Exception("connection refused"))

    with patch("main.engine.connect", side_effect=error):
        response = health_check()

    assert response.status_code == 503
    assert b'"status":"unavailable"' in response.body
