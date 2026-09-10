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
    
    # Verify initial listing is returned successfully
    response = client.get("/api/config/llm")
    assert response.status_code == 200
    initial_count = len(response.json())
    
    # Create LLM provider via API
    payload = {
        "name": "Test API Provider",
        "model": "openai/gpt-4o",
        "api_key": "test-key-api",
        "enabled": True,
        "priority": 10
    }
    response = client.post("/api/config/llm", json=payload)
    assert response.status_code == 200
    created = response.json()
    assert created["name"] == "Test API Provider"
    assert created["id"] is not None
    
    # Update LLM provider details
    payload["name"] = "Updated API Provider Name"
    response = client.put(f"/api/config/llm/{created['id']}", json=payload)
    assert response.status_code == 200
    assert response.json()["name"] == "Updated API Provider Name"
    
    # List after creation
    response = client.get("/api/config/llm")
    assert len(response.json()) == initial_count + 1
    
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


def test_pre_search_counts_com_status(client_with_db):
    """Garante que POST /workflow/pre-search-counts repassa o campo 'status' ao PNCPClient."""
    client, _ = client_with_db

    with patch("app.api.endpoints.PNCPClient") as mock_pncp_class:
        mock_pncp_instance = MagicMock()
        mock_pncp_instance.buscar_contagem_por_texto.return_value = 10
        mock_pncp_class.return_value = mock_pncp_instance

        payload = {
            "objeto": "cimento",
            "sinonimos": ["argamassa"],
            "data_inicial": "2026-07-01",
            "status": "encerradas"
        }
        response = client.post("/api/workflow/pre-search-counts", json=payload)

        assert response.status_code == 200
        data = response.json()
        assert "counts" in data
        # Both "cimento" and "argamassa" should be counted
        assert data["counts"].get("cimento") == 10
        assert data["counts"].get("argamassa") == 10

        # Verify status was forwarded on every call
        for call_args in mock_pncp_instance.buscar_contagem_por_texto.call_args_list:
            assert call_args.kwargs.get("status") == "encerradas"


def test_pre_search_counts_default_status(client_with_db):
    """Garante que status='todos' é usado quando o campo não é enviado."""
    client, _ = client_with_db

    with patch("app.api.endpoints.PNCPClient") as mock_pncp_class:
        mock_pncp_instance = MagicMock()
        mock_pncp_instance.buscar_contagem_por_texto.return_value = 5
        mock_pncp_class.return_value = mock_pncp_instance

        payload = {
            "objeto": "papel",
            "sinonimos": [],
            "data_inicial": "2026-07-01"
            # status omitted — should default to 'todos'
        }
        response = client.post("/api/workflow/pre-search-counts", json=payload)

        assert response.status_code == 200
        for call_args in mock_pncp_instance.buscar_contagem_por_texto.call_args_list:
            assert call_args.kwargs.get("status") == "todos"
