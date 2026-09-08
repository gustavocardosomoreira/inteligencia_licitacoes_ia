import os
import asyncio
import contextlib
import copy
import functools
import inspect
import json
import logging
import re
import tempfile
from importlib.metadata import PackageNotFoundError, version as package_version
from pathlib import Path
from datetime import datetime, timezone
from typing import List, Dict, Any, Optional, AsyncGenerator, Literal, Awaitable, Callable
from sqlalchemy.orm import Session

from google.antigravity import Agent, LocalOpenAIAgentConfig, CapabilitiesConfig
from google.antigravity import types as agy_types

from app.db.workspace_models import Workspace, WorkspaceCandidate, WorkspaceConversation
from app.domain.agent_contract import AgentEvent, AgentEventType, AgentInputContext, AgentProtocol
from app.domain.hitl import HitlCheckpointInterrupt, HitlState
from app.domain.tools import create_domain_tools
from app.llm.router import RouterLLM
from app.llm.router_bridge import RouterLLMBridge
from app.core.config import settings
from app.services.workspace_trajectory import (
    normalize_sdk_trajectory_id,
    normalize_trajectory_kind,
)
from app.services.turn_control import TurnControl, turn_execution_registry

from google.antigravity.hooks import hooks as agy_hooks

logger = logging.getLogger(__name__)

SYSTEM_ERROR_LIVENESS_TIMEOUT_SECONDS = 50.0
SYSTEM_ERROR_CANCEL_GRACE_SECONDS = 5.0
SYSTEM_ERROR_RECOVERY_LIMIT = 3
EXPLICIT_TURN_CONTINUATION_LIMIT = 6
EMPTY_HITL_RECOVERY_PROMPT = (
    "Continue the interrupted turn after the invalid ask_question call. "
    "The user's previous HITL answer was already accepted. If the requested next step is "
    "to replay that same HITL interaction, call ask_question again with the complete non-empty "
    "question and options exactly as before so the runtime can reuse the accepted answer. "
    "Do not ask the user to repeat an accepted decision in text. Then continue the original request."
)

DEEP_ANALYSIS_PLACEHOLDER_TEXT = (
    "A análise profunda está temporariamente indisponível enquanto o fluxo de "
    "documentos e subagentes é concluído. O chat normal continua disponível."
)

_DEEP_ANALYSIS_REQUEST_RE = re.compile(
    r"\s*(?:por\s+favor[,;:]?\s+)?(?:fa[çc]a|execute|realize|inicie)"
    r"\s+(?:uma\s+)?an[áa]lise\s+profunda\b",
    flags=re.IGNORECASE,
)

_EXPLICIT_TOOL_COUNT_WORDS = {
    "1": 1,
    "uma": 1,
    "um": 1,
    "2": 2,
    "duas": 2,
    "dois": 2,
}
_TOOL_CARDINALITY_DENIAL_PREFIX = "Tool cardinality guard:"

try:
    _AGY_SDK_VERSION = package_version("google-antigravity")
except PackageNotFoundError:
    _AGY_SDK_VERSION = ""

_AGY_BRIDGE_REASONING_FALLBACK_VERSIONS = frozenset({"0.1.8"})


def _requires_bridge_reasoning_fallback() -> bool:
    """Use the private fallback only for harness versions known to drop reasoning."""
    return _AGY_SDK_VERSION in _AGY_BRIDGE_REASONING_FALLBACK_VERSIONS


def _is_explicit_deep_analysis_request(message: Optional[str]) -> bool:
    return bool(_DEEP_ANALYSIS_REQUEST_RE.match(message or ""))


def _explicit_tool_call_limits(
    message: Optional[str], tool_names: set[str]
) -> dict[str, int]:
    """Extract narrow, explicit per-turn call counts for named local tools."""
    text = message or ""
    limits: dict[str, int] = {}
    count = r"(?P<count>1|2|uma|um|duas|dois)"
    unit = r"(?:vez|vezes|chamada|chamadas)"
    for tool_name in tool_names:
        escaped_name = re.escape(tool_name)
        patterns = (
            rf"\b{escaped_name}\b[^.;\n]{{0,48}}?\bexatamente\s+{count}\s+{unit}\b",
            rf"\bexatamente\s+{count}\s+{unit}\b[^.;\n]{{0,48}}?\b{escaped_name}\b",
        )
        for pattern in patterns:
            match = re.search(pattern, text, flags=re.IGNORECASE)
            if match:
                limits[tool_name] = _EXPLICIT_TOOL_COUNT_WORDS[
                    match.group("count").lower()
                ]
                break
    return limits


def _explicit_hitl_questions(message: Optional[str]) -> tuple[str, ...]:
    """Extract distinct quoted HITL questions explicitly requested by the user."""
    text = message or ""
    patterns = (
        r'\bHITL\b[^.;\n]{0,80}?\b(?:para\s+)?pergunt(?:ar|e)\b'
        r'(?:\s+exatamente)?\s*["“]([^"”]{1,200})["”]',
        r'\bpergunt(?:ar|e)\b[^.;\n]{0,40}?\b(?:via|por)\s+HITL\b'
        r'\s*["“]([^"”]{1,200})["”]',
    )
    questions: list[str] = []
    for pattern in patterns:
        for match in re.finditer(pattern, text, flags=re.IGNORECASE):
            question = match.group(1).strip()
            if question and question not in questions:
                questions.append(question)
    return tuple(questions)


def _explicit_hitl_call_limits(
    message: Optional[str], questions: tuple[str, ...]
) -> dict[str, int]:
    """Extract explicit replay cardinality for quoted HITL questions."""
    limits = {question: 1 for question in questions}
    text = message or ""
    identical_replay = re.search(
        r"\bsegunda\s+chamada\s+(?:a|à|de)\s+`?ask_question`?"
        r"[^.;\n]{0,120}\bmesma\s+pergunta\b",
        text,
        flags=re.IGNORECASE,
    )
    if identical_replay and len(questions) == 1:
        limits[questions[0]] = 2
    return limits


def _is_retryable_system_error_step(step: Any) -> bool:
    status = getattr(step, "status", None)
    status_value = getattr(status, "value", status)
    source = getattr(step, "source", None)
    source_value = getattr(source, "value", source)
    http_code = getattr(step, "http_code", 0)
    return status_value == "ERROR" and source_value == "SYSTEM" and http_code == 0


def _is_retryable_hitl_validation_message(message: str) -> bool:
    normalized = message.lower()
    if all(
        marker in normalized
        for marker in ("inputvalidationerror", "toolaction", "required in tool call")
    ):
        return True
    if "invalid tool call" not in normalized:
        return False
    if (
        "invalid_args" in normalized
        and "at least one question is required" in normalized
    ):
        return True
    return (
        "invalid_signature" in normalized
        and "cannot unmarshal string" in normalized
        and "askquestionargs.questions." in normalized
        and ".is_multi_select" in normalized
        and "type bool" in normalized
    )


def _is_retryable_hitl_validation_tool_error(exc: BaseException) -> bool:
    if not isinstance(exc, agy_types.AntigravityExecutionError):
        return False
    return _is_retryable_hitl_validation_message(str(exc))


def _is_retryable_hitl_validation_system_error_step(step: Any) -> bool:
    if not _is_retryable_system_error_step(step):
        return False
    message = " ".join(
        str(getattr(step, field, ""))
        for field in ("error", "message", "content")
    )
    return _is_retryable_hitl_validation_message(message)


def _is_retryable_empty_model_output_system_error_step(step: Any) -> bool:
    if not _is_retryable_system_error_step(step):
        return False
    message = " ".join(
        str(getattr(step, field, ""))
        for field in ("error", "message", "content")
    ).lower()
    return (
        "model output must contain either output text or tool calls" in message
        and "these cannot both be empty" in message
    )


def _empty_hitl_recovery_prompt(turn_control: TurnControl) -> str:
    accepted = turn_control.latest_answered_interaction()
    if accepted is None:
        return EMPTY_HITL_RECOVERY_PROMPT

    replay_arguments = {
        "questions": [
            {
                "question": accepted["question"],
                "options": accepted["options"],
                "is_multi_select": accepted["is_multi_select"],
            }
        ]
    }
    selected_labels = [
        accepted["options"][index]
        for index in accepted["selected_option_indexes"]
        if 0 <= index < len(accepted["options"])
    ]
    accepted_answer = {
        "selected_options": selected_labels,
        "freeform_response": accepted["freeform_response"],
    }
    return (
        f"{EMPTY_HITL_RECOVERY_PROMPT}\n"
        "The runtime has the exact accepted interaction. Replay ask_question with exactly these "
        f"arguments: {json.dumps(replay_arguments, ensure_ascii=False)}. "
        "Do not emit an empty questions array or change the question/options. "
        "For continuation context, the already accepted answer was "
        f"{json.dumps(accepted_answer, ensure_ascii=False)}."
    )


def _strip_internal_hitl_answer_prefix(
    text: str,
    turn_control: TurnControl | None,
) -> str:
    """Remove AGY's internal accepted-answer prefix from public model text.

    After an ``ask_question`` replay, the harness can prepend the accepted
    interaction result (for example ``R1: Rapidez —``) to the actual model
    response.  That prefix is protocol output, not assistant content.
    """
    if not text or turn_control is None:
        return text

    accepted = turn_control.latest_answered_interaction()
    if accepted is None:
        return text

    selected_labels = [
        accepted["options"][index]
        for index in accepted["selected_option_indexes"]
        if 0 <= index < len(accepted["options"])
    ]
    answers = []
    if selected_labels:
        answers.append(", ".join(selected_labels))
    freeform = str(accepted.get("freeform_response") or "").strip()
    if freeform:
        answers.append(freeform)

    for answer in answers:
        match = re.match(
            rf"^\s*[AR]\d+:\s*{re.escape(answer)}(?:\s*[—–-]\s*|\s*$)",
            text,
            flags=re.IGNORECASE,
        )
        if match:
            return text[match.end():].lstrip()
    return text


def _proves_system_error_recovery(step: Any) -> bool:
    """Return whether a post-error step proves the harness recovered.

    The harness can start a fresh model attempt after an HTTP-0 system error.
    Thinking/active bookkeeping from that attempt is only liveness, not proof
    that the failed model output was replaced successfully.  Keep the watchdog
    armed until the model produces a valid tool call or a terminal answer.
    """
    source = getattr(step, "source", None)
    source_value = getattr(source, "value", source)
    if source_value != "MODEL":
        return False

    step_type = getattr(step, "type", None)
    step_type_value = getattr(step_type, "value", step_type)
    status = getattr(step, "status", None)
    status_value = getattr(status, "value", status)

    if step_type_value == "TOOL_CALL" and status_value != "ERROR":
        return True
    if step_type_value == "TEXT_RESPONSE" and status_value == "DONE":
        return bool(getattr(step, "content", "") or getattr(step, "content_delta", ""))
    return step_type_value == "FINISH" and status_value == "DONE"


def _detach_stale_step_read(task: asyncio.Task, step_stream: Any) -> None:
    """Cancel a timed-out SDK read without blocking the recovery path on it."""

    def cleanup(done_task: asyncio.Task) -> None:
        with contextlib.suppress(asyncio.CancelledError, Exception):
            done_task.result()

        aclose = getattr(step_stream, "aclose", None)
        if not callable(aclose):
            return

        close_task = asyncio.create_task(aclose())

        def consume_close_result(done_close_task: asyncio.Task) -> None:
            with contextlib.suppress(asyncio.CancelledError, Exception):
                done_close_task.result()

        close_task.add_done_callback(consume_close_result)

    task.add_done_callback(cleanup)
    task.cancel()


class _LocalToolCompletionStrategy:
    """Observe terminal local tool results without widening the public agent contract."""

    def __init__(
        self,
        strategy: Any,
        callback: Callable[[str, str, str], Awaitable[None]],
    ) -> None:
        self._strategy = strategy
        self._callback = callback

    async def __aenter__(self):
        await self._strategy.__aenter__()
        connection = self._strategy.connect()
        processor = getattr(connection, "_processor", None)
        send_tool_results = getattr(processor, "_send_tool_results", None)
        if processor is None or send_tool_results is None:
            return self

        async def send_tool_results_with_completion(results):
            await send_tool_results(results)
            for result in results:
                tool_name = getattr(
                    getattr(result, "name", None),
                    "value",
                    getattr(result, "name", None),
                )
                call_id = getattr(result, "id", None)
                if not isinstance(tool_name, str) or not tool_name:
                    continue
                if not isinstance(call_id, str) or not call_id:
                    continue
                status = (
                    "error"
                    if getattr(result, "error", None) is not None
                    or getattr(result, "exception", None) is not None
                    else "completed"
                )
                try:
                    await self._callback(tool_name, call_id, status)
                except Exception:
                    logger.exception("Failed to capture local tool completion")

        processor._send_tool_results = send_tool_results_with_completion
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        return await self._strategy.__aexit__(exc_type, exc_val, exc_tb)

    def connect(self):
        return self._strategy.connect()


class PersistentLocalOpenAIAgentConfig(LocalOpenAIAgentConfig):
    """AGY config that preserves the requested continuation mode.

    google-antigravity 0.1.8 accepts ``session_continuation_mode`` on the
    config, but its LocalOpenAIAgentConfig.create_strategy() omits it when
    constructing LocalOpenAIConnectionStrategy.  That silently turns RESUME
    into the strategy default and loses context after a process restart.
    """

    local_tool_completion_callback: Optional[
        Callable[[str, str, str], Awaitable[None]]
    ] = None

    def create_strategy(self, *, tool_runner, hook_runner):
        model_name = ""
        resolved_base_url = self.base_url
        if isinstance(self.model, agy_types.ModelTarget):
            model_name = self.model.name or ""
            if not resolved_base_url and self.model.endpoint:
                resolved_base_url = self.model.endpoint.base_url
        elif isinstance(self.model, str):
            model_name = self.model

        # AGY 0.1.8 shipped the OpenAI strategy through the LiteRT module in
        # some distributions; newer local harness packages expose the same
        # class in ``local_openai_connection``.  Keep the pinned contract
        # working while making this seam explicit for local smoke runners.
        try:
            from google.antigravity.connections.local import local_openai_connection

            strategy_class = local_openai_connection.LocalOpenAIConnectionStrategy
        except (ImportError, AttributeError):
            from google.antigravity.connections.local import litert_connection

            strategy_class = litert_connection.LocalOpenAIConnectionStrategy

        strategy = strategy_class(
            base_url=resolved_base_url or "",
            model_name=model_name,
            tool_runner=tool_runner,
            hook_runner=hook_runner,
            system_instructions=self._get_system_instructions(),
            capabilities_config=self.capabilities,
            conversation_id=self.conversation_id,
            session_continuation_mode=self.session_continuation_mode,
            save_dir=self._get_or_create_save_dir(),
            workspaces=self.workspaces,
            app_data_dir=self.app_data_dir,
            skills_paths=self.skills_paths,
            mcp_servers=self.mcp_servers,
            subagents=self.subagents,
            env=self.env,
        )
        if self.local_tool_completion_callback is None:
            return strategy
        return _LocalToolCompletionStrategy(
            strategy,
            self.local_tool_completion_callback,
        )


class InvalidSavedAgentConversationError(ValueError):
    """A persisted AGY conversation identifier cannot be resumed safely."""


def validate_saved_agent_conversation_id(conversation_id: Optional[str]) -> None:
    """Reject IDs that AGY would not accept as a resumable session."""
    if conversation_id is not None and (
        not isinstance(conversation_id, str)
        or len(conversation_id) < 32
        or re.fullmatch(r"[a-zA-Z0-9-]+", conversation_id) is None
    ):
        raise InvalidSavedAgentConversationError(
            "A conversa salva do agente é inválida e não pode ser retomada."
        )


class AgentStorageConfigurationError(ValueError):
    """Production cannot safely resume AGY without shared persistent storage."""


def _configured_sdk_storage_root() -> Path:
    """Resolve the application-owned AGY storage root.

    A PostgreSQL deployment must opt into a mounted volume explicitly.  The
    local fallback is intentionally available only for SQLite/development,
    where the process-local directory is an appropriate test default.
    """
    configured_root = settings.AGY_STORAGE_DIR
    if configured_root:
        root = Path(configured_root).expanduser()
        if not root.is_absolute():
            raise AgentStorageConfigurationError(
                "AGY_STORAGE_DIR deve ser um caminho absoluto para garantir a retomada durável."
            )
        return root.resolve()

    database_url = (settings.DATABASE_URL or "").lower()
    if database_url.startswith(("postgresql://", "postgres://", "postgresql+")):
        raise AgentStorageConfigurationError(
            "AGY_STORAGE_DIR deve apontar para um volume persistente compartilhado em produção."
        )
    return (Path(__file__).resolve().parents[2] / "storage" / "agy").resolve()


def default_sdk_storage_path(workspace_id: str) -> str:
    """Returns the stable AGY trajectory directory for one workspace."""
    return str((_configured_sdk_storage_root() / workspace_id).resolve())


def validate_agy_storage_configuration() -> str:
    """Validate and provision the AGY root before accepting application traffic.

    The write probe is deliberately performed once during startup.  It catches
    missing Railway volume mounts, file paths, and permission failures before a
    user starts a conversation that could not be resumed after a restart.
    """
    root = _configured_sdk_storage_root()
    try:
        root.mkdir(parents=True, exist_ok=True)
        if not root.is_dir():
            raise NotADirectoryError(str(root))
        with tempfile.NamedTemporaryFile(
            prefix=".agy-storage-check-", dir=root, delete=True
        ):
            pass
    except (OSError, ValueError) as exc:
        raise AgentStorageConfigurationError(
            "O armazenamento AGY não está disponível para gravação; "
            "configure um volume persistente e gravável em AGY_STORAGE_DIR."
        ) from exc
    return str(root)


def default_agent_skills_path() -> str:
    """Return the repository-owned micro-skill directory for AGY agents."""
    return str((Path(__file__).resolve().parents[1] / "skills").resolve())


class _DeepAnalysisInference:
    """Agent-owned tool visibility for the pinned AGY shared tool registry.

    AGY 0.1.8 registers child custom tools on the parent too. Limit the parent's
    inference menu without changing the child menu, model output, or SDK loop.
    Only the parent has invoke_subagent: nested children are disabled in config.
    """

    def __init__(self, router: Any, document_tool_names: set[str]):
        self.router = router
        self.document_tool_names = document_tool_names
        self._initial_delegation_forced = False

    def _options(self, options: Dict[str, Any]) -> Dict[str, Any]:
        tools = options.get("tools") or []
        if not any(tool.get("function", {}).get("name") == "invoke_subagent" for tool in tools):
            return options
        filtered = {**options, "tools": [
            tool for tool in tools
            if tool.get("function", {}).get("name") not in self.document_tool_names
        ]}
        if not self._initial_delegation_forced:
            self._initial_delegation_forced = True
            filtered["tool_choice"] = {
                "type": "function",
                "function": {"name": "invoke_subagent"},
            }
        return filtered

    async def ainvoke(self, messages, **options):
        return await self.router.ainvoke(messages, **self._options(options))

    async def astream_raw(self, messages, **options):
        async for chunk in self.router.astream_raw(messages, **self._options(options)):
            yield chunk


class WorkspaceAgentRuntime:
    """AGY-backed runtime for one workspace turn.

    AGY owns the conversation and tool loop.  ``RouterLLMBridge`` is only the
    process-private OpenAI transport used by AGY to reach ``RouterLLM``.
    """

    def __init__(self, llm: RouterLLM, *, bridge_factory=RouterLLMBridge,
                 agent_factory=Agent):
        self.llm = llm
        self._bridge_factory = bridge_factory
        self._agent_factory = agent_factory

    @staticmethod
    def _deep_analysis_subagent(
        domain_tools: Optional[list[Any]] = None,
    ) -> agy_types.SubagentConfig:
        """Describe the one supported child trajectory to the AGY harness.

        AGY owns the child loop after ``start_subagent`` is called.  The child
        has no subagent capability of its own, which keeps unsupported nested
        trajectories out of the public contract.
        """
        deep_tool_names = {
            "obter_detalhes_candidato",
            "ler_documento",
            "extrair_tabela_de_precos",
            "comparar_candidato",
            "salvar_analise",
            "buscar_evidencias_preco",
        }
        child_tools = [
            tool
            for tool in (domain_tools or [])
            if getattr(tool, "__name__", None) in deep_tool_names
        ]
        return agy_types.SubagentConfig(
            name="deep-document-analysis",
            description="Analisa profundamente os documentos do candidato solicitado.",
            system_instructions=(
                "Execute a análise profunda solicitada pelo Maestro. "
                "Use obter_detalhes_candidato e ler_documento para consultar "
                "cada arquivo necessário, extraia apenas evidências verificáveis "
                "com extrair_tabela_de_precos, informando o price_basis explícito "
                "da fonte e a referential_revision confirmada; depois use "
                "comparar_candidato com a mesma revisão para registrar a "
                "avaliação revisionada. Para a mesma combinação de candidato e "
                "arquivo, chame extrair_tabela_de_precos no máximo uma vez por "
                "turno; se o resultado vier vazio, não verificado ou com erro, "
                "registre a limitação e prossiga sem repetir a extração. Retorne "
                "achados estruturados e limitações; "
                "não inicie subagentes adicionais."
            ),
            capabilities=agy_types.SubagentCapabilities(enabled_tools=[]),
            tools=child_tools,
        )

    @staticmethod
    def _event_for(chunk: Any) -> AgentEvent:
        if isinstance(chunk, agy_types.Thought):
            return AgentEvent(AgentEventType.THOUGHT, {"text": chunk.text})
        if isinstance(chunk, agy_types.Text):
            return AgentEvent(AgentEventType.MESSAGE, {"text": chunk.text})
        if isinstance(chunk, agy_types.ToolCall):
            # Arguments are intentionally omitted: they can contain secrets or
            # provider-specific payloads and are not part of our public contract.
            return AgentEvent(AgentEventType.TOOL_CALL, {
                "tool_name": str(chunk.name), "call_id": chunk.id,
            })
        if isinstance(chunk, agy_types.ToolResult):
            payload = {"tool_name": str(chunk.name), "call_id": chunk.id}
            if chunk.error:
                payload["status"] = "error"
            else:
                payload["status"] = "completed"
            return AgentEvent(AgentEventType.TOOL_RESULT, payload)
        # Unknown SDK chunks may carry provider-private payloads in their
        # repr. Never expose that data through the public activity contract.
        return AgentEvent(
            AgentEventType.MESSAGE,
            {"text": "[Evento AGY não reconhecido; conteúdo omitido.]"},
        )

    @classmethod
    def _events_for_step(cls, step: Any) -> list[AgentEvent]:
        """Map a low-level AGY step while retaining only its public id.

        ``receive_chunks`` intentionally omits trajectory attribution.  The
        low-level stream is used when available, but private step fields are
        reduced to the existing AgentEvent contract before leaving the
        runtime.
        """
        trajectory_id = normalize_sdk_trajectory_id(getattr(step, "trajectory_id", None))
        trajectory_kind = normalize_trajectory_kind(
            getattr(step, "trajectory_kind", None)
            or getattr(step, "trajectory_role", None)
            or getattr(step, "trajectory_type", None)
        )
        parent_trajectory_id = normalize_sdk_trajectory_id(
            getattr(step, "parent_trajectory_id", None)
            or getattr(step, "parent_sdk_trajectory_id", None)
            or getattr(step, "parent_id", None)
        )
        step_index = getattr(step, "step_index", None)
        step_id = (
            f"agy:{trajectory_id}:{step_index}"
            if trajectory_id is not None and isinstance(step_index, int)
            else None
        )
        step_type = getattr(step, "type", None)
        step_type_value = getattr(step_type, "value", step_type)
        step_status = getattr(step, "status", None)
        step_status_value = getattr(step_status, "value", step_status)
        source = getattr(step, "source", None)
        source_value = getattr(source, "value", source)
        target = getattr(step, "target", None)
        target_value = getattr(target, "value", target)
        public_model_output = (
            source_value in {None, "", "UNKNOWN", "MODEL"}
            and target_value in {None, "", "UNKNOWN", "TARGET_USER"}
        )
        events: list[AgentEvent] = []

        def add(event: AgentEvent) -> None:
            if trajectory_id is not None:
                event.payload["trajectory_id"] = trajectory_id
            if trajectory_kind is not None:
                event.payload["trajectory_kind"] = trajectory_kind
            if parent_trajectory_id is not None:
                event.payload["parent_trajectory_id"] = parent_trajectory_id
            if step_id is not None:
                event.payload["step_id"] = step_id
            events.append(event)

        if step_type_value == "THINKING":
            if not public_model_output:
                return events
            text = getattr(step, "thinking_delta", "") or getattr(step, "thinking", "")
            add(AgentEvent(AgentEventType.THOUGHT, {"text": text}))
        elif step_type_value == "TEXT_RESPONSE":
            if not public_model_output:
                return events
            delta = getattr(step, "content_delta", "")
            content = getattr(step, "content", "")
            # Wave 2 regression fix: explicitly send delta flag so frontend knows if it's a snapshot
            if delta:
                add(AgentEvent(AgentEventType.MESSAGE, {"text": delta, "delta": True}))
            elif content:
                add(AgentEvent(AgentEventType.MESSAGE, {"text": content, "delta": False}))
        elif step_type_value == "TOOL_CALL":
            tool_calls = getattr(step, "tool_calls", None) or []
            for tool_call in tool_calls:
                if step_status_value in {"DONE", "ERROR", "CANCELED"}:
                    event = AgentEvent(
                        AgentEventType.TOOL_RESULT,
                        {
                            "tool_name": str(tool_call.name),
                            "call_id": tool_call.id,
                            "status": (
                                "completed" if step_status_value == "DONE" else "error"
                            ),
                        },
                    )
                else:
                    event = cls._event_for(tool_call)
                add(event)
        elif step_type_value == "FINISH":
            add(AgentEvent(AgentEventType.PIPELINE_STEP, {"step": "agent_run", "status": "completed"}))
        elif step_type_value == "SYSTEM_MESSAGE":
            add(AgentEvent(AgentEventType.PIPELINE_STEP, {"step": "agent_run", "status": "progress"}))
        elif step_type_value == "COMPACTION":
            add(AgentEvent(AgentEventType.PIPELINE_STEP, {"step": "context", "status": "progress"}))
        elif step_status_value == "WAITING_FOR_USER":
            # The application hook already emitted the actionable checkpoint
            # with its opaque handle, question, and options. receive_steps()
            # can replay the SDK's historical waiting marker after the answer;
            # projecting that handle-less marker would reopen a stale modal.
            return events
        elif step_status_value in {"ERROR", "CANCELED"}:
            add(AgentEvent(AgentEventType.ERROR, {"mensagem": getattr(step, "error", "") or "A execução encontrou um erro."}))
        else:
            text = getattr(step, "content_delta", "") or getattr(step, "content", "")
            if text and public_model_output:
                add(AgentEvent(AgentEventType.MESSAGE, {"text": text}))
        return events

    async def stream_run(self, context: AgentInputContext, db: Optional[Session] = None,
                         conversation_id: Optional[str] = None,
                         conversation_record_id: Optional[str] = None,
                         turn_control: Optional[TurnControl] = None) -> AsyncGenerator[AgentEvent, None]:
        tools = context.tools
        if not tools and db is not None:
            tools = create_domain_tools(
                db=db,
                workspace_id=context.workspace_id,
                router_llm=self.llm,
                referential_revision=(
                    context.metadata.get("active_referential_revision")
                    or context.metadata.get("referential_revision")
                ),
            )
        # Reuse completed extraction results within this turn. Rejecting a
        # duplicate in AGY's decision hook emits a technical denial as assistant
        # text and leaves the model without the result it is trying to recover.
        def reuse_price_extraction(tool):
            results = {}
            signature = inspect.signature(tool)

            @functools.wraps(tool)
            def cached(*args, **kwargs):
                bound = signature.bind(*args, **kwargs)
                bound.apply_defaults()
                key = json.dumps(bound.arguments, sort_keys=True, ensure_ascii=False)
                if key not in results:
                    results[key] = copy.deepcopy(tool(*args, **kwargs))
                return copy.deepcopy(results[key])

            return cached

        tools = [
            reuse_price_extraction(tool)
            if getattr(tool, "__name__", None) == "extrair_tabela_de_precos" else tool
            for tool in tools
        ]
        local_tool_names = {
            name
            for tool in tools
            if (name := getattr(tool, "__name__", None))
        }
        explicit_tool_call_limits = _explicit_tool_call_limits(
            context.user_message, local_tool_names
        )
        explicit_hitl_questions = _explicit_hitl_questions(context.user_message)
        explicit_hitl_call_limits = _explicit_hitl_call_limits(
            context.user_message, explicit_hitl_questions
        )
        allowed_local_tool_calls: dict[str, int] = {}
        realized_local_tool_call_ids: dict[str, set[str]] = {}
        pending_local_tool_results: dict[str, AgentEvent] = {}
        local_tool_start_payloads: dict[str, dict[str, Any]] = {}
        emitted_local_tool_results: set[str] = set()
        db_ws = None
        db_conversation = None
        storage_path = None
        if db is not None:
            db_ws = db.query(Workspace).filter_by(id=context.workspace_id).first()
            if db_ws is not None:
                if conversation_record_id:
                    db_conversation = db.query(WorkspaceConversation).filter_by(
                        id=conversation_record_id, workspace_id=context.workspace_id
                    ).first()
                    if db_conversation is None:
                        raise ValueError("Conversa não encontrada.")
                    if conversation_id is None and context.session_id is None:
                        conversation_id = db_conversation.sdk_conversation_id
                    storage_path = db_conversation.sdk_storage_path
                    if not storage_path:
                        storage_path = str(
                            Path(default_sdk_storage_path(context.workspace_id))
                            / db_conversation.id
                        )
                        db_conversation.sdk_storage_path = storage_path
                        db.commit()
                else:
                    if conversation_id is None and context.session_id is None:
                        conversation_id = db_ws.sdk_conversation_id
                    storage_path = db_ws.sdk_storage_path or default_sdk_storage_path(
                        context.workspace_id
                    )
                    if db_ws.sdk_storage_path != storage_path:
                        db_ws.sdk_storage_path = storage_path
                        db.commit()
        saved_id = conversation_id if conversation_id is not None else context.session_id
        validate_saved_agent_conversation_id(saved_id)
        if turn_control is None:
            turn_control = turn_execution_registry.get(context.metadata.get("turn_id"))
        response = None
        response_consumer = None
        main_trajectory_id: Optional[str] = None
        pending_subagent_launch = False
        child_trajectory_parents: dict[str, str] = {}
        subagent_launch_requested = False
        deep_analysis_enabled = context.metadata.get("deep_analysis_enabled", True) is not False
        # Direct deep-analysis commands give the parent only candidate selection
        # tools; document work belongs to the child. Other turns keep all tools.
        explicit_deep_analysis = (
            deep_analysis_enabled
            and _is_explicit_deep_analysis_request(context.user_message)
        )
        inference = self.llm
        if explicit_deep_analysis:
            inference = _DeepAnalysisInference(self.llm, {
                tool.__name__ for tool in tools
                if getattr(tool, "__name__", None) not in {
                    "listar_candidatos", "obter_detalhes_candidato",
                }
            })
        bridge = self._bridge_factory(router=inference, model="router-maestro")
        emitted_bridge_reasoning_calls: set[int] = set()
        live_bridge_reasoning_calls: set[str] = set()
        live_bridge_events: asyncio.Queue[AgentEvent] = asyncio.Queue()
        bridge_publish_tasks: set[asyncio.Task] = set()
        native_reasoning_seen = False
        accept_live_bridge_reasoning = True
        reasoning_listener_active = False

        def stop_live_bridge_reasoning() -> None:
            """Close the bridge callback gate before a turn becomes terminal."""
            nonlocal accept_live_bridge_reasoning, reasoning_listener_active
            accept_live_bridge_reasoning = False
            if not reasoning_listener_active:
                return
            clear_reasoning_listener = getattr(bridge, "clear_reasoning_listener", None)
            if callable(clear_reasoning_listener):
                clear_reasoning_listener()
            reasoning_listener_active = False

        def handle_live_bridge_reasoning(call_key: str, text: str) -> None:
            """Adapt OpenRouter reasoning deltas back into AGY's Thought primitive.

            The pinned AGY 0.1.x OpenAI harness drops provider reasoning
            extensions before producing ``thinking_delta``.  Keep this as a
            private compatibility fallback: native AGY thinking wins whenever
            it exists, and once a subagent launch is accepted we wait for an
            attributable AGY step boundary rather than guessing a child
            trajectory for a provider request.
            """
            if (
                not accept_live_bridge_reasoning
                or native_reasoning_seen
                or subagent_launch_requested
                or (turn_control is not None and turn_control.cancel_requested)
                or not isinstance(text, str)
                or not text
            ):
                return
            if isinstance(call_key, str) and call_key:
                live_bridge_reasoning_calls.add(call_key)
            event = self._event_for(agy_types.Thought(step_index=0, text=text))
            event.payload.setdefault("trajectory_kind", "main")
            if main_trajectory_id is not None:
                event.payload.setdefault("trajectory_id", main_trajectory_id)
            if turn_control is None:
                live_bridge_events.put_nowait(event)
                return

            task = asyncio.create_task(turn_control.publish_event(event))
            bridge_publish_tasks.add(task)

            def consume_publish_result(done_task: asyncio.Task) -> None:
                bridge_publish_tasks.discard(done_task)
                with contextlib.suppress(asyncio.CancelledError, Exception):
                    done_task.result()

            task.add_done_callback(consume_publish_result)

        set_reasoning_listener = getattr(bridge, "set_reasoning_listener", None)
        if callable(set_reasoning_listener) and _requires_bridge_reasoning_fallback():
            set_reasoning_listener(
                handle_live_bridge_reasoning,
                loop=asyncio.get_running_loop(),
            )
            reasoning_listener_active = True

        def record_realized_local_tool_call(tool_name: str, call_id: Any) -> None:
            if (
                tool_name not in local_tool_names
                or not isinstance(call_id, str)
                or not call_id
            ):
                return
            realized_local_tool_call_ids.setdefault(tool_name, set()).add(call_id)

        def realized_local_tool_call_count(tool_name: str) -> int:
            return len(realized_local_tool_call_ids.get(tool_name, set()))

        def unmet_explicit_turn_obligations() -> list[str]:
            unmet: list[str] = []
            for tool_name, required_count in explicit_tool_call_limits.items():
                realized_count = realized_local_tool_call_count(tool_name)
                if realized_count < required_count:
                    unmet.append(
                        f"call {tool_name} {required_count - realized_count} more time(s)"
                    )
            if turn_control is not None:
                answered_questions = set(turn_control.answered_interaction_questions())
                for question, required_count in explicit_hitl_call_limits.items():
                    if question not in answered_questions:
                        unmet.append(f'ask the HITL question "{question}"')
                    realized_count = turn_control.interaction_call_count(question)
                    if realized_count < required_count:
                        unmet.append(
                            f'call ask_question for "{question}" '
                            f'{required_count - realized_count} more time(s)'
                        )
            return unmet

        def release_unrealized_local_tool_reservations() -> None:
            """Allow a retry when AGY approved a call but never materialized it."""
            for tool_name in explicit_tool_call_limits:
                allowed_local_tool_calls[tool_name] = realized_local_tool_call_count(
                    tool_name
                )

        def explicit_turn_continuation_prompt(unmet: list[str]) -> str:
            accepted_state = ""
            if turn_control is not None:
                accepted = turn_control.latest_answered_interaction()
                if accepted is not None:
                    selected_indexes = accepted.get("selected_option_indexes") or []
                    options = accepted.get("options") or []
                    selected_labels = [
                        options[index]
                        for index in selected_indexes
                        if isinstance(index, int) and 0 <= index < len(options)
                    ]
                    accepted_state = (
                        " Latest accepted HITL state: "
                        f"question={accepted.get('question')!r}; "
                        f"selected={selected_labels!r}; "
                        f"freeform={accepted.get('freeform_response', '')!r}."
                    )
            return (
                "Continue the same user turn. The previous model output ended the turn "
                "before all explicitly requested steps were completed, so it must not be "
                "treated as the final assistant answer. Preserve every already accepted HITL "
                "answer and every tool call already completed. Remaining required steps: "
                + "; ".join(unmet)
                + ". Original user request: "
                + (context.user_message or "")
                + "."
                + accepted_state
                + " Continue the original request now. An ask_question result such as "
                "A1:/A2: is internal interaction output, not the final assistant response."
            )

        async def guard_turn_tool_calls(tool_call: agy_types.ToolCall):
            nonlocal subagent_launch_requested, pending_subagent_launch

            tool_name = getattr(
                getattr(tool_call, "name", None),
                "value",
                getattr(tool_call, "name", None),
            )
            explicit_limit = explicit_tool_call_limits.get(tool_name)
            if explicit_limit is not None:
                already_allowed = allowed_local_tool_calls.get(tool_name, 0)
                if already_allowed >= explicit_limit:
                    return agy_types.HookResult(
                        allow=False,
                        message=(
                            f"{_TOOL_CARDINALITY_DENIAL_PREFIX} The user explicitly requested "
                            f"exactly {explicit_limit} call(s) "
                            f"to {tool_name} in this turn, and that count is already satisfied. "
                            "Do not call this tool again. Continue with the next requested step "
                            "and produce the requested terminal response."
                        ),
                    )
                allowed_local_tool_calls[tool_name] = already_allowed + 1
                return agy_types.HookResult(allow=True)
            if tool_name != agy_types.BuiltinTools.START_SUBAGENT.value:
                return agy_types.HookResult(allow=True)
            if subagent_launch_requested:
                return agy_types.HookResult(
                    allow=False,
                    message=(
                        "The deep-analysis subagent was already started in this turn. "
                        "Use its completed result and finish the parent response without "
                        "starting another subagent."
                    ),
                )
            subagent_launch_requested = True
            # AGY 0.1.8 may omit the launch from receive_steps(). The public
            # decision hook still observes it before the child can execute.
            pending_subagent_launch = True
            return agy_types.HookResult(allow=True)

        async def capture_local_tool_completion(
            tool_name: str, call_id: str, status: str
        ) -> None:
            """Capture exact local custom-tool completion without private payloads."""
            record_realized_local_tool_call(tool_name, call_id)
            if (
                tool_name not in local_tool_names
                or not call_id
                or call_id in emitted_local_tool_results
            ):
                return
            pending_local_tool_results[call_id] = AgentEvent(
                AgentEventType.TOOL_RESULT,
                {
                    "tool_name": tool_name,
                    "call_id": call_id,
                    "status": status,
                },
            )

        def attach_local_tool_start_attribution(
            result: AgentEvent, start_payload: dict[str, Any]
        ) -> AgentEvent:
            for key in (
                "trajectory_id", "trajectory_kind", "parent_trajectory_id", "step_id",
            ):
                if key in start_payload:
                    result.payload[key] = start_payload[key]
            return result

        def flush_pending_local_tool_results() -> list[AgentEvent]:
            flushed: list[AgentEvent] = []
            for call_id, start_payload in list(local_tool_start_payloads.items()):
                result = pending_local_tool_results.pop(call_id, None)
                if result is None or call_id in emitted_local_tool_results:
                    continue
                emitted_local_tool_results.add(call_id)
                flushed.append(attach_local_tool_start_attribution(result, start_payload))
            return flushed

        def events_for_stream_step(step: Any) -> list[AgentEvent]:
            nonlocal main_trajectory_id, pending_subagent_launch, native_reasoning_seen

            def bridge_trace_is_pending(index: int, item: dict[str, Any]) -> bool:
                return (
                    index not in emitted_bridge_reasoning_calls
                    and item.get("call_key") not in live_bridge_reasoning_calls
                )

            trajectory_id = normalize_sdk_trajectory_id(getattr(step, "trajectory_id", None))
            step_index = getattr(step, "step_index", None)
            step_type = getattr(step, "type", None)
            step_type_value = getattr(step_type, "value", step_type)
            if main_trajectory_id is None and trajectory_id is not None:
                main_trajectory_id = trajectory_id

            if trajectory_id == main_trajectory_id:
                tool_calls = getattr(step, "tool_calls", None) or []
                if step_type_value == "TOOL_CALL":
                    for tool_call in tool_calls:
                        tool_name = getattr(
                            getattr(tool_call, "name", None),
                            "value",
                            getattr(tool_call, "name", None),
                        )
                        if tool_name not in local_tool_names:
                            continue
                        call_id = getattr(tool_call, "id", None)
                        record_realized_local_tool_call(tool_name, call_id)
                if any(
                    getattr(getattr(tool_call, "name", None), "value", getattr(tool_call, "name", None))
                    == agy_types.BuiltinTools.START_SUBAGENT.value
                    for tool_call in tool_calls
                ):
                    pending_subagent_launch = True
            elif trajectory_id is not None and main_trajectory_id is not None:
                if trajectory_id not in child_trajectory_parents and pending_subagent_launch:
                    child_trajectory_parents[trajectory_id] = main_trajectory_id
                    pending_subagent_launch = False

            events = self._events_for_step(step)
            if (
                step_type_value == "THINKING"
                and any(event.event_type is AgentEventType.THOUGHT for event in events)
            ):
                native_reasoning_seen = True
                stop_live_bridge_reasoning()

            # AGY 0.1.x exposes Thought/thinking_delta, but its local OpenAI
            # harness drops provider extension fields such as reasoning_content
            # and reasoning_details. The private bridge therefore keeps a safe
            # visible-reasoning trace per model call. Fold that trace back into
            # the existing AGY Thought primitive at the matching tool/text
            # boundary, unless a newer harness already supplied native thinking.
            if not native_reasoning_seen:
                trace_reader = getattr(bridge, "reasoning_trace", None)
                trace = trace_reader() if callable(trace_reader) else []
                matching_indices: list[int] = []
                if step_type_value == "TOOL_CALL":
                    step_call_ids = {
                        getattr(tool_call, "id", None)
                        for tool_call in (getattr(step, "tool_calls", None) or [])
                    }
                    matching_indices = [
                        index
                        for index, item in enumerate(trace)
                        if bridge_trace_is_pending(index, item)
                        and step_call_ids.intersection(item.get("tool_call_ids") or [])
                    ]
                    if not matching_indices:
                        matching_indices = [
                            index
                            for index, item in enumerate(trace)
                            if bridge_trace_is_pending(index, item)
                            and (item.get("tool_call_ids") or [])
                        ][:1]
                elif step_type_value == "TEXT_RESPONSE":
                    matching_indices = [
                        index
                        for index, item in enumerate(trace)
                        if bridge_trace_is_pending(index, item)
                        and not (item.get("tool_call_ids") or [])
                    ]

                bridge_events: list[AgentEvent] = []
                for index in matching_indices:
                    emitted_bridge_reasoning_calls.add(index)
                    for text in trace[index].get("reasoning") or []:
                        if not isinstance(text, str) or not text:
                            continue
                        bridge_events.append(
                            self._event_for(
                                agy_types.Thought(
                                    step_index=(
                                        step_index if isinstance(step_index, int) else 0
                                    ),
                                    text=text,
                                )
                            )
                        )
                if bridge_events:
                    events = [*bridge_events, *events]
            projected: list[AgentEvent] = []
            for event in events:
                if (
                    event.event_type is AgentEventType.MESSAGE
                    and _TOOL_CARDINALITY_DENIAL_PREFIX
                    in str(event.payload.get("text", ""))
                ):
                    continue
                if trajectory_id == main_trajectory_id:
                    event.payload.setdefault("trajectory_kind", "main")
                elif trajectory_id in child_trajectory_parents:
                    event.payload.setdefault("trajectory_kind", "child")
                    event.payload.setdefault(
                        "parent_trajectory_id", child_trajectory_parents[trajectory_id]
                    )
                call_id = event.payload.get("call_id")
                tool_name = event.payload.get("tool_name")
                if (
                    event.event_type is AgentEventType.TOOL_CALL
                    and tool_name in local_tool_names
                    and isinstance(call_id, str)
                    and call_id
                ):
                    local_tool_start_payloads[call_id] = dict(event.payload)
                    projected.append(event)
                    result = pending_local_tool_results.pop(call_id, None)
                    if result is not None and call_id not in emitted_local_tool_results:
                        emitted_local_tool_results.add(call_id)
                        projected.append(
                            attach_local_tool_start_attribution(result, event.payload)
                        )
                    continue
                if (
                    event.event_type is AgentEventType.TOOL_RESULT
                    and tool_name in local_tool_names
                    and isinstance(call_id, str)
                    and call_id
                ):
                    pending_local_tool_results.pop(call_id, None)
                    if call_id in emitted_local_tool_results:
                        continue
                    emitted_local_tool_results.add(call_id)
                projected.append(event)
            return projected

        async def receive_steps_with_live_reasoning(receive_steps):
            """Merge AGY steps with bridge fallback Thoughts as they arrive."""
            step_stream = receive_steps().__aiter__()
            step_read = asyncio.create_task(anext(step_stream))
            reasoning_read = asyncio.create_task(live_bridge_events.get())
            try:
                while True:
                    done, _ = await asyncio.wait(
                        {step_read, reasoning_read},
                        return_when=asyncio.FIRST_COMPLETED,
                    )
                    if reasoning_read in done:
                        yield "reasoning", reasoning_read.result()
                        reasoning_read = asyncio.create_task(live_bridge_events.get())
                    if step_read in done:
                        try:
                            step = step_read.result()
                        except StopAsyncIteration:
                            # Let any listener callbacks already queued on this
                            # loop run before declaring the merged stream done.
                            await asyncio.sleep(0)
                            while not live_bridge_events.empty():
                                yield "reasoning", live_bridge_events.get_nowait()
                            break
                        yield "step", step
                        step_read = asyncio.create_task(anext(step_stream))
            finally:
                for task in (step_read, reasoning_read):
                    if task is not None and not task.done():
                        task.cancel()
                        with contextlib.suppress(asyncio.CancelledError):
                            await task
                aclose = getattr(step_stream, "aclose", None)
                if callable(aclose):
                    with contextlib.suppress(asyncio.CancelledError, Exception):
                        await aclose()

        def events_for_omitted_child_trajectory() -> list[AgentEvent]:
            """Preserve a verified launch when AGY omits every child trajectory id.

            The accepted ``start_subagent`` hook is the public launch boundary.
            Prefer a real child trajectory whenever AGY supplies one; only fall
            back after the stream is exhausted and no distinct child id was
            observed.  The synthetic id is scoped by the application parent
            turn in persistence and is never exposed by the public API.
            """
            if (
                not subagent_launch_requested
                or child_trajectory_parents
                or main_trajectory_id is None
            ):
                return []
            fallback_child_id = "agy-child:accepted-start_subagent"
            return [
                AgentEvent(
                    AgentEventType.PIPELINE_STEP,
                    {
                        "step": "subagent",
                        "status": "completed",
                        "trajectory_id": fallback_child_id,
                        "trajectory_kind": "child",
                        "parent_trajectory_id": main_trajectory_id,
                        "step_id": f"agy:{fallback_child_id}:launch",
                    },
                )
            ]

        try:
            with bridge:
                harness_base_url = getattr(bridge, "harness_base_url", None)
                if not harness_base_url:
                    harness_base_url = bridge.base_url.removesuffix("/v1")

                async def handle_turn_interaction(interaction_spec):
                    assert turn_control is not None
                    return await turn_control.handle_interaction(interaction_spec)

                def make_agent_config(
                    conversation_id: Optional[str],
                    continuation_mode: agy_types.SessionContinuationMode,
                    save_dir: Optional[str] = storage_path,
                ) -> PersistentLocalOpenAIAgentConfig:
                    return PersistentLocalOpenAIAgentConfig(
                        model=bridge.model,
                        # AGY's Go harness appends /v1 to GemmaEndpoint URLs.
                        # Passing the conventional OpenAI URL here would produce
                        # /v1/v1/chat/completions and a misleading 404.
                        base_url=harness_base_url,
                        system_instructions=context.metadata.get("system_prompt", ""),
                        capabilities=CapabilitiesConfig(
                            enable_subagents=deep_analysis_enabled,
                            enabled_tools=(
                                (
                                    [agy_types.BuiltinTools.START_SUBAGENT]
                                    if deep_analysis_enabled
                                    else []
                                )
                                + (
                                    [agy_types.BuiltinTools.ASK_QUESTION]
                                    if turn_control is not None
                                    else []
                                )
                            ),
                            compaction_threshold=50000,
                        ),
                        tools=tools,
                        local_tool_completion_callback=capture_local_tool_completion,
                        subagents=(
                            [self._deep_analysis_subagent(tools)]
                            if deep_analysis_enabled
                            else []
                        ),
                        skills_paths=[default_agent_skills_path()],
                        hooks=[
                            agy_hooks.pre_tool_call_decide(guard_turn_tool_calls),
                            *(
                                [agy_hooks.on_interaction(handle_turn_interaction)]
                                if turn_control is not None
                                else []
                            ),
                        ],
                        conversation_id=conversation_id,
                        save_dir=save_dir,
                        session_continuation_mode=continuation_mode,
                    )

                config = make_agent_config(
                    saved_id,
                    (
                        agy_types.SessionContinuationMode.RESUME
                        if saved_id
                        else agy_types.SessionContinuationMode.CREATE_ONLY
                    ),
                )
                async with self._agent_factory(config) as agent:
                    def persist_active_identity():
                        active_id = getattr(agent, "conversation_id", None)
                        if not active_id:
                            return
                        if db_conversation is not None:
                            db_conversation.sdk_conversation_id = active_id
                            db.commit()
                            # Keep legacy workspace fields synchronized for the
                            # migrated default conversation only.
                            if db_ws and db_ws.sdk_storage_path == db_conversation.sdk_storage_path:
                                db_ws.sdk_conversation_id = active_id
                                db.commit()
                        elif db_ws and db_ws.sdk_conversation_id != active_id:
                            db_ws.sdk_conversation_id = active_id
                            db.commit()

                    # Persist an identity as soon as AGY exposes it. Some SDK
                    # versions allocate it when entering the context, while
                    # others expose it with the first trajectory step.
                    persist_active_identity()
                    try:
                        if turn_control is None:
                            response = await agent.chat(context.user_message)
                        else:
                            # ASK_QUESTION may invoke the interaction hook
                            # before chat() returns. Drain those application
                            # events concurrently so the browser can answer
                            # the question that chat() is waiting on.
                            chat_task = asyncio.create_task(
                                agent.chat(context.user_message)
                            )
                            while not chat_task.done():
                                control_event_task = asyncio.create_task(
                                    turn_control.next_event()
                                )
                                done, _pending = await asyncio.wait(
                                    {chat_task, control_event_task},
                                    return_when=asyncio.FIRST_COMPLETED,
                                )
                                if control_event_task in done:
                                    item_type, item = control_event_task.result()
                                    if item_type == "event":
                                        yield item
                                    elif item_type == "done":
                                        break
                                    elif isinstance(item, asyncio.CancelledError):
                                        raise item
                                    else:
                                        raise item
                                else:
                                    control_event_task.cancel()
                                    with contextlib.suppress(asyncio.CancelledError):
                                        await control_event_task
                            response = await chat_task
                            await turn_control.attach_response(response)
                    except BaseException:
                        persist_active_identity()
                        raise
                    persist_active_identity()
                    try:
                        conversation = getattr(agent, "conversation", None)
                        receive_steps = getattr(conversation, "receive_steps", None)
                        if turn_control is None:
                            if callable(receive_steps):
                                async for item_type, item in receive_steps_with_live_reasoning(
                                    receive_steps
                                ):
                                    persist_active_identity()
                                    if item_type == "reasoning":
                                        yield item
                                        continue
                                    for event in events_for_stream_step(item):
                                        yield event
                                for event in flush_pending_local_tool_results():
                                    yield event
                                for event in events_for_omitted_child_trajectory():
                                    yield event
                            else:
                                async for chunk in response.chunks:
                                    persist_active_identity()
                                    yield self._event_for(chunk)
                        else:
                            async def consume_response():
                                nonlocal response, agent
                                recovery_agent_context = None
                                try:
                                    if callable(receive_steps):
                                        recovery_attempts = 0
                                        explicit_continuation_attempts = 0
                                        last_explicit_unmet: tuple[str, ...] | None = None
                                        hitl_recovery_prompt = None
                                        while True:
                                            active_conversation = getattr(agent, "conversation", None)
                                            active_receive_steps = getattr(
                                                active_conversation, "receive_steps", None
                                            )
                                            if not callable(active_receive_steps):
                                                raise RuntimeError(
                                                    "A conversa do agente perdeu o fluxo de eventos."
                                                )

                                            step_stream = active_receive_steps().__aiter__()
                                            pending_system_error = False
                                            system_error_recovery_deadline = None
                                            should_recover = False
                                            recovery_prompt = None
                                            requires_agent_resume = False
                                            explicit_obligation_continuation = False
                                            stale_step_read = None
                                            while True:
                                                try:
                                                    if pending_system_error:
                                                        assert system_error_recovery_deadline is not None
                                                        remaining_recovery_time = (
                                                            system_error_recovery_deadline
                                                            - asyncio.get_running_loop().time()
                                                        )
                                                        if remaining_recovery_time <= 0:
                                                            should_recover = True
                                                            break
                                                        step_read = asyncio.create_task(
                                                            anext(step_stream)
                                                        )
                                                        try:
                                                            done_reads, _ = await asyncio.wait(
                                                                {step_read},
                                                                timeout=remaining_recovery_time,
                                                            )
                                                        except asyncio.CancelledError:
                                                            _detach_stale_step_read(
                                                                step_read, step_stream
                                                            )
                                                            raise
                                                        if not done_reads:
                                                            stale_step_read = step_read
                                                            _detach_stale_step_read(
                                                                step_read, step_stream
                                                            )
                                                            should_recover = True
                                                            break
                                                        step = step_read.result()
                                                    else:
                                                        step = await anext(step_stream)
                                                except StopAsyncIteration:
                                                    should_recover = pending_system_error
                                                    if not should_recover:
                                                        unmet = unmet_explicit_turn_obligations()
                                                        if unmet:
                                                            should_recover = True
                                                            explicit_obligation_continuation = True
                                                            recovery_prompt = (
                                                                explicit_turn_continuation_prompt(unmet)
                                                            )
                                                    break
                                                except asyncio.TimeoutError:
                                                    should_recover = pending_system_error
                                                    if not should_recover:
                                                        raise
                                                    break
                                                except agy_types.AntigravityExecutionError as exc:
                                                    if not _is_retryable_hitl_validation_tool_error(exc):
                                                        raise
                                                    should_recover = True
                                                    hitl_recovery_prompt = _empty_hitl_recovery_prompt(
                                                        turn_control
                                                    )
                                                    recovery_prompt = hitl_recovery_prompt
                                                    requires_agent_resume = True
                                                    break

                                                persist_active_identity()
                                                if _is_retryable_system_error_step(step):
                                                    if _is_retryable_hitl_validation_system_error_step(step):
                                                        hitl_recovery_prompt = _empty_hitl_recovery_prompt(
                                                            turn_control
                                                        )
                                                        recovery_prompt = hitl_recovery_prompt
                                                        requires_agent_resume = True
                                                        should_recover = True
                                                        break
                                                    if _is_retryable_empty_model_output_system_error_step(step):
                                                        should_recover = True
                                                        break
                                                    if turn_control.latest_answered_interaction() is not None:
                                                        hitl_recovery_prompt = _empty_hitl_recovery_prompt(
                                                            turn_control
                                                        )
                                                        recovery_prompt = hitl_recovery_prompt
                                                        requires_agent_resume = True
                                                        should_recover = True
                                                        break
                                                    if not pending_system_error:
                                                        pending_system_error = True
                                                        system_error_recovery_deadline = (
                                                            asyncio.get_running_loop().time()
                                                            + SYSTEM_ERROR_LIVENESS_TIMEOUT_SECONDS
                                                        )
                                                    continue

                                                if pending_system_error and _proves_system_error_recovery(step):
                                                    pending_system_error = False
                                                    system_error_recovery_deadline = None
                                                for event in events_for_stream_step(step):
                                                    if event.event_type is AgentEventType.MESSAGE:
                                                        text = str(event.payload.get("text", ""))
                                                        public_text = _strip_internal_hitl_answer_prefix(
                                                            text,
                                                            turn_control,
                                                        )
                                                        if not public_text:
                                                            continue
                                                        event.payload["text"] = public_text
                                                        if unmet_explicit_turn_obligations():
                                                            continue
                                                    await turn_control.publish_event(event)

                                            if not should_recover:
                                                break
                                            if recovery_prompt is None and hitl_recovery_prompt is not None:
                                                recovery_prompt = hitl_recovery_prompt
                                            if explicit_obligation_continuation:
                                                current_unmet = tuple(
                                                    unmet_explicit_turn_obligations()
                                                )
                                                if current_unmet != last_explicit_unmet:
                                                    explicit_continuation_attempts = 0
                                                    last_explicit_unmet = current_unmet
                                                if (
                                                    explicit_continuation_attempts
                                                    >= EXPLICIT_TURN_CONTINUATION_LIMIT
                                                ):
                                                    raise RuntimeError(
                                                        "A execução do agente não conseguiu concluir "
                                                        "as etapas explicitamente solicitadas."
                                                    )
                                                explicit_continuation_attempts += 1
                                                logger.warning(
                                                    "AGY explicit turn continuation requested (%s/%s)",
                                                    explicit_continuation_attempts,
                                                    EXPLICIT_TURN_CONTINUATION_LIMIT,
                                                )
                                            else:
                                                if recovery_attempts >= SYSTEM_ERROR_RECOVERY_LIMIT:
                                                    raise RuntimeError(
                                                        "A execução do agente não conseguiu se recuperar "
                                                        "de uma falha temporária."
                                                    )
                                                recovery_attempts += 1
                                                logger.warning(
                                                    "AGY system recovery requested (%s/%s)",
                                                    recovery_attempts,
                                                    SYSTEM_ERROR_RECOVERY_LIMIT,
                                                )
                                            if stale_step_read is None:
                                                aclose = getattr(step_stream, "aclose", None)
                                                if callable(aclose):
                                                    with contextlib.suppress(
                                                        asyncio.CancelledError, Exception
                                                    ):
                                                        await aclose()

                                            if response is not None:
                                                with contextlib.suppress(
                                                    asyncio.CancelledError, Exception
                                                ):
                                                    await asyncio.wait_for(
                                                        response.cancel(),
                                                        timeout=SYSTEM_ERROR_CANCEL_GRACE_SECONDS,
                                                    )

                                            connection = getattr(
                                                active_conversation, "_connection", None
                                            )
                                            is_idle = getattr(connection, "is_idle", None)
                                            wait_until_idle = getattr(is_idle, "wait", None)
                                            if callable(wait_until_idle):
                                                with contextlib.suppress(asyncio.TimeoutError):
                                                    await asyncio.wait_for(
                                                        wait_until_idle(),
                                                        timeout=SYSTEM_ERROR_CANCEL_GRACE_SECONDS,
                                                    )

                                            if requires_agent_resume:
                                                active_id = getattr(agent, "conversation_id", None)
                                                if not active_id:
                                                    raise RuntimeError(
                                                        "A sessão AGY interrompida não possui identidade persistida."
                                                    )
                                                active_strategy = getattr(agent, "_strategy", None)
                                                while hasattr(active_strategy, "_strategy"):
                                                    active_strategy = active_strategy._strategy
                                                active_save_dir = (
                                                    getattr(active_strategy, "_save_dir", None)
                                                    or storage_path
                                                )
                                                if recovery_agent_context is not None:
                                                    await recovery_agent_context.__aexit__(
                                                        None, None, None
                                                    )
                                                else:
                                                    # AntigravityExecutionError is terminal for the
                                                    # current SDK agent. Release its harness before
                                                    # opening the persisted conversation again.
                                                    await agent.__aexit__(None, None, None)
                                                recovery_config = make_agent_config(
                                                    active_id,
                                                    agy_types.SessionContinuationMode.RESUME,
                                                    save_dir=active_save_dir,
                                                )
                                                recovery_agent_context = self._agent_factory(
                                                    recovery_config
                                                )
                                                agent = await recovery_agent_context.__aenter__()
                                                persist_active_identity()

                                            release_unrealized_local_tool_reservations()
                                            response = await agent.chat(recovery_prompt)
                                            await turn_control.attach_response(response)
                                            persist_active_identity()

                                        for event in flush_pending_local_tool_results():
                                            await turn_control.publish_event(event)
                                        for event in events_for_omitted_child_trajectory():
                                            await turn_control.publish_event(event)
                                    else:
                                        async for chunk in response.chunks:
                                            persist_active_identity()
                                            await turn_control.publish_event(self._event_for(chunk))
                                except asyncio.CancelledError as exc:
                                    await turn_control.publish_error(exc)
                                except Exception as exc:
                                    await turn_control.publish_error(exc)
                                finally:
                                    if recovery_agent_context is not None:
                                        with contextlib.suppress(Exception):
                                            await recovery_agent_context.__aexit__(None, None, None)
                                    stop_live_bridge_reasoning()
                                    # Reasoning callbacks are marshalled from
                                    # the bridge HTTP thread onto this loop.
                                    # Once the listener gate is closed, flush
                                    # already accepted queue writes before the
                                    # terminal marker. Any callback racing with
                                    # listener removal observes the closed gate.
                                    await asyncio.sleep(0)
                                    while bridge_publish_tasks:
                                        await asyncio.gather(
                                            *list(bridge_publish_tasks),
                                            return_exceptions=True,
                                        )
                                    await turn_control.publish_done()

                            response_consumer = asyncio.create_task(consume_response())
                            while True:
                                item_type, item = await turn_control.next_event()
                                if item_type == "event":
                                    if (
                                        turn_control.cancel_requested
                                        and item.event_type is AgentEventType.THOUGHT
                                    ):
                                        continue
                                    yield item
                                    continue
                                if item_type == "done":
                                    break
                                if turn_control.cancel_requested:
                                    yield AgentEvent(
                                        AgentEventType.PIPELINE_STEP,
                                        {"step": "turn", "status": "stopped"},
                                    )
                                    break
                                if isinstance(item, asyncio.CancelledError):
                                    raise item
                                raise item
                            if not turn_control.cancel_requested:
                                yield AgentEvent(
                                    AgentEventType.PIPELINE_STEP,
                                    {"step": "agent_run", "status": "completed"},
                                )
                    finally:
                        if response_consumer is not None and not response_consumer.done():
                            response_consumer.cancel()
                            with contextlib.suppress(asyncio.CancelledError):
                                await response_consumer
                        persist_active_identity()
                    if turn_control is None:
                        stop_live_bridge_reasoning()
                        yield AgentEvent(
                            AgentEventType.PIPELINE_STEP,
                            {"step": "agent_run", "status": "completed"},
                        )
        except asyncio.CancelledError:
            if response is not None:
                try:
                    await asyncio.shield(response.cancel())
                except BaseException:
                    logger.debug("Unable to cancel AGY response cleanly", exc_info=True)
            raise
        except HitlCheckpointInterrupt:
            raise
        except Exception as exc:
            logger.exception("Erro na execução do runtime AGY: %s", exc)
            yield AgentEvent(AgentEventType.ERROR, {"mensagem": str(exc)})
        finally:
            stop_live_bridge_reasoning()


def _load_skill_prompt(skill_name: str) -> str:
    """Carrega o conteúdo Markdown de uma skill localizada em backend/app/skills/."""
    skills_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), "skills")
    file_path = os.path.join(skills_dir, f"{skill_name}.md")
    if os.path.exists(file_path):
        try:
            with open(file_path, "r", encoding="utf-8") as f:
                return f.read()
        except Exception as e:
            logger.warning(f"Erro ao ler skill '{skill_name}': {e}")
    return ""


def get_router_for_tier(tier: str = "any") -> RouterLLM:
    """
    Retorna uma instância de RouterLLM configurada com os providers habilitados do tier solicitado.
    """
    from app.db.session import SessionLocal
    from app.db.models import LLMProvider

    db = SessionLocal()
    try:
        query = db.query(LLMProvider).filter(LLMProvider.enabled == True)
        if tier in ("maestro", "worker"):
            tier_query = query.filter(LLMProvider.tier == tier)
            providers = tier_query.order_by(LLMProvider.priority.asc(), LLMProvider.id.asc()).all()
            if not providers:
                providers = query.order_by(LLMProvider.priority.asc(), LLMProvider.id.asc()).all()
        else:
            providers = query.order_by(LLMProvider.priority.asc(), LLMProvider.id.asc()).all()

        if providers:
            configs = [
                {"model": p.model, "api_key": p.api_key or "", "api_base": p.api_base}
                for p in providers
            ]
            return RouterLLM(models_config=configs)
    except Exception as e:
        logger.warning(f"Erro ao carregar LLMProvider: {e}")
    finally:
        db.close()

    return RouterLLM()


class MaestroAgentService:
    """
    Serviço principal do Maestro utilizando o SDK Agent loop (google.antigravity).
    Implementa o contrato AgentProtocol.
    """

    def __init__(self, llm: Optional[RouterLLM] = None):
        self.llm = llm or get_router_for_tier("maestro")
        self.runtime = WorkspaceAgentRuntime(self.llm)

    def get_sdk_conversation_id(self, db: Session, workspace_id: str) -> Optional[str]:
        ws = db.query(Workspace).filter_by(id=workspace_id).first()
        return ws.sdk_conversation_id if ws else None

    def save_sdk_conversation_id(self, db: Session, workspace_id: str, conversation_id: str) -> Optional[str]:
        validate_saved_agent_conversation_id(conversation_id)
        ws = db.query(Workspace).filter_by(id=workspace_id).first()
        if ws:
            ws.sdk_conversation_id = conversation_id
            db.commit()
            return ws.sdk_conversation_id
        return None

    def build_system_prompt(self, context: AgentInputContext) -> str:
        """Contrói o system prompt completo integrando o prompt modular com as instruções evoluídas do workspace."""
        skill_name = f"{context.workspace_type}_skill"
        base_prompt = _load_skill_prompt(skill_name)
        if not base_prompt:
            base_prompt = "Você é o Maestro Especialista em Pesquisa de Preços (Art. 23 da Lei 14.133/2021)."

        system_parts = [base_prompt]
        system_parts.append(
            "\n\n# CHAT DIRETO\n"
            "Saudações, confirmações, pedidos de explicação e outras mensagens que possam "
            "ser respondidas sem consultar ou alterar dados do workspace devem receber uma "
            "resposta direta. Não chame ferramentas de domínio nem peça HITL nesses casos. "
            "Use ferramentas somente quando a solicitação realmente exigir dados ou uma ação "
            "do workspace."
        )
        system_parts.append(
            "\n\n# REPLAY HITL NO MESMO TURNO\n"
            "Quando a solicitação exigir repetir semanticamente a mesma chamada `ask_question` "
            "no mesmo turno, faça a chamada novamente. Depois que a primeira resposta for "
            "aceita, o runtime reutiliza automaticamente a resposta já aceita para uma repetição "
            "semanticamente equivalente, sem exigir nova interação do usuário. Execute a chamada "
            "repetida sem pedir confirmação nem substituir a chamada por uma explicação em texto. "
            "Uma pergunta ou opções semanticamente diferentes representam uma nova interação e "
            "devem abrir um checkpoint distinto."
        )
        system_parts.append(
            "\n\n# CONTINUIDADE E CONTAGEM NO MESMO TURNO\n"
            "Depois que uma resposta HITL for aceita, continue executando a sequência solicitada "
            "pelo usuário no mesmo turno até produzir a resposta terminal pedida. A opção escolhida "
            "é apenas o resultado da interação; não a trate como resposta final, salvo se o usuário "
            "tiver pedido explicitamente para encerrá-la ali. "
            "Respeite rigorosamente contagens explícitas de chamadas de ferramenta. Se o usuário "
            "pedir uma ferramenta exatamente uma vez, execute-a uma única vez e, depois do resultado, "
            "avance para a próxima etapa sem repeti-la. Se pedir duas chamadas reais, execute duas "
            "chamadas distintas. Não repita ferramentas por iniciativa própria quando a contagem "
            "solicitada já tiver sido satisfeita."
        )
        system_parts.append(f"\n\n# CONTEXTO DO WORKSPACE\nWorkspace ID: {context.workspace_id}")
        system_parts.append(f"Descrição da Necessidade: {context.descricao_necessidade}")
        if context.criterios:
            system_parts.append(f"Critérios de Busca: {json.dumps(context.criterios, ensure_ascii=False)}")

        if context.maestro_instructions:
            system_parts.append(f"\n\n# INSTRUÇÕES EVOLUÍDAS (MEMÓRIA EXPERIENCIAL)\n{context.maestro_instructions}")

        workspace_context = context.metadata.get("workspace_context")
        if workspace_context is not None:
            if hasattr(workspace_context, "to_prompt"):
                workspace_context = workspace_context.to_prompt()
            elif not isinstance(workspace_context, str):
                workspace_context = json.dumps(
                    workspace_context, ensure_ascii=False, separators=(",", ":")
                )
            system_parts.append(
                "\n\n# DIRETÓRIO E FOCO DO WORKSPACE\n"
                "Use o diretório compacto para compreender todos os candidatos. "
                "Consulte o Focus Packet apenas para o candidato explicitamente focado; "
                "não trate a atividade ou detalhes focados como histórico do modelo.\n"
                f"{workspace_context}"
            )

        if not settings.DEEP_ANALYSIS_ENABLED:
            system_parts.append(
                "\n\n# DISPONIBILIDADE TEMPORÁRIA\n"
                "A análise profunda e a criação de subagentes estão temporariamente "
                "desabilitadas neste ambiente. Não ofereça nem tente iniciar uma "
                "trajetória filha. Se uma escolha do usuário pedir análise profunda, "
                "explique a indisponibilidade e continue apenas com o chat normal."
            )

        return "\n".join(system_parts)

    def _create_isolated_domain_tools(self, session_factory, context: AgentInputContext) -> List[Any]:
        """Bind each domain-tool invocation to its own SQLAlchemy session."""
        referential_revision = (
            context.metadata.get("active_referential_revision")
            or context.metadata.get("referential_revision")
        )

        prototype_session = session_factory()
        try:
            prototypes = create_domain_tools(
                db=prototype_session,
                workspace_id=context.workspace_id,
                router_llm=self.llm,
                referential_revision=referential_revision,
            )
        finally:
            prototype_session.close()

        isolated_tools = []
        for prototype in prototypes:
            tool_name = getattr(prototype, "__name__", None)
            if not tool_name:
                continue

            @functools.wraps(prototype)
            def isolated_tool(*args, __tool_name=tool_name, **kwargs):
                tool_session = session_factory()
                try:
                    tools = create_domain_tools(
                        db=tool_session,
                        workspace_id=context.workspace_id,
                        router_llm=self.llm,
                        referential_revision=referential_revision,
                    )
                    target = next(
                        (
                            tool
                            for tool in tools
                            if getattr(tool, "__name__", None) == __tool_name
                        ),
                        None,
                    )
                    if target is None:
                        raise RuntimeError(f"Ferramenta indisponível: {__tool_name}")
                    return target(*args, **kwargs)
                finally:
                    tool_session.close()

            isolated_tools.append(isolated_tool)

        return isolated_tools

    async def stream_run(
        self,
        context: AgentInputContext,
        db: Optional[Session] = None
    ) -> AsyncGenerator[AgentEvent, None]:
        """
        Executa o loop agêntico do SDK Antigravity emitindo eventos contínuos de AgentEvent.
        Suporta o protocolo de Stateless Suspension em caso de HITL Checkpoint.
        """
        from app.db.session import SessionLocal
        session = db or SessionLocal()

        try:
            if (
                not settings.DEEP_ANALYSIS_ENABLED
                and _is_explicit_deep_analysis_request(context.user_message)
            ):
                yield AgentEvent(
                    event_type=AgentEventType.MESSAGE,
                    payload={"text": DEEP_ANALYSIS_PLACEHOLDER_TEXT},
                )
                yield AgentEvent(
                    event_type=AgentEventType.PIPELINE_STEP,
                    payload={"step": "agent_run", "status": "completed"},
                )
                return

            # AGY may execute independent tool calls concurrently. Each
            # invocation therefore owns a fresh SQLAlchemy Session instead of
            # sharing the request/activity session or another tool's session.
            domain_tools = self._create_isolated_domain_tools(SessionLocal, context)
            system_prompt = self.build_system_prompt(context)

            history = context.chat_history or []
            if context.user_message:
                history.append({"role": "user", "content": context.user_message})

            try:
                runtime_context = context
                runtime_context.metadata = dict(context.metadata)
                runtime_context.metadata["system_prompt"] = system_prompt
                runtime_context.metadata["deep_analysis_enabled"] = settings.DEEP_ANALYSIS_ENABLED
                runtime_context.tools = domain_tools
                async for event in self.runtime.stream_run(
                    runtime_context,
                    db=session,
                    conversation_id=(
                        None
                        if context.metadata.get("conversation_id")
                        else self.get_sdk_conversation_id(session, context.workspace_id)
                    ),
                    conversation_record_id=context.metadata.get("conversation_id"),
                ):
                    yield event

            except HitlCheckpointInterrupt as hitl:
                # Trata a interrupção HITL: salva o HitlState no banco e emite o evento CHECKPOINT
                hitl_state = HitlState(
                    checkpoint_id=hitl.checkpoint_id,
                    pergunta=hitl.pergunta,
                    opcoes=hitl.opcoes,
                    conversation_history=history,
                    pending_tool_call_id=hitl.pending_tool_call_id
                )
                ws = session.query(Workspace).filter_by(id=context.workspace_id).first()
                if ws:
                    ws.hitl_state_json = hitl_state.model_dump_json()
                    session.commit()

                yield AgentEvent(
                    event_type=AgentEventType.CHECKPOINT,
                    payload={
                        "checkpoint_id": hitl.checkpoint_id,
                        "pergunta": hitl.pergunta,
                        "opcoes": hitl.opcoes
                    }
                )

        except Exception as e:
            logger.exception(f"Erro na execução do MaestroAgentService: {e}")
            yield AgentEvent(
                event_type=AgentEventType.ERROR,
                payload={"mensagem": str(e)}
            )
        finally:
            if not db:
                session.close()

    def build_resume_history(
        self,
        db: Session,
        workspace_id: str,
        user_answer: str
    ) -> List[Dict[str, Any]]:
        """
        Carrega o HitlState salvo no banco e injeta a resposta do usuário como retorno de ferramenta (Tool Return).
        """
        ws = db.query(Workspace).filter_by(id=workspace_id).first()
        if not ws or not ws.hitl_state_json:
            raise ValueError(f"Nenhum estado de HITL pendente encontrado para o workspace {workspace_id}")

        hitl_state = HitlState.model_validate_json(ws.hitl_state_json)
        history = list(hitl_state.conversation_history)

        # Injeta a mensagem de retorno da ferramenta
        history.append({
            "role": "tool",
            "tool_call_id": hitl_state.pending_tool_call_id,
            "content": json.dumps({"resposta_usuario": user_answer}, ensure_ascii=False)
        })

        # Limpa o estado HITL pendente do banco após a retomada
        ws.hitl_state_json = None
        db.commit()

        return history

    async def run_candidate_evaluation(
        self,
        db: Session,
        workspace_id: str,
        candidate_ids: List[int],
        criterios: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """
        Run HITL evaluation loop for up to 15 candidates.
        For each candidate: extract data → compare → generate score.
        Returns aggregate report when all candidates are evaluated.
        """
        from app.services.hitl_aggregate import HITLAggregateStrategy

        if len(candidate_ids) > 15:
            return {"erro": "Máximo de 15 candidatos por avaliação", "status": "erro"}

        # Get workspace criteria
        if not criterios:
            ws = db.query(Workspace).filter_by(id=workspace_id).first()
            if ws and ws.criterios_json:
                try:
                    import json
                    criterios = json.loads(ws.criterios_json) if isinstance(ws.criterios_json, str) else ws.criterios_json
                except (json.JSONDecodeError, TypeError):
                    criterios = {}
            else:
                criterios = {}

        # Create tools once (outside the loop)
        from app.domain.tools import create_domain_tools
        tools = create_domain_tools(
            db=db,
            workspace_id=workspace_id,
            router_llm=self.llm,
        )
        tool_dict = {fn.__name__: fn for fn in tools}
        comparar_fn = tool_dict.get("comparar_candidato")

        # Evaluate each candidate
        avaliacoes = []
        for cid in candidate_ids:
            try:
                if comparar_fn:
                    result = comparar_fn(candidate_id=cid, criterios=criterios)
                    if result.get("status") != "erro":
                        avaliacoes.append({
                            "candidate_id": cid,
                            "title": result.get("candidate_title", f"Candidato {cid}"),
                            "similaridade": result.get("score", 0),
                            "conformidade": len(result.get("especificacoes_atendidas", [])) * 10,
                            "completude": 100 - len(result.get("especificacoes_nao_atendidas", [])) * 10,
                            "confianca": 0.8 if result.get("score", 0) > 50 else 0.5,
                            "tipo_objeto": "bem",  # Default; could be extracted from candidate metadata
                            "especificacoes_atendidas": result.get("especificacoes_atendidas", []),
                            "especificacoes_nao_atendidas": result.get("especificacoes_nao_atendidas", []),
                            "justificativa": result.get("justificativa", ""),
                        })
            except Exception as e:
                logger.warning(f"Erro ao avaliar candidato {cid}: {e}")
                avaliacoes.append({
                    "candidate_id": cid,
                    "title": f"Candidato {cid}",
                    "similaridade": 0,
                    "conformidade": 0,
                    "completude": 0,
                    "confianca": 0.0,
                    "tipo_objeto": "desconhecido",
                    "especificacoes_atendidas": [],
                    "especificacoes_nao_atendidas": [],
                    "justificativa": f"Erro na avaliação: {e}",
                })

        # Generate aggregate report
        strategy = HITLAggregateStrategy(llm=self.llm)
        report = strategy.calcular_agregado(avaliacoes, criterios=criterios)

        return {
            "status": "sucesso",
            "total_avaliados": report.total_avaliados,
            "ranking": [
                {
                    "candidate_id": r.candidate_id,
                    "title": r.title,
                    "score": r.score_sintetico,
                    "similaridade": r.similaridade_score,
                    "conformidade": r.conformidade_score,
                    "especificacoes_atendidas": r.especificacoes_atendidas,
                    "especificacoes_nao_atendidas": r.especificacoes_nao_atendidas,
                }
                for r in report.ranking
            ],
            "especificacoes_comuns": report.especificacoes_comuns,
            "outliers": report.outliers,
            "alertas": report.alertas,
            "resumo_executivo": report.resumo_executivo,
            "recomendacao": {
                "candidate_id": report.recomendacao.candidate_id,
                "title": report.recomendacao.title,
                "score": report.recomendacao.score,
                "justificativa": report.recomendacao.justificativa,
            } if report.recomendacao else None,
        }

    def capture_user_decision(
        self,
        db: Session,
        workspace_id: str,
        candidate_id: int,
        decisao: Literal["aprovar", "rejeitar", "aprofundar", "ajustar"],
        justificativa: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Capture user decision for a candidate in the HITL flow.
        Persists to workspace memory for future reference.
        """
        ws = db.query(Workspace).filter_by(id=workspace_id).first()
        if not ws:
            return {"erro": "Workspace não encontrado", "status": "erro"}

        candidate = db.query(WorkspaceCandidate).filter_by(
            id=candidate_id, workspace_id=workspace_id
        ).first()
        if not candidate:
            return {"erro": f"Candidato {candidate_id} não encontrado", "status": "erro"}

        # Update candidate status based on decision
        if decisao == "aprovar":
            candidate.potencial_aprofundamento = "aprovado"
        elif decisao == "rejeitar":
            candidate.potencial_aprofundamento = "rejeitado"
            candidate.situacao = "descartado"
        elif decisao == "aprofundar":
            candidate.potencial_aprofundamento = "aprofundar"
            candidate.analise_profunda_status = "pendente"
        elif decisao == "ajustar":
            # User wants to modify criteria; no candidate status change
            pass

        # Store decision in workspace memory
        memoria = ws.maestro_instructions or ""
        memoria += f"\n[CANDIDATO {candidate_id}] Decisão: {decisao}"
        if justificativa:
            memoria += f" — {justificativa}"
        ws.maestro_instructions = memoria.strip()

        db.commit()

        return {
            "status": "sucesso",
            "candidate_id": candidate_id,
            "decisao": decisao,
            "mensagem": f"Decisão '{decisao}' registrada para candidato {candidate_id}.",
        }
