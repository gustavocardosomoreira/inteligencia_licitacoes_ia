import pytest
from fastapi.testclient import TestClient
from unittest.mock import patch, MagicMock
from app.db.models import Base, LLMProvider
from app.domain.models import CriteriosBusca, TipoClassificacao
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
    
    # Patch sessionmaker inside the codebase
    with patch("app.db.session.SessionLocal", TestingSessionLocal), \
         patch("app.workflows.hitl.SessionLocal", TestingSessionLocal):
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

def test_workflow_api_flow(client_with_db):
    client, db = client_with_db
    
    mock_criterios = CriteriosBusca(
        objeto="Hospedagem AWS",
        sinonimos_tecnicos=["aws"],
        tipo_classificacao=TipoClassificacao.SIMPLES,
        criterio_completo="AWS Cloud Services",
        criterio_parcial="AWS VPS"
    )
    
    with patch("app.workflows.hitl.obter_llm") as mock_obter_llm, \
         patch("app.workflows.hitl.TriageService") as mock_triage_class:
         
        mock_triage_instance = MagicMock()
        mock_triage_class.return_value = mock_triage_instance
        mock_triage_instance.gerar_criterios_de_busca.return_value = mock_criterios
        
        # Start a new workflow
        payload = {
            "descricao_necessidade": "Hospedagem em nuvem AWS",
            "data_inicial": "2026-07-01",
            "modo": "pesquisa_mercado"
        }
        response = client.post("/api/workflow/start", json=payload)
        assert response.status_code == 200
        data = response.json()
        assert "thread_id" in data
        assert data["status"] == "criteria_ready"
        assert data["criterios"]["objeto"] == "Hospedagem AWS"
        
        thread_id = data["thread_id"]
        
        # Get result for thread
        response = client.get(f"/api/workflow/{thread_id}/result")
        assert response.status_code == 200
        result = response.json()
        assert result["values"]["descricao_necessidade"] == "Hospedagem em nuvem AWS"
        
        # List history
        response = client.get("/api/workflow/history")
        assert response.status_code == 200
        history = response.json()
        assert len(history) > 0
        assert any(item["thread_id"] == thread_id for item in history)
        
        # Connect to stream SSE
        response = client.get(f"/api/workflow/{thread_id}/stream")
        assert response.status_code == 200
        
        # Test approval of criteria (will start search/triage in background)
        approve_payload = {"criterios": mock_criterios.model_dump()}
        response = client.post(f"/api/workflow/{thread_id}/approve", json=approve_payload)
        assert response.status_code == 200
        assert response.json()["status"] == "processing_triage"
        
        # Test feedback endpoint on criteria
        feedback_payload = {"feedback": "Make criteria more generic"}
        # Reset state to simulate rejection
        with patch("app.workflows.hitl.workflow_app.get_state") as mock_get_state:
            mock_state = MagicMock()
            mock_state.values = {"descricao_necessidade": "Test"}
            mock_state.next = ["node_gerar_criterios"]
            mock_get_state.return_value = mock_state
            
            response = client.post(f"/api/workflow/{thread_id}/feedback", json=feedback_payload)
            assert response.status_code == 200
            assert response.json()["status"] == "regenerating_criteria"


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
