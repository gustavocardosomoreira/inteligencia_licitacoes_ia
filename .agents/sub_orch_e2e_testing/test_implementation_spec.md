# E2E Test Implementation Specification

The E2E test suite must be implemented under `backend/tests/` using `pytest`.
Since the implementation of `RouterLLM` and the LangGraph workflow is concurrent, the tests must use mocks or stubs of these components. To prevent conflicting with the implementation track, all mocks and stubs must be self-contained in `backend/tests/` (e.g., in `backend/tests/mocks.py` or in `backend/tests/conftest.py`). If the real implementation is present, the tests can dynamically use it, otherwise fall back to the mock stubs.

---

## 1. Mock Implementations

### A. Mock RouterLLM (`backend/tests/mocks.py`)
`RouterLLM` is a wrapper class that inherits from LangChain's `BaseChatModel` (or implements the same interfaces) and uses LiteLLM internally.
For testing purposes, the mock `RouterLLM` should:
- Accept a list of models: `models_config: List[Dict[str, Any]]`.
- Implement `invoke` or `_generate` method.
- Maintain a list of attempts/invocations to track which provider was called.
- Support a mechanism to simulate failures (e.g., raising `APIError`, `Timeout`, `RateLimitError` for specific providers or indices).
- Support a configured timeout.

### B. Mock LangGraph HITL Workflow (`backend/tests/mocks.py`)
The HITL workflow state machine manages the search & triage pipeline.
For testing purposes, the mock HITL workflow should:
- Maintain state conforming to `WorkflowState`:
  ```python
  class WorkflowState(TypedDict):
      descricao_necessidade: str
      data_inicial: str
      modo: str
      criterios: Dict[str, Any]
      candidatos: List[Dict[str, Any]]
      resultados_triados: List[Dict[str, Any]]
      criterios_aprovados: bool
      resultados_aprovados: bool
      feedback_usuario: str
  ```
- Implement nodes: `node_gerar_criterios`, `node_buscar_e_triar`, and `node_finalizar`.
- Implement a checkpoint mechanism using a mock `MemorySaver` that pauses the workflow execution:
  - After `node_gerar_criterios` if `criterios_aprovados` is not yet set (or is False without feedback).
  - After `node_buscar_e_triar` if `resultados_aprovados` is not yet set (or is False without feedback).
- Allow resuming execution from checkpoints by updating the state (e.g., setting `criterios_aprovados = True` or injecting `feedback_usuario` and setting approval to False).
- Support thread ID based persistence.

---

## 2. Test Cases Specification

### backend/tests/test_router_e2e.py

1. **`test_router_initialization_valid_config`**
   - **Logic**: Initialize `RouterLLM` with a valid JSON config containing two models (e.g. Gemini and Ollama). Verify initialization succeeds and configurations are stored correctly in priority order.

2. **`test_router_successful_routing_primary`**
   - **Logic**: Call the router. The primary provider is responsive. Verify that the request is routed to the primary provider and the result is returned successfully.

3. **`test_router_failover_single_failure`**
   - **Logic**: Configure the primary provider to raise an API Error (e.g. `litellm.exceptions.APIError`). Verify that the router catches the error, logs it, falls back to the secondary provider, and returns the result from the secondary provider.

4. **`test_router_failover_multiple_failures`**
   - **Logic**: Configure primary and secondary providers to fail. Verify that the router falls back to the tertiary provider and returns its response.

5. **`test_router_failover_on_timeout`**
   - **Logic**: Configure the primary provider to exceed the timeout duration. Verify that the router times out on the primary provider and automatically calls the secondary provider.

6. **`test_router_empty_config_error`**
   - **Logic**: Attempt to initialize `RouterLLM` with an empty model configuration list or empty environment variables. Verify it raises a `ValueError`.

7. **`test_router_all_providers_fail`**
   - **Logic**: Configure all providers to fail. Call the router and verify it raises a custom exception or the last encountered provider exception (e.g. `RouterAllProvidersFailedError`).

8. **`test_router_invalid_model_config_format`**
   - **Logic**: Initialize `RouterLLM` with a malformed model config (e.g. missing `model` key or invalid JSON string). Verify it raises a configuration validation error.

9. **`test_router_rate_limit_failover`**
   - **Logic**: Configure the primary provider to raise a rate limit error (e.g. `RateLimitError`). Verify that the router fails over immediately to the secondary provider without trying to retry the primary provider.

10. **`test_router_recovery_and_logging`**
    - **Logic**: Verify that routing events, model failures, and fallback actions are correctly logged (using Pytest's `caplog` fixture) with details of provider names and error messages.

---

### backend/tests/test_hitl_workflow_e2e.py

11. **`test_hitl_workflow_happy_path`**
    - **Logic**: Run the workflow with initial state inputs. Simulate the checkpoints automatically receiving user approval (`criterios_aprovados = True` and `resultados_aprovados = True`). Verify that the workflow runs all three nodes and completes in the final state with finalized results.

12. **`test_hitl_interruption_criteria_generation`**
    - **Logic**: Start the workflow. Verify that execution pauses after `node_gerar_criterios` is run, and the state checkpoint shows `criterios_aprovados` is pending.

13. **`test_hitl_resumption_criteria_approved`**
    - **Logic**: Resume the paused workflow from the criteria generation checkpoint by setting `criterios_aprovados = True` and triggering the workflow run. Verify it successfully leaves the first checkpoint and executes `node_buscar_e_triar`.

14. **`test_hitl_interruption_results_triage`**
    - **Logic**: From the criteria approval state, continue execution. Verify that execution pauses again after `node_buscar_e_triar` is run, with the checkpoint showing `resultados_aprovados` is pending.

15. **`test_hitl_resumption_results_approved`**
    - **Logic**: Resume the workflow from the results triage checkpoint by setting `resultados_aprovados = True`. Verify it proceeds to `node_finalizar` and completes the workflow.

16. **`test_hitl_criteria_rejected_with_feedback`**
    - **Logic**: Pause at the criteria checkpoint. Reject the criteria by setting `criterios_aprovados = False` and providing `feedback_usuario = "Only show construction tenders"`. Resume the workflow. Verify it transitions back to `node_gerar_criterios`, incorporates the feedback, updates the criteria, and pauses again waiting for approval.

17. **`test_hitl_results_rejected_with_feedback`**
    - **Logic**: Pause at the results checkpoint. Reject the results by setting `resultados_aprovados = False` and providing `feedback_usuario = "Exclude contract ID 123"`. Resume the workflow. Verify it triages again, removes the excluded contract, and pauses again at the results checkpoint.

18. **`test_hitl_missing_initial_state_keys`**
    - **Logic**: Run the workflow with missing initial state keys (like `descricao_necessidade`). Verify it raises a `ValueError` or validation error.

19. **`test_hitl_invalid_state_transition`**
    - **Logic**: Attempt to resume the workflow from a checkpoint with malformed state values (e.g. `criterios` is None or wrong type). Verify it handles it gracefully, raising a validation error or returning an error status.

20. **`test_hitl_checkpoint_persistence`**
    - **Logic**: Run the workflow to the first checkpoint. Verify that the checkpoint is saved in the memory saver. Clear the local memory references but keep the memory saver instance. Retrieve the workflow state using the thread ID and verify the state matches the checkpoint.

---

### backend/tests/test_cross_feature_e2e.py

21. **`test_workflow_uses_router_normal`**
    - **Logic**: Run the HITL workflow nodes which require LLM invocation. Verify that they call the `RouterLLM` and that the primary LLM model is used successfully.

22. **`test_workflow_uses_router_during_failover`**
    - **Logic**: Run the HITL workflow nodes. Simulate a failure on the primary LLM model. Verify that the workflow executes successfully without raising exceptions because the `RouterLLM` silently fell back to the secondary model.

---

### backend/tests/test_scenarios_e2e.py

23. **`scenario_tender_search_construction_materials`**
    - **Logic**: Real-world workload. User searches for construction material tenders. Criteria generated -> approved -> 5 tenders triaged -> user edits triage results (removes 1 tender) -> workflow finalized with 4 tenders.

24. **`scenario_it_services_provider_failover`**
    - **Logic**: IT services tender search. The primary OpenAI model returns an API error during criteria generation. The workflow automatically routes the query through the router to Ollama, completes criteria generation, pauses for approval, and finishes correctly.

25. **`scenario_user_rejects_and_modifies_criteria`**
    - **Logic**: Security services search. The user rejects initial criteria as too broad. User provides feedback ("exclude police contracts"). Regenerated criteria is approved. Triage runs, and workflow is finalized.

26. **`scenario_no_search_results_found`**
    - **Logic**: Specialized scientific equipment search. Search PNCP node returns empty candidates. The workflow triages empty list, pauses at results checkpoint with empty list, and finalizes with empty results.

27. **`scenario_timeout_during_workflow_execution`**
    - **Logic**: Search workflow runs. During PNCP triage, LLM router primary model times out. Router fails over to backup model, triage finishes, and workflow pauses at results checkpoint.

---

## 3. Worker Instructions

1. Write `TEST_INFRA.md` in the project root containing the test plan.
2. Create the directory `backend/tests/` if it does not exist.
3. Write `backend/tests/mocks.py` implementing the mock RouterLLM and LangGraph workflow state machine, conforming to the interface contracts in `PROJECT.md`.
4. Implement all 27 test cases across the files:
   - `backend/tests/test_router_e2e.py`
   - `backend/tests/test_hitl_workflow_e2e.py`
   - `backend/tests/test_cross_feature_e2e.py`
   - `backend/tests/test_scenarios_e2e.py`
5. Run the tests via pytest inside the backend environment to verify that all 27 test cases pass and the test suite infrastructure is correct.
6. Create `TEST_READY.md` in the project root, outlining that the test suite is ready, with a coverage checklist and test run output.
7. Return a detailed handoff report when complete.
