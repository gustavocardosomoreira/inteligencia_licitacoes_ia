# LLM Router Integration Analysis (Explorer 2)

This report details the architectural design and proposed implementation of the `RouterLLM` wrapper class using LiteLLM in the backend of **Inteligência de Licitações IA**, satisfying the requirements specified in `PROJECT.md` and alignment with the E2E Test Suite design.

---

## 1. Architectural Philosophy: LiteLLM `Router` vs. Custom Loop

There are two primary approaches to orchestrating fallback routing with LiteLLM in a custom class:

### Option A: Using LiteLLM's `Router` Class (`from litellm import Router`)
Initialize a `litellm.Router` with the model list and leverage LiteLLM's built-in fallback orchestration.
*   **Pros**: Access to LiteLLM-managed features like cool-downs (disabling a model for $N$ seconds after rate limits).
*   **Cons**:
    *   LiteLLM's `Router` is stateful. Cool-downs make deterministic testing difficult (mocking a provider failure during unit testing can lock that provider for subsequent test cases).
    *   Rigid mapping of settings into a structured model list (requiring `litellm_params` nesting).
    *   Lacks explicit log/exception control on a per-step basis without setting up verbose success/failure callbacks.

### Option B: Custom Sequential Loop (Direct `litellm.completion` calls)
Implement a stateless loop that iterates through the configured model list in order, executing `litellm.completion()` for each item and catching specific LiteLLM errors.
*   **Pros**:
    *   **Fully Deterministic & Stateless**: Every call begins at the top of the priority list, ensuring compliance with the order priority. Excellent for unit/E2E testing.
    *   **Parameter Flexibility**: Each provider configuration in the JSON list can be passed directly as kwargs to `litellm.completion(**config)`.
    *   **Explicit Diagnostics**: Allows immediate per-step warnings in logs (e.g., `"Provider X failed due to Timeout. Attempting provider Y..."`).
    *   **Lightweight**: No background health check threads or rate-limit trackers are initialized, eliminating test suite leakage.

### Recommendation
We recommend **Option B (Custom Sequential Loop)**. It guarantees strict adherence to priority order, simplifies logging and error handling, behaves statelessly (essential for consistent test execution), and is easier to mock in unit tests.

---

## 2. Interface Contracts & System Integration

```
                 +-----------------------------------+
                 |        TriageService /            |
                 |     LangGraph HITL Workflow       |
                 +-----------------+-----------------+
                                   |
                                   | (LCEL | Pipes)
                                   v
                 +-----------------+-----------------+
                 |            obter_llm()            |
                 +-----------------+-----------------+
                                   |
                                   v
                 +-----------------+-----------------+
                 |            RouterLLM              |
                 |      (inherits BaseChatModel)     |
                 +--------+-----------------+--------+
                          |                 |
                (Try 1)   v                 v   (Try 2)
                 +--------+--------+  +-----+--------+
                 |  Primary Provider|  |Fallback Provider|
                 | (e.g. Gemini 1.5)|  | (e.g. Llama 3) |
                 +-----------------+  +--------------+
```

### LangChain Compatibility (LCEL)
Inheriting from `BaseChatModel` automatically binds the model to the LangChain Runnable interface, enabling seamless integration with the expression language (e.g. `prompt | llm | parser`).
By overriding `_generate` (synchronous) and `_agenerate` (asynchronous), we support both synchronous API endpoints and asynchronous LangGraph state machines.

---

## 3. Proposed Code Modifications

### 3.1. `backend/requirements.txt`
Add `litellm` to backend dependencies.
```text
# ... existing dependencies ...
google-api-python-client
requests

# LLM Routing Layer
litellm>=1.40.0
```

### 3.2. `backend/app/core/config.py`
Introduce `LLM_ROUTER_MODELS` while maintaining backward compatibility with legacy single-model settings. Pydantic automatically parses JSON array strings from environment variables for typing `List[Dict[str, Any]]`.

```python
from typing import List, Dict, Any, Optional

class Settings(BaseSettings):
    # --- Legacy Configuration (Fallback Support) ---
    LLM_PROVIDER: str = "ollama"
    LLM_MODEL_NAME: str = "llama3"
    OLLAMA_BASE_URL: str = "http://localhost:11434"
    OPENAI_API_KEY: str = ""
    ANTHROPIC_API_KEY: str = ""
    
    # --- LLM Router Configs ---
    # Example format in .env:
    # LLM_ROUTER_MODELS='[{"model": "gemini/gemini-1.5-flash", "api_key": "x"}, {"model": "ollama/llama3", "api_base": "http://localhost:11434"}]'
    LLM_ROUTER_MODELS: Optional[List[Dict[str, Any]]] = None
    
    # General router configuration defaults
    LLM_ROUTER_TIMEOUT: int = 30
    LLM_ROUTER_MAX_RETRIES: int = 1

    @property
    def router_models_list(self) -> List[Dict[str, Any]]:
        """
        Returns the parsed list of models.
        If LLM_ROUTER_MODELS is not defined in .env, falls back to legacy settings.
        """
        if self.LLM_ROUTER_MODELS is not None:
            return self.LLM_ROUTER_MODELS
            
        # Fallback compatibility map
        legacy_provider = self.LLM_PROVIDER.lower()
        model_config = {}
        
        if legacy_provider == "ollama":
            model_config = {
                "model": f"ollama/{self.LLM_MODEL_NAME}",
                "api_base": self.OLLAMA_BASE_URL,
                "temperature": 0.0
            }
        elif legacy_provider == "openai":
            model_config = {
                "model": f"openai/{self.LLM_MODEL_NAME}",
                "api_key": self.OPENAI_API_KEY,
                "temperature": 0.0
            }
        elif legacy_provider == "anthropic":
            model_config = {
                "model": f"anthropic/{self.LLM_MODEL_NAME}",
                "api_key": self.ANTHROPIC_API_KEY,
                "temperature": 0.0
            }
        else:
            model_config = {
                "model": "ollama/llama3",
                "api_base": self.OLLAMA_BASE_URL,
                "temperature": 0.0
            }
            
        return [model_config]
```

### 3.3. `backend/app/llm/router.py` (New File)
Implement `RouterLLM` wrapper. Imports are structured inside execution scopes to prevent startup crashes in environments missing LiteLLM during initial stages.

```python
import logging
from typing import Any, List, Optional, Dict
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import BaseMessage, AIMessage, HumanMessage, SystemMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.callbacks.manager import CallbackManagerForLLMRun, AsyncCallbackManagerForLLMRun

logger = logging.getLogger(__name__)

def convert_to_litellm_messages(messages: List[BaseMessage]) -> List[Dict[str, Any]]:
    """Converts LangChain messages to standard OpenAI-style message dicts."""
    litellm_messages = []
    for msg in messages:
        if msg.type == "system":
            role = "system"
        elif msg.type in ("human", "user"):
            role = "user"
        elif msg.type in ("ai", "assistant"):
            role = "assistant"
        else:
            role = "user"
        litellm_messages.append({"role": role, "content": msg.content})
    return litellm_messages

class RouterLLM(BaseChatModel):
    """
    A LangChain BaseChatModel wrapper around LiteLLM that sequentializes LLM calls,
    routing requests to the highest-priority model and falling back on failures.
    """
    router_models: List[Dict[str, Any]]
    router_timeout: int = 30
    router_max_retries: int = 1

    @property
    def _llm_type(self) -> str:
        return "litellm-router"

    def _generate(
        self,
        messages: List[BaseMessage],
        stop: Optional[List[str]] = None,
        run_manager: Optional[CallbackManagerForLLMRun] = None,
        **kwargs: Any
    ) -> ChatResult:
        import litellm
        litellm.telemetry = False  # Disable analytics/telemetry delay
        
        litellm_messages = convert_to_litellm_messages(messages)
        last_exception = None

        for idx, config in enumerate(self.router_models):
            model_name = config.get("model")
            if not model_name:
                continue

            # Merge default parameters, configurations, and runtime options
            model_params = config.copy()
            model_params.pop("model", None)
            
            merged_params = {**model_params, **kwargs}
            timeout = merged_params.pop("timeout", self.router_timeout)
            num_retries = merged_params.pop("num_retries", self.router_max_retries)

            logger.info(f"Routing request to provider: {model_name} (Priority {idx+1})")

            try:
                # Sync execution
                response = litellm.completion(
                    model=model_name,
                    messages=litellm_messages,
                    timeout=timeout,
                    num_retries=num_retries,
                    **merged_params
                )

                choice = response.choices[0]
                content = choice.message.content or ""
                model_used = response.get("model", model_name)
                usage = response.get("usage", {})

                ai_message = AIMessage(
                    content=content,
                    response_metadata={
                        "model_used": model_used,
                        "usage": usage,
                        "raw_response": dict(response)
                    }
                )

                logger.info(f"Successfully processed request using model: {model_name}")
                return ChatResult(
                    generations=[ChatGeneration(message=ai_message)],
                    llm_output={"token_usage": usage, "model_name": model_used}
                )

            except (
                litellm.exceptions.Timeout,
                litellm.exceptions.RateLimitError,
                litellm.exceptions.APIConnectionError,
                litellm.exceptions.APIError,
                Exception
            ) as e:
                logger.warning(
                    f"Provider '{model_name}' failed. Error: {type(e).__name__} - {str(e)}. "
                    "Trying next fallback provider."
                )
                last_exception = e
                continue

        error_msg = f"All LLM providers failed. Last exception details: {str(last_exception)}"
        logger.critical(error_msg)
        raise RuntimeError(error_msg) from last_exception

    async def _agenerate(
        self,
        messages: List[BaseMessage],
        stop: Optional[List[str]] = None,
        run_manager: Optional[AsyncCallbackManagerForLLMRun] = None,
        **kwargs: Any
    ) -> ChatResult:
        import litellm
        litellm.telemetry = False
        
        litellm_messages = convert_to_litellm_messages(messages)
        last_exception = None

        for idx, config in enumerate(self.router_models):
            model_name = config.get("model")
            if not model_name:
                continue

            model_params = config.copy()
            model_params.pop("model", None)
            
            merged_params = {**model_params, **kwargs}
            timeout = merged_params.pop("timeout", self.router_timeout)
            num_retries = merged_params.pop("num_retries", self.router_max_retries)

            logger.info(f"Routing async request to provider: {model_name} (Priority {idx+1})")

            try:
                # Async execution using acompletion
                response = await litellm.acompletion(
                    model=model_name,
                    messages=litellm_messages,
                    timeout=timeout,
                    num_retries=num_retries,
                    **merged_params
                )

                choice = response.choices[0]
                content = choice.message.content or ""
                model_used = response.get("model", model_name)
                usage = response.get("usage", {})

                ai_message = AIMessage(
                    content=content,
                    response_metadata={
                        "model_used": model_used,
                        "usage": usage,
                        "raw_response": dict(response)
                    }
                )

                logger.info(f"Successfully processed async request using model: {model_name}")
                return ChatResult(
                    generations=[ChatGeneration(message=ai_message)],
                    llm_output={"token_usage": usage, "model_name": model_used}
                )

            except (
                litellm.exceptions.Timeout,
                litellm.exceptions.RateLimitError,
                litellm.exceptions.APIConnectionError,
                litellm.exceptions.APIError,
                Exception
            ) as e:
                logger.warning(
                    f"Async provider '{model_name}' failed. Error: {type(e).__name__} - {str(e)}. "
                    "Trying next fallback provider."
                )
                last_exception = e
                continue

        error_msg = f"All async LLM providers failed. Last exception details: {str(last_exception)}"
        logger.critical(error_msg)
        raise RuntimeError(error_msg) from last_exception
```

### 3.4. `backend/app/llm/factory.py`
Update `obter_llm()` to instantiate `RouterLLM` wrapping settings.

```python
from langchain_core.language_models.chat_models import BaseChatModel
from app.core.config import settings
from app.llm.router import RouterLLM

def obter_llm() -> BaseChatModel:
    """
    Factory resolving the active LLM implementation. Integrates
    RouterLLM configured with fallback priorities to handle errors transparently.
    """
    return RouterLLM(
        router_models=settings.router_models_list,
        router_timeout=settings.LLM_ROUTER_TIMEOUT,
        router_max_retries=settings.LLM_ROUTER_MAX_RETRIES
    )
```

---

## 4. Operational Fallback Scenarios & Logic

The list priority acts as follows during production failures:

1.  **Scenario: Rate Limit Exceeded (Google AI Studio)**
    *   **Event**: `litellm.exceptions.RateLimitError` is raised on the primary provider.
    *   **Action**: Caught in the loop exception clause. Logs a warning and executes the second item in the list (e.g. `ollama/llama3` on local or `openai/gpt-4o` as a backup paid model).
2.  **Scenario: Connection Timeout (Ollama Offline)**
    *   **Event**: Local server is offline or fails to respond within `timeout` (e.g. 30 seconds).
    *   **Action**: `litellm.exceptions.Timeout` is raised. The wrapper immediately proceeds to retry or falls back to the third provider (e.g., OpenAI).
3.  **Scenario: Internal API Issues (OpenRouter Outage)**
    *   **Event**: OpenRouter API responds with a `500 Internal Server Error`.
    *   **Action**: LiteLLM raises `APIError`. The router catches it and proceeds to the next provider.

---

## 5. Proposed Testing Plan (`backend/tests/test_router.py`)

A set of automated unit tests using Mocking ensures failover operates correctly without triggering real API costs or relying on external systems.

### Test Cases
1.  **`test_router_llm_primary_success`**: Confirms that when the first model succeeds, the fallback models are never invoked.
2.  **`test_router_llm_fallback_on_timeout`**: Mocks the first model raising a `litellm.exceptions.Timeout` and asserts the model falls back to the second model, returning its content.
3.  **`test_router_llm_fallback_on_rate_limit`**: Mocks `litellm.exceptions.RateLimitError` on the first model, verifying immediate rollover.
4.  **`test_router_llm_all_failed_raises_runtime_error`**: Verifies that when all configured models fail, a clean `RuntimeError` is raised detailing the last failure.
5.  **`test_router_llm_async_fallback_success`**: Verifies that the asynchronous path (`_agenerate`) correctly runs and fails over.
