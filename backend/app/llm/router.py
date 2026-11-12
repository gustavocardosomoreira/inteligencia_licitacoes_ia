import logging
import json
import time
import threading
import asyncio
import contextlib
import random
import os
from datetime import datetime, timedelta, timezone
from typing import Any, AsyncIterator, List, Dict, Optional, Tuple
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import BaseMessage, AIMessage
from langchain_core.outputs import ChatResult, ChatGeneration
from langchain_core.callbacks.manager import CallbackManagerForLLMRun, AsyncCallbackManagerForLLMRun
from pydantic import Field
from litellm.exceptions import Timeout as ProviderTimeout

from app.llm.circuit_breaker import circuit_breaker
from app.llm.reasoning import displayable_reasoning_parts

logger = logging.getLogger(__name__)

# Global concurrency lock to guarantee strictly 1 call at a time for Ollama models
OLLAMA_LOCK = threading.Lock()
ASYNC_OLLAMA_LOCK = asyncio.Lock()


class LocalCompletionDeadlineExceeded(ProviderTimeout):
    """The app's wall-clock budget expired, independently of provider health."""


def _completion_with_hard_timeout(litellm_module, *, timeout, **kwargs):
    """Enforce the configured deadline even if the sync HTTP client stalls.

    LiteLLM forwards ``timeout`` to provider clients, but that is not a hard
    wall-clock bound for every transport. Its own timeout wrapper runs the
    blocking call in a daemon thread and returns control to the router at the
    configured deadline.
    """
    try:
        timeout_seconds = float(timeout)
    except (TypeError, ValueError):
        timeout_seconds = 0.0
    completion = litellm_module.completion
    if timeout_seconds > 0:
        from litellm.timeout import timeout as enforce_timeout

        completion = enforce_timeout(
            timeout_seconds, exception_to_raise=LocalCompletionDeadlineExceeded
        )(completion)
    return completion(timeout=timeout, **kwargs)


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
        elif msg.type == "tool":
            role = "tool"
        else:
            role = "user"
        converted: Dict[str, Any] = {"role": role, "content": msg.content}
        if role == "assistant":
            additional = getattr(msg, "additional_kwargs", {}) or {}
            raw_tool_calls = additional.get("tool_calls")
            if raw_tool_calls:
                converted["tool_calls"] = raw_tool_calls
            elif getattr(msg, "tool_calls", None):
                converted["tool_calls"] = [
                    {
                        "id": call.get("id", ""),
                        "type": "function",
                        "function": {
                            "name": call.get("name", ""),
                            "arguments": json.dumps(call.get("args", {}), ensure_ascii=False),
                        },
                    }
                    for call in msg.tool_calls
                ]
            if additional.get("reasoning_details") is not None:
                converted["reasoning_details"] = additional["reasoning_details"]
            for name in ("reasoning_content", "reasoning", "thinking"):
                value = additional.get(name)
                if isinstance(value, str) and value:
                    converted[name] = value
        elif role == "tool":
            converted["tool_call_id"] = getattr(msg, "tool_call_id", "")
        litellm_messages.append(converted)
    return litellm_messages


def extract_reasoning_deltas(delta: Any) -> List[str]:
    """Return provider reasoning deltas from the common LiteLLM response shapes.

    Providers use different names for the same optional stream channel.  Only
    non-empty strings are exposed, so provider metadata and structured/private
    payloads never become user-facing SSE events.
    """
    return displayable_reasoning_parts(delta)


def get_rate_limit_config(model_name: str) -> Dict[str, int]:
    """
    Retorna a configuração de rate limit (RPM/RPD) para um dado modelo.
    Realiza match por substring (case-insensitive) contra as chaves definidas em settings.LLM_RATE_LIMITS.
    Faz fallback para a entrada 'default' se nenhuma chave corresponder.
    """
    from app.core.config import settings
    model_lower = model_name.lower()
    for key, limits in settings.LLM_RATE_LIMITS.items():
        if key == "default":
            continue
        if key.lower() in model_lower or model_lower in key.lower():
            return limits
    return settings.LLM_RATE_LIMITS.get("default", {"RPM": 60, "RPD": 10000})


def check_model_rate_limit(model_name: str) -> Tuple[bool, Optional[str], Optional[float]]:
    """
    Verifica se o modelo está em cooldown por rate limiting.

    Estratégia:
    1. Verifica se houve um erro HTTP 429 (RateLimitError) nos últimos 60 segundos -> cooldown fixo de 60s.
    2. Conta chamadas recentes (RPM: último minuto, RPD: últimas 24h) excluindo skips.
       Se exceder o limite, calcula quanto tempo resta até o request mais antigo sair da janela.

    Returns:
        (is_limited, reason_str, remaining_seconds)
    """
    try:
        from app.db.session import SessionLocal
        from app.db.models import LLMCallLog
        db = SessionLocal()
        try:
            now = datetime.utcnow()

            def _utc_naive(value: datetime) -> datetime:
                if value.tzinfo is None:
                    return value
                return value.astimezone(timezone.utc).replace(tzinfo=None)
            one_minute_ago = now - timedelta(seconds=60)
            one_day_ago = now - timedelta(hours=24)

            # 1. Check for hard 429 rate limit error in the last 60 seconds
            hard_rate_limit = db.query(LLMCallLog).filter(
                LLMCallLog.model == model_name,
                LLMCallLog.status == "failed",
                LLMCallLog.error.ilike("%ratelimit%"),
                LLMCallLog.timestamp >= one_minute_ago
            ).order_by(LLMCallLog.timestamp.desc()).first()

            if hard_rate_limit:
                elapsed = (now - _utc_naive(hard_rate_limit.timestamp)).total_seconds()
                remaining = max(0.0, 60.0 - elapsed)
                if remaining > 0:
                    return True, "HTTP 429 Rate Limit recebido do provedor", remaining

            # 2. Sliding window check (skip skipped statuses)
            SKIP_STATUSES = ("skipped", "skipped_rate_limit")
            limits = get_rate_limit_config(model_name)
            rpm_limit = limits.get("RPM", 60)
            rpd_limit = limits.get("RPD", 10000)

            # RPM check: count requests in the last 60 seconds
            recent_rpm_logs = db.query(LLMCallLog).filter(
                LLMCallLog.model == model_name,
                LLMCallLog.status.notin_(SKIP_STATUSES),
                LLMCallLog.timestamp >= one_minute_ago
            ).order_by(LLMCallLog.timestamp.asc()).all()

            if len(recent_rpm_logs) >= rpm_limit:
                # Calculate how many seconds until the oldest request exits the window
                oldest = _utc_naive(recent_rpm_logs[0].timestamp)
                remaining = max(0.0, 60.0 - (now - oldest).total_seconds())
                if remaining > 0:
                    return True, f"Limite de RPM atingido ({rpm_limit} req/min)", remaining

            # RPD check: count requests in the last 24 hours
            recent_rpd_logs = db.query(LLMCallLog).filter(
                LLMCallLog.model == model_name,
                LLMCallLog.status.notin_(SKIP_STATUSES),
                LLMCallLog.timestamp >= one_day_ago
            ).order_by(LLMCallLog.timestamp.asc()).all()

            if len(recent_rpd_logs) >= rpd_limit:
                oldest = _utc_naive(recent_rpd_logs[0].timestamp)
                remaining = max(0.0, 86400.0 - (now - oldest).total_seconds())
                if remaining > 0:
                    return True, f"Limite de RPD atingido ({rpd_limit} req/dia)", remaining

            return False, None, None
        finally:
            db.close()
    except Exception as e:
        logger.warning(f"Não foi possível verificar rate limit para {model_name}: {e}")
        return False, None, None


def provider_to_router_config(provider: Any) -> Dict[str, Any]:
    """Resolve one stored provider exactly as RouterLLM does at runtime."""
    api_key = provider.api_key
    if not api_key:
        model_lower = provider.model.lower()
        if model_lower.startswith("openai/"):
            api_key = os.getenv("OPENAI_API_KEY")
        elif model_lower.startswith("anthropic/"):
            api_key = os.getenv("ANTHROPIC_API_KEY")
        elif model_lower.startswith("gemini/") or "gemini" in model_lower:
            api_key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
        elif model_lower.startswith("openrouter/"):
            api_key = os.getenv("OPENROUTER_API_KEY")
        elif model_lower.startswith("xai/") or model_lower.startswith("grok/"):
            api_key = os.getenv("XAI_API_KEY") or os.getenv("GROK_API_KEY")
        elif model_lower.startswith("xiaomi_mimo/") or model_lower.startswith("mimo/"):
            api_key = os.getenv("XIAOMI_MIMO_API_KEY")
        elif "openai" in model_lower:
            api_key = os.getenv("OPENAI_API_KEY")
        elif "anthropic" in model_lower:
            api_key = os.getenv("ANTHROPIC_API_KEY")
        elif "google" in model_lower or "gemini" in model_lower:
            api_key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
        elif "openrouter" in model_lower:
            api_key = os.getenv("OPENROUTER_API_KEY")
        elif "xai" in model_lower or "grok" in model_lower:
            api_key = os.getenv("XAI_API_KEY") or os.getenv("GROK_API_KEY")
        elif "xiaomi" in model_lower or "mimo" in model_lower:
            api_key = os.getenv("XIAOMI_MIMO_API_KEY")

    config = {
        "model": provider.model,
        "api_key": api_key if api_key else None,
        "api_base": provider.api_base if provider.api_base else None,
        "input_token_limit": provider.input_token_limit,
        "output_token_limit": provider.output_token_limit,
        "timeout": provider.timeout,
        "retries": provider.retries,
        "max_retries": provider.max_retries if provider.max_retries is not None else 3,
        "base_backoff_seconds": (
            provider.base_backoff_seconds
            if provider.base_backoff_seconds is not None
            else 1.0
        ),
    }
    return {key: value for key, value in config.items() if value is not None and value != ""}

class RouterLLM(BaseChatModel):
    models_config: List[Dict[str, Any]] = Field(default_factory=list)
    thread_id: Optional[str] = Field(default=None)
    forced_model: Optional[str] = Field(default=None)
    no_fallback: bool = Field(default=False)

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

    def _create_log_entry(self, model_name: str, attempt: int) -> Optional[int]:
        try:
            from app.db.session import SessionLocal
            from app.db.models import LLMCallLog
            db = SessionLocal()
            try:
                log_entry = LLMCallLog(
                    thread_id=self.thread_id,
                    model=model_name,
                    attempt=attempt,
                    status="pending"
                )
                db.add(log_entry)
                db.commit()
                db.refresh(log_entry)
                return log_entry.id
            finally:
                db.close()
        except Exception as e:
            logger.error(f"Error creating LLM call log entry: {e}")
            return None

    def _update_log_entry(
        self,
        log_id: Optional[int],
        status: str,
        error: Optional[str] = None,
        prompt_tokens: Optional[int] = None,
        completion_tokens: Optional[int] = None,
        estimated_cost: Optional[float] = None,
        latency: Optional[float] = None
    ) -> None:
        if log_id is None:
            return
        try:
            from app.db.session import SessionLocal
            from app.db.models import LLMCallLog
            db = SessionLocal()
            try:
                db.query(LLMCallLog).filter(LLMCallLog.id == log_id).update({
                    "status": status,
                    "error": error,
                    "prompt_tokens": prompt_tokens,
                    "completion_tokens": completion_tokens,
                    "estimated_cost": estimated_cost,
                    "latency": latency
                })
                db.commit()
            finally:
                db.close()
        except Exception as e:
            logger.error(f"Error updating LLM call log entry {log_id}: {e}")


    @property
    def _llm_type(self) -> str:
        return "router-llm"

    def _get_active_configs(self) -> List[Dict[str, Any]]:
        try:
            from app.db.session import SessionLocal
            from app.db.models import LLMProvider
            db = SessionLocal()
            try:
                providers = db.query(LLMProvider).filter(LLMProvider.enabled == True).order_by(LLMProvider.priority.asc(), LLMProvider.id.asc()).all()
                if providers:
                    active_configs = [provider_to_router_config(p) for p in providers]

                    if self.forced_model:
                        filtered = [c for c in active_configs if self.forced_model.lower() in c.get("model", "").lower() or c.get("model", "").lower() in self.forced_model.lower()]
                        if filtered:
                            return filtered
                        return [{"model": self.forced_model}]

                    return active_configs
            finally:
                db.close()
        except Exception as e:
            logger.error(f"Error loading LLM providers from database: {e}")

        if self.forced_model:
            filtered = [c for c in self.models_config if self.forced_model.lower() in c.get("model", "").lower() or c.get("model", "").lower() in self.forced_model.lower()]
            if filtered:
                return filtered
            return [{"model": self.forced_model}]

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
        litellm.drop_params = True
        
        litellm_messages = convert_to_litellm_messages(messages)
        last_exception = None
        
        # Exceções que justificam fallback para o próximo provedor
        FALLBACK_EXCEPTIONS = (
            litellm.exceptions.APIError,
            litellm.exceptions.BadRequestError,
            litellm.exceptions.AuthenticationError,
            litellm.exceptions.RateLimitError,
            litellm.exceptions.Timeout,
            litellm.exceptions.ServiceUnavailableError,
            litellm.exceptions.APIConnectionError,
        )

        RETRYABLE_EXCEPTIONS = (
            litellm.exceptions.RateLimitError,
            litellm.exceptions.ServiceUnavailableError,
        )
        
        active_configs = self._get_active_configs()
        if self.no_fallback and not self.forced_model:
            active_configs = active_configs[:1]
        estimated_tokens = self._estimate_tokens(messages)
        logger.info(f"RouterLLM prompt token estimation: {estimated_tokens} tokens")
        
        while True:
            for idx, config in enumerate(active_configs):
                provider_model = config.get("model")
                if not provider_model:
                    continue

                litellm_model = provider_model
                if litellm_model.lower().startswith("grok/"):
                    litellm_model = "xai/" + litellm_model[5:]

                log_id = self._create_log_entry(provider_model, idx + 1)

                # 1. Circuit Breaker Check
                cb_allowed, cb_state, cb_cooldown = circuit_breaker.should_allow_request(provider_model)
                if not cb_allowed:
                    if self.no_fallback or self.forced_model:
                        wait_sec = max(cb_cooldown or 5.0, 5.0)
                        print(f"⏳ [Rate Limit Backoff] Modelo '{provider_model}' em Circuit Breaker OPEN ({cb_cooldown:.0f}s cooldown). Aguardando {wait_sec:.0f}s...", flush=True)
                        time.sleep(wait_sec)
                        circuit_breaker.record_success(provider_model)
                    else:
                        logger.warning(
                            f"Circuit Breaker [{provider_model}] is OPEN. Cooldown: {cb_cooldown:.0f}s remaining. Skipping."
                        )
                        self._update_log_entry(
                            log_id,
                            status="skipped_circuit_breaker",
                            error=f"Circuit Breaker OPEN | Cooldown: {cb_cooldown:.0f}s"
                        )
                        continue

                # 2. Check input token limit
                input_limit = config.get("input_token_limit")
                if input_limit and estimated_tokens > input_limit:
                    if not (self.no_fallback or self.forced_model):
                        logger.warning(f"Skipping model {provider_model}: prompt tokens {estimated_tokens} exceeds input token limit {input_limit}")
                        self._update_log_entry(log_id, status="skipped", error=f"Excede limite: {estimated_tokens} > {input_limit} tokens")
                        continue

                # 3. Check rate limit before attempting the call
                is_limited, rl_reason, rl_remaining = check_model_rate_limit(provider_model)
                if is_limited:
                    wait_sec = max(rl_remaining or 5.0, 5.0)
                    print(f"⏳ [Rate Limit Backoff] Modelo '{provider_model}' em Rate Limit ({rl_reason}). Cooldown: {wait_sec:.0f}s. Aguardando {wait_sec:.0f}s antes da tentativa...", flush=True)
                    time.sleep(wait_sec)
                    is_limited, rl_reason, rl_remaining = check_model_rate_limit(provider_model)
                    if is_limited and not (self.no_fallback or self.forced_model):
                        self._update_log_entry(
                            log_id,
                            status="skipped_rate_limit",
                            error=f"{rl_reason} | Cooldown: {rl_remaining:.0f}s"
                        )
                        continue

                model_params = config.copy()
                model_params.pop("model", None)
                model_params.pop("input_token_limit", None)
                model_params.pop("output_token_limit", None)
                model_params.pop("retries", None)
                configured_max_retries = model_params.pop("max_retries", 3)
                configured_base_backoff = model_params.pop("base_backoff_seconds", 1.0)

                merged_params = {**model_params, **kwargs}
                max_retries = int(merged_params.pop("max_retries", configured_max_retries))
                base_backoff = float(
                    merged_params.pop("base_backoff_seconds", configured_base_backoff)
                )
                merged_params["num_retries"] = 0
                timeout = merged_params.pop("timeout", 30)

                logger.info(f"Routing request to model {provider_model} (Attempt {idx+1}/{len(active_configs)})")
                start_time = time.time()

                # Intra-provider exponential backoff retry loop
                for retry in range(max_retries + 1):
                    try:
                        if "ollama" in litellm_model.lower():
                            with OLLAMA_LOCK:
                                response = _completion_with_hard_timeout(
                                    litellm,
                                    model=litellm_model,
                                    messages=litellm_messages,
                                    timeout=timeout,
                                    **merged_params
                                )
                        else:
                            response = _completion_with_hard_timeout(
                                litellm,
                                model=litellm_model,
                                messages=litellm_messages,
                                timeout=timeout,
                                **merged_params
                            )

                        latency = time.time() - start_time
                        content = response.choices[0].message.content or ""
                        model_used = response.get("model", provider_model)

                        usage = response.get("usage", {}) if hasattr(response, "get") else getattr(response, "usage", None)
                        prompt_tokens = usage.get("prompt_tokens") if isinstance(usage, dict) else getattr(usage, "prompt_tokens", None)
                        completion_tokens = usage.get("completion_tokens") if isinstance(usage, dict) else getattr(usage, "completion_tokens", None)

                        try:
                            estimated_cost = litellm.completion_cost(completion_response=response)
                        except Exception:
                            estimated_cost = None

                        circuit_breaker.record_success(provider_model)
                        
                        self._update_log_entry(
                            log_id,
                            status="success",
                            prompt_tokens=prompt_tokens,
                            completion_tokens=completion_tokens,
                            estimated_cost=estimated_cost,
                            latency=latency
                        )
                        
                        ai_message = AIMessage(
                            content=content,
                            additional_kwargs={
                                "model_used": model_used,
                                "response_metadata": dict(response)
                            }
                        )
                        return ChatResult(generations=[ChatGeneration(message=ai_message)])
                        
                    except LocalCompletionDeadlineExceeded as e:
                        # A local operation deadline is not evidence that the
                        # shared provider is unavailable to other workloads.
                        # Provider timeouts and HTTP errors retain their normal
                        # circuit-breaker policy below.
                        last_exception = e
                        self._update_log_entry(
                            log_id,
                            status="failed",
                            error=f"{type(e).__name__}: {str(e)}",
                            latency=time.time() - start_time,
                        )
                        break
                    except RETRYABLE_EXCEPTIONS as e:
                        if retry < max_retries:
                            delay = min(base_backoff * (2 ** min(retry, 6)) + random.uniform(0.0, 0.5), 60.0)
                            print(f"⏳ [Rate Limit Backoff] Modelo '{provider_model}' com erro temporário ({type(e).__name__}). Tentando novamente em {delay:.1f}s (Tentativa {retry+1}/{max_retries})...", flush=True)
                            time.sleep(delay)
                            continue
                        last_exception = e
                        circuit_breaker.record_failure(provider_model)
                        self._update_log_entry(
                            log_id,
                            status="failed",
                            error=f"{type(e).__name__}: {str(e)}"
                        )
                        break
                    except FALLBACK_EXCEPTIONS as e:
                        last_exception = e
                        circuit_breaker.record_failure(provider_model)
                        self._update_log_entry(
                            log_id,
                            status="failed",
                            error=f"{type(e).__name__}: {str(e)}"
                        )
                        break
                    except Exception as e:
                        last_exception = e
                        circuit_breaker.record_failure(provider_model)
                        self._update_log_entry(
                            log_id,
                            status="failed",
                            error=f"{type(e).__name__}: {str(e)}"
                        )
                        break

            break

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
        litellm.drop_params = True
        
        litellm_messages = convert_to_litellm_messages(messages)
        last_exception = None
        
        # Exceções que justificam fallback para o próximo provedor
        FALLBACK_EXCEPTIONS = (
            litellm.exceptions.APIError,
            litellm.exceptions.BadRequestError,
            litellm.exceptions.AuthenticationError,
            litellm.exceptions.RateLimitError,
            litellm.exceptions.Timeout,
            litellm.exceptions.ServiceUnavailableError,
            litellm.exceptions.APIConnectionError,
        )

        RETRYABLE_EXCEPTIONS = (
            litellm.exceptions.RateLimitError,
            litellm.exceptions.ServiceUnavailableError,
        )
        
        active_configs = self._get_active_configs()
        estimated_tokens = self._estimate_tokens(messages)
        logger.info(f"RouterLLM prompt token estimation (async): {estimated_tokens} tokens")
        
        for idx, config in enumerate(active_configs):
            provider_model = config.get("model")
            if not provider_model:
                continue

            litellm_model = provider_model
            if litellm_model.lower().startswith("grok/"):
                litellm_model = "xai/" + litellm_model[5:]

            log_id = self._create_log_entry(provider_model, idx + 1)

            # 1. Circuit Breaker Check
            cb_allowed, cb_state, cb_cooldown = circuit_breaker.should_allow_request(provider_model)
            if not cb_allowed:
                logger.warning(
                    f"Async Circuit Breaker [{provider_model}] is OPEN. Cooldown: {cb_cooldown:.0f}s remaining. Skipping."
                )
                self._update_log_entry(
                    log_id,
                    status="skipped_circuit_breaker",
                    error=f"Circuit Breaker OPEN | Cooldown: {cb_cooldown:.0f}s"
                )
                continue

            # 2. Check input token limit
            input_limit = config.get("input_token_limit")
            if input_limit and estimated_tokens > input_limit:
                logger.warning(f"Skipping model {provider_model} (async): prompt tokens {estimated_tokens} exceeds input token limit {input_limit}")
                self._update_log_entry(log_id, status="skipped", error=f"Excede limite: {estimated_tokens} > {input_limit} tokens")
                continue

            # 3. Check rate limit before attempting the async call
            is_limited, rl_reason, rl_remaining = check_model_rate_limit(provider_model)
            if is_limited:
                logger.warning(
                    f"Async model {provider_model} is rate-limited. Reason: {rl_reason}. "
                    f"Cooldown: {rl_remaining:.0f}s. Skipping."
                )
                self._update_log_entry(
                    log_id,
                    status="skipped_rate_limit",
                    error=f"{rl_reason} | Cooldown: {rl_remaining:.0f}s"
                )
                continue

            model_params = config.copy()
            model_params.pop("model", None)
            model_params.pop("input_token_limit", None)
            model_params.pop("output_token_limit", None)
            model_params.pop("retries", None)
            configured_max_retries = model_params.pop("max_retries", 3)
            configured_base_backoff = model_params.pop("base_backoff_seconds", 1.0)

            merged_params = {**model_params, **kwargs}
            max_retries = int(merged_params.pop("max_retries", configured_max_retries))
            base_backoff = float(
                merged_params.pop("base_backoff_seconds", configured_base_backoff)
            )
            merged_params["num_retries"] = 0
            timeout = merged_params.pop("timeout", 30)

            logger.info(f"Routing async request to model {provider_model} (Attempt {idx+1}/{len(active_configs)})")
            start_time = time.time()

            for retry in range(max_retries + 1):
                try:
                    if "ollama" in litellm_model.lower():
                        async with ASYNC_OLLAMA_LOCK:
                            response = await litellm.acompletion(
                                model=litellm_model,
                                messages=litellm_messages,
                                timeout=timeout,
                                **merged_params
                            )
                    else:
                        response = await litellm.acompletion(
                            model=litellm_model,
                            messages=litellm_messages,
                            timeout=timeout,
                            **merged_params
                        )

                    latency = time.time() - start_time
                    content = response.choices[0].message.content or ""
                    model_used = response.get("model", provider_model)

                    usage = response.get("usage", {}) if hasattr(response, "get") else getattr(response, "usage", None)
                    prompt_tokens = usage.get("prompt_tokens") if isinstance(usage, dict) else getattr(usage, "prompt_tokens", None)
                    completion_tokens = usage.get("completion_tokens") if isinstance(usage, dict) else getattr(usage, "completion_tokens", None)

                    try:
                        estimated_cost = litellm.completion_cost(completion_response=response)
                    except Exception:
                        estimated_cost = None

                    circuit_breaker.record_success(provider_model)

                    self._update_log_entry(
                        log_id,
                        status="success",
                        prompt_tokens=prompt_tokens,
                        completion_tokens=completion_tokens,
                        estimated_cost=estimated_cost,
                        latency=latency
                    )

                    provider_message = response.choices[0].message
                    tool_calls = getattr(provider_message, "tool_calls", None)
                    if not isinstance(tool_calls, list):
                        tool_calls = []
                    reasoning_parts = extract_reasoning_deltas(provider_message)
                    reasoning_content = "".join(reasoning_parts) or None
                    reasoning_details = getattr(provider_message, "reasoning_details", None)
                    finish_reason = getattr(response.choices[0], "finish_reason", None)
                    if not isinstance(finish_reason, str):
                        finish_reason = None
                    ai_message = AIMessage(
                        content=content,
                        tool_calls=tool_calls,
                        additional_kwargs={
                            "model_used": model_used,
                            "reasoning_content": reasoning_content,
                            **({"reasoning_details": reasoning_details} if reasoning_details is not None else {}),
                            "response_metadata": {
                                **dict(response),
                                "finish_reason": finish_reason,
                                "usage": usage,
                            },
                        }
                    )
                    return ChatResult(generations=[ChatGeneration(message=ai_message)])

                except RETRYABLE_EXCEPTIONS as e:
                    if retry < max_retries:
                        delay = base_backoff * (2 ** retry) + random.uniform(0.0, 0.5)
                        logger.warning(
                            f"Async model {provider_model} encountered transient error: {type(e).__name__} - {e}. "
                            f"Retrying in {delay:.2f}s (Retry {retry+1}/{max_retries})..."
                        )
                        await asyncio.sleep(delay)
                        continue
                    else:
                        latency = time.time() - start_time
                        circuit_breaker.record_failure(provider_model)
                        logger.warning(f"Async model {provider_model} exhausted retries ({max_retries}). Error: {type(e).__name__} - {str(e)}")
                        self._update_log_entry(
                            log_id,
                            status="failed",
                            error=f"{type(e).__name__}: {str(e)}",
                            latency=latency
                        )
                        last_exception = e
                        break

                except FALLBACK_EXCEPTIONS as e:
                    latency = time.time() - start_time
                    circuit_breaker.record_failure(provider_model)
                    logger.warning(f"Async model {provider_model} failed with non-retryable error. Trying next. Error: {type(e).__name__} - {str(e)}")
                    self._update_log_entry(
                        log_id,
                        status="failed",
                        error=f"{type(e).__name__}: {str(e)}",
                        latency=latency
                    )
                    last_exception = e
                    break
                
        if last_exception:
            raise last_exception
        raise RuntimeError("All async models failed and no exception was caught or all were skipped.")

    async def astream_raw(self, messages: List[BaseMessage], **kwargs: Any) -> AsyncIterator[Any]:
        """Yield untouched provider chunks while retaining RouterLLM fallback policy.

        This is an infrastructure seam for protocol adapters (for example the
        loopback OpenAI bridge).  User-facing callers should generally consume
        :meth:`astream_events`, which intentionally exposes only safe text and
        reasoning fields.
        """
        import litellm
        import litellm.exceptions

        litellm.telemetry = False
        litellm.drop_params = True
        litellm_messages = convert_to_litellm_messages(messages)
        last_exception = None
        fallback_exceptions = (
            litellm.exceptions.APIError,
            litellm.exceptions.BadRequestError,
            litellm.exceptions.AuthenticationError,
            litellm.exceptions.RateLimitError,
            litellm.exceptions.Timeout,
            litellm.exceptions.ServiceUnavailableError,
            litellm.exceptions.APIConnectionError,
        )
        retryable_exceptions = (
            litellm.exceptions.RateLimitError,
            litellm.exceptions.ServiceUnavailableError,
            TimeoutError,
        )

        active_configs = self._get_active_configs()
        for idx, config in enumerate(active_configs):
            provider_model = config.get("model")
            if not provider_model:
                continue
            log_id = self._create_log_entry(provider_model, idx + 1)
            cb_allowed, _, cb_cooldown = circuit_breaker.should_allow_request(provider_model)
            if not cb_allowed:
                # With no viable fallback, honor the circuit cooldown instead of
                # returning immediately to AGY.  Immediate failure makes the AGY
                # recovery loop hammer this bridge while the same circuit remains
                # open, defeating the cooldown the RouterLLM is meant to enforce.
                should_wait = bool(self.no_fallback or self.forced_model or len(active_configs) == 1)
                if should_wait:
                    wait_sec = max(cb_cooldown or 5.0, 5.0)
                    await asyncio.sleep(wait_sec)
                    cb_allowed, _, cb_cooldown = circuit_breaker.should_allow_request(provider_model)
                if not cb_allowed:
                    self._update_log_entry(
                        log_id,
                        status="skipped_circuit_breaker",
                        error=f"Circuit Breaker OPEN | Cooldown: {(cb_cooldown or 0):.0f}s",
                    )
                    continue
            if config.get("input_token_limit") and self._estimate_tokens(messages) > config["input_token_limit"]:
                self._update_log_entry(log_id, status="skipped", error="Excede limite de tokens de entrada")
                continue
            is_limited, rate_limit_reason, rate_limit_remaining = check_model_rate_limit(provider_model)
            if is_limited:
                # Keep streaming transport behavior aligned with invoke(): a hard
                # provider 429 establishes a cooldown that must be awaited before
                # the next provider attempt.  Previously astream_raw skipped the
                # wait and surfaced an immediate error, after which AGY retried the
                # bridge repeatedly during the same cooldown window.
                wait_sec = max(rate_limit_remaining or 5.0, 5.0)
                await asyncio.sleep(wait_sec)
                is_limited, rate_limit_reason, rate_limit_remaining = check_model_rate_limit(provider_model)
                if is_limited and not (self.no_fallback or self.forced_model):
                    self._update_log_entry(
                        log_id,
                        status="skipped_rate_limit",
                        error=(
                            f"{rate_limit_reason} | Cooldown: "
                            f"{(rate_limit_remaining or 0):.0f}s"
                        ),
                    )
                    continue

            model_params = config.copy()
            model_params.pop("model", None)
            model_params.pop("input_token_limit", None)
            model_params.pop("output_token_limit", None)
            model_params.pop("retries", None)
            max_retries = model_params.pop("max_retries", 3)
            base_backoff = model_params.pop("base_backoff_seconds", 1.0)
            timeout = model_params.pop("timeout", 30)
            model_params.update(kwargs)
            model_params["num_retries"] = 0
            litellm_model = "xai/" + provider_model[5:] if provider_model.lower().startswith("grok/") else provider_model
            started_at = time.time()
            emitted_output = False
            stream_lock = ASYNC_OLLAMA_LOCK if "ollama" in litellm_model.lower() else None

            try:
                for retry in range(max_retries + 1):
                    try:
                        if stream_lock:
                            await stream_lock.acquire()
                        try:
                            async with contextlib.AsyncExitStack() as timeout_stack:
                                try:
                                    timeout_seconds = float(timeout)
                                except (TypeError, ValueError):
                                    timeout_seconds = 0.0
                                stream_deadline = None
                                if timeout_seconds > 0:
                                    stream_deadline = await timeout_stack.enter_async_context(
                                        asyncio.timeout(timeout_seconds)
                                    )
                                stream = await litellm.acompletion(
                                    model=litellm_model,
                                    messages=litellm_messages,
                                    stream=True,
                                    timeout=timeout,
                                    **model_params,
                                )
                                async for chunk in stream:
                                    made_progress = False
                                    choices = getattr(chunk, "choices", None)
                                    if choices is None and isinstance(chunk, dict):
                                        choices = chunk.get("choices", [])
                                    if choices:
                                        choice = choices[0]
                                        delta = getattr(choice, "delta", None)
                                        if delta is None and isinstance(choice, dict):
                                            delta = choice.get("delta", {})
                                        if extract_reasoning_deltas(delta):
                                            made_progress = True
                                        content = getattr(delta, "content", None)
                                        if content is None and isinstance(delta, dict):
                                            content = delta.get("content")
                                        if content:
                                            made_progress = True
                                        if getattr(delta, "tool_calls", None) or (isinstance(delta, dict) and delta.get("tool_calls")):
                                            made_progress = True
                                    if made_progress:
                                        emitted_output = True
                                        if stream_deadline is not None:
                                            # Bound inactivity, not the total duration of a
                                            # healthy reasoning/tool stream. Empty keepalives
                                            # do not extend the deadline.
                                            stream_deadline.reschedule(
                                                asyncio.get_running_loop().time() + timeout_seconds
                                            )
                                    yield chunk
                            break
                        finally:
                            if stream_lock and stream_lock.locked():
                                stream_lock.release()
                    except retryable_exceptions as exc:
                        if emitted_output or retry == max_retries:
                            raise
                        logger.warning(
                            "Streaming model %s hit transient %s before semantic output; "
                            "retrying %s/%s",
                            provider_model,
                            type(exc).__name__,
                            retry + 1,
                            max_retries,
                        )
                        delay = base_backoff * (2 ** retry) + random.uniform(0.0, 0.5)
                        await asyncio.sleep(delay)

                circuit_breaker.record_success(provider_model)
                self._update_log_entry(log_id, status="success", latency=time.time() - started_at)
                return
            except fallback_exceptions as exc:
                last_exception = exc
                circuit_breaker.record_failure(provider_model)
                logger.warning(
                    "Streaming model %s failed with %s (emitted_output=%s)",
                    provider_model,
                    type(exc).__name__,
                    emitted_output,
                )
                self._update_log_entry(log_id, status="failed", error=f"{type(exc).__name__}: {exc}", latency=time.time() - started_at)
                if emitted_output or self.no_fallback or self.forced_model:
                    raise
            except Exception as exc:
                last_exception = exc
                circuit_breaker.record_failure(provider_model)
                self._update_log_entry(log_id, status="failed", error=f"{type(exc).__name__}: {exc}", latency=time.time() - started_at)
                if emitted_output or self.no_fallback or self.forced_model:
                    raise

        if last_exception:
            raise last_exception
        raise RuntimeError("All models failed before producing a stream.")

    async def astream_events(self, messages: List[BaseMessage]) -> AsyncIterator[Dict[str, str]]:
        """Forward safe visible-text and reasoning deltas without buffering."""
        import litellm
        import litellm.exceptions

        litellm.telemetry = False
        litellm.drop_params = True
        litellm_messages = convert_to_litellm_messages(messages)
        last_exception = None
        fallback_exceptions = (
            litellm.exceptions.APIError,
            litellm.exceptions.BadRequestError,
            litellm.exceptions.AuthenticationError,
            litellm.exceptions.RateLimitError,
            litellm.exceptions.Timeout,
            litellm.exceptions.ServiceUnavailableError,
            litellm.exceptions.APIConnectionError,
        )
        retryable_exceptions = (
            litellm.exceptions.RateLimitError,
            litellm.exceptions.ServiceUnavailableError,
        )

        for idx, config in enumerate(self._get_active_configs()):
            provider_model = config.get("model")
            if not provider_model:
                continue

            log_id = self._create_log_entry(provider_model, idx + 1)
            cb_allowed, _, _ = circuit_breaker.should_allow_request(provider_model)
            if not cb_allowed:
                self._update_log_entry(log_id, status="skipped_circuit_breaker")
                continue
            if config.get("input_token_limit") and self._estimate_tokens(messages) > config["input_token_limit"]:
                self._update_log_entry(log_id, status="skipped", error="Excede limite de tokens de entrada")
                continue
            is_limited, rate_limit_reason, _ = check_model_rate_limit(provider_model)
            if is_limited:
                self._update_log_entry(log_id, status="skipped_rate_limit", error=rate_limit_reason)
                continue

            model_params = config.copy()
            model_params.pop("model", None)
            model_params.pop("input_token_limit", None)
            model_params.pop("output_token_limit", None)
            model_params.pop("retries", None)
            max_retries = model_params.pop("max_retries", 3)
            base_backoff = model_params.pop("base_backoff_seconds", 1.0)
            timeout = model_params.pop("timeout", 30)
            model_params["num_retries"] = 0
            litellm_model = "xai/" + provider_model[5:] if provider_model.lower().startswith("grok/") else provider_model
            started_at = time.time()
            has_emitted_output = False
            stream_lock = ASYNC_OLLAMA_LOCK if "ollama" in litellm_model.lower() else None
            prompt_tokens = completion_tokens = None

            try:
                for retry in range(max_retries + 1):
                    try:
                        if stream_lock:
                            await stream_lock.acquire()
                        try:
                            stream = await litellm.acompletion(
                                model=litellm_model,
                                messages=litellm_messages,
                                stream=True,
                                timeout=timeout,
                                **model_params,
                            )
                            async for chunk in stream:
                                usage = getattr(chunk, "usage", None)
                                if usage is None and isinstance(chunk, dict):
                                    usage = chunk.get("usage")
                                if usage:
                                    if isinstance(usage, dict):
                                        prompt_tokens = usage.get("prompt_tokens")
                                        completion_tokens = usage.get("completion_tokens")
                                    else:
                                        prompt_tokens = getattr(usage, "prompt_tokens", None)
                                        completion_tokens = getattr(usage, "completion_tokens", None)

                                choices = getattr(chunk, "choices", None)
                                if choices is None and isinstance(chunk, dict):
                                    choices = chunk.get("choices", [])
                                if not choices:
                                    continue

                                choice = choices[0]
                                delta = getattr(choice, "delta", None)
                                if delta is None and isinstance(choice, dict):
                                    delta = choice.get("delta", {})
                                for reasoning in extract_reasoning_deltas(delta):
                                    has_emitted_output = True
                                    yield {"type": "reasoning", "content": reasoning}
                                content = getattr(delta, "content", None)
                                if content is None and isinstance(delta, dict):
                                    content = delta.get("content")
                                if content:
                                    has_emitted_output = True
                                    yield {"type": "text", "content": content}
                            break
                        finally:
                            if stream_lock and stream_lock.locked():
                                stream_lock.release()
                    except retryable_exceptions:
                        if has_emitted_output or retry == max_retries:
                            raise
                        delay = base_backoff * (2 ** retry) + random.uniform(0.0, 0.5)
                        await asyncio.sleep(delay)

                circuit_breaker.record_success(provider_model)
                self._update_log_entry(
                    log_id,
                    status="success",
                    prompt_tokens=prompt_tokens,
                    completion_tokens=completion_tokens,
                    latency=time.time() - started_at,
                )
                return
            except fallback_exceptions as exc:
                last_exception = exc
                circuit_breaker.record_failure(provider_model)
                self._update_log_entry(
                    log_id,
                    status="failed",
                    error=f"{type(exc).__name__}: {exc}",
                    latency=time.time() - started_at,
                )
                if has_emitted_output or self.no_fallback or self.forced_model:
                    raise
            except Exception as exc:
                last_exception = exc
                circuit_breaker.record_failure(provider_model)
                self._update_log_entry(
                    log_id,
                    status="failed",
                    error=f"{type(exc).__name__}: {exc}",
                    latency=time.time() - started_at,
                )
                if has_emitted_output or self.no_fallback or self.forced_model:
                    raise

        if last_exception:
            raise last_exception
        raise RuntimeError("All models failed before producing a stream.")

    async def astream_tokens(self, messages: List[BaseMessage]) -> AsyncIterator[str]:
        """Backward-compatible visible-text-only view of :meth:`astream_events`."""
        async for event in self.astream_events(messages):
            if event["type"] == "text":
                yield event["content"]
