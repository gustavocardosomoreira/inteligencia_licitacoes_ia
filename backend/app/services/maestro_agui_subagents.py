"""Native AG-UI subagent semantics for Antigravity child trajectories.

The official Antigravity adapter already owns ordinary step translation.  This
extension only adds the AG-UI subagent lifecycle that adapter 0.2.1 does not
yet expose, while delegating every ordinary event to its public
``EventTranslator``.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import AsyncGenerator, Callable

from ag_ui.core import (
    BaseEvent,
    SubagentErrorEvent,
    SubagentFinishedEvent,
    SubagentStartedEvent,
)
from ag_ui_antigravity import EventTranslator
from google.antigravity import hooks as agy_hooks
from google.antigravity import types as agy_types


@dataclass
class _ChildRun:
    run_id: str
    parent_tool_call_id: str
    name: str
    parent_subagent_run_id: str | None = None
    parent_message_id: str | None = None
    terminal: bool = False


@dataclass
class _Invocation:
    tool_call_id: str
    name: str
    parent_message_id: str | None = None
    children: set[str] = field(default_factory=set)


class MaestroSubagentEventTranslator(EventTranslator):
    """Decorate the public adapter translator with native AG-UI child runs."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._maestro_invocations: dict[str, _Invocation] = {}
        self._maestro_children: dict[str, _ChildRun] = {}

    @staticmethod
    def _tool_name(call: agy_types.ToolCall) -> str:
        return call.name.value if hasattr(call.name, "value") else str(call.name)

    @classmethod
    def _invoke_call(cls, step: agy_types.Step) -> agy_types.ToolCall | None:
        for call in step.tool_calls:
            if cls._tool_name(call) == agy_types.BuiltinTools.INVOKE_SUBAGENT.value:
                return call
        return None

    @staticmethod
    def _invocation_name(call: agy_types.ToolCall, trajectory_id: str) -> str:
        args = call.args if isinstance(call.args, dict) else {}
        for key in ("name", "subagent", "subagent_name", "agent", "agent_name"):
            value = args.get(key)
            if isinstance(value, str) and value:
                return value
        subagents = args.get("Subagents") or args.get("subagents")
        if isinstance(subagents, list) and len(subagents) == 1 and isinstance(subagents[0], dict):
            item = subagents[0]
            for key in ("TypeName", "typeName", "name"):
                value = item.get(key)
                if isinstance(value, str) and value:
                    return value
        return f"subagent:{trajectory_id}"

    @staticmethod
    def _attributed(event: BaseEvent, run_id: str) -> BaseEvent:
        if "subagent_run_id" not in getattr(type(event), "model_fields", {}):
            return event
        return event.model_copy(update={"subagent_run_id": run_id})

    def _register_invocation(self, step: agy_types.Step, call: agy_types.ToolCall) -> _Invocation:
        trajectory_id = step.trajectory_id or (step.id.split(":", 1)[0] if step.id else "")
        # Local Antigravity supplies a stable call id for built-ins.  Keep the
        # same fallback deterministic when a test/custom connection omits it so
        # the parentToolCallId is exactly the id the base translator will emit.
        if not call.id:
            call.id = step.id or f"{trajectory_id}:{step.step_index}"
        invocation = self._maestro_invocations.get(trajectory_id)
        if invocation is None or invocation.tool_call_id != call.id:
            invocation = _Invocation(
                tool_call_id=call.id,
                name=self._invocation_name(call, trajectory_id),
            )
            self._maestro_invocations[trajectory_id] = invocation
        return invocation

    def _child_for(self, step: agy_types.Step) -> tuple[_ChildRun | None, bool]:
        trajectory_id = step.trajectory_id or (step.id.split(":", 1)[0] if step.id else "")
        if not trajectory_id or not step.parent_trajectory_id:
            return None, False
        child = self._maestro_children.get(trajectory_id)
        if child is not None:
            return child, False
        invocation = self._maestro_invocations.get(step.parent_trajectory_id)
        if invocation is None:
            return None, False
        parent_child = self._maestro_children.get(step.parent_trajectory_id)
        child = _ChildRun(
            run_id=trajectory_id,
            parent_tool_call_id=invocation.tool_call_id,
            name=invocation.name,
            parent_subagent_run_id=parent_child.run_id if parent_child else None,
            parent_message_id=invocation.parent_message_id,
        )
        self._maestro_children[trajectory_id] = child
        invocation.children.add(trajectory_id)
        return child, True

    @staticmethod
    def _started(child: _ChildRun) -> SubagentStartedEvent:
        return SubagentStartedEvent(
            type="SUBAGENT_STARTED",
            subagent_run_id=child.run_id,
            name=child.name,
            parent_subagent_run_id=child.parent_subagent_run_id,
            parent_tool_call_id=child.parent_tool_call_id,
            parent_message_id=child.parent_message_id,
        )

    def finish_active_subagents(self) -> list[SubagentFinishedEvent]:
        """Close native child runs when AGY reports the root trajectory fully idle."""

        def depth(child: _ChildRun) -> int:
            current = child
            seen: set[str] = set()
            result = 0
            while current.parent_subagent_run_id and current.parent_subagent_run_id not in seen:
                seen.add(current.parent_subagent_run_id)
                parent = self._maestro_children.get(current.parent_subagent_run_id)
                if parent is None:
                    break
                result += 1
                current = parent
            return result

        active = [child for child in self._maestro_children.values() if not child.terminal]
        active.sort(key=depth, reverse=True)
        events = []
        for child in active:
            child.terminal = True
            events.append(
                SubagentFinishedEvent(
                    type="SUBAGENT_FINISHED",
                    subagent_run_id=child.run_id,
                )
            )
        self._maestro_invocations.clear()
        self._maestro_children.clear()
        return events

    async def translate(self, step: agy_types.Step) -> AsyncGenerator[BaseEvent, None]:
        invoke = self._invoke_call(step)
        invocation = None
        if invoke is not None:
            invocation = self._register_invocation(step, invoke)

        child, is_new_child = self._child_for(step)
        if is_new_child and child is not None:
            yield self._started(child)

        async for event in super().translate(step):
            # Adapter 0.2.1 models subagents as STEP_* brackets.  Native AG-UI
            # SUBAGENT_* replaces those brackets rather than duplicating them.
            if event.type in {"STEP_STARTED", "STEP_FINISHED"}:
                continue
            if invocation is not None and event.type == "TOOL_CALL_START":
                if getattr(event, "tool_call_id", None) == invocation.tool_call_id:
                    invocation.parent_message_id = getattr(event, "parent_message_id", None)
            yield self._attributed(event, child.run_id) if child is not None else event

    async def translate_subagent_failure(
        self, step: agy_types.Step
    ) -> AsyncGenerator[BaseEvent, None]:
        """Translate a failing child before the adapter turns it into RUN_ERROR."""
        child, is_new_child = self._child_for(step)
        if child is not None:
            if is_new_child:
                yield self._started(child)
            if not child.terminal:
                child.terminal = True
                yield SubagentErrorEvent(
                    type="SUBAGENT_ERROR",
                    subagent_run_id=child.run_id,
                    message=step.error or "Antigravity child trajectory failed",
                    code="ANTIGRAVITY_STEP_ERROR",
                )
            return

        invoke = self._invoke_call(step)
        if invoke is None:
            return
        invocation = self._maestro_invocations.pop(step.trajectory_id, None)
        if invocation is None:
            return
        for child_id in tuple(invocation.children):
            active = self._maestro_children.get(child_id)
            if active is None or active.terminal:
                continue
            active.terminal = True
            yield SubagentErrorEvent(
                type="SUBAGENT_ERROR",
                subagent_run_id=active.run_id,
                message=step.error or "Antigravity subagent invocation failed",
                code="ANTIGRAVITY_STEP_ERROR",
            )

    async def close(self) -> AsyncGenerator[BaseEvent, None]:
        # close() is also called when an AG-UI run parks while the underlying
        # Antigravity turn remains alive.  Flush ordinary adapter blocks but do
        # not retire native child correlation at that transport boundary.
        async for event in super().close():
            if event.type not in {"STEP_STARTED", "STEP_FINISHED"}:
                yield event


class MaestroSubagentLifecycleHook(agy_hooks.StopHook):
    """Close native AG-UI child runs at AGY's public fully-idle boundary."""

    def __init__(
        self,
        translator: Callable[[], MaestroSubagentEventTranslator | None],
        emit: Callable[[BaseEvent], None],
    ):
        self._translator = translator
        self._emit = emit

    async def run(
        self,
        context: agy_hooks.HookContext,
        data: agy_types.StopArgs,
    ) -> agy_types.StopHookResult | None:
        translator = self._translator()
        if translator is None:
            return
        for event in translator.finish_active_subagents():
            self._emit(event)
        # None means ALLOW_STOP unless a later StopHook requests continuation.
        return None
