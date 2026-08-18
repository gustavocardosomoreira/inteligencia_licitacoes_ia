import pytest
from fastapi.testclient import TestClient
from app.db.session import SessionLocal, inicializar_banco
from app.db.models import LLMProvider, LLMCallLog

@pytest.fixture
def client():
    from main import app
    return TestClient(app)

@pytest.fixture(autouse=True)
def setup_db():
    inicializar_banco()

def test_get_llm_status_endpoint(client):
    response = client.get("/api/llm/status")
    assert response.status_code == 200
    data = response.json()
    assert "providers" in data
    assert len(data["providers"]) > 0

    p = data["providers"][0]
    assert "circuit_state" in p
    assert "usage" in p
    assert "today" in p["usage"]
    assert "estimated_cost" in p["usage"]["today"]

def test_toggle_llm_provider_endpoint(client):
    db = SessionLocal()
    provider = db.query(LLMProvider).first()
    provider_id = provider.id
    initial_enabled = provider.enabled
    db.close()

    # Toggle to opposite
    target_enabled = not initial_enabled
    res = client.patch(f"/api/config/llm/{provider_id}/toggle", json={"enabled": target_enabled})
    assert res.status_code == 200
    updated = res.json()
    assert updated["enabled"] == target_enabled

    # Revert back
    client.patch(f"/api/config/llm/{provider_id}/toggle", json={"enabled": initial_enabled})


def test_llm_call_without_thread_id_updates_telemetry_and_status(monkeypatch, client):
    from unittest.mock import MagicMock, patch
    from app.llm.router import RouterLLM

    db = SessionLocal()
    provider = db.query(LLMProvider).filter(LLMProvider.enabled == True).order_by(LLMProvider.priority.asc(), LLMProvider.id.asc()).first()
    model_name = provider.model
    db.close()

    mock_response = MagicMock()
    mock_response.choices = [MagicMock()]
    mock_response.choices[0].message.content = "Test response telemetry"
    mock_response.get.side_effect = lambda key, default=None: {
        "model": model_name,
        "usage": {"prompt_tokens": 50, "completion_tokens": 20}
    }.get(key, default)

    router = RouterLLM()

    with patch("litellm.completion", return_value=mock_response), \
         patch("litellm.completion_cost", return_value=0.00125):
        res = router.invoke("Test prompt")
        assert res.content == "Test response telemetry"

    # Verify status endpoint reflects updated tokens, cost and last_call
    status_res = client.get("/api/llm/status")
    assert status_res.status_code == 200
    providers_status = status_res.json()["providers"]
    target_p = next((p for p in providers_status if p["model"] == model_name), None)

    assert target_p is not None
    assert target_p["usage"]["today"]["prompt_tokens"] >= 50
    assert target_p["usage"]["today"]["completion_tokens"] >= 20
    assert target_p["usage"]["today"]["total_tokens"] >= 70
    assert target_p["usage"]["today"]["estimated_cost"] > 0
    assert target_p["last_call"] is not None
    assert target_p["last_call"]["status"] == "success"
    assert target_p["last_call"]["latency"] is not None

