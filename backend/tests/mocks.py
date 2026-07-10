import logging
from typing import Any, Dict, List, Optional, Union, Generator
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import BaseMessage, AIMessage
from langchain_core.outputs import ChatResult, ChatGeneration
from langchain_core.callbacks import CallbackManagerForLLMRun
from pydantic import Field

# Try importing litellm exceptions, fallback to mock exceptions if not installed
try:
    from litellm.exceptions import APIError as RealAPIError, RateLimitError as RealRateLimitError
    
    class APIError(RealAPIError):
        def __init__(self, message="API Error", model="mock-model", status_code=500, llm_provider="mock-provider", **kwargs):
            # RealAPIError has status_code as first positional argument
            super().__init__(status_code, message, llm_provider, model, **kwargs)
            
    class RateLimitError(RealRateLimitError):
        def __init__(self, message="Rate Limit Error", model="mock-model", llm_provider="mock-provider", **kwargs):
            super().__init__(message, llm_provider, model, **kwargs)
except ImportError:
    class APIError(Exception):
        def __init__(self, message="API Error", model=None, status_code=500, llm_provider=None):
            super().__init__(message)
            self.message = message
            self.model = model
            self.status_code = status_code
            self.llm_provider = llm_provider
            
    class RateLimitError(Exception):
        def __init__(self, message="Rate Limit Error", model=None, status_code=429, llm_provider=None):
            super().__init__(message)
            self.message = message
            self.model = model
            self.status_code = status_code
            self.llm_provider = llm_provider

class Timeout(Exception):
    pass

class RouterAllProvidersFailedError(Exception):
    pass

class RouterLLM(BaseChatModel):
    models_config: List[Dict[str, Any]] = Field(default_factory=list)
    attempts: List[Dict[str, Any]] = Field(default_factory=list)
    failures: Dict[str, Any] = Field(default_factory=dict)
    timeout: float = 10.0
    simulate_timeout: Optional[str] = None

    def __init__(self, **kwargs: Any):
        if "models_config" not in kwargs or kwargs["models_config"] is None:
            raise ValueError("models_config is required")
        models_config = kwargs["models_config"]
        if not isinstance(models_config, list):
            raise ValueError("models_config must be a list")
        if not models_config:
            raise ValueError("models_config cannot be empty")
        for config in models_config:
            if not isinstance(config, dict) or "model" not in config:
                raise ValueError("Each model configuration must be a dict with a 'model' key")
        super().__init__(**kwargs)

    @property
    def _llm_type(self) -> str:
        return "router-llm-mock"

    def _generate(
        self,
        messages: List[BaseMessage],
        stop: Optional[List[str]] = None,
        run_manager: Optional[CallbackManagerForLLMRun] = None,
        **kwargs: Any,
    ) -> ChatResult:
        if not self.models_config:
            raise ValueError("Empty model configuration")
            
        last_exception = None
        for i, config in enumerate(self.models_config):
            model_name = config.get("model")
            
            # Record attempt
            self.attempts.append({"model": model_name, "index": i})
            
            # Check if we should simulate failure for this model
            exc = None
            if str(i) in self.failures:
                exc = self.failures[str(i)]
            elif i in self.failures:
                exc = self.failures[i]
            elif model_name in self.failures:
                exc = self.failures[model_name]
                
            if exc is not None:
                last_exception = exc
                logging.warning(f"Simulating failure on model {model_name}: {exc}")
                continue
                
            # Simulate timeout
            if self.simulate_timeout == model_name:
                last_exception = Timeout(f"Request to {model_name} timed out")
                logging.warning(f"Simulating timeout on model {model_name}")
                continue
                
            # If successful, return response
            content = f"Response from {model_name}"
            generation = ChatGeneration(message=AIMessage(content=content))
            return ChatResult(generations=[generation])
            
        # If we get here, all models failed
        raise RouterAllProvidersFailedError(f"All providers failed. Last error: {last_exception}")


class StateSnapshot:
    def __init__(self, values: Dict[str, Any], next_nodes: tuple):
        self.values = values
        self.next = next_nodes


class MockMemorySaver:
    def __init__(self):
        self.storage = {}

    def get(self, config: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        thread_id = config.get("configurable", {}).get("thread_id")
        return self.storage.get(thread_id)

    def put(self, config: Dict[str, Any], checkpoint: Dict[str, Any]) -> None:
        thread_id = config.get("configurable", {}).get("thread_id")
        if thread_id:
            self.storage[thread_id] = checkpoint


class MockCompiledGraph:
    def __init__(self, router: Optional[RouterLLM] = None, checkpointer: Optional[MockMemorySaver] = None):
        self.router = router
        self.checkpointer = checkpointer if checkpointer else MockMemorySaver()
        
    @property
    def db(self):
        return self.checkpointer.storage

    def get_state(self, config: Dict[str, Any]) -> StateSnapshot:
        thread_id = config.get("configurable", {}).get("thread_id")
        if not thread_id or thread_id not in self.db:
            return StateSnapshot({}, ())
        state = self.db[thread_id]
        next_nodes = ()
        if state.get("_next_node"):
            next_nodes = (state["_next_node"],)
        return StateSnapshot(dict(state), next_nodes)

    def update_state(self, config: Dict[str, Any], values: Dict[str, Any], as_node: Optional[str] = None) -> None:
        thread_id = config.get("configurable", {}).get("thread_id")
        if not thread_id:
            raise ValueError("thread_id is required in config")
        if thread_id not in self.db:
            self.db[thread_id] = {}
        
        # Validation for state transitions
        if "criterios" in values and values["criterios"] is not None and not isinstance(values["criterios"], dict):
            raise ValueError("Invalid state transition: criterios must be a dictionary")
        if "descricao_necessidade" in values and not isinstance(values["descricao_necessidade"], str):
            raise ValueError("Invalid state transition: descricao_necessidade must be a string")
            
        self.db[thread_id].update(values)

    def stream(self, input_state: Optional[Dict[str, Any]], config: Dict[str, Any]) -> Generator[Dict[str, Any], None, None]:
        thread_id = config.get("configurable", {}).get("thread_id")
        if not thread_id:
            raise ValueError("thread_id is required in config")
            
        if thread_id not in self.db:
            if input_state is None:
                raise ValueError("Initial state input required")
            if "descricao_necessidade" not in input_state:
                raise ValueError("Missing initial state key: descricao_necessidade")
            state = {
                "descricao_necessidade": input_state.get("descricao_necessidade"),
                "data_inicial": input_state.get("data_inicial", "2026-07-10"),
                "modo": input_state.get("modo", "auto"),
                "criterios": None,
                "candidatos": [],
                "resultados_triados": [],
                "criterios_aprovados": None,
                "resultados_aprovados": None,
                "feedback_usuario": "",
                "_next_node": "node_gerar_criterios"
            }
            self.db[thread_id] = state
        else:
            state = self.db[thread_id]
            if input_state:
                state.update(input_state)

        while state.get("_next_node"):
            next_node = state["_next_node"]
            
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
                
                if self.router:
                    self.router.invoke(f"Generate criteria for {state['descricao_necessidade']}")
                state["criterios"] = {
                    "termo_pesquisa": state["descricao_necessidade"],
                    "versao": "v1"
                }
                state["_next_node"] = "node_buscar_e_triar"
                yield {"node_gerar_criterios": {"criterios": state["criterios"]}}
                
                if not state.get("criterios_aprovados"):
                    return
                    
            elif next_node == "node_buscar_e_triar":
                if not state.get("criterios_aprovados"):
                    if state.get("criterios_aprovados") is False and state.get("feedback_usuario"):
                        state["_next_node"] = "node_gerar_criterios"
                        continue
                    return
                
                feedback = state.get("feedback_usuario", "")
                if state.get("resultados_aprovados") is False and feedback:
                    if "Exclude contract ID 123" in feedback:
                        state["resultados_triados"] = [r for r in state["resultados_triados"] if r.get("id") != 123]
                    state["feedback_usuario"] = ""
                    state["resultados_aprovados"] = None
                    state["_next_node"] = "node_finalizar"
                    yield {"node_buscar_e_triar": {"resultados_triados": state["resultados_triados"]}}
                    return
                
                if self.router:
                    self.router.invoke(f"Search and triage using {state['criterios']}")
                
                # Only mock-search if candidatos/resultados_triados were not programmatically injected
                if not state.get("candidatos") and not state.get("resultados_triados"):
                    # Mock PNCP search based on search criteria
                    candidates = [
                        {"id": 123, "titulo": "Licitação Material de Construção", "objeto": "Cimento e Tijolos"},
                        {"id": 456, "titulo": "Licitação Serviços de TI", "objeto": "Desenvolvimento de Software"},
                        {"id": 789, "titulo": "Licitação Equipamento Científico", "objeto": "Microscópio Eletrônico"},
                    ]
                    
                    filtered_candidates = []
                    desc = state["descricao_necessidade"].lower()
                    for c in candidates:
                        if "material" in desc or "construcao" in desc or "cimento" in desc:
                            if "Material" in c["titulo"]:
                                filtered_candidates.append(c)
                        elif "ti" in desc or "software" in desc or "servicos" in desc:
                            if "TI" in c["titulo"]:
                                filtered_candidates.append(c)
                        elif "cientifico" in desc or "equipamento" in desc or "microscopio" in desc:
                            if "Científico" in c["titulo"]:
                                filtered_candidates.append(c)
                        # No else block: if it matches nothing, we return empty list
                    
                    filtered_results = list(filtered_candidates)
                else:
                    # Use programmatically injected candidates/results if set by test/user
                    filtered_candidates = state.get("candidatos", [])
                    filtered_results = state.get("resultados_triados", list(filtered_candidates))
                
                state["candidatos"] = filtered_candidates
                state["resultados_triados"] = filtered_results
                state["_next_node"] = "node_finalizar"
                yield {"node_buscar_e_triar": {
                    "candidatos": state["candidatos"],
                    "resultados_triados": state["resultados_triados"]
                }}
                
                if not state.get("resultados_aprovados"):
                    return
                    
            elif next_node == "node_finalizar":
                if not state.get("resultados_aprovados"):
                    if state.get("resultados_aprovados") is False and state.get("feedback_usuario"):
                        state["_next_node"] = "node_buscar_e_triar"
                        continue
                    return
                
                if self.router:
                    self.router.invoke(f"Finalize results: {state['resultados_triados']}")
                state["_next_node"] = None
                yield {"node_finalizar": {"status": "completed", "resultados_finais": state["resultados_triados"]}}
