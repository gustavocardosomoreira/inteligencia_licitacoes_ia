import logging
from typing import Any, List, Dict, Optional
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import BaseMessage, AIMessage
from langchain_core.outputs import ChatResult, ChatGeneration
from langchain_core.callbacks.manager import CallbackManagerForLLMRun, AsyncCallbackManagerForLLMRun
from pydantic import Field

logger = logging.getLogger(__name__)

class RouterAllProvidersFailedError(RuntimeError):
    """Exception raised when all configured models in the router fail."""
    pass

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

    def _generate(
        self,
        messages: List[BaseMessage],
        stop: Optional[List[str]] = None,
        run_manager: Optional[CallbackManagerForLLMRun] = None,
        **kwargs: Any,
    ) -> ChatResult:
        import litellm
        litellm.telemetry = False
        
        litellm_messages = convert_to_litellm_messages(messages)
        last_exception = None
        
        for idx, config in enumerate(self.models_config):
            model_name = config.get("model")
            if not model_name:
                continue
                
            model_params = config.copy()
            model_params.pop("model", None)
            
            merged_params = {**model_params, **kwargs}
            timeout = merged_params.pop("timeout", 30)
            
            logger.info(f"Routing request to model {model_name} (Attempt {idx+1}/{len(self.models_config)})")
            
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
                
            except Exception as e:
                logger.warning(f"Model {model_name} failed. Error: {type(e).__name__} - {str(e)}")
                last_exception = e
                continue
                
        if last_exception:
            raise RouterAllProvidersFailedError(f"All providers failed. Last error: {last_exception}") from last_exception
        raise RouterAllProvidersFailedError("All models failed and no exception was caught.")

    async def _agenerate(
        self,
        messages: List[BaseMessage],
        stop: Optional[List[str]] = None,
        run_manager: Optional[AsyncCallbackManagerForLLMRun] = None,
        **kwargs: Any,
    ) -> ChatResult:
        import litellm
        litellm.telemetry = False
        
        litellm_messages = convert_to_litellm_messages(messages)
        last_exception = None
        
        for idx, config in enumerate(self.models_config):
            model_name = config.get("model")
            if not model_name:
                continue
                
            model_params = config.copy()
            model_params.pop("model", None)
            
            merged_params = {**model_params, **kwargs}
            timeout = merged_params.pop("timeout", 30)
            
            logger.info(f"Routing async request to model {model_name} (Attempt {idx+1}/{len(self.models_config)})")
            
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
                
            except Exception as e:
                logger.warning(f"Async model {model_name} failed. Error: {type(e).__name__} - {str(e)}")
                last_exception = e
                continue
                
        if last_exception:
            raise RouterAllProvidersFailedError(f"All providers failed. Last error: {last_exception}") from last_exception
        raise RouterAllProvidersFailedError("All async models failed and no exception was caught.")
