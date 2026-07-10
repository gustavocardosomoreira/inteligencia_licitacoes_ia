import logging
from typing import Any, List, Dict, Optional
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import BaseMessage, AIMessage
from langchain_core.outputs import ChatResult, ChatGeneration
from langchain_core.callbacks.manager import CallbackManagerForLLMRun, AsyncCallbackManagerForLLMRun
from pydantic import Field

logger = logging.getLogger(__name__)

def convert_to_litellm_messages(messages: List[BaseMessage]) -> List[Dict[str, Any]]:
    if isinstance(messages, str):
        from langchain_core.messages import HumanMessage
        messages = [HumanMessage(content=messages)]
        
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
    models_config: List[Dict[str, Any]] = Field(default_factory=list)

    def __init__(self, **kwargs: Any):
        # Allow both router_models and models_config
        if "router_models" in kwargs and "models_config" not in kwargs:
            kwargs["models_config"] = kwargs.pop("router_models")
            
        if "models_config" not in kwargs or kwargs["models_config"] is None:
            from app.core.config import settings
            kwargs["models_config"] = settings.router_models_list
            
        models_config = kwargs["models_config"]
        if not isinstance(models_config, list):
            raise ValueError("models_config must be a list")
        if not models_config:
            raise ValueError("RouterLLM requires at least one model in config")
        for config in models_config:
            if not isinstance(config, dict) or "model" not in config:
                raise ValueError("Each model configuration must be a dict with a 'model' key")
                
        super().__init__(**kwargs)

    @property
    def _llm_type(self) -> str:
        return "router-llm"

    def _get_active_configs(self) -> List[Dict[str, Any]]:
        try:
            from app.db.session import SessionLocal
            from app.db.models import LLMProvider
            import os
            db = SessionLocal()
            try:
                providers = db.query(LLMProvider).filter(LLMProvider.enabled == True).order_by(LLMProvider.priority.asc(), LLMProvider.id.asc()).all()
                if providers:
                    active_configs = []
                    for p in providers:
                        # Resolução híbrida: se o banco não possuir a chave, tenta obter das variáveis de ambiente
                        api_key = p.api_key
                        if not api_key:
                            model_lower = p.model.lower()
                            if model_lower.startswith("openai/"):
                                api_key = os.getenv("OPENAI_API_KEY")
                            elif model_lower.startswith("anthropic/"):
                                api_key = os.getenv("ANTHROPIC_API_KEY")
                            elif model_lower.startswith("gemini/") or "gemini" in model_lower:
                                api_key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
                            elif model_lower.startswith("openrouter/"):
                                api_key = os.getenv("OPENROUTER_API_KEY")
                            else:
                                if "openai" in model_lower:
                                    api_key = os.getenv("OPENAI_API_KEY")
                                elif "anthropic" in model_lower:
                                    api_key = os.getenv("ANTHROPIC_API_KEY")
                                elif "google" in model_lower or "gemini" in model_lower:
                                    api_key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
                                elif "openrouter" in model_lower:
                                    api_key = os.getenv("OPENROUTER_API_KEY")

                        cfg = {
                            "model": p.model,
                            "api_key": api_key if api_key else None,
                            "api_base": p.api_base if p.api_base else None,
                            "input_token_limit": p.input_token_limit,
                            "output_token_limit": p.output_token_limit,
                            "timeout": p.timeout,
                            "retries": p.retries,
                        }
                        cfg = {k: v for k, v in cfg.items() if v is not None and v != ""}
                        active_configs.append(cfg)
                    return active_configs
            finally:
                db.close()
        except Exception as e:
            logger.error(f"Error loading LLM providers from database: {e}")
        return self.models_config

    def _estimate_tokens(self, messages: List[BaseMessage]) -> int:
        total_chars = 0
        for msg in messages:
            if isinstance(msg.content, str):
                total_chars += len(msg.content)
            elif isinstance(msg.content, list):
                for item in msg.content:
                    if isinstance(item, dict) and "text" in item:
                        total_chars += len(item["text"])
        return int(total_chars / 4) + 10

    def _generate(
        self,
        messages: List[BaseMessage],
        stop: Optional[List[str]] = None,
        run_manager: Optional[CallbackManagerForLLMRun] = None,
        **kwargs: Any,
    ) -> ChatResult:
        import litellm
        import litellm.exceptions
        litellm.telemetry = False
        
        litellm_messages = convert_to_litellm_messages(messages)
        last_exception = None
        
        # Exceções que justificam fallback para o próximo provedor
        FALLBACK_EXCEPTIONS = (
            litellm.exceptions.APIError,
            litellm.exceptions.RateLimitError,
            litellm.exceptions.Timeout,
            litellm.exceptions.ServiceUnavailableError,
            litellm.exceptions.APIConnectionError,
        )
        
        active_configs = self._get_active_configs()
        estimated_tokens = self._estimate_tokens(messages)
        logger.info(f"RouterLLM prompt token estimation: {estimated_tokens} tokens")
        
        for idx, config in enumerate(active_configs):
            model_name = config.get("model")
            if not model_name:
                continue
                
            # Check input token limit
            input_limit = config.get("input_token_limit")
            if input_limit and estimated_tokens > input_limit:
                logger.warning(f"Skipping model {model_name}: prompt tokens {estimated_tokens} exceeds input token limit {input_limit}")
                continue
                
            model_params = config.copy()
            model_params.pop("model", None)
            model_params.pop("input_token_limit", None)
            model_params.pop("output_token_limit", None)
            
            merged_params = {**model_params, **kwargs}
            timeout = merged_params.pop("timeout", 30)
            
            logger.info(f"Routing request to model {model_name} (Attempt {idx+1}/{len(active_configs)})")
            
            try:
                response = litellm.completion(
                    model=model_name,
                    messages=litellm_messages,
                    timeout=timeout,
                    **merged_params
                )
                
                content = response.choices[0].message.content or ""
                model_used = response.get("model", model_name)
                
                ai_message = AIMessage(
                    content=content,
                    additional_kwargs={
                        "model_used": model_used,
                        "response_metadata": dict(response)
                    }
                )
                return ChatResult(generations=[ChatGeneration(message=ai_message)])
                
            except FALLBACK_EXCEPTIONS as e:
                logger.warning(f"Model {model_name} failed with recoverable error. Trying next. Error: {type(e).__name__} - {str(e)}")
                last_exception = e
                continue
                
        if last_exception:
            raise last_exception
        raise RuntimeError("All models failed and no exception was caught or all were skipped.")


    async def _agenerate(
        self,
        messages: List[BaseMessage],
        stop: Optional[List[str]] = None,
        run_manager: Optional[AsyncCallbackManagerForLLMRun] = None,
        **kwargs: Any,
    ) -> ChatResult:
        import litellm
        import litellm.exceptions
        litellm.telemetry = False
        
        litellm_messages = convert_to_litellm_messages(messages)
        last_exception = None
        
        # Exceções que justificam fallback para o próximo provedor
        FALLBACK_EXCEPTIONS = (
            litellm.exceptions.APIError,
            litellm.exceptions.RateLimitError,
            litellm.exceptions.Timeout,
            litellm.exceptions.ServiceUnavailableError,
            litellm.exceptions.APIConnectionError,
        )
        
        active_configs = self._get_active_configs()
        estimated_tokens = self._estimate_tokens(messages)
        logger.info(f"RouterLLM prompt token estimation (async): {estimated_tokens} tokens")
        
        for idx, config in enumerate(active_configs):
            model_name = config.get("model")
            if not model_name:
                continue
                
            # Check input token limit
            input_limit = config.get("input_token_limit")
            if input_limit and estimated_tokens > input_limit:
                logger.warning(f"Skipping model {model_name} (async): prompt tokens {estimated_tokens} exceeds input token limit {input_limit}")
                continue
                
            model_params = config.copy()
            model_params.pop("model", None)
            model_params.pop("input_token_limit", None)
            model_params.pop("output_token_limit", None)
            
            merged_params = {**model_params, **kwargs}
            timeout = merged_params.pop("timeout", 30)
            
            logger.info(f"Routing async request to model {model_name} (Attempt {idx+1}/{len(active_configs)})")
            
            try:
                response = await litellm.acompletion(
                    model=model_name,
                    messages=litellm_messages,
                    timeout=timeout,
                    **merged_params
                )
                
                content = response.choices[0].message.content or ""
                model_used = response.get("model", model_name)
                
                ai_message = AIMessage(
                    content=content,
                    additional_kwargs={
                        "model_used": model_used,
                        "response_metadata": dict(response)
                    }
                )
                return ChatResult(generations=[ChatGeneration(message=ai_message)])
                
            except FALLBACK_EXCEPTIONS as e:
                logger.warning(f"Async model {model_name} failed with recoverable error. Trying next. Error: {type(e).__name__} - {str(e)}")
                last_exception = e
                continue
                
        if last_exception:
            raise last_exception
        raise RuntimeError("All async models failed and no exception was caught or all were skipped.")
