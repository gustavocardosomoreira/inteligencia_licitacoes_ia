import pytest
from tests.mocks import APIError

def test_workflow_uses_router_normal(mock_router, mock_workflow):
    config = {"configurable": {"thread_id": "cross_normal"}}
    initial_state = {"descricao_necessidade": "Material de Construção"}
    
    # Run node_gerar_criterios
    list(mock_workflow.stream(initial_state, config))
    
    # Verify router was called
    assert len(mock_router.attempts) > 0
    assert mock_router.attempts[0]["model"] == "gemini/gemini-1.5-flash"

def test_workflow_uses_router_during_failover(mock_router, mock_workflow):
    config = {"configurable": {"thread_id": "cross_failover"}}
    initial_state = {"descricao_necessidade": "Material de Construção"}
    
    # Inject failure into primary model
    mock_router.failures[0] = APIError("Primary LLM is down")
    
    # Running the workflow node should succeed because LLM router fails over silently
    events = list(mock_workflow.stream(initial_state, config))
    assert len(events) == 1
    assert "node_gerar_criterios" in events[0]
    
    # Verify router attempts trace fallback sequence
    assert len(mock_router.attempts) >= 2
    assert mock_router.attempts[0]["model"] == "gemini/gemini-1.5-flash"
    assert mock_router.attempts[1]["model"] == "ollama/llama3"
