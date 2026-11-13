"""Ephemeral AGY compatibility probe for one RouterLLM provider.

The probe deliberately reuses the production AGY/OpenAI-compatible bridge
boundary.  It does not create a workspace, conversation record, research
artifact, or a second agent loop.
"""

from __future__ import annotations

import asyncio
import logging
import re
import tempfile
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable, Optional

from google.antigravity import Agent, CapabilitiesConfig
from google.antigravity import types as agy_types
from google.antigravity.hooks import hooks as agy_hooks

from app.db.models import LLMProvider
from app.llm.circuit_breaker import circuit_breaker
from app.llm.router import (
    RouterLLM,
    check_model_rate_limit,
    get_rate_limit_config,
    provider_to_router_config,
)
from app.llm.router_bridge import RouterLLMBridge
from app.services.maestro_agent import PersistentLocalOpenAIAgentConfig


logger = logging.getLogger(__name__)

EXPECTED_CODE = 7319
EXPECTED_TERMINAL = "OK-7319"
PROBE_TOOL_A = "agy_probe_codigo"
PROBE_TOOL_B = "agy_probe_confirmar"
PROBE_MAX_LLM_CALLS = 4
PROBE_MAX_OUTPUT_TOKENS = 256
PROBE_TOTAL_TIMEOUT_SECONDS = 45.0
PROBE_ROUNDS = frozenset({1, 5})
PROBE_MIN_REQUEST_INTERVAL_SECONDS = 3.0
PROBE_RATE_LIMIT_HEADROOM = 1.05
INCONCLUSIVE_STAGES = frozenset({"rate_limit", "circuit_breaker"})

CHECK_NAMES = (
    "connectivity",
    "first_tool_call",
    "valid_arguments",
    "continuation_after_tool_result",
    "second_tool_call",
    "terminal_response",
)


class ProbeLimitExceeded(RuntimeError):
    """The synthetic probe exceeded its explicit bounded execution limits."""


class ProbeInconclusive(RuntimeError):
    """The probe could not make a fair compatibility observation."""

    def __init__(self, stage: str, message: str):
        super().__init__(message)
        self.stage = stage


@dataclass(frozen=True)
class ToolObservation:
    name: str
    llm_call_index: int
    arguments_valid: bool


@dataclass
class ProbeTrace:
    llm_calls: int = 0
    responded_calls: int = 0
    tool_calls: list[ToolObservation] = field(default_factory=list)
    tool_results: list[tuple[str, int]] = field(default_factory=list)
    terminal_text: Optional[str] = None
    limit_exceeded: bool = False
    inconclusive_stage: Optional[str] = None
    runtime_error: Optional[BaseException] = None


def probe_request_interval_seconds(model_name: str) -> float:
    """Return a conservative start-to-start request interval for this model."""
    limits = get_rate_limit_config(model_name)
    try:
        rpm = int(limits.get("RPM", 60))
    except (TypeError, ValueError):
        rpm = 60
    if rpm <= 0:
        rpm = 60
    configured_interval = (60.0 / rpm) * PROBE_RATE_LIMIT_HEADROOM
    return max(PROBE_MIN_REQUEST_INTERVAL_SECONDS, configured_interval)


def _probe_availability(model_name: str) -> Optional[tuple[str, str]]:
    cb_allowed, cb_state, cb_cooldown = circuit_breaker.should_allow_request(model_name)
    if not cb_allowed:
        return (
            "circuit_breaker",
            f"Circuit breaker {cb_state or 'open'}; cooldown {(cb_cooldown or 0):.0f}s.",
        )

    is_limited, rate_reason, rate_remaining = check_model_rate_limit(model_name)
    if is_limited:
        return (
            "rate_limit",
            f"Rate limit ativo: {rate_reason or 'limite temporário'}; "
            f"retoma em {(rate_remaining or 0):.0f}s.",
        )
    return None


def _inconclusive_stage_from_error(error: BaseException) -> Optional[str]:
    if isinstance(error, ProbeInconclusive):
        return error.stage
    error_name = type(error).__name__.lower()
    text = str(error).lower()
    if (
        "ratelimit" in error_name
        or "rate limit" in text
        or "too many requests" in text
        or "status code: 429" in text
        or "status_code=429" in text
        or "http 429" in text
    ):
        return "rate_limit"
    if "circuit breaker" in text:
        return "circuit_breaker"
    return None


def _probe_router_config(provider: LLMProvider) -> dict[str, Any]:
    """Use the selected provider while preventing hidden retry bursts."""
    config = provider_to_router_config(provider)
    config["max_retries"] = 0
    config["retries"] = 0
    return config


class _ProviderScopedRouter(RouterLLM):
    """Keep one explicit provider config authoritative for this probe only."""

    def _get_active_configs(self) -> list[dict[str, Any]]:
        return [dict(config) for config in self.models_config]


class _ProbeRouterGuard:
    """Bound RouterLLM calls/tokens without owning any agent orchestration."""

    def __init__(
        self,
        router: RouterLLM,
        trace: ProbeTrace,
        *,
        max_calls: int = PROBE_MAX_LLM_CALLS,
        max_output_tokens: int = PROBE_MAX_OUTPUT_TOKENS,
        min_request_interval_seconds: float = 0.0,
        availability_check: Optional[Callable[[], Optional[tuple[str, str]]]] = None,
        sleeper: Callable[[float], Any] = asyncio.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.router = router
        self.trace = trace
        self.max_calls = max_calls
        self.max_output_tokens = max_output_tokens
        self.min_request_interval_seconds = max(0.0, min_request_interval_seconds)
        self.availability_check = availability_check
        self.sleeper = sleeper
        self.clock = clock
        self._last_call_started_at: Optional[float] = None

    def _begin_call(self) -> None:
        if self.trace.llm_calls >= self.max_calls:
            self.trace.limit_exceeded = True
            raise ProbeLimitExceeded(
                f"O probe atingiu o limite de {self.max_calls} chamadas LLM."
            )
        self.trace.llm_calls += 1

    def _raise_if_unavailable(self) -> None:
        if self.availability_check is None:
            return
        unavailable = self.availability_check()
        if unavailable is None:
            return
        stage, message = unavailable
        error = ProbeInconclusive(stage, message)
        self.trace.inconclusive_stage = stage
        self.trace.runtime_error = error
        raise error

    async def _before_call(self) -> None:
        if self.trace.llm_calls >= self.max_calls:
            self._begin_call()
        if self._last_call_started_at is None:
            self._raise_if_unavailable()
        else:
            if self.min_request_interval_seconds > 0:
                elapsed = self.clock() - self._last_call_started_at
                remaining = self.min_request_interval_seconds - elapsed
                if remaining > 0:
                    await self.sleeper(remaining)
            self._raise_if_unavailable()
        self._begin_call()
        self._last_call_started_at = self.clock()

    def _options(self, kwargs: dict[str, Any]) -> dict[str, Any]:
        options = dict(kwargs)
        configured = options.get("max_tokens")
        if not isinstance(configured, int) or configured <= 0:
            options["max_tokens"] = self.max_output_tokens
        else:
            options["max_tokens"] = min(configured, self.max_output_tokens)
        return options

    async def astream_raw(self, messages, **kwargs):
        await self._before_call()
        responded = False
        async for chunk in self.router.astream_raw(messages, **self._options(kwargs)):
            if not responded:
                self.trace.responded_calls += 1
                responded = True
            yield chunk

    async def ainvoke(self, messages, **kwargs):
        await self._before_call()
        response = await self.router.ainvoke(messages, **self._options(kwargs))
        self.trace.responded_calls += 1
        return response


_SECRET_PATTERNS = (
    re.compile(r"(?i)(authorization\s*[:=]\s*bearer\s+)[^\s,;}]+"),
    re.compile(r"(?i)((?:api[_ -]?key|x-api-key)\s*[:=]\s*)[^\s,;}]+"),
    re.compile(r"\bsk-[A-Za-z0-9_-]{8,}\b"),
    re.compile(r"\bAIza[A-Za-z0-9_-]{8,}\b"),
)


def sanitize_probe_error(error: BaseException | str | None) -> Optional[str]:
    """Return a bounded diagnostic while redacting common credential shapes."""
    if error is None:
        return None
    text = str(error).replace("\r", " ").replace("\n", " ").strip()
    if not text:
        text = type(error).__name__ if isinstance(error, BaseException) else "Erro desconhecido"
    for pattern in _SECRET_PATTERNS:
        if pattern.groups:
            text = pattern.sub(r"\1[redigido]", text)
        else:
            text = pattern.sub("[redigido]", text)
    for marker in ("headers=", "payload=", "messages=", "request="):
        index = text.lower().find(marker)
        if index >= 0:
            text = text[:index].rstrip(" ,;:") + f" {marker[:-1]}=[omitido]"
            break
    if len(text) > 320:
        text = text[:317].rstrip() + "..."
    return text


def _not_reached_checks() -> dict[str, str]:
    return {name: "not_reached" for name in CHECK_NAMES}


def evaluate_probe_trace(trace: ProbeTrace) -> tuple[dict[str, str], Optional[str], Optional[str]]:
    """Classify one deterministic trace without relying on provider text or secrets."""
    checks = _not_reached_checks()

    if trace.responded_calls > 0:
        checks["connectivity"] = "passed"
    elif trace.inconclusive_stage:
        checks["connectivity"] = "not_reached"
    else:
        checks["connectivity"] = "failed"
    if trace.limit_exceeded:
        return checks, "non_termination", "O probe excedeu o limite de chamadas LLM."
    if trace.inconclusive_stage and trace.responded_calls == 0:
        return checks, trace.inconclusive_stage, sanitize_probe_error(trace.runtime_error)
    if trace.runtime_error is not None and trace.responded_calls == 0:
        return checks, "connectivity", sanitize_probe_error(trace.runtime_error)
    if not trace.tool_calls:
        checks["first_tool_call"] = "failed"
        error = sanitize_probe_error(trace.runtime_error) or "A primeira tool call não foi emitida."
        return checks, "missing_first_tool_call", error

    first = trace.tool_calls[0]
    checks["first_tool_call"] = "passed" if first.name == PROBE_TOOL_A else "failed"
    if first.name != PROBE_TOOL_A:
        return checks, "incorrect_order", "A primeira tool call não foi a ferramenta A."

    checks["valid_arguments"] = "passed" if first.arguments_valid else "failed"
    if not first.arguments_valid:
        return checks, "invalid_arguments", "Os argumentos da ferramenta A são inválidos."

    first_result_calls = [call_index for name, call_index in trace.tool_results if name == PROBE_TOOL_A]
    if not first_result_calls:
        checks["continuation_after_tool_result"] = "failed"
        return checks, "continuation_failure", "A ferramenta A não concluiu no harness AGY."

    later_model_call = trace.llm_calls > first.llm_call_index
    if not later_model_call:
        if trace.inconclusive_stage:
            return checks, trace.inconclusive_stage, sanitize_probe_error(trace.runtime_error)
        checks["continuation_after_tool_result"] = "failed"
        return checks, "continuation_failure", "O modelo não continuou após o resultado da ferramenta A."
    checks["continuation_after_tool_result"] = "passed"

    if len(trace.tool_calls) < 2:
        if trace.inconclusive_stage and trace.responded_calls <= first.llm_call_index:
            return checks, trace.inconclusive_stage, sanitize_probe_error(trace.runtime_error)
        checks["second_tool_call"] = "failed"
        error = sanitize_probe_error(trace.runtime_error) or "A segunda tool call não foi emitida."
        return checks, "missing_second_tool_call", error

    second = trace.tool_calls[1]
    if second.name != PROBE_TOOL_B:
        checks["second_tool_call"] = "failed"
        return checks, "incorrect_order", "A segunda tool call não foi a ferramenta B."
    if second.llm_call_index <= first.llm_call_index:
        checks["second_tool_call"] = "failed"
        checks["continuation_after_tool_result"] = "failed"
        return checks, "continuation_failure", "A ferramenta B foi chamada antes de uma nova decisão do modelo."
    checks["second_tool_call"] = "passed"

    if not second.arguments_valid:
        checks["valid_arguments"] = "failed"
        return checks, "invalid_arguments", f"A ferramenta B não recebeu codigo={EXPECTED_CODE}."

    if len(trace.tool_calls) != 2:
        return checks, "incorrect_order", "Foram emitidas tool calls extras no fluxo sintético."

    second_result_calls = [call_index for name, call_index in trace.tool_results if name == PROBE_TOOL_B]
    if not second_result_calls:
        return checks, "continuation_failure", "A ferramenta B não concluiu no harness AGY."

    if trace.llm_calls <= second.llm_call_index:
        if trace.inconclusive_stage:
            return checks, trace.inconclusive_stage, sanitize_probe_error(trace.runtime_error)
        checks["continuation_after_tool_result"] = "failed"
        return checks, "continuation_failure", "O modelo não continuou após o resultado da ferramenta B."

    if trace.terminal_text is None and trace.inconclusive_stage:
        return checks, trace.inconclusive_stage, sanitize_probe_error(trace.runtime_error)
    checks["terminal_response"] = "passed" if trace.terminal_text == EXPECTED_TERMINAL else "failed"
    if trace.terminal_text != EXPECTED_TERMINAL:
        return checks, "incorrect_terminal_response", f"A resposta terminal não foi exatamente {EXPECTED_TERMINAL}."
    if trace.runtime_error is not None:
        checks["terminal_response"] = "failed"
        return checks, "continuation_failure", sanitize_probe_error(trace.runtime_error)
    return checks, None, None


def _usage_payload(usage: Any) -> Optional[dict[str, int]]:
    if usage is None:
        return None
    prompt = getattr(usage, "prompt_token_count", None)
    candidate = getattr(usage, "candidates_token_count", None)
    thoughts = getattr(usage, "thoughts_token_count", None)
    total = getattr(usage, "total_token_count", None)
    output = None
    if candidate is not None or thoughts is not None:
        output = int(candidate or 0) + int(thoughts or 0)
    payload = {
        key: int(value)
        for key, value in {
            "prompt_tokens": prompt,
            "output_tokens": output,
            "total_tokens": total,
        }.items()
        if value is not None
    }
    return payload or None


class AGYProviderProbeHarness:
    """Run one isolated synthetic turn through AGY + bridge + RouterLLM."""

    def __init__(
        self,
        *,
        router_factory: Callable[..., RouterLLM] = _ProviderScopedRouter,
        bridge_factory: Callable[..., Any] = RouterLLMBridge,
        agent_factory: Callable[..., Any] = Agent,
        timeout_seconds: float = PROBE_TOTAL_TIMEOUT_SECONDS,
        max_llm_calls: int = PROBE_MAX_LLM_CALLS,
        interval_resolver: Callable[[str], float] = probe_request_interval_seconds,
        sleeper: Callable[[float], Any] = asyncio.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.router_factory = router_factory
        self.bridge_factory = bridge_factory
        self.agent_factory = agent_factory
        self.timeout_seconds = timeout_seconds
        self.max_llm_calls = max_llm_calls
        self.interval_resolver = interval_resolver
        self.sleeper = sleeper
        self.clock = clock

    async def run_once(self, provider: LLMProvider, round_number: int) -> dict[str, Any]:
        started_at = time.perf_counter()
        trace = ProbeTrace()
        usage_payload = None

        unavailable = _probe_availability(provider.model)
        if unavailable is not None:
            stage, message = unavailable
            trace.inconclusive_stage = stage
            trace.runtime_error = ProbeInconclusive(stage, message)
            return self._result(trace, round_number, started_at, usage_payload)

        request_interval = self.interval_resolver(provider.model)
        router = self.router_factory(
            models_config=[_probe_router_config(provider)],
            forced_model=provider.model,
            no_fallback=True,
            thread_id=f"agy-probe-{provider.id}-{uuid.uuid4().hex[:10]}",
        )
        guarded_router = _ProbeRouterGuard(
            router,
            trace,
            max_calls=self.max_llm_calls,
            min_request_interval_seconds=request_interval,
            availability_check=lambda: _probe_availability(provider.model),
            sleeper=self.sleeper,
            clock=self.clock,
        )

        def agy_probe_codigo() -> dict[str, int]:
            """Retorna o código sintético que deve ser usado na próxima ferramenta."""
            trace.tool_results.append((PROBE_TOOL_A, trace.llm_calls))
            return {"codigo": EXPECTED_CODE}

        def agy_probe_confirmar(codigo: int) -> dict[str, str]:
            """Confirma o código recebido da ferramenta sintética anterior."""
            trace.tool_results.append((PROBE_TOOL_B, trace.llm_calls))
            if codigo != EXPECTED_CODE:
                return {"resultado": "CODIGO_INVALIDO"}
            return {"resultado": EXPECTED_TERMINAL}

        async def observe_tool_call(tool_call: agy_types.ToolCall):
            raw_name = getattr(tool_call, "name", "")
            name = getattr(raw_name, "value", raw_name)
            args = getattr(tool_call, "args", None)
            if not isinstance(args, dict):
                args = {}
            if name == PROBE_TOOL_A:
                valid = args == {}
            elif name == PROBE_TOOL_B:
                valid = args == {"codigo": EXPECTED_CODE}
            else:
                valid = False
            trace.tool_calls.append(
                ToolObservation(
                    name=str(name),
                    llm_call_index=max(trace.llm_calls, 1),
                    arguments_valid=valid,
                )
            )
            return agy_types.HookResult(allow=True)

        system_prompt = (
            "Execute exatamente este probe sintético de compatibilidade. "
            f"Primeiro chame {PROBE_TOOL_A} sem argumentos. "
            f"Use o codigo retornado por ela para chamar {PROBE_TOOL_B} com codigo={EXPECTED_CODE}. "
            f"Somente depois do resultado da segunda ferramenta, encerre respondendo exatamente {EXPECTED_TERMINAL}. "
            "Não escreva nenhum outro texto público e não chame ferramentas extras."
        )

        async def execute() -> None:
            nonlocal usage_payload
            with tempfile.TemporaryDirectory(prefix="agy-provider-probe-") as save_dir:
                bridge = self.bridge_factory(router=guarded_router, model="router-maestro")
                with bridge:
                    harness_base_url = getattr(bridge, "harness_base_url", None)
                    if not harness_base_url:
                        harness_base_url = bridge.base_url.removesuffix("/v1")
                    config = PersistentLocalOpenAIAgentConfig(
                        model=bridge.model,
                        base_url=harness_base_url,
                        system_instructions=system_prompt,
                        capabilities=CapabilitiesConfig(
                            enable_subagents=False,
                            enabled_tools=[],
                        ),
                        compaction_config=agy_types.CompactionConfig(token_threshold=4000),
                        tools=[agy_probe_codigo, agy_probe_confirmar],
                        hooks=[agy_hooks.pre_tool_call_decide(observe_tool_call)],
                        mcp_servers=[],
                        subagents=[],
                        workspaces=[],
                        skills_paths=[],
                        save_dir=save_dir,
                        session_continuation_mode=agy_types.SessionContinuationMode.CREATE_ONLY,
                    )
                    async with self.agent_factory(config) as agent:
                        response = await agent.chat("Execute o probe sintético agora.")
                        try:
                            trace.terminal_text = await response.text()
                        finally:
                            usage_payload = _usage_payload(
                                getattr(response, "usage_metadata", None)
                            )

        try:
            pacing_budget = request_interval * max(0, self.max_llm_calls - 1)
            await asyncio.wait_for(execute(), timeout=self.timeout_seconds + pacing_budget)
        except asyncio.TimeoutError as exc:
            trace.limit_exceeded = trace.responded_calls > 0
            trace.runtime_error = exc
        except BaseException as exc:  # noqa: BLE001 - provider/harness failures are probe results
            inconclusive_stage = _inconclusive_stage_from_error(exc)
            if inconclusive_stage:
                trace.inconclusive_stage = inconclusive_stage
            trace.runtime_error = exc

        return self._result(trace, round_number, started_at, usage_payload)

    @staticmethod
    def _result(
        trace: ProbeTrace,
        round_number: int,
        started_at: float,
        usage_payload: Optional[dict[str, int]],
    ) -> dict[str, Any]:
        checks, failure_stage, error = evaluate_probe_trace(trace)
        inconclusive = failure_stage in INCONCLUSIVE_STAGES
        return {
            "round": round_number,
            "ok": failure_stage is None and not inconclusive,
            "inconclusive": inconclusive,
            "checks": checks,
            "llm_calls": trace.llm_calls,
            "duration_ms": max(0, round((time.perf_counter() - started_at) * 1000)),
            "tokens": usage_payload,
            "failure_stage": failure_stage,
            "error": error,
        }


class AGYProviderProbeService:
    """Repeat the isolated probe and aggregate reliability without persistence."""

    def __init__(
        self,
        harness: Optional[AGYProviderProbeHarness] = None,
        *,
        interval_resolver: Callable[[str], float] = probe_request_interval_seconds,
        sleeper: Callable[[float], Any] = asyncio.sleep,
    ) -> None:
        self.harness = harness or AGYProviderProbeHarness()
        self.interval_resolver = interval_resolver
        self.sleeper = sleeper

    async def run(self, provider: LLMProvider, rounds: int) -> dict[str, Any]:
        if rounds not in PROBE_ROUNDS:
            raise ValueError("rounds deve ser 1 ou 5")

        started_at = time.perf_counter()
        results = []
        request_interval = self.interval_resolver(provider.model)
        for round_number in range(1, rounds + 1):
            if round_number > 1:
                await self.sleeper(request_interval)
            results.append(await self.harness.run_once(provider, round_number))

        successes = sum(1 for result in results if result["ok"])
        inconclusive_rounds = sum(1 for result in results if result.get("inconclusive"))
        failures = rounds - successes - inconclusive_rounds
        if successes == rounds:
            classification = "compatible"
        elif successes > 0 and failures > 0:
            classification = "unstable"
        elif inconclusive_rounds > 0:
            classification = "inconclusive"
        elif failures == rounds:
            classification = "incompatible"
        else:
            classification = "unstable"

        aggregate_checks = {}
        for check_name in CHECK_NAMES:
            passed = sum(
                1 for result in results
                if result["checks"].get(check_name) == "passed"
            )
            attempted = sum(
                1 for result in results
                if result["checks"].get(check_name) != "not_reached"
            )
            aggregate_checks[check_name] = {
                "passed": passed,
                "attempted": attempted,
                "total": rounds,
            }

        token_totals: dict[str, int] = {}
        for result in results:
            for key, value in (result.get("tokens") or {}).items():
                token_totals[key] = token_totals.get(key, 0) + int(value)

        return {
            "provider": {
                "id": provider.id,
                "name": provider.name,
                "model": provider.model,
            },
            "classification": classification,
            "successes": successes,
            "failures": failures,
            "inconclusive_rounds": inconclusive_rounds,
            "total_rounds": rounds,
            "score": f"{successes}/{rounds}",
            "request_interval_ms": round(request_interval * 1000),
            "checks": aggregate_checks,
            "llm_calls": sum(result["llm_calls"] for result in results),
            "duration_ms": max(0, round((time.perf_counter() - started_at) * 1000)),
            "tokens": token_totals or None,
            "rounds": results,
        }


def get_agy_provider_probe_service() -> AGYProviderProbeService:
    return AGYProviderProbeService()
