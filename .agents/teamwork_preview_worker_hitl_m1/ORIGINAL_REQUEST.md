## 2026-07-10T14:04:44Z

Your task is to implement the LangGraph HITL workflow in `backend/app/workflows/hitl.py` and create unit/integration tests in `backend/tests/test_hitl_workflow.py`.

MANDATORY INTEGRITY WARNING:
> DO NOT CHEAT. All implementations must be genuine. DO NOT
> hardcode test results, create dummy/facade implementations, or
> circumvent the intended task. A Forensic Auditor will independently
> verify your work. Integrity violations WILL be detected and your
> work WILL be rejected.

Guidelines:
1. Implement `backend/app/workflows/hitl.py` following the structure proposed in the explorer's handoff:
   - Define a `WorkflowState` schema:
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
   - Implement `node_gerar_criterios` which calls `TriageService.gerar_criterios_de_busca`.
   - Implement `node_buscar_e_triar` which retrieves a DB session using a context manager (`with SessionLocal() as db:`), calls `IngestionService.buscar_lista_contratacoes`, and then triages the candidates using `TriageService.avaliar_candidatos`.
   - Implement `node_finalizar` as the final node.
   - Implement conditional routing functions `route_after_criterios` and `route_after_triage`.
   - Compile the graph with a `MemorySaver` checkpointer and configure it to interrupt after `node_gerar_criterios` and `node_buscar_e_triar`.
2. Create `backend/tests/test_hitl_workflow.py` to test the entire lifecycle of the workflow:
   - Mock `TriageService` and `IngestionService` appropriately to avoid hitting real external endpoints.
   - Assert that the graph halts at the first interrupt after criteria generation.
   - Inject updated criteria and set `criterios_aprovados=True` via `update_state` (with `as_node="node_gerar_criterios"`), then resume.
   - Assert that the graph halts at the second interrupt after search & triage.
   - Inject `resultados_aprovados=True` via `update_state` (with `as_node="node_buscar_e_triar"`), then resume.
   - Assert that the graph completes successfully.
3. Run tests using pytest within the backend virtual environment to verify your changes. The backend virtual environment is located at `backend/venv`. Execute pytest from the `backend` directory.
4. Save your handoff report to `handoff.md` in your agent directory: `c:\Users\gustavomoreira\Documents\Antigravity Projects\inteligencia-licitacoes-ia\.agents\teamwork_preview_worker_hitl_m1\handoff.md`.
5. Let me know when you are done by sending a message.
