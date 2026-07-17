import pytest
from tests.mocks import APIError

def test_scenario_tender_search_construction_materials(mock_workflow):
    # Scenario 1: User searches for construction material tenders.
    # Criteria generated -> approved -> 5 tenders triaged -> user edits triage results (removes 1 tender) -> workflow finalized with 4 tenders.
    config = {"configurable": {"thread_id": "scenario_construction"}}
    initial_state = {"descricao_necessidade": "Material de Construção"}
    
    # 1. Criteria generation
    events = list(mock_workflow.stream(initial_state, config))
    assert "node_gerar_criterios" in events[0]
    
    # 2. Approve criteria
    mock_workflow.update_state(config, {"criterios_aprovados": True})
    
    # 3. PNCP Search & Triage (triage returns 5 tenders)
    # We will programmatically inject 5 triaged tenders to simulate the tool's PNCP search result
    mock_workflow.update_state(config, {
        "candidatos": [{"id": i, "titulo": f"Tender {i}"} for i in range(1, 6)],
        "resultados_triados": [{"id": i, "titulo": f"Tender {i}"} for i in range(1, 6)],
        "_next_node": "node_buscar_e_triar"
    })
    
    # Resume to run search & triage node
    events = list(mock_workflow.stream(None, config))
    assert "node_buscar_e_triar" in events[0]
    
    # Check that we have 5 tenders
    state = mock_workflow.get_state(config)
    assert len(state.values["resultados_triados"]) == 5
    
    # 4. User edits triage results (removes Tender 5) and approves
    edited_tenders = [t for t in state.values["resultados_triados"] if t["id"] != 5]
    mock_workflow.update_state(config, {
        "resultados_triados": edited_tenders,
        "resultados_aprovados": True
    })
    
    # 5. Finalize workflow
    events = list(mock_workflow.stream(None, config))
    assert "node_finalizar" in events[0]
    
    # Verify finalized with 4 tenders
    state = mock_workflow.get_state(config)
    assert state.next == ()
    assert len(state.values["resultados_triados"]) == 4

def test_scenario_it_services_provider_failover(mock_router, mock_workflow):
    # Scenario 2: IT services tender search.
    # The primary model returns an API error during criteria generation.
    # The workflow automatically routes the query through the router to Ollama, completes criteria generation, pauses for approval, and finishes correctly.
    config = {"configurable": {"thread_id": "scenario_it_failover"}}
    initial_state = {"descricao_necessidade": "Serviços de TI"}
    
    # Set primary LLM to fail
    mock_router.failures[0] = APIError("Primary provider quota exceeded")
    
    # Run criteria generation
    events = list(mock_workflow.stream(initial_state, config))
    assert "node_gerar_criterios" in events[0]
    
    # Verify primary failed and fell back to secondary (Ollama)
    assert len(mock_router.attempts) == 2
    assert mock_router.attempts[0]["model"] == "gemini/gemini-1.5-flash"
    assert mock_router.attempts[1]["model"] == "ollama/llama3"
    
    # Approve criteria and complete workflow
    mock_workflow.update_state(config, {"criterios_aprovados": True})
    list(mock_workflow.stream(None, config))
    
    mock_workflow.update_state(config, {"resultados_aprovados": True})
    list(mock_workflow.stream(None, config))
    
    state = mock_workflow.get_state(config)
    assert state.next == ()

def test_scenario_user_rejects_and_modifies_criteria(mock_workflow):
    # Scenario 3: Security services search.
    # The user rejects initial criteria as too broad. User provides feedback ("exclude police contracts").
    # Regenerated criteria is approved. Triage runs, and workflow is finalized.
    config = {"configurable": {"thread_id": "scenario_security_feedback"}}
    initial_state = {"descricao_necessidade": "Serviços de Segurança"}
    
    # Generate initial criteria
    list(mock_workflow.stream(initial_state, config))
    
    # User rejects criteria and provides feedback
    mock_workflow.update_state(config, {
        "criterios_aprovados": False,
        "feedback_usuario": "exclude police contracts"
    })
    
    # Regenerate criteria
    events = list(mock_workflow.stream(None, config))
    assert "node_gerar_criterios" in events[0]
    
    # Verify feedback incorporated
    state = mock_workflow.get_state(config)
    assert state.values["criterios"]["feedback_aplicado"] == "exclude police contracts"
    
    # Approve criteria and continue
    mock_workflow.update_state(config, {"criterios_aprovados": True})
    list(mock_workflow.stream(None, config))
    
    # Approve results and finalize
    mock_workflow.update_state(config, {"resultados_aprovados": True})
    list(mock_workflow.stream(None, config))
    
    state = mock_workflow.get_state(config)
    assert state.next == ()

def test_scenario_no_search_results_found(mock_workflow):
    # Scenario 4: Specialized scientific equipment search.
    # Search PNCP node returns empty candidates. The workflow triages empty list, pauses at results checkpoint with empty list, and finalizes with empty results.
    config = {"configurable": {"thread_id": "scenario_empty_results"}}
    initial_state = {"descricao_necessidade": "Search query that returns nothing"}
    
    # Criteria generation
    list(mock_workflow.stream(initial_state, config))
    mock_workflow.update_state(config, {"criterios_aprovados": True})
    
    # Run search & triage node
    events = list(mock_workflow.stream(None, config))
    assert "node_buscar_e_triar" in events[0]
    
    # Verify candidates and triaged results are empty
    state = mock_workflow.get_state(config)
    assert len(state.values["candidatos"]) == 0
    assert len(state.values["resultados_triados"]) == 0
    assert state.next == ("node_buscar_e_triar",)
    
    # Approve empty results and finalize
    mock_workflow.update_state(config, {"resultados_aprovados": True})
    list(mock_workflow.stream(None, config))
    
    state = mock_workflow.get_state(config)
    assert state.next == ()
    assert len(state.values["resultados_triados"]) == 0

def test_scenario_timeout_during_workflow_execution(mock_router, mock_workflow):
    # Scenario 5: Search workflow runs.
    # During PNCP triage, LLM router primary model times out.
    # Router fails over to backup model, triage finishes, and workflow pauses at results checkpoint.
    config = {"configurable": {"thread_id": "scenario_timeout"}}
    initial_state = {"descricao_necessidade": "Material de Construção"}
    
    # Run to first checkpoint
    list(mock_workflow.stream(initial_state, config))
    mock_workflow.update_state(config, {"criterios_aprovados": True})
    
    # Configure primary model to timeout for PNCP search/triage step
    mock_router.simulate_timeout = "gemini/gemini-1.5-flash"
    
    # Run search & triage
    events = list(mock_workflow.stream(None, config))
    assert "node_buscar_e_triar" in events[0]
    
    # Verify timeout occurred and fell back
    # The first model tried was gemini, which timed out, then ollama succeeded.
    # Attempts during this node execution starts after the first node attempts.
    # Node 1 took 1 attempt. Node 2 took 2 attempts (gemini timeout + ollama success).
    assert len(mock_router.attempts) == 3
    assert mock_router.attempts[1]["model"] == "gemini/gemini-1.5-flash"
    assert mock_router.attempts[2]["model"] == "ollama/llama3"
    
    # Paused at results checkpoint
    state = mock_workflow.get_state(config)
    assert state.next == ("node_buscar_e_triar",)
    assert state.values["resultados_aprovados"] is None
