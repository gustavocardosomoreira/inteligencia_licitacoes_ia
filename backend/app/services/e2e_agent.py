"""Deterministic agent boundary used only by authenticated E2E runs."""

from __future__ import annotations

import asyncio
import hmac
import os
import re
from typing import AsyncGenerator

from fastapi import HTTPException, Request

from app.domain.agent_contract import AgentEvent, AgentEventType, AgentInputContext
from app.services.turn_control import turn_execution_registry


_TRUE_VALUES = {"1", "true", "yes", "on"}
_PRODUCTION_NAMES = {"prod", "production"}


def _e2e_enabled() -> bool:
    return os.getenv("E2E_TEST_MODE", "").strip().lower() in _TRUE_VALUES


def _is_production() -> bool:
    for name in ("RAILWAY_ENVIRONMENT_NAME", "ENVIRONMENT", "APP_ENV"):
        if os.getenv(name, "").strip().lower() in _PRODUCTION_NAMES:
            return True
    return False


class E2EAgentService:
    """Small deterministic implementation of the public agent protocol."""

    def __init__(self, scenario: str):
        self.scenario = scenario

    async def stream_run(
        self,
        context: AgentInputContext,
        **_kwargs,
    ) -> AsyncGenerator[AgentEvent, None]:
        if self.scenario == "simple":
            yield AgentEvent(AgentEventType.MESSAGE, {"text": "Resposta E2E única."})
            yield AgentEvent(
                AgentEventType.PIPELINE_STEP,
                {"step": "agent_run", "status": "completed"},
            )
            return

        if self.scenario == "turn_activity":
            match = re.search(r"\b([ABC])\b", context.user_message)
            marker = match.group(1) if match else "A"
            yield AgentEvent(
                AgentEventType.PIPELINE_STEP,
                {"step": f"{marker}1", "status": "progress"},
            )
            yield AgentEvent(
                AgentEventType.PIPELINE_STEP,
                {"step": f"{marker}2", "status": "progress"},
            )
            yield AgentEvent(AgentEventType.MESSAGE, {"text": f"Resposta {marker}."})
            yield AgentEvent(
                AgentEventType.PIPELINE_STEP,
                {"step": "agent_run", "status": "completed"},
            )
            return

        if self.scenario == "reasoning_wait":
            turn_id = context.metadata.get("turn_id")
            control = turn_execution_registry.get(turn_id)
            yield AgentEvent(
                AgentEventType.PIPELINE_STEP,
                {"step": "reasoning_e2e", "status": "progress"},
            )
            while control is not None and not control.cancel_requested:
                await asyncio.sleep(0.02)
            yield AgentEvent(
                AgentEventType.PIPELINE_STEP,
                {"step": "agent_run", "status": "stopped"},
            )
            return

        if self.scenario == "streamed_response":
            turn_id = context.metadata.get("turn_id")
            control = turn_execution_registry.get(turn_id)
            for index in range(1, 7):
                if control is not None and control.cancel_requested:
                    break
                yield AgentEvent(
                    AgentEventType.MESSAGE,
                    {"text": f"Delta {index}. "},
                )
                # Railway adds browser/edge/backend round-trip latency around
                # the stop action. Keep the deterministic chunks far enough
                # apart that E2E-06 can truly cancel after Delta 2, while still
                # exercising the real SSE and cancellation path.
                await asyncio.sleep(1.50)
            if control is not None and control.cancel_requested:
                yield AgentEvent(
                    AgentEventType.PIPELINE_STEP,
                    {"step": "agent_run", "status": "stopped"},
                )
                return
            yield AgentEvent(
                AgentEventType.PIPELINE_STEP,
                {"step": "agent_run", "status": "completed"},
            )
            return

        if self.scenario == "tool_redaction":
            private_payload = {
                "raw_arguments": {"secret": "E2E_SECRET_SENTINEL"},
                "private_id": "private-e2e-id-789",
                "provider_payload": {"request": "E2E_SECRET_SENTINEL"},
            }
            yield AgentEvent(
                AgentEventType.TOOL_CALL,
                {
                    "tool_name": "buscar_evidencia_e2e",
                    **private_payload,
                },
            )
            await asyncio.sleep(0.25)
            yield AgentEvent(
                AgentEventType.TOOL_RESULT,
                {
                    "tool_name": "buscar_evidencia_e2e",
                    "status": "completed",
                    "result": private_payload,
                    **private_payload,
                },
            )
            yield AgentEvent(
                AgentEventType.MESSAGE,
                {"text": "Ferramenta E2E concluída."},
            )
            yield AgentEvent(
                AgentEventType.PIPELINE_STEP,
                {"step": "agent_run", "status": "completed"},
            )
            return

        if self.scenario == "delayed_tool_activity":
            # Reproduce the real-runtime gap between starting a turn and receiving
            # its first displayable activity event. During this interval the UI
            # must not mark a previous turn's reasoning pill as running.
            await asyncio.sleep(1.0)
            yield AgentEvent(
                AgentEventType.TOOL_CALL,
                {"tool_name": "ler_candidatos_e2e"},
            )
            await asyncio.sleep(0.5)
            yield AgentEvent(
                AgentEventType.TOOL_RESULT,
                {"tool_name": "ler_candidatos_e2e", "status": "completed"},
            )
            yield AgentEvent(AgentEventType.MESSAGE, {"text": "SIM"})
            yield AgentEvent(
                AgentEventType.PIPELINE_STEP,
                {"step": "agent_run", "status": "completed"},
            )
            return

        if self.scenario == "checkpoint_three_options":
            from google.antigravity import types as agy_types

            turn_id = context.metadata.get("turn_id")
            control = turn_execution_registry.get(turn_id)
            if control is None:
                yield AgentEvent(
                    AgentEventType.ERROR,
                    {"mensagem": "Controle do turno E2E indisponível."},
                )
                return

            interaction = agy_types.AskQuestionInteractionSpec(
                questions=[
                    agy_types.AskQuestionEntry(
                        question="Qual caminho E2E devemos seguir?",
                        options=[
                            agy_types.AskQuestionOption(id="opt-1", text="Opção 1"),
                            agy_types.AskQuestionOption(id="opt-2", text="Opção 2"),
                            agy_types.AskQuestionOption(id="opt-3", text="Opção 3"),
                        ],
                    )
                ]
            )
            answer_task = asyncio.create_task(control.handle_interaction(interaction))
            kind, pending = await control.next_event()
            if kind == "event":
                yield pending
            answer = await answer_task
            selected = ""
            responses = getattr(answer, "responses", None) or []
            if responses:
                selected_ids = getattr(responses[0], "selected_option_ids", None) or []
                selected = str(
                    selected_ids[0]
                    if selected_ids
                    else (getattr(responses[0], "freeform_response", "") or "")
                )
            step = "checkpoint_option_2" if selected == "opt-2" else "checkpoint_other_option"
            yield AgentEvent(
                AgentEventType.PIPELINE_STEP,
                {"step": step, "status": "completed"},
            )
            yield AgentEvent(
                AgentEventType.MESSAGE,
                {"text": "Continuação E2E após opção 2." if selected == "opt-2" else "Continuação E2E."},
            )
            yield AgentEvent(
                AgentEventType.PIPELINE_STEP,
                {"step": "agent_run", "status": "completed"},
            )
            return

        if self.scenario == "deep_analysis":
            main_trajectory = "sdk-main-e2e"
            child_trajectory = "sdk-child-e2e"
            yield AgentEvent(
                AgentEventType.PIPELINE_STEP,
                {
                    "step": "deep_analysis",
                    "status": "progress",
                    "trajectory_id": main_trajectory,
                    "trajectory_kind": "main",
                },
            )
            for document_index in (1, 2):
                relation = {
                    "trajectory_id": child_trajectory,
                    "trajectory_kind": "child",
                    "parent_trajectory_id": main_trajectory,
                }
                yield AgentEvent(
                    AgentEventType.TOOL_CALL,
                    {
                        "tool_name": "ler_documento",
                        "step_id": f"ler_documento:{document_index}",
                        "document_id": f"private-doc-{document_index}",
                        **relation,
                    },
                )
                yield AgentEvent(
                    AgentEventType.TOOL_RESULT,
                    {
                        "tool_name": "ler_documento",
                        "step_id": f"ler_documento:{document_index}",
                        "status": "completed",
                        "result": {"private": f"doc-{document_index}"},
                        **relation,
                    },
                )
            yield AgentEvent(
                AgentEventType.PIPELINE_STEP,
                {
                    "step": "child_summary",
                    "status": "completed",
                    "trajectory_id": child_trajectory,
                    "trajectory_kind": "child",
                    "parent_trajectory_id": main_trajectory,
                },
            )
            yield AgentEvent(
                AgentEventType.THOUGHT,
                {
                    "text": "thought text mentions invent_tool_name but is not a tool call",
                    "trajectory_id": "sdk-unverified-e2e",
                },
            )
            yield AgentEvent(
                AgentEventType.MESSAGE,
                {"text": "Resultado profundo E2E concluído."},
            )
            yield AgentEvent(
                AgentEventType.PIPELINE_STEP,
                {
                    "step": "agent_run",
                    "status": "completed",
                    "trajectory_id": main_trajectory,
                    "trajectory_kind": "main",
                },
            )
            return

        if self.scenario == "no_activity":
            yield AgentEvent(
                AgentEventType.MESSAGE,
                {"text": "Resposta sem atividade E2E."},
            )
            return

        if self.scenario == "long_conflict":
            turn_id = context.metadata.get("turn_id")
            control = turn_execution_registry.get(turn_id)
            yield AgentEvent(
                AgentEventType.PIPELINE_STEP,
                {"step": "long_turn_e2e", "status": "progress"},
            )
            while control is not None and not control.cancel_requested:
                await asyncio.sleep(0.02)
            yield AgentEvent(
                AgentEventType.PIPELINE_STEP,
                {"step": "agent_run", "status": "stopped"},
            )
            return

        else:
            yield AgentEvent(
                AgentEventType.ERROR,
                {"mensagem": f"Cenário E2E desconhecido: {self.scenario}"},
            )
            return


def resolve_e2e_agent_service(request: Request) -> E2EAgentService | None:
    """Return an E2E agent only for explicitly authenticated non-production runs."""

    scenario = request.headers.get("x-e2e-scenario")
    token = request.headers.get("x-e2e-token", "")
    if not scenario and not token:
        return None

    if _is_production() or not _e2e_enabled():
        raise HTTPException(status_code=403, detail="E2E agent indisponível neste ambiente.")

    expected = os.getenv("E2E_TEST_TOKEN", "")
    if not expected or not hmac.compare_digest(token, expected):
        raise HTTPException(status_code=403, detail="Credencial E2E inválida.")

    return E2EAgentService(scenario or "simple")


def require_e2e_request(request: Request) -> None:
    """Authorize a test-support API request with the same E2E guardrails."""

    token = request.headers.get("x-e2e-token", "")
    if _is_production() or not _e2e_enabled():
        raise HTTPException(status_code=403, detail="E2E API indisponível neste ambiente.")
    expected = os.getenv("E2E_TEST_TOKEN", "")
    if not expected or not hmac.compare_digest(token, expected):
        raise HTTPException(status_code=403, detail="Credencial E2E inválida.")
