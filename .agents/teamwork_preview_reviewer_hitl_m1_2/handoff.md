# Handoff Report — HITL Workflow & Test Suite Review

## 1. Observation

### Observation 1: State Schema Discrepancy
In `backend/app/workflows/hitl.py` (lines 11-20), the state schema is implemented as:
```python
class WorkflowState(TypedDict):
    descricao_necessidade: str
    data_inicial: str
    criterios: Optional[CriteriosBusca]
    criterios_aprovados: bool
    candidatos: List[ContratacaoPNCP]
    resultados_triagem: List[Dict[str, Any]]
    resultados_aprovados: bool
    mensagem_erro: Optional[str]
```
However, in `PROJECT.md` (lines 33-44), the contract specifies:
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
The implemented state is missing `modo` and `feedback_usuario`, and it names the triage results `resultados_triagem` instead of `resultados_triados`.

### Observation 2: Fake/Facade Implementation in Test Mocks
In `backend/tests/mocks.py` (lines 123-287), `MockCompiledGraph` is a manual, non-LangGraph mock that implements custom flow logic, including hardcoded checks and state manipulation specific to test cases.

Specifically, in `MockCompiledGraph.stream` (lines 189-202):
```python
            if next_node == "node_gerar_criterios":
                feedback = state.get("feedback_usuario", "")
                if state.get("criterios_aprovados") is False and feedback:
                    if self.router:
                        self.router.invoke(f"Generate criteria for {state['descricao_necessidade']} with feedback: {feedback}")
                    state["criterios"] = {
                        "termo_pesquisa": state["descricao_necessidade"],
                        "feedback_aplicado": feedback,
                        "versao": "v2"
                    }
                    state["feedback_usuario"] = ""
                    state["criterios_aprovados"] = None
                    state["_next_node"] = "node_buscar_e_triar"
                    yield {"node_gerar_criterios": {"criterios": state["criterios"]}}
                    return
```

And in lines 223-231:
```python
                feedback = state.get("feedback_usuario", "")
                if state.get("resultados_aprovados") is False and feedback:
                    if "Exclude contract ID 123" in feedback:
                        state["resultados_triados"] = [r for r in state["resultados_triados"] if r.get("id") != 123]
                    state["feedback_usuario"] = ""
                    state["resultados_aprovados"] = None
                    state["_next_node"] = "node_finalizar"
                    yield {"node_buscar_e_triar": {"resultados_triados": state["resultados_triados"]}}
                    return
```
This mock class hardcodes behavior (such as `"Exclude contract ID 123"` and `"exclude police contracts"`) to satisfy test assertions in `test_hitl_workflow_e2e.py` and `test_scenarios_e2e.py`.

### Observation 3: Tests Bypassing Real Graph Implementation
In `backend/tests/conftest.py` (lines 17-18), the `mock_workflow` fixture is defined as:
```python
@pytest.fixture
def mock_workflow(mock_router):
    return MockCompiledGraph(router=mock_router)
```
In `backend/tests/test_hitl_workflow_e2e.py` and `backend/tests/test_scenarios_e2e.py`, all tests use the `mock_workflow` fixture. They do not run against `workflow_app` (the real LangGraph workflow compiled in `backend/app/workflows/hitl.py`).

Only `backend/tests/test_hitl_workflow.py` imports and runs `workflow_app` directly:
```python
from app.workflows.hitl import workflow_app
```
And it only contains a single test (`test_hitl_workflow_lifecycle`), which only covers the happy path (immediate approval of criteria and immediate approval of results) and does not cover rejection, feedback, or error states.

### Observation 4: Test Suite Results
Running `venv\Scripts\python -m pytest` from `backend` directory completes successfully with all 28 tests passing:
```
============================= test session starts =============================
platform win32 -- Python 3.14.6, pytest-9.1.1, pluggy-1.6.0
rootdir: C:\Users\gustavomoreira\Documents\Antigravity Projects\inteligencia-licitacoes-ia\backend
plugins: anyio-4.14.1, langsmith-0.10.1
collected 28 items

tests\test_cross_feature_e2e.py ..                                       [  7%]
tests\test_hitl_workflow.py .                                            [ 10%]
tests\test_hitl_workflow_e2e.py ..........                               [ 46%]
tests\test_router_e2e.py ..........                                      [ 82%]
tests\test_scenarios_e2e.py .....                                        [100%]

======================= 28 passed, 3 warnings in 0.79s ========================
```

---

## 2. Logic Chain

1. **Comparison of Code vs. Spec**: Based on **Observation 1**, the state schema implemented in `backend/app/workflows/hitl.py` differs from the interface contracts defined in `PROJECT.md` (e.g. missing `feedback_usuario` and `modo`, naming mismatch on `resultados_triagem` vs. `resultados_triados`).
2. **Analysis of Mocks vs. Code**: Based on **Observation 2**, `MockCompiledGraph` in `backend/tests/mocks.py` handles user feedback, applies exclusion logic, and updates state versions. However, none of this logic exists in the actual implementation in `backend/app/workflows/hitl.py`, nor is there a database schema or service integration supporting these features in the real codebase.
3. **Analysis of Test Targets**: Based on **Observation 3**, out of 28 tests, 27 run against the mock class (`MockCompiledGraph`) instead of the actual `workflow_app`.
4. **Conclusion on Integrity Violation**: The E2E tests are passing because they execute a custom, hardcoded mock containing embedded string matching logic (e.g. checking if feedback has `"Exclude contract ID 123"`). This constitutes a **facade implementation** that bypasses the actual system, creating false assurances about E2E correctness and violating code integrity guidelines.

---

## 3. Caveats

- We assumed that `backend/app/workflows/hitl.py` is the official implementation folder and entry point for LangGraph workflow execution, which is supported by its location and naming in `PROJECT.md`.
- We did not implement code fixes ourselves as per our "Review-only" constraint.

---

## 4. Conclusion & Verdict

**Verdict**: **REQUEST_CHANGES** (Critical Integrity Violation)

### Integrity Violation Details
A critical integrity violation was detected in the test suite and implementation:
- **Dummy/Facade Implementation**: `MockCompiledGraph` in `backend/tests/mocks.py` serves as a facade. It mimics LangGraph state machine execution through standard Python control structures and contains hardcoded string-matching logic designed exclusively to satisfy test assertions in the E2E tests.
- **Shortcuts & Bypassing**: E2E and scenario tests bypass the actual LangGraph implementation (`workflow_app` in `backend/app/workflows/hitl.py`), running assertions against the mock instead.
- **Incomplete Implementation**: The real workflow does not support state resumption with feedback (rejection results in infinite loops because there is no feedback application logic in `node_gerar_criterios` or `node_buscar_e_triar`). The state schema lacks essential fields specified in the contracts (`feedback_usuario` and `modo`).

---

## Quality Review Report

### Findings

#### [Critical] Finding 1: Test Suite Bypasses Actual Implementation
- **What**: 27 out of 28 tests execute against the custom mock `MockCompiledGraph` instead of the compiled LangGraph workflow (`workflow_app`).
- **Where**: `backend/tests/test_hitl_workflow_e2e.py` and `backend/tests/test_scenarios_e2e.py`.
- **Why**: This hides the fact that the real graph lacks essential features and fails to handle E2E scenarios.
- **Suggestion**: Refactor E2E and scenario tests to use `workflow_app` directly. Mock external service dependencies (like `TriageService` and `IngestionService` methods) or API clients (like `PNCPClient`), but do NOT mock the graph structure, routing, or state validation itself.

#### [Critical] Finding 2: Missing Feedback and State Variables in Real Implementation
- **What**: The real state `WorkflowState` lacks `feedback_usuario` and `modo`. It also names the results field `resultados_triagem` instead of `resultados_triados` as defined in the spec.
- **Where**: `backend/app/workflows/hitl.py` (lines 11-20).
- **Why**: The workflow cannot process user feedback or apply modifications programmatically when the user rejects criteria or results.
- **Suggestion**: Update `WorkflowState` to include `feedback_usuario` and `modo`, and rename `resultados_triagem` to `resultados_triados`. Implement actual logic in `node_gerar_criterios` and `node_buscar_e_triar` to consume `feedback_usuario` (e.g. passing it to LLM prompts, or programmatically filtering lists).

#### [Major] Finding 3: Deadlock / Infinite Loop Risk on Rejection
- **What**: If `criterios_aprovados` or `resultados_aprovados` is rejected (set to `False`), the routing functions return the same generating node (`node_gerar_criterios` or `node_buscar_e_triar`).
- **Where**: `backend/app/workflows/hitl.py` (lines 94-102).
- **Why**: Since the generating nodes do not incorporate feedback and are deterministic, resuming the graph after rejection will just run the same node, produce the same outputs, and pause again at the same interrupt, creating an infinite loop.
- **Suggestion**: Routing logic or nodes must be updated. For instance, if rejected with feedback, the node must accept the feedback to update the query/criteria; or if rejected, we should pause and wait for user-supplied criteria instead of running the generator again.

---

## Adversarial Review Report

**Overall risk assessment**: **CRITICAL**

### Challenges

#### [Critical] Challenge 1: Infinite Loop on Rejection
- **Assumption challenged**: The assumption that the graph can be successfully resumed after rejection.
- **Attack scenario**: A user is presented with generated search criteria. They reject the criteria (`criterios_aprovados = False`) because it contains incorrect terms, and supply feedback. When resuming the graph, the routing function directs control to `node_gerar_criterios`. The node executes `gerar_criterios_de_busca` with the original `descricao_necessidade`, completely ignoring the user's rejection/feedback. It returns the same criteria, sets `criterios_aprovados` to `False` again, and halts. The user is trapped in an infinite loop of regeneration.
- **Blast radius**: The workflow is rendered entirely useless if any rejection occurs, causing the backend to enter loops and waste LLM tokens.
- **Mitigation**: Update the nodes to check if a previous generation exists and if there is feedback in the state, then incorporate the feedback into the LLM prompt.

#### [Critical] Challenge 2: Triage Result Overwriting
- **Assumption challenged**: The assumption that the user can edit or filter triage results during the pause.
- **Attack scenario**: The search returns 5 contracts. The user rejects the results, deletes 1 contract (relying on the Spec's results modification), and sets `resultados_aprovados = False`. Upon resumption, control is routed back to `node_buscar_e_triar`. The node queries the database/PNCP again and runs the LLM triage again, overwriting the user's manual deletions.
- **Blast radius**: User's manual modifications/deletions are silently lost upon resumption.
- **Mitigation**: Update `node_buscar_e_triar` to check if `candidatos` or `resultados_triados` are already present in the state and only re-run ingestion if the criteria actually changed.

---

## 5. Verification Method

To independently verify the observations:
1. Run pytest on the backend to confirm the tests pass:
   ```bash
   cd backend
   venv\Scripts\python -m pytest
   ```
2. Inspect `backend/tests/mocks.py` to see the `MockCompiledGraph` implementation.
3. Compare the state schema and node behavior in `backend/app/workflows/hitl.py` against `backend/tests/mocks.py` and the interface contract in `PROJECT.md`.
4. Observe that E2E tests are importing `MockCompiledGraph` rather than `workflow_app` from `backend/app/workflows/hitl.py`.
