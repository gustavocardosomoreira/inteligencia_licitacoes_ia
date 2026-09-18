import pytest
from fastapi.testclient import TestClient
from unittest.mock import patch, MagicMock
from app.db.models import Base, LLMProvider
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from sqlalchemy.pool import StaticPool

@pytest.fixture
def client_with_db():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool
    )
    Base.metadata.create_all(bind=engine)
    TestingSessionLocal = sessionmaker(bind=engine)
    
    # Overwrite get_db in endpoints
    from app.db.session import get_db
    from main import app
    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()
            
    app.dependency_overrides[get_db] = override_get_db
    
    # Patch the shared sessionmaker used by supported API code.
    with patch("app.db.session.SessionLocal", TestingSessionLocal):
        db = TestingSessionLocal()
        yield TestClient(app), db
        db.close()
        
    app.dependency_overrides.clear()

def test_api_config_llm_crud(client_with_db):
    client, db = client_with_db
    secret = "unit-test-provider-secret"
    
    # Verify initial listing is returned successfully
    response = client.get("/api/config/llm")
    assert response.status_code == 200
    initial_count = len(response.json())
    
    # Create LLM provider via API
    payload = {
        "name": "Test API Provider",
        "model": "openai/gpt-4o",
        "api_key": secret,
        "enabled": True,
        "priority": 10
    }
    response = client.post("/api/config/llm", json=payload)
    assert response.status_code == 200
    created = response.json()
    assert created["name"] == "Test API Provider"
    assert created["id"] is not None
    assert "api_key" not in created
    assert secret not in response.text
    
    # Edit without re-entering the credential: blank must preserve the stored key.
    payload["name"] = "Updated API Provider Name"
    payload["api_key"] = ""
    response = client.put(f"/api/config/llm/{created['id']}", json=payload)
    assert response.status_code == 200
    updated = response.json()
    assert updated["name"] == "Updated API Provider Name"
    assert "api_key" not in updated
    assert secret not in response.text
    db.expire_all()
    stored = db.query(LLMProvider).filter(LLMProvider.id == created["id"]).one()
    assert stored.api_key == secret
    
    # List after creation
    response = client.get("/api/config/llm")
    listed = response.json()
    assert len(listed) == initial_count + 1
    assert all("api_key" not in provider for provider in listed)
    assert secret not in response.text

    # Toggle response must use the same public projection.
    response = client.patch(f"/api/config/llm/{created['id']}/toggle", json={"enabled": False})
    assert response.status_code == 200
    toggled = response.json()
    assert toggled["enabled"] is False
    assert "api_key" not in toggled
    assert secret not in response.text
    db.expire_all()
    stored = db.query(LLMProvider).filter(LLMProvider.id == created["id"]).one()
    assert stored.api_key == secret
    
    # Update order/priority of providers
    order_payload = {"ids": [created["id"]]}
    response = client.put("/api/config/llm/order", json=order_payload)
    assert response.status_code == 200
    
    # Delete provider
    response = client.delete(f"/api/config/llm/{created['id']}")
    assert response.status_code == 200
    
    # Verify deletion
    response = client.get("/api/config/llm")
    assert len(response.json()) == initial_count


def test_router_llm_test_endpoint_returns_response_and_model(client_with_db):
    client, _ = client_with_db

    mock_response = MagicMock()
    mock_response.content = "OK"
    mock_response.additional_kwargs = {"model_used": "openai/test-model"}

    with patch("app.api.endpoints.obter_llm") as mock_obter_llm:
        mock_obter_llm.return_value.invoke.return_value = mock_response

        response = client.post("/api/llm/test")

    assert response.status_code == 200
    assert response.json() == {
        "ok": True,
        "response": "OK",
        "model_used": "openai/test-model",
    }
    mock_obter_llm.return_value.invoke.assert_called_once_with("Responda somente OK.")


def test_agy_provider_probe_http_seam_uses_selected_provider_and_replaceable_harness(client_with_db):
    client, db = client_with_db
    from main import app
    from app.services.agy_provider_probe import (
        AGYProviderProbeService,
        CHECK_NAMES,
        get_agy_provider_probe_service,
    )

    provider = LLMProvider(
        name="Provider isolado",
        model="openrouter/test-probe-model",
        api_key="never-return-this-key",
        enabled=False,
        priority=99,
    )
    db.add(provider)
    db.commit()
    db.refresh(provider)

    class FakeHarness:
        def __init__(self):
            self.seen = []

        async def run_once(self, selected_provider, round_number):
            self.seen.append((selected_provider.id, selected_provider.model, round_number))
            return {
                "round": round_number,
                "ok": True,
                "checks": {name: "passed" for name in CHECK_NAMES},
                "llm_calls": 3,
                "duration_ms": 12,
                "tokens": {"total_tokens": 20},
                "failure_stage": None,
                "error": None,
            }

    async def no_sleep(_seconds):
        return None

    harness = FakeHarness()
    app.dependency_overrides[get_agy_provider_probe_service] = lambda: AGYProviderProbeService(
        harness,
        interval_resolver=lambda _model: 0.0,
        sleeper=no_sleep,
    )
    try:
        response = client.post(
            f"/api/config/llm/{provider.id}/agy-probe",
            json={"rounds": 5},
        )
    finally:
        app.dependency_overrides.pop(get_agy_provider_probe_service, None)

    assert response.status_code == 200
    payload = response.json()
    assert payload["classification"] == "compatible"
    assert payload["score"] == "5/5"
    assert payload["llm_calls"] == 15
    assert payload["tokens"] == {"total_tokens": 100}
    assert harness.seen == [
        (provider.id, provider.model, round_number) for round_number in range(1, 6)
    ]
    assert "never-return-this-key" not in response.text


def test_agy_provider_probe_rejects_round_counts_other_than_quick_or_battery(client_with_db):
    client, db = client_with_db
    provider = LLMProvider(
        name="Provider",
        model="openai/test",
        enabled=True,
        priority=1,
    )
    db.add(provider)
    db.commit()
    db.refresh(provider)

    response = client.post(
        f"/api/config/llm/{provider.id}/agy-probe",
        json={"rounds": 3},
    )

    assert response.status_code == 422

def test_retired_research_workflow_routes_return_gone_without_running_legacy_graph(client_with_db):
    client, _ = client_with_db
    payload = {
        "descricao_necessidade": "Hospedagem em nuvem AWS",
        "data_inicial": "2026-07-01",
        "modo": "pesquisa_mercado",
    }

    responses = [
        client.post("/api/workflow/start", json=payload),
        client.get("/api/workflow/legacy-thread/result"),
        client.get("/api/workflow/history"),
        client.get("/api/workflow/legacy-thread/stream"),
        client.post("/api/workflow/legacy-thread/approve", json={"criterios": {"objeto": "AWS"}}),
        client.post("/api/workflow/legacy-thread/feedback", json={"feedback": "mais amplo"}),
        client.post("/api/workflow/legacy-thread/stop"),
        client.post("/api/workflow/legacy-thread/resume"),
        client.post("/api/workflow/pre-search-counts", json={"objeto": "AWS"}),
    ]

    assert {response.status_code for response in responses} == {410}
    assert all(response.json()["detail"] == "Workflow de pesquisa legado aposentado" for response in responses)


def test_retired_pesquisa_inteligente_returns_gone_without_triage(client_with_db):
    client, _ = client_with_db
    payload = {
        "descricao_necessidade": "Hospedagem em nuvem AWS",
        "data_inicial": "2026-07-01",
        "modo": "pesquisa_mercado",
    }

    response = client.post("/api/pesquisa-inteligente", json=payload)

    assert response.status_code == 410
    assert response.json()["detail"] == "Pesquisa inteligente legada aposentada"
