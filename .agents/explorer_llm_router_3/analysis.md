# Analysis Report: RouterLLM Integration and Testing Strategy

This report details how to integrate the new `RouterLLM` class into the LLM factory (`backend/app/llm/factory.py`) and designs the testing strategy for fallback capability in `backend/tests/test_router.py`.

---

## 1. Context & Architecture

The application requires an intelligent LLM Router using LiteLLM to handle request routing, provider prioritization, and automatic failover/fallback.
The router prioritizes free/primary cloud providers (e.g., Google AI Studio, OpenRouter) and automatically falls back to secondary/paid/local providers (e.g., local Ollama, OpenAI) if the primary provider fails due to invalid keys, timeouts, connection errors, or rate limits.

---

## 2. Integration into `backend/app/llm/factory.py`

Currently, `obter_llm()` in `factory.py` loads a single provider from environment variables:

```python
# CURRENT IMPLEMENTATION (backend/app/llm/factory.py)
def obter_llm() -> BaseChatModel:
    provider = settings.LLM_PROVIDER.lower()
    model_name = settings.LLM_MODEL_NAME
    # ... returns ChatOllama, ChatOpenAI, or ChatAnthropic
```

### Proposed Integration
We will update `obter_llm()` to support a new provider value: `"router"`. When `settings.LLM_PROVIDER` is set to `"router"`, it will dynamically import and initialize the `RouterLLM` class.

#### Modified `factory.py` Code Proposal:

```python
from langchain_core.language_models.chat_models import BaseChatModel
from app.core.config import settings

def obter_llm() -> BaseChatModel:
    """
    Factory que inicializa o LLM de forma agnóstica baseada nas configurações
    do arquivo .env (Ollama, OpenAI, Anthropic, etc.).
    Suporta o provedor "router" para resiliência com LiteLLM.
    """
    provider = settings.LLM_PROVIDER.lower()
    model_name = settings.LLM_MODEL_NAME

    if provider == "router":
        # Importação local para evitar carregar litellm/dependências se não usado
        from app.llm.router import RouterLLM
        return RouterLLM()

    elif provider == "ollama":
        from langchain_community.chat_models import ChatOllama
        return ChatOllama(
            model=model_name,
            base_url=settings.OLLAMA_BASE_URL,
            temperature=0.0
        )
        
    elif provider == "openai":
        from langchain_openai import ChatOpenAI
        return ChatOpenAI(
            model=model_name,
            api_key=settings.OPENAI_API_KEY,
            temperature=0.0
        )
        
    elif provider == "anthropic":
        from langchain_anthropic import ChatAnthropic
        return ChatAnthropic(
            model_name=model_name,
            api_key=settings.ANTHROPIC_API_KEY,
            temperature=0.0
        )
        
    else:
        raise ValueError(f"Provedor de LLM não suportado: {provider}")
```

---

## 3. RouterLLM Structure & Design Sketch (`backend/app/llm/router.py`)

To make `RouterLLM` fully compatible with LangChain's pipeline (used in `TriageService` chains), it must inherit from `BaseChatModel` and implement both synchronous `_generate` and asynchronous `_agenerate` methods.

```python
import os
import json
import logging
from typing import List, Dict, Any, Optional

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import BaseMessage, AIMessage
from langchain_core.outputs import ChatResult, ChatGeneration
from pydantic import PrivateAttr
from litellm import Router

logger = logging.getLogger(__name__)

def _convert_messages(messages: List[BaseMessage]) -> List[Dict[str, Any]]:
    """Converte mensagens do LangChain para o formato esperado pela API do LiteLLM (OpenAI style)."""
    formatted_messages = []
    for msg in messages:
        if msg.type in ("human", "user"):
            role = "user"
        elif msg.type in ("ai", "assistant"):
            role = "assistant"
        elif msg.type == "system":
            role = "system"
        else:
            role = "user"
        formatted_messages.append({"role": role, "content": msg.content})
    return formatted_messages

class RouterLLM(BaseChatModel):
    """
    Subclasse de BaseChatModel do LangChain que encapsula o LiteLLM Router.
    Suporta failover automático baseado em lista priorizada de provedores.
    """
    models_config: Optional[List[Dict[str, Any]]] = None
    _router: Router = PrivateAttr(default=None)

    def __init__(self, models_config: Optional[List[Dict[str, Any]]] = None, **kwargs):
        # 1. Carrega configurações do settings se não fornecidas (ideal para injeção em testes)
        if models_config is None:
            from app.core.config import settings
            raw_models = getattr(settings, "LLM_ROUTER_MODELS", None)
            if isinstance(raw_models, str):
                models_config = json.loads(raw_models)
            elif isinstance(raw_models, list):
                models_config = raw_models
            else:
                models_config = []

        if not models_config:
            raise ValueError("RouterLLM requer pelo menos um modelo na configuração.")

        super().__init__(models_config=models_config, **kwargs)

        # 2. Converte para o formato de lista de modelos do LiteLLM Router
        litellm_model_list = []
        for i, cfg in enumerate(models_config):
            params = {
                "model": cfg["model"],
                "api_key": cfg.get("api_key", ""),
                "temperature": cfg.get("temperature", 0.0),
            }
            if "api_base" in cfg:
                params["api_base"] = cfg["api_base"]
            elif "base_url" in cfg:
                params["api_base"] = cfg["base_url"]

            litellm_model_list.append({
                "model_name": f"model_{i}",
                "litellm_params": params
            })

        self._router = Router(model_list=litellm_model_list)

    @property
    def _llm_type(self) -> str:
        return "router-llm"

    def _generate(
        self,
        messages: List[BaseMessage],
        stop: Optional[List[str]] = None,
        run_manager: Optional[Any] = None,
        **kwargs: Any,
    ) -> ChatResult:
        formatted_messages = _convert_messages(messages)
        fallbacks = [f"model_{i}" for i in range(1, len(self.models_config))]

        completion_kwargs = {
            "model": "model_0",
            "messages": formatted_messages,
            "fallbacks": fallbacks,
        }
        if stop:
            completion_kwargs["stop"] = stop
        completion_kwargs.update(kwargs)

        # LiteLLM gerencia os erros internamente e avança pelos fallbacks
        response = self._router.completion(**completion_kwargs)

        content = response.choices[0].message.content or ""
        model_used = response.get("model", "")
        logger.info(f"Requisição concluída no RouterLLM usando o modelo: {model_used}")

        ai_message = AIMessage(
            content=content,
            additional_kwargs={
                "model_used": model_used,
                "response_metadata": dict(response)
            }
        )
        return ChatResult(generations=[ChatGeneration(message=ai_message)])

    async def _agenerate(
        self,
        messages: List[BaseMessage],
        stop: Optional[List[str]] = None,
        run_manager: Optional[Any] = None,
        **kwargs: Any,
    ) -> ChatResult:
        formatted_messages = _convert_messages(messages)
        fallbacks = [f"model_{i}" for i in range(1, len(self.models_config))]

        completion_kwargs = {
            "model": "model_0",
            "messages": formatted_messages,
            "fallbacks": fallbacks,
        }
        if stop:
            completion_kwargs["stop"] = stop
        completion_kwargs.update(kwargs)

        # Executa a chamada assíncrona com fallbacks automáticos
        response = await self._router.acompletion(**completion_kwargs)

        content = response.choices[0].message.content or ""
        model_used = response.get("model", "")
        logger.info(f"Requisição assíncrona concluída no RouterLLM usando o modelo: {model_used}")

        ai_message = AIMessage(
            content=content,
            additional_kwargs={
                "model_used": model_used,
                "response_metadata": dict(response)
            }
        )
        return ChatResult(generations=[ChatGeneration(message=ai_message)])
```

---

## 4. Testing Strategy (`backend/tests/test_router.py`)

Since the test environment is execution-restricted (CODE_ONLY network mode), we cannot call real external APIs.
The testing strategy will rely on mocking the `litellm.completion` and `litellm.acompletion` methods. This permits:
1. Complete isolation from network and external dependencies.
2. Control over failure mechanisms (mocking specific exceptions like invalid API keys, rate limits, and timeouts).
3. Verification of fallback order.

### Target Test Cases:
1. **Successful Direct Call**: Primary model succeeds immediately.
2. **Authentication Failure Failover**: Primary fails with `AuthenticationError`, router falls back to secondary and succeeds.
3. **Timeout & Network Error Failover**: Primary times out, router falls back to secondary and succeeds.
4. **Rate Limit Failover**: Primary fails with `RateLimitError`, router falls back to secondary and succeeds.
5. **Full Failover Exhaustion**: All models in configuration fail; verify that the router correctly throws the final exception.
6. **Async Fallback Execution**: Validates fallback works in asynchronous mode.

### Proposed Test File Structure (`backend/tests/test_router.py`):

```python
import pytest
from unittest.mock import patch, MagicMock
from litellm.exceptions import AuthenticationError, Timeout, RateLimitError

from app.llm.router import RouterLLM
from langchain_core.messages import HumanMessage

# --- Mock Response Classes ---
class MockMessage:
    def __init__(self, content: str):
        self.content = content

class MockChoice:
    def __init__(self, content: str):
        self.message = MockMessage(content)

class MockResponse:
    def __init__(self, content: str, model: str):
        self.choices = [MockChoice(content)]
        self.model = model
        
    def get(self, key, default=None):
        if key == "model":
            return self.model
        return default

    def __getitem__(self, key):
        if key == "model":
            return self.model
        raise KeyError(key)

# --- Test Configurations ---
@pytest.fixture
def mock_router_config():
    return [
        {
            "model": "gemini/gemini-1.5-flash",
            "api_key": "invalid-gemini-key"
        },
        {
            "model": "ollama/llama3",
            "api_base": "http://localhost:11434"
        }
    ]

# --- Unit & Integration Test Cases ---

def test_router_initialization(mock_router_config):
    """Garante que o RouterLLM é inicializado com a lista de modelos correta."""
    router_llm = RouterLLM(models_config=mock_router_config)
    assert len(router_llm.models_config) == 2
    assert router_llm.models_config[0]["model"] == "gemini/gemini-1.5-flash"
    assert router_llm._llm_type == "router-llm"


def test_router_fallback_on_auth_error(mock_router_config):
    """
    Testa se o RouterLLM falha no primeiro provedor (chave inválida)
    e executa o fallback com sucesso para o segundo provedor.
    """
    router_llm = RouterLLM(models_config=mock_router_config)
    calls = []

    def mock_completion(*args, **kwargs):
        model = kwargs.get("model")
        calls.append(model)
        
        if "gemini" in model:
            # Lança erro de autenticação para simular chave inválida
            raise AuthenticationError(
                message="Invalid API Key",
                result=MagicMock(),
                exception=Exception("API key invalid")
            )
        elif "ollama" in model:
            # Retorna sucesso no fallback
            return MockResponse(content="Sucesso no Ollama", model="ollama/llama3")
        else:
            pytest.fail(f"Modelo não esperado chamado: {model}")

    with patch("litellm.completion", side_effect=mock_completion):
        messages = [HumanMessage(content="Olá")]
        result = router_llm.invoke(messages)
        
        # Validações
        assert result.content == "Sucesso no Ollama"
        assert len(calls) == 2
        assert calls[0] == "gemini/gemini-1.5-flash"
        assert calls[1] == "ollama/llama3"
        assert result.additional_kwargs["model_used"] == "ollama/llama3"


def test_router_fallback_on_timeout(mock_router_config):
    """Testa se o RouterLLM realiza failover se o primeiro provedor expirar (timeout)."""
    router_llm = RouterLLM(models_config=mock_router_config)
    calls = []

    def mock_completion(*args, **kwargs):
        model = kwargs.get("model")
        calls.append(model)
        
        if "gemini" in model:
            raise Timeout(message="Request timed out", model="gemini/gemini-1.5-flash")
        elif "ollama" in model:
            return MockResponse(content="Sucesso após timeout", model="ollama/llama3")
        else:
            pytest.fail(f"Modelo não esperado: {model}")

    with patch("litellm.completion", side_effect=mock_completion):
        messages = [HumanMessage(content="Olá")]
        result = router_llm.invoke(messages)
        
        assert result.content == "Sucesso após timeout"
        assert len(calls) == 2
        assert result.additional_kwargs["model_used"] == "ollama/llama3"


def test_router_fallback_on_rate_limit(mock_router_config):
    """Testa se o RouterLLM faz failover caso o primeiro provedor retorne limite de requisições excedido."""
    router_llm = RouterLLM(models_config=mock_router_config)
    calls = []

    def mock_completion(*args, **kwargs):
        model = kwargs.get("model")
        calls.append(model)
        
        if "gemini" in model:
            raise RateLimitError(message="Rate limit exceeded", response=MagicMock())
        elif "ollama" in model:
            return MockResponse(content="Sucesso após rate limit", model="ollama/llama3")
        else:
            pytest.fail(f"Modelo não esperado: {model}")

    with patch("litellm.completion", side_effect=mock_completion):
        messages = [HumanMessage(content="Olá")]
        result = router_llm.invoke(messages)
        
        assert result.content == "Sucesso após rate limit"
        assert len(calls) == 2
        assert result.additional_kwargs["model_used"] == "ollama/llama3"


@pytest.mark.asyncio
async def test_router_fallback_async(mock_router_config):
    """Garante que a chamada assíncrona ainvoke também executa a cadeia de fallback corretamente."""
    router_llm = RouterLLM(models_config=mock_router_config)
    calls = []

    async def mock_acompletion(*args, **kwargs):
        model = kwargs.get("model")
        calls.append(model)
        
        if "gemini" in model:
            raise AuthenticationError(
                message="Invalid API Key",
                result=MagicMock(),
                exception=Exception("API key invalid")
            )
        elif "ollama" in model:
            return MockResponse(content="Sucesso Async", model="ollama/llama3")
        else:
            pytest.fail(f"Modelo não esperado: {model}")

    with patch("litellm.acompletion", side_effect=mock_acompletion):
        messages = [HumanMessage(content="Olá")]
        result = await router_llm.ainvoke(messages)
        
        assert result.content == "Sucesso Async"
        assert len(calls) == 2
        assert result.additional_kwargs["model_used"] == "ollama/llama3"


def test_router_all_providers_fail(mock_router_config):
    """Garante que se todos os provedores falharem, o erro final seja propagado."""
    router_llm = RouterLLM(models_config=mock_router_config)

    def mock_completion(*args, **kwargs):
        # Lança erro em qualquer modelo
        raise AuthenticationError(
            message="Invalid API Key",
            result=MagicMock(),
            exception=Exception("API key invalid")
        )

    with patch("litellm.completion", side_effect=mock_completion):
        messages = [HumanMessage(content="Olá")]
        with pytest.raises(AuthenticationError):
            router_llm.invoke(messages)
```
