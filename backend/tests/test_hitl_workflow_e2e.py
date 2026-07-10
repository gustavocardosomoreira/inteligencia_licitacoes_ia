import pytest
from tests.mocks import MockCompiledGraph, MockMemorySaver

def test_hitl_workflow_happy_path(mock_workflow):
    config = {"configurable": {"thread_id": "happy_path_thread"}}
    initial_state = {"descricao_necessidade": "Material de Construção"}
    
    events = list(mock_workflow.stream(initial_state, config))
    assert len(events) == 1
    assert "node_gerar_criterios" in events[0]
    
    state = mock_workflow.get_state(config)
    assert state.next == ("node_buscar_e_triar",)
    assert state.values["criterios_aprovados"] is None
    
    mock_workflow.update_state(config, {"criterios_aprovados": True})
    events = list(mock_workflow.stream(None, config))
    assert len(events) == 1
    assert "node_buscar_e_triar" in events[0]
    
    state = mock_workflow.get_state(config)
    assert state.next == ("node_finalizar",)
    assert state.values["resultados_aprovados"] is None
    
    mock_workflow.update_state(config, {"resultados_aprovados": True})
    events = list(mock_workflow.stream(None, config))
    assert len(events) == 1
    assert "node_finalizar" in events[0]
    
    state = mock_workflow.get_state(config)
    assert state.next == ()
    assert len(state.values["resultados_triados"]) > 0

def test_hitl_interruption_criteria_generation(mock_workflow):
    config = {"configurable": {"thread_id": "interruption_criteria"}}
    initial_state = {"descricao_necessidade": "Material de Construção"}
    
    events = list(mock_workflow.stream(initial_state, config))
    assert len(events) == 1
    
    state = mock_workflow.get_state(config)
    assert state.next == ("node_buscar_e_triar",)
    assert state.values["criterios_aprovados"] is None

def test_hitl_resumption_criteria_approved(mock_workflow):
    config = {"configurable": {"thread_id": "resumption_criteria"}}
    initial_state = {"descricao_necessidade": "Material de Construção"}
    
    list(mock_workflow.stream(initial_state, config))
    
    mock_workflow.update_state(config, {"criterios_aprovados": True})
    events = list(mock_workflow.stream(None, config))
    assert len(events) == 1
    assert "node_buscar_e_triar" in events[0]

def test_hitl_interruption_results_triage(mock_workflow):
    config = {"configurable": {"thread_id": "interruption_results"}}
    initial_state = {"descricao_necessidade": "Material de Construção"}
    
    list(mock_workflow.stream(initial_state, config))
    mock_workflow.update_state(config, {"criterios_aprovados": True})
    events = list(mock_workflow.stream(None, config))
    assert len(events) == 1
    
    state = mock_workflow.get_state(config)
    assert state.next == ("node_finalizar",)
    assert state.values["resultados_aprovados"] is None

def test_hitl_resumption_results_approved(mock_workflow):
    config = {"configurable": {"thread_id": "resumption_results"}}
    initial_state = {"descricao_necessidade": "Material de Construção"}
    
    list(mock_workflow.stream(initial_state, config))
    mock_workflow.update_state(config, {"criterios_aprovados": True})
    list(mock_workflow.stream(None, config))
    
    mock_workflow.update_state(config, {"resultados_aprovados": True})
    events = list(mock_workflow.stream(None, config))
    assert len(events) == 1
    assert "node_finalizar" in events[0]
    
    state = mock_workflow.get_state(config)
    assert state.next == ()

def test_hitl_criteria_rejected_with_feedback(mock_workflow):
    config = {"configurable": {"thread_id": "criteria_rejected"}}
    initial_state = {"descricao_necessidade": "Material de Construção"}
    
    # Run to checkpoint 1
    list(mock_workflow.stream(initial_state, config))
    
    # Reject with feedback
    mock_workflow.update_state(config, {
        "criterios_aprovados": False,
        "feedback_usuario": "Only show construction tenders"
    })
    
    # Resume
    events = list(mock_workflow.stream(None, config))
    assert len(events) == 1
    assert "node_gerar_criterios" in events[0]
    
    state = mock_workflow.get_state(config)
    # Check that feedback was applied to criteria
    assert state.values["criterios"]["feedback_aplicado"] == "Only show construction tenders"
    assert state.values["criterios"]["versao"] == "v2"
    # Should pause again at the checkpoint (since criteria_aprovados is reset to None)
    assert state.next == ("node_buscar_e_triar",)
    assert state.values["criterios_aprovados"] is None

def test_hitl_results_rejected_with_feedback(mock_workflow):
    config = {"configurable": {"thread_id": "results_rejected"}}
    initial_state = {"descricao_necessidade": "Material de Construção"}
    
    list(mock_workflow.stream(initial_state, config))
    mock_workflow.update_state(config, {"criterios_aprovados": True})
    list(mock_workflow.stream(None, config))
    
    # Verify we are at results checkpoint and have candidates
    state = mock_workflow.get_state(config)
    assert len(state.values["resultados_triados"]) > 0
    
    # Reject results with feedback to exclude contract ID 123
    mock_workflow.update_state(config, {
        "resultados_aprovados": False,
        "feedback_usuario": "Exclude contract ID 123"
    })
    
    # Resume
    events = list(mock_workflow.stream(None, config))
    assert len(events) == 1
    assert "node_buscar_e_triar" in events[0]
    
    state = mock_workflow.get_state(config)
    # Exclude logic must be executed: verify ID 123 is removed
    assert not any(r["id"] == 123 for r in state.values["resultados_triados"])
    # Should pause again at results approval checkpoint
    assert state.next == ("node_finalizar",)
    assert state.values["resultados_aprovados"] is None

def test_hitl_missing_initial_state_keys(mock_workflow):
    config = {"configurable": {"thread_id": "missing_keys"}}
    with pytest.raises(ValueError, match="Missing initial state key: descricao_necessidade"):
        list(mock_workflow.stream({}, config))

def test_hitl_invalid_state_transition(mock_workflow):
    config = {"configurable": {"thread_id": "invalid_transition"}}
    initial_state = {"descricao_necessidade": "Material de Construção"}
    list(mock_workflow.stream(initial_state, config))
    
    # Invalid transition (criterios must be dict)
    with pytest.raises(ValueError, match="Invalid state transition: criterios must be a dictionary"):
        mock_workflow.update_state(config, {"criterios": "invalid_string_format"})

def test_hitl_checkpoint_persistence(mock_router):
    # Test that thread ID persistence works with MemorySaver independent of workflow instantiations
    memory_saver = MockMemorySaver()
    workflow_instance_1 = MockCompiledGraph(router=mock_router, checkpointer=memory_saver)
    
    config = {"configurable": {"thread_id": "persistent_thread"}}
    initial_state = {"descricao_necessidade": "Serviços de TI"}
    
    # Run to first checkpoint
    list(workflow_instance_1.stream(initial_state, config))
    
    # Clear reference to workflow_instance_1
    del workflow_instance_1
    
    # Re-instantiate graph with same memory saver
    workflow_instance_2 = MockCompiledGraph(router=mock_router, checkpointer=memory_saver)
    
    # Retrieve state
    state = workflow_instance_2.get_state(config)
    assert state.values["descricao_necessidade"] == "Serviços de TI"
    assert state.next == ("node_buscar_e_triar",)
