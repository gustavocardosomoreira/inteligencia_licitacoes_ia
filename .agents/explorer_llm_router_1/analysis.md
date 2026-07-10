# LLM Router Integration Analysis

This document details the proposed configuration and architectural layout to implement the **LLM Router (LiteLLM)** with fallback routing in the **Inteligência de Licitações IA** backend, satisfying the interface contracts defined in `PROJECT.md`.

---

## 1. Executive Summary

We propose a robust, backward-compatible integration of `litellm` to serve as the unified LLM routing layer. The setup utilizes `litellm`'s native `Router` capabilities combined with a custom LangChain `BaseChatModel` implementation (`RouterLLM`). 
- **Configuration**: Managed via a JSON-formatted list of models (`LLM_ROUTER_MODELS`) parsed automatically by Pydantic. If this is not provided, it falls back gracefully to legacy configuration fields (`LLM_PROVIDER`, `LLM_MODEL_NAME`) to prevent breaking local development.
- **Failover Logic**: Sequentially tries models based on their list order. It captures API keys and base URLs dynamically, allowing free cloud providers to fail over to local Ollama or paid OpenAI instances.

---

## 2. Dependencies and Setup (`backend/requirements.txt`)

To support LiteLLM and its routing functionalities, `litellm` must be added to the python dependencies. 

### Proposed Changes to `backend/requirements.txt`
We will append `litellm` with a stable version pin to avoid breaking changes.
```text
# ... existing dependencies ...
google-api-python-client
requests

# LLM Routing and Fallback Management
litellm>=1.40.0
```

### Rationale
- `litellm` includes the routing capabilities natively, so installing `litellm` is sufficient.
- LiteLLM performs direct HTTP calls to API endpoints (OpenAI, Gemini, Anthropic, OpenRouter) without needing vendor-specific SDKs (like `openai` or `google-generativeai`) inside the runtime, which keeps the image slim and avoids dependency conflicts.

---

## 3. Settings Configuration & Layout (`backend/app/core/config.py`)

To satisfy the contract, we introduce the `LLM_ROUTER_MODELS` setting. By utilizing Pydantic's automatic JSON decoding for container types (`List[Dict[str, Any]]`), we keep the implementation clean.

### Proposed Settings additions
We expand the `Settings` class in `backend/app/core/config.py` as follows:

```python
from typing import List, Dict, Any, Optional

class Settings(BaseSettings):
    # ... (Keep existing fields for legacy compatibility) ...
    LLM_PROVIDER: str = "ollama"
    LLM_MODEL_NAME: str = "llama3"
    OLLAMA_BASE_URL: str = "http://localhost:11434"
    OPENAI_API_KEY: str = ""
    ANTHROPIC_API_KEY: str = ""
    GOOGLE_DRIVE_FOLDER_ID: str = ""
    
    # --- New LLM Router Configs ---
    # Can be defined in .env as a JSON list of dictionaries:
    # LLM_ROUTER_MODELS='[{"model": "gemini/gemini-1.5-flash", "api_key": "x"}, {"model": "ollama/llama3", "api_base": "http://localhost:11434"}]'
    LLM_ROUTER_MODELS: Optional[List[Dict[str, Any]]] = None
    
    # Global timeouts and retry configurations for routing
    LLM_ROUTER_TIMEOUT: int = 30
    LLM_ROUTER_MAX_RETRIES: int = 1

    @property
    def router_models_list(self) -> List[Dict[str, Any]]:
        """
        Returns the parsed model list for LiteLLM Router.
        If LLM_ROUTER_MODELS is not defined in .env, falls back to legacy configurations.
        """
        if self.LLM_ROUTER_MODELS is not None:
            return self.LLM_ROUTER_MODELS
            
        # Fallback compatibility with legacy environment parameters
        legacy_provider = self.LLM_PROVIDER.lower()
        model_config = {}
        
        if legacy_provider == "ollama":
            model_config = {
                "model": f"ollama/{self.LLM_MODEL_NAME}",
                "api_base": self.OLLAMA_BASE_URL
            }
        elif legacy_provider == "openai":
            model_config = {
                "model": f"openai/{self.LLM_MODEL_NAME}",
                "api_key": self.OPENAI_API_KEY
            }
        elif legacy_provider == "anthropic":
            model_config = {
                "model": f"anthropic/{self.LLM_MODEL_NAME}",
                "api_key": self.ANTHROPIC_API_KEY
            }
        else:
            # Safe local default if nothing is configured
            model_config = {
                "model": "ollama/llama3",
                "api_base": self.OLLAMA_BASE_URL
            }
            
        return [model_config]

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"
```

### Loading Strategy
1. **Implicit Order Priority**: The order of objects inside `LLM_ROUTER_MODELS` denotes priority. The first item is primary, while subsequent items act as fallbacks.
2. **Key Resolution**: LiteLLM expects keys either inside `litellm_params` or in standard environment variables. Our design supports:
   - Defining `"api_key"` directly inside the JSON items (maximum customization).
   - Leaving `"api_key"` out of JSON, letting LiteLLM read it directly from standard environment variables (e.g. `GEMINI_API_KEY`, `OPENAI_API_KEY`, etc.) defined in `.env`.

---

## 4. LLM Router Class Implementation (`backend/app/llm/router.py`)

A new file `backend/app/llm/router.py` will implement `class RouterLLM(BaseChatModel)`. This wrapper encapsulates the LiteLLM Router and acts as a LangChain-compatible chat model.

### Class Architecture Design Sketch
```python
import logging
from typing import Any, List, Dict, Optional, Mapping
from pydantic import Field, PrivateAttr

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import BaseMessage, SystemMessage, HumanMessage, AIMessage
from langchain_core.outputs import ChatResult, ChatGeneration
from litellm import Router

logger = logging.getLogger(__name__)

def convert_to_litellm_messages(messages: List[BaseMessage]) -> List[Dict[str, Any]]:
    """Converts LangChain messages to the OpenAI/LiteLLM dict format."""
    litellm_messages = []
    for msg in messages:
        if msg.type == "system":
            role = "system"
        elif msg.type == "human":
            role = "user"
        elif msg.type == "ai":
            role = "assistant"
        else:
            role = msg.type
        litellm_messages.append({"role": role, "content": msg.content})
    return litellm_messages

class RouterLLM(BaseChatModel):
    """
    A LangChain-compatible wrapper around LiteLLM Router that implements 
    automatic fallback/failover sequence based on configuration order.
    """
    router_models: List[Dict[str, Any]]
    router_timeout: int = 30
    router_max_retries: int = 1
    
    # Private attribute to store the Router instance across invocations safely
    _router_instance: Optional[Router] = PrivateAttr(default=None)

    def __init__(self, **kwargs: Any):
        super().__init__(**kwargs)
        if not self.router_models:
            raise ValueError("O roteador LLM precisa de pelo menos um modelo configurado.")

    @property
    def router(self) -> Router:
        """Lazily instantiates the LiteLLM Router."""
        if self._router_instance is None:
            # Map the input router_models configuration into the LiteLLM format
            model_list = []
            for i, item in enumerate(self.router_models):
                model_name = f"router-model-{i}"
                litellm_params = {
                    "model": item["model"],
                }
                if "api_key" in item and item["api_key"]:
                    litellm_params["api_key"] = item["api_key"]
                if "api_base" in item and item["api_base"]:
                    litellm_params["api_base"] = item["api_base"]
                
                model_list.append({
                    "model_name": model_name,
                    "litellm_params": litellm_params
                })
            
            self._router_instance = Router(
                model_list=model_list,
                default_timeout=self.router_timeout
            )
        return self._router_instance

    def _generate(
        self,
        messages: List[BaseMessage],
        stop: Optional[List[str]] = None,
        run_manager: Optional[Any] = None,
        **kwargs: Any,
    ) -> ChatResult:
        """Executes completion on the primary model, automatically falling back sequentially if error occurs."""
        litellm_messages = convert_to_litellm_messages(messages)
        
        # Sequentially map primary model name and fallback model names
        primary_model = "router-model-0"
        fallback_models = [f"router-model-{i}" for i in range(1, len(self.router_models))]
        
        from litellm.exceptions import APIError, Timeout, RateLimitError
        
        try:
            response = self.router.completion(
                model=primary_model,
                messages=litellm_messages,
                fallbacks=fallback_models,
                num_retries=self.router_max_retries,
                **kwargs
            )
            
            content = response.choices[0].message.content or ""
            model_used = response.get("_response_ms_info", {}).get("model", "") or response.model
            
            ai_message = AIMessage(
                content=content,
                response_metadata={
                    "model_used": model_used,
                    "raw_response": response
                }
            )
            return ChatResult(generations=[ChatGeneration(message=ai_message)])
            
        except (APIError, Timeout, RateLimitError, Exception) as e:
            logger.error(f"Erro em todas as rotas do LLM: {str(e)}")
            raise RuntimeError(f"Todas as tentativas de LLM falharam. Último erro: {str(e)}") from e

    async def _agenerate(
        self,
        messages: List[BaseMessage],
        stop: Optional[List[str]] = None,
        run_manager: Optional[Any] = None,
        **kwargs: Any,
    ) -> ChatResult:
        """Asynchronous execution of the route completion."""
        litellm_messages = convert_to_litellm_messages(messages)
        primary_model = "router-model-0"
        fallback_models = [f"router-model-{i}" for i in range(1, len(self.router_models))]
        
        from litellm.exceptions import APIError, Timeout, RateLimitError
        
        try:
            response = await self.router.acompletion(
                model=primary_model,
                messages=litellm_messages,
                fallbacks=fallback_models,
                num_retries=self.router_max_retries,
                **kwargs
            )
            
            content = response.choices[0].message.content or ""
            model_used = response.get("_response_ms_info", {}).get("model", "") or response.model
            
            ai_message = AIMessage(
                content=content,
                response_metadata={
                    "model_used": model_used,
                    "raw_response": response
                }
            )
            return ChatResult(generations=[ChatGeneration(message=ai_message)])
            
        except (APIError, Timeout, RateLimitError, Exception) as e:
            logger.error(f"Erro em todas as rotas asíncronas do LLM: {str(e)}")
            raise RuntimeError(f"Todas as tentativas asíncronas de LLM falharam. Último erro: {str(e)}") from e

    @property
    def _llm_type(self) -> str:
        return "litellm-router"
```

---

## 5. Factory Integration (`backend/app/llm/factory.py`)

The factory function `obter_llm()` will be simplified to instantiate our `RouterLLM` class. This allows the backend endpoints and workflows to automatically leverage fallback logic without changing their existing invocations of `obter_llm()`.

### Proposed Changes to `backend/app/llm/factory.py`
```python
from langchain_core.language_models.chat_models import BaseChatModel
from app.core.config import settings
from app.llm.router import RouterLLM

def obter_llm() -> BaseChatModel:
    """
    Factory que inicializa o LLM de forma agnóstica baseada nas configurações
    do arquivo .env, retornando uma instância do RouterLLM com suporte a fallbacks.
    """
    return RouterLLM(
        router_models=settings.router_models_list,
        router_timeout=settings.LLM_ROUTER_TIMEOUT,
        router_max_retries=settings.LLM_ROUTER_MAX_RETRIES
    )
```

---

## 6. Integration Testing & Verification Proposal

To verify the router, a test script (`backend/tests/test_router.py`) should be created.
The test must mock or force a failure on the primary model (e.g. passing an invalid API key or forcing a connection timeout) and verify that:
1. The request falls back to the second model in the list.
2. The response content is correctly returned from the secondary/fallback provider.
3. The correct exceptions are thrown if all models in the sequence fail.
