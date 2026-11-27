"""Process-local controls for live workspace turn lifecycle operations.

The AGY SDK can cancel a live response and can pause behind an interaction
hook, but this installed version does not expose a stateless answer-injection
API.  This module keeps those capabilities behind a small application-owned
handle.  Durable turn rows still record the outcome; the handle is deliberately
ephemeral so a process restart cannot be mistaken for a resumable session.
"""

from __future__ import annotations

import asyncio
import uuid
from dataclasses import dataclass
from typing import Any, Optional

from app.domain.agent_contract import AgentEvent, AgentEventType


_DONE = object()
_InteractionKey = tuple[str, bool, tuple[str, ...]]


@dataclass(frozen=True)
class _AnsweredInteraction:
    selected_option_indexes: tuple[int, ...]
    freeform_response: str


@dataclass(frozen=True)
class PendingTurnInput:
    """Safe, generic description of the question currently shown to a user."""

    checkpoint_id: str
    question: str
    options: list[dict[str, str]]

    def as_payload(self) -> dict[str, Any]:
        return {
            "checkpoint_id": self.checkpoint_id,
            "pergunta": self.question,
            "question": self.question,
            "opcoes": self.options,
            "options": self.options,
            "status": "awaiting_input",
        }


@dataclass(frozen=True)
class PendingSteering:
    """Process-local wake-up for one already durable steering record."""

    id: str
    sequence: int
    content: str


class TurnControl:
    """Own cancellation and live user input for one application turn."""

    def __init__(self, workspace_id: str, turn_id: str):
        self.workspace_id = workspace_id
        self.turn_id = turn_id
        self.cancel_requested = False
        self._response: Any = None
        self._response_ready = asyncio.Event()
        self._input_ready = asyncio.Event()
        self._events: asyncio.Queue[tuple[str, Any]] = asyncio.Queue()
        self._pending_input: PendingTurnInput | None = None
        self._pending_interaction_key: _InteractionKey | None = None
        self._answer_future: asyncio.Future[Any] | None = None
        self._answered_interactions: dict[_InteractionKey, _AnsweredInteraction] = {}
        self._last_answered_interaction_key: _InteractionKey | None = None
        self._interaction_call_counts: dict[_InteractionKey, int] = {}
        self._steering_lock = asyncio.Lock()
        self._pending_steering: dict[str, PendingSteering] = {}
        self._seen_steering: set[str] = set()
        self._steering_closed = False

    @property
    def pending_input(self) -> PendingTurnInput | None:
        return self._pending_input

    @property
    def response_ready(self) -> asyncio.Event:
        """Event set once the lazy AGY response is attached."""
        return self._response_ready

    def latest_answered_interaction(self) -> dict[str, Any] | None:
        """Return the latest accepted HITL interaction without provider-specific IDs."""
        interaction_key = self._last_answered_interaction_key
        if interaction_key is None:
            return None
        answered = self._answered_interactions.get(interaction_key)
        if answered is None:
            return None
        question, is_multi_select, option_labels = interaction_key
        return {
            "question": question,
            "options": list(option_labels),
            "is_multi_select": is_multi_select,
            "selected_option_indexes": list(answered.selected_option_indexes),
            "freeform_response": answered.freeform_response,
        }

    def answered_interaction_questions(self) -> list[str]:
        """Return distinct HITL questions already answered in this live turn."""
        return [question for question, _is_multi, _options in self._answered_interactions]

    def interaction_call_count(self, question: str) -> int:
        """Return how many real HITL calls used the given question in this turn."""
        return sum(
            count
            for (candidate, _is_multi, _options), count in self._interaction_call_counts.items()
            if candidate == question
        )

    async def input_ready(self) -> dict[str, Any]:
        """Wait until AGY asks a supported user interaction."""
        await self._input_ready.wait()
        if self._pending_input is None:
            return {}
        return self._pending_input.as_payload()

    async def attach_response(self, response: Any) -> None:
        """Attach the lazy AGY response, honoring a racing cancellation."""
        self._response = response
        self._response_ready.set()
        if self.cancel_requested:
            await self._cancel_response(response)

    async def queue_steering(self, steering_id: str, sequence: int, content: str) -> bool:
        """Wake the active runtime for a steering item already persisted by the app."""
        async with self._steering_lock:
            if self._steering_closed:
                return False
            if steering_id in self._seen_steering or steering_id in self._pending_steering:
                return False
            self._pending_steering[steering_id] = PendingSteering(
                id=steering_id,
                sequence=sequence,
                content=content,
            )
            return True

    async def drain_steering(self, *, close_if_empty: bool = False) -> list[PendingSteering]:
        async with self._steering_lock:
            items = sorted(self._pending_steering.values(), key=lambda item: item.sequence)
            self._pending_steering.clear()
            self._seen_steering.update(item.id for item in items)
            if close_if_empty and not items:
                self._steering_closed = True
            return items

    async def has_pending_steering(self) -> bool:
        async with self._steering_lock:
            return bool(self._pending_steering)

    @property
    def steering_closed(self) -> bool:
        return self._steering_closed

    async def _cancel_response(self, response: Any) -> None:
        cancel = getattr(response, "cancel", None)
        if not callable(cancel):
            return
        try:
            await cancel()
        except asyncio.CancelledError:
            # The SDK uses CancelledError for a normal cancellation outcome.
            return
        except Exception:
            # Cancellation is a best-effort provider operation. The durable
            # application outcome remains stopped even if the transport has
            # already disconnected or the SDK reports a late provider error.
            return

    async def cancel(self) -> None:
        """Cancel the live AGY response and unblock a pending interaction."""
        self.cancel_requested = True
        if self._answer_future is not None and not self._answer_future.done():
            self._answer_future.cancel()
        if self._response is not None:
            await self._cancel_response(self._response)

    async def answer(
        self,
        checkpoint_id: str,
        answer: Optional[str] = None,
        *,
        selected_option_ids: Optional[list[str]] = None,
        freeform_response: Optional[str] = None,
    ) -> bool:
        """Deliver a generic answer to the currently blocked interaction."""
        from google.antigravity import types as agy_types

        pending = self._pending_input
        future = self._answer_future
        if pending is None or future is None or future.done():
            return False
        if checkpoint_id != pending.checkpoint_id:
            return False

        selected = selected_option_ids or []
        if (
            not isinstance(selected, list)
            or len(selected) > 20
            or not all(isinstance(item, str) and 0 < len(item) <= 120 for item in selected)
        ):
            return False
        if freeform_response is not None:
            freeform = freeform_response
        elif answer is not None:
            freeform = answer
        else:
            # A selected option and a write-in answer are distinct SDK inputs.
            # Sending the numeric option id as both makes the tool result
            # ambiguous (for example, ``A1: Rapidez, 1``) and can cause the
            # provider to reopen the same checkpoint.
            freeform = ""
        if not isinstance(freeform, str):
            freeform = str(freeform)
        result = agy_types.QuestionHookResult(
            responses=[
                agy_types.QuestionResponse(
                    selected_option_ids=selected or None,
                    freeform_response=freeform[:2_000],
                )
            ]
        )
        if self._pending_interaction_key is not None:
            option_indexes = {
                option["id"]: index for index, option in enumerate(pending.options)
            }
            self._answered_interactions[self._pending_interaction_key] = _AnsweredInteraction(
                selected_option_indexes=tuple(
                    option_indexes[selected_id]
                    for selected_id in selected
                    if selected_id in option_indexes
                ),
                freeform_response=freeform[:2_000],
            )
            self._last_answered_interaction_key = self._pending_interaction_key
        future.set_result(result)
        return True

    async def handle_interaction(
        self,
        interaction_spec: agy_types.AskQuestionInteractionSpec,
    ) -> agy_types.QuestionHookResult:
        """Translate an AGY question into a safe generic checkpoint."""
        from google.antigravity import types as agy_types

        if self.cancel_requested:
            return agy_types.QuestionHookResult(responses=[], cancelled=True)

        questions = getattr(interaction_spec, "questions", []) or []
        first = questions[0] if questions else None
        question = str(getattr(first, "question", "") or "A execução precisa da sua orientação.")[:2_000]
        options: list[dict[str, str]] = []
        # The public HITL contract deliberately stays small and actionable.
        # Provider models may ignore the prompt and generate a long candidate
        # list, so enforce the UI limit at the application boundary.
        for option in (getattr(first, "options", []) or [])[:3]:
            option_id = str(getattr(option, "id", "") or "")[:120]
            text = str(getattr(option, "text", "") or "")[:200]
            if option_id and text:
                options.append({"id": option_id, "label": text})

        interaction_key: _InteractionKey = (
            question,
            bool(getattr(first, "is_multi_select", False)),
            tuple(option["label"] for option in options),
        )
        self._interaction_call_counts[interaction_key] = (
            self._interaction_call_counts.get(interaction_key, 0) + 1
        )
        answered = self._answered_interactions.get(interaction_key)
        if answered is not None:
            selected_option_ids = [
                options[index]["id"] for index in answered.selected_option_indexes
            ]
            return agy_types.QuestionHookResult(
                responses=[
                    agy_types.QuestionResponse(
                        selected_option_ids=selected_option_ids or None,
                        freeform_response=answered.freeform_response,
                    )
                ]
            )

        pending = PendingTurnInput(
            checkpoint_id=f"input-{uuid.uuid4().hex}",
            question=question,
            options=options,
        )
        loop = asyncio.get_running_loop()
        self._pending_input = pending
        self._pending_interaction_key = interaction_key
        self._input_ready.set()
        self._answer_future = loop.create_future()
        if self.cancel_requested:
            self._answer_future.cancel()
        await self._events.put(
            (
                "event",
                AgentEvent(AgentEventType.CHECKPOINT, pending.as_payload()),
            )
        )
        try:
            return await self._answer_future
        except asyncio.CancelledError:
            return agy_types.QuestionHookResult(responses=[], cancelled=True)
        finally:
            self._pending_input = None
            self._pending_interaction_key = None
            self._answer_future = None
            self._input_ready.clear()

    async def publish_event(self, event: AgentEvent) -> None:
        await self._events.put(("event", event))

    async def publish_error(self, error: BaseException) -> None:
        await self._events.put(("error", error))

    async def publish_done(self) -> None:
        await self._events.put(("done", _DONE))

    async def next_event(self) -> tuple[str, Any]:
        return await self._events.get()


class TurnExecutionRegistry:
    """Registry of live controls; intentionally empty after process restart."""

    def __init__(self):
        self._controls: dict[str, TurnControl] = {}

    def register(self, workspace_id: str, turn_id: str) -> TurnControl:
        control = TurnControl(workspace_id, turn_id)
        self._controls[turn_id] = control
        return control

    def get(self, turn_id: str | None) -> TurnControl | None:
        return self._controls.get(turn_id) if turn_id else None

    def find_for_workspace(
        self, workspace_id: str, checkpoint_id: str | None = None
    ) -> TurnControl | None:
        for control in self._controls.values():
            if control.workspace_id != workspace_id:
                continue
            if checkpoint_id is None or control.pending_input and control.pending_input.checkpoint_id == checkpoint_id:
                return control
        return None

    async def cancel(self, turn_id: str) -> bool:
        control = self.get(turn_id)
        if control is None:
            return False
        await control.cancel()
        return True

    async def answer(
        self,
        turn_id: str,
        checkpoint_id: str,
        answer: Optional[str] = None,
        *,
        selected_option_ids: Optional[list[str]] = None,
        freeform_response: Optional[str] = None,
    ) -> bool:
        control = self.get(turn_id)
        if control is None:
            return False
        return await control.answer(
            checkpoint_id,
            answer,
            selected_option_ids=selected_option_ids,
            freeform_response=freeform_response,
        )

    def unregister(self, turn_id: str | None) -> None:
        if turn_id:
            self._controls.pop(turn_id, None)


turn_execution_registry = TurnExecutionRegistry()
