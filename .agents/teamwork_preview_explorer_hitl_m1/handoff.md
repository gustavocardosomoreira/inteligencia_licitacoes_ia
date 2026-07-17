# Handoff Report — HITL Workflow in LangGraph Planning (Milestone 1)

## 1. Observation

During the investigation of the `inteligencia-licitacoes-ia` backend codebase, the following files and definitions were examined:

- **`backend/app/services/triage.py`**:
  - Class `TriageService` constructor signature:
    ```python
    15:     def __init__(self, llm: BaseChatModel):
    16:         self.llm = llm
    ```
  - Class methods:
    - `gerar_criterios_de_busca(self, descricao_necessidade: str) -> CriteriosBusca` (lines 26-38)
    - `avaliar_candidatos(self, criterios: CriteriosBusca, candidatos: List[ContratacaoPNCP]) -> List[Dict[str, Any]]` (lines 40-67)

- **`backend/app/services/ingestion.py`**:
  - Class `IngestionService` constructor signature:
    ```python
    15:     def __init__(self, db_session: Session):
    16:         self.pncp_client = PNCPClient()
    17:         self.db = db_session
    ```
  - Class methods:
    - `buscar_lista_contratacoes(self, termo_busca: str, data_inicial: str) -> List[ContratacaoPNCP]` (lines 20-44)
    - `buscar_metadados_com_cache(self, numero_controle_pncp: str) -> Optional[ContratacaoPNCP]` (lines 46-89)

- **`backend/app/db/session.py`**:
  - Contains SQLAlchemy configuration:
    ```python
    23: SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    ...
    29: def get_db():
    30:     """
    31:     Função geradora (dependência) para obter uma sessão de banco de dados
    32:     a cada requisição da API FastAPI e fechar após o uso.
    33:     """
    34:     db: Session = SessionLocal()
    35:     try:
    36:         yield db
    37:     finally:
    38:         db.close()
    ```

- **`backend/app/domain/models.py`**:
  - Contains the domain models: `TipoClassificacao` (Enum), `ResultadoTriagemEnum` (Enum), `CriteriosBusca` (BaseModel), `ContratacaoPNCP` (BaseModel), and `ResultadoTriagem` (BaseModel).

- **`backend/main.py`**:
  - Starts the FastAPI app and initializes the SQLite tables:
    ```python
    23: @app.on_event("startup")
    24: def startup_event():
    25:     inicializar_banco()
    ```

- **`backend/requirements.txt`**:
  - LangGraph is listed as a dependency:
    ```
    7: langgraph
    ```

- **Directory Status**:
  - `backend/app/workflows/` and `backend/tests/` do not currently exist in the codebase.

---

## 2. Logic Chain

1. **Service Instantiation in LangGraph Nodes**:
   - `TriageService` requires a `BaseChatModel` instance. The factory function `obter_llm()` in `app/llm/factory.py` reads configuration (Ollama, OpenAI, Anthropic) and returns a preconfigured `BaseChatModel`. Thus, nodes can easily instantiate it using `TriageService(llm=obter_llm())`.
   - `IngestionService` requires a SQLAlchemy `Session` (`db_session`). In LangGraph, states are checkpointed and serialized (e.g. via `MemorySaver`), meaning a live database connection pool session **must not** be stored in the graph state.
   - Consequently, the database session should be managed locally within each node function using a context manager around `SessionLocal()` (e.g., `with SessionLocal() as db:`), ensuring connections are opened on demand and closed cleanly at the end of node execution.

2. **Graph Structure Planning (`backend/app/workflows/hitl.py`)**:
   - **State**: The TypedDict state `WorkflowState` should store the input requirements (`descricao_necessidade`, `data_inicial`), the output models (`criterios` as `CriteriosBusca`, `candidatos` as `List[ContratacaoPNCP]`, `resultados_triagem` as a list of dicts), approval flags (`criterios_aprovados`, `resultados_aprovados`), and error logging (`mensagem_erro`).
   - **Nodes**:
     - `node_gerar_criterios`: Generates criteria via `TriageService.gerar_criterios_de_busca`, saves to state, sets `criterios_aprovados = False`.
     - `node_buscar_e_triar`: Instantiates `IngestionService` using the context-managed database session, calls `buscar_lista_contratacoes` (using `criterios.objeto` as search term), passes the results to `TriageService.avaliar_candidatos`, saves candidates and evaluation results to state, and sets `resultados_aprovados = False`.
     - `node_finalizar`: Performs final bookkeeping (and database persistence of approved results, if necessary) and cleans up.
   - **Interrupt Mechanism**:
     - Compiling the state graph with `interrupt_after=["node_gerar_criterios", "node_buscar_e_triar"]` allows the graph to pause execution immediately after these nodes run.
     - When paused, the state will be checkpointed. The user can fetch the state, edit/approve the variables (using `update_state(config, {"criterios": updated_criterios, "criterios_aprovados": True})`), and resume the workflow.
     - Conditional edges `route_after_criterios` and `route_after_triage` check these approval flags to either advance the execution or loop/halt if not approved.

3. **Test Structure Planning (`backend/tests/test_hitl_workflow.py`)**:
   - To verify the state transitions and pausing/resuming, a test suite with mocks should be written.
   - The test should mock LLM calls and API calls (`PNCPClient`) to avoid external system dependency.
   - The test asserts:
     - The graph pauses after running `node_gerar_criterios`.
     - `criterios_aprovados` is initially `False`.
     - Updating `criterios` and setting `criterios_aprovados=True` via `update_state` allow the graph to proceed when resumed.
     - The graph pauses again after running `node_buscar_e_triar`.
     - `resultados_aprovados` is initially `False`.
     - Setting `resultados_aprovados=True` via `update_state` enables completion.
     - The graph successfully finalizes (returns no next nodes).

---

## 3. Caveats

- **Transient Checkpointer**: `MemorySaver` keeps thread states in-memory. If the app restarts, current workflow states are lost. In production, a persistent database-backed checkpointer (like `SqliteSaver` or `PostgresSaver`) should be used.
- **Search Parameter Handling**: `buscar_lista_contratacoes` accepts a single `termo_busca` string. The plan maps `criterios.objeto` as the primary search term. If multiple terms or synonyms are to be searched, the node logic would need to iterate and combine ingestion lists, which might lead to duplicate records. De-duplication should be handled if so.
- **SQLite Concurrency**: Standard SQLite configuration is thread-safe due to `check_same_thread=False` in `session.py`, but SQLite has write-locking behavior. A scoped context manager in each node ensures locks are minimized.

---

## 4. Conclusion

The planned architecture is clean, follows standard LangGraph Human-in-the-loop patterns, avoids database connection leaks, and can be verified using unit tests.

### Proposed Code: `backend/app/workflows/hitl.py`

```python
from typing import TypedDict, List, Dict, Any, Optional
from langgraph.graph import StateGraph, END
from langgraph.checkpoint.memory import MemorySaver

from app.domain.models import CriteriosBusca, ContratacaoPNCP
from app.llm.factory import obter_llm
from app.services.triage import TriageService
from app.services.ingestion import IngestionService
from app.db.session import SessionLocal

# 1. State Schema
class WorkflowState(TypedDict):
    descricao_necessidade: str
    data_inicial: str
    criterios: Optional[CriteriosBusca]
    criterios_aprovados: bool
    candidatos: List[ContratacaoPNCP]
    resultados_triagem: List[Dict[str, Any]]
    resultados_aprovados: bool
    mensagem_erro: Optional[str]

# 2. Node Functions
def node_gerar_criterios(state: WorkflowState) -> Dict[str, Any]:
    """
    Gera critérios de busca técnicos a partir da necessidade descrita pelo usuário.
    """
    try:
        llm = obter_llm()
        triage_service = TriageService(llm=llm)
        
        criterios: CriteriosBusca = triage_service.gerar_criterios_de_busca(
            descricao_necessidade=state["descricao_necessidade"]
        )
        
        return {
            "criterios": criterios,
            "criterios_aprovados": False,  # Reseta para aprovação humana
            "mensagem_erro": None
        }
    except Exception as e:
        return {
            "mensagem_erro": f"Erro em node_gerar_criterios: {str(e)}"
        }

def node_buscar_e_triar(state: WorkflowState) -> Dict[str, Any]:
    """
    Busca as contratações no PNCP e realiza a triagem IA.
    """
    try:
        criterios = state.get("criterios")
        data_inicial = state.get("data_inicial")
        
        if not criterios:
            raise ValueError("Critérios de busca ausentes na transição.")
            
        # IngestionService exige Session do SQLAlchemy (gerido por context manager)
        with SessionLocal() as db:
            ingestion_service = IngestionService(db_session=db)
            
            # Realiza a busca no PNCP com o objeto gerado
            candidatos: List[ContratacaoPNCP] = ingestion_service.buscar_lista_contratacoes(
                termo_busca=criterios.objeto,
                data_inicial=data_inicial
            )
            
        # TriageService avalia os candidatos contra os critérios técnicos
        llm = obter_llm()
        triage_service = TriageService(llm=llm)
        resultados_triagem = triage_service.avaliar_candidatos(
            criterios=criterios,
            candidatos=candidatos
        )
        
        return {
            "candidatos": candidatos,
            "resultados_triagem": resultados_triagem,
            "resultados_aprovados": False,  # Reseta para aprovação humana
            "mensagem_erro": None
        }
    except Exception as e:
        return {
            "mensagem_erro": f"Erro em node_buscar_e_triar: {str(e)}"
        }

def node_finalizar(state: WorkflowState) -> Dict[str, Any]:
    """
    Consolida e finaliza o fluxo.
    """
    return {
        "mensagem_erro": None
    }

# 3. Routing Functions
def route_after_criterios(state: WorkflowState) -> str:
    if state.get("criterios_aprovados"):
        return "node_buscar_e_triar"
    return "node_gerar_criterios"

def route_after_triage(state: WorkflowState) -> str:
    if state.get("resultados_aprovados"):
        return "node_finalizar"
    return "node_buscar_e_triar"

# 4. Graph Compilation
workflow = StateGraph(WorkflowState)

workflow.add_node("node_gerar_criterios", node_gerar_criterios)
workflow.add_node("node_buscar_e_triar", node_buscar_e_triar)
workflow.add_node("node_finalizar", node_finalizar)

workflow.set_entry_point("node_gerar_criterios")

workflow.add_conditional_edges(
    "node_gerar_criterios",
    route_after_criterios,
    {
        "node_buscar_e_triar": "node_buscar_e_triar",
        "node_gerar_criterios": "node_gerar_criterios"
    }
)

workflow.add_conditional_edges(
    "node_buscar_e_triar",
    route_after_triage,
    {
        "node_finalizar": "node_finalizar",
        "node_buscar_e_triar": "node_buscar_e_triar"
    }
)

workflow.add_edge("node_finalizar", END)

memory = MemorySaver()

workflow_app = workflow.compile(
    checkpointer=memory,
    interrupt_after=["node_gerar_criterios", "node_buscar_e_triar"]
)
```

### Proposed Code: `backend/tests/test_hitl_workflow.py`

```python
from unittest.mock import MagicMock, patch
import pytest
from app.workflows.hitl import workflow_app
from app.domain.models import CriteriosBusca, ContratacaoPNCP, TipoClassificacao

def test_hitl_workflow_lifecycle():
    config = {"configurable": {"thread_id": "test-thread-hitl"}}
    initial_state = {
        "descricao_necessidade": "Serviços de cloud computing AWS",
        "data_inicial": "2026-07-01",
        "criterios": None,
        "criterios_aprovados": False,
        "candidatos": [],
        "resultados_triagem": [],
        "resultados_aprovados": False,
        "mensagem_erro": None
    }
    
    # 1. Mocks de Serviços e IA para a primeira etapa
    mock_criterios = CriteriosBusca(
        objeto="Hospedagem em nuvem",
        sinonimos_tecnicos=["cloud", "aws", "nuvem"],
        tipo_classificacao=TipoClassificacao.SIMPLES,
        criterio_completo="Ambiente de nuvem gerenciada AWS",
        criterio_parcial="Hospedagem em nuvem sem suporte"
    )
    
    with patch("app.workflows.hitl.TriageService") as mock_triage_class:
        mock_triage_instance = MagicMock()
        mock_triage_class.return_value = mock_triage_instance
        mock_triage_instance.gerar_criterios_de_busca.return_value = mock_criterios
        
        # Inicia a execução do grafo
        events = list(workflow_app.stream(initial_state, config))
        
    # 2. Verifica a pausa e o estado pós-geração de critérios
    state = workflow_app.get_state(config)
    assert state.values["criterios"] == mock_criterios
    assert state.values["criterios_aprovados"] is False
    assert state.next == ("node_buscar_e_triar",)  # Pausa antes da busca
    
    # 3. Usuário atualiza os critérios e aprova
    updated_criterios = CriteriosBusca(
        objeto="Hospedagem em nuvem AWS e Google Cloud",  # Edição do usuário
        sinonimos_tecnicos=["cloud", "aws", "gcp"],
        tipo_classificacao=TipoClassificacao.SIMPLES,
        criterio_completo="Ambiente de nuvem gerenciada",
        criterio_parcial="Hospedagem em nuvem"
    )
    
    workflow_app.update_state(
        config,
        {"criterios": updated_criterios, "criterios_aprovados": True},
        as_node="node_gerar_criterios"
    )
    
    # 4. Mocks de Ingestão e Triagem para a segunda etapa
    mock_candidatos = [
        ContratacaoPNCP(
            numero_controle_pncp="12345-2026-0001",
            orgao_nome="Ministério da Tecnologia",
            modalidade_id=1,
            data_publicacao_pncp="2026-07-05",
            valorTotalEstimado=150000.0,
            title="Licitação Nuvem",
            description="Contratação de infraestrutura de nuvem"
        )
    ]
    
    mock_resultados = [{
        "contratacao": mock_candidatos[0].model_dump(),
        "triagem_ia": {
            "analysis": "Adequado para os requisitos de nuvem.",
            "resultado": "MATCH"
        }
    }]
    
    with patch("app.workflows.hitl.TriageService") as mock_triage_class, \
         patch("app.workflows.hitl.IngestionService") as mock_ingestion_class:
         
        mock_triage_instance = MagicMock()
        mock_triage_class.return_value = mock_triage_instance
        mock_triage_instance.avaliar_candidatos.return_value = mock_resultados
        
        mock_ingestion_instance = MagicMock()
        mock_ingestion_class.return_value = mock_ingestion_instance
        mock_ingestion_instance.buscar_lista_contratacoes.return_value = mock_candidatos
        
        # Resume a execução passando None
        events2 = list(workflow_app.stream(None, config))
        
    # 5. Verifica a segunda pausa (após busca e triagem)
    state2 = workflow_app.get_state(config)
    assert len(state2.values["candidatos"]) == 1
    assert state2.values["resultados_triagem"] == mock_resultados
    assert state2.values["resultados_aprovados"] is False
    assert state2.next == ("node_finalizar",)
    
    # 6. Usuário aprova os resultados e finaliza
    workflow_app.update_state(
        config,
        {"resultados_aprovados": True},
        as_node="node_buscar_e_triar"
    )
    
    events3 = list(workflow_app.stream(None, config))
    
    # 7. Verifica conclusão
    final_state = workflow_app.get_state(config)
    assert final_state.next == ()  # Finalizado com sucesso
```

---

## 5. Verification Method

To verify the implementation once written:

1. **Install Requirements**: Ensure all backend dependencies (specifically `langgraph` and `pytest`) are installed:
   ```bash
   pip install -r backend/requirements.txt pytest
   ```
2. **Execute Tests**: Run the pytest command targeting the new test file:
   ```bash
   pytest backend/tests/test_hitl_workflow.py
   ```
3. **Invalidation conditions**: The verification fails if:
   - The test fails to pause after `node_gerar_criterios` or `node_buscar_e_triar`.
   - The SQLAlchemy Session is stored directly in the state, causing serialization failures during checkpointer saves.
   - The graph fails to transition to `node_finalizar` after the approvals are set.
