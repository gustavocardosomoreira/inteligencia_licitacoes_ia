import pytest
from fastapi.testclient import TestClient
from main import app
from app.db.session import SessionLocal, inicializar_banco
from app.db.models import LLMProvider, LLMCallLog

client = TestClient(app)

@pytest.fixture(autouse=True)
def setup_db():
    inicializar_banco()

def test_get_llm_status_endpoint():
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

def test_toggle_llm_provider_endpoint():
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
