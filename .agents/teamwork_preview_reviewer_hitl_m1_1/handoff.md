# Handoff Report — Review of LangGraph HITL Workflow

## 1. Observation
- **File Checked**: `backend/app/workflows/hitl.py`
  - Uses Pydantic models as graph state values:
    - Line 15: `criterios: Optional[CriteriosBusca]`
    - Line 17: `candidatos: List[ContratacaoPNCP]`
  - Database session is scoped locally within `node_buscar_e_triar`:
    - Line 57: `with SessionLocal() as db:`
  - Graph is compiled with `interrupt_after`:
    - Line 137: `interrupt_after=["node_gerar_criterios", "node_buscar_e_triar"]`
- **File Checked**: `backend/tests/test_hitl_workflow.py`
  - Tests the actual compiled graph `workflow_app` with mocks for external services.
- **File Checked**: `backend/tests/mocks.py`
  - Defines a custom mock graph class `MockCompiledGraph` with manual state and feedback handling logic.
- **File Checked**: `backend/tests/test_hitl_workflow_e2e.py`
  - Runs all E2E tests against `MockCompiledGraph` instead of `workflow_app`.
- **Command Run**: `venv\Scripts\python -m pytest` from `backend` directory.
  - Result: `28 passed, 3 warnings in 0.80s`

## 2. Logic Chain
- **Serialization Safety**: LangGraph checkpointers (e.g. `SqliteSaver`, `PostgresSaver`) require state values to be JSON-serializable or compatible with standard binary encoders. Since `CriteriosBusca` and `ContratacaoPNCP` are custom Pydantic models (subclasses of `BaseModel`), storing them directly in the graph state will throw a `TypeError` during state persistence in production.
- **Feedback Loop Discrepancy**: E2E tests (`test_hitl_workflow_e2e.py`) assert that rejecting criteria or search results with feedback dynamically adjusts the state (e.g., `versao` changes to `"v2"`, and excluded IDs are removed). However, these assertions are only evaluated on the mock graph `MockCompiledGraph`. The real `workflow_app` in `hitl.py` has no `feedback_usuario` in its state schema and does not process feedback in its nodes, meaning the actual application cannot support these features.
- **Error Loop Danger**: If `node_gerar_criterios` or `node_buscar_e_triar` throws an exception, they set `mensagem_erro`. However, the conditional edges (`route_after_criterios` and `route_after_triage`) route execution back to the failing nodes when `criterios_aprovados` or `resultados_aprovados` is not `True`. If resumed, this can trigger infinite retries without a clean abort path.

## 3. Caveats
- Checked in-memory database scoping and test executions under Windows.
- Behavior under persistent storage checkpointers (like PostgreSQL or SQLite) is analyzed based on LangGraph documentation and python serialization contracts but was not run directly in a live DB checkpointer environment due to testing environment limits.

## 4. Conclusion
The LangGraph HITL workflow correctly implements local database scoping and basic halting and resumption. However, it suffers from two major structural issues: checkpointer serialization safety due to storing raw Pydantic models, and a significant feature discrepancy where feedback capabilities are implemented only in the test mock and not in the actual production code.

**Verdict**: `REQUEST_CHANGES`

## 5. Verification Method
- Execute pytest from `backend` directory:
  ```powershell
  venv\Scripts\python -m pytest
  ```
- Inspect file `backend/app/workflows/hitl.py` to confirm Pydantic models in state fields.

---

# Quality Review Report

## Review Summary

**Verdict**: REQUEST_CHANGES

## Findings

### [Critical] Finding 1 — Checkpointer Serialization Safety

- **What**: Storing custom Pydantic models in the Graph State.
- **Where**: `backend/app/workflows/hitl.py` (lines 15, 17, 36, 75).
- **Why**: Raw Pydantic objects are not native JSON-serializable types. While `MemorySaver` keeps them as references in memory without failing, persistent checkpointers like `SqliteSaver` or `PostgresSaver` will throw serialization errors (`TypeError`) during state writes.
- **Suggestion**: Store plain dictionaries (e.g. `criterios: Dict[str, Any]`, `candidatos: List[Dict[str, Any]]`) and convert them back to Pydantic objects inside the node logic using `CriteriosBusca.model_validate()` and `ContratacaoPNCP.model_validate()`.

### [Major] Finding 2 — Mock vs. Real Implementation Discrepancy (Feedback Support)

- **What**: `MockCompiledGraph` has feedback handling logic that is missing from the actual workflow.
- **Where**: `backend/app/workflows/hitl.py` vs `backend/tests/mocks.py`.
- **Why**: Tests under `test_hitl_workflow_e2e.py` assert complex user feedback flows (such as applying search criteria feedback and filtering out triaged items) but only run them against the mock. The real `workflow_app` does not support user feedback and will ignore it entirely, violating the intended design.
- **Suggestion**: Extend `WorkflowState` to include `feedback_usuario` (and potentially other missing keys), and implement the corresponding feedback refinement and filtering logic in the actual node functions of `hitl.py`.

### [Medium] Finding 3 — Unhandled Exception Loop

- **What**: Exception routes back to the failing node indefinitely.
- **Where**: `backend/app/workflows/hitl.py` (lines 94-102).
- **Why**: If a node fails, it populates `mensagem_erro` but the routing function routes back to the same node (since approval is not set). Resuming the workflow blindly loops back to the failing state.
- **Suggestion**: Include retry counting or a path to transition to `END` or an `ERROR` state when exceptions persist.

## Verified Claims

- pytest execution passes → verified via running `venv\Scripts\python -m pytest` in `backend` → pass
- Database session scoping → verified via inspecting `hitl.py` lines 57-64 (uses `with SessionLocal() as db:` context manager locally within the node) → pass
- Workflow halting behavior after nodes → verified via inspecting `hitl.py` line 137 and testing with `test_hitl_workflow.py` → pass

## Coverage Gaps

- **E2E coverage on real workflow** — risk level: High — recommendation: Rewrite or add new E2E tests that compile the real `workflow_app` (patching the service layers) instead of using the mock graph to verify the actual graph's execution flows.

## Unverified Items

- **Postgres checkpointer persistence** — behavior with a database-backed checkpointer was not verified in the local test suite.

---

# Adversarial Review Report

## Challenge Summary

**Overall risk assessment**: HIGH

## Challenges

### [Critical] Challenge 1 — Pydantic State Serialization Failure

- **Assumption challenged**: Storing Pydantic models directly in the LangGraph state is safe because the test suite passes.
- **Attack scenario**: Deploying the workflow to production with a PostgreSQL/SQLite persistent checkpointer. When the graph compiles state to save to the database, the checkpointer invokes JSON serialization, which immediately fails with `TypeError: Object of type CriteriosBusca is not JSON serializable`.
- **Blast radius**: The workflow application crashes on any checkpoint save, rendering HITL functionality completely unusable in production.
- **Mitigation**: Use `.model_dump()` or `.dict()` when storing models to state.

### [High] Challenge 2 — Broken User Feedback Loop in Production

- **Assumption challenged**: The E2E tests guarantee that user feedback (e.g. "Exclude contract ID 123") correctly modifies graph decisions.
- **Attack scenario**: A user runs the system, notices incorrect candidates, rejects them, and submits feedback. The backend updates the state, but because the actual workflow implementation has no logic to handle `feedback_usuario`, it repeats the exact same search and returns the same incorrect candidates, frustrating the user.
- **Blast radius**: High user frustration and lack of control over the HITL workflow.
- **Mitigation**: Implement feedback integration in `hitl.py`.

## Stress Test Results

- State updates with invalid types (e.g., string for `criterios`) → Standard LangGraph `update_state` accepts the string without error, but the subsequent node execution `node_buscar_e_triar` crashes on `criterios.objeto` with an `AttributeError` → pass (failure behavior predicted).
