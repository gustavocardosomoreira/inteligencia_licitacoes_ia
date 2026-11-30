import pytest

from google.antigravity import types as agy_types

from app.services.maestro_agui_subagents import (
    MaestroSubagentEventTranslator,
    MaestroSubagentLifecycleHook,
)


async def translated(translator, step):
    return [event async for event in translator.translate(step)]


async def failed(translator, step):
    return [event async for event in translator.translate_subagent_failure(step)]


class HookContext:
    def __init__(self, trajectory_id):
        self.trajectory_id = trajectory_id

    def get_state(self, key):
        return self.trajectory_id if key == "trajectory_id" else None


def invoke_step(*, trajectory="root", index=3, status=agy_types.StepStatus.ACTIVE, call_id=None):
    call_id = call_id or f"{trajectory}:{index}"
    return agy_types.Step(
        id=f"{trajectory}:{index}",
        trajectory_id=trajectory,
        step_index=index,
        type=agy_types.StepType.TOOL_CALL,
        source=agy_types.StepSource.MODEL,
        status=status,
        tool_calls=[
            agy_types.ToolCall(
                id=call_id,
                name=agy_types.BuiltinTools.INVOKE_SUBAGENT,
                args={"name": "deep-document-analysis"},
            )
        ],
    )


def child_step(
    *,
    trajectory="child-1",
    parent="root",
    index=0,
    status=agy_types.StepStatus.ACTIVE,
    delta="child text",
    error="",
):
    return agy_types.Step(
        id=f"{trajectory}:{index}",
        trajectory_id=trajectory,
        parent_trajectory_id=parent,
        depth=1,
        step_index=index,
        type=agy_types.StepType.TEXT_RESPONSE,
        source=agy_types.StepSource.MODEL,
        status=status,
        content_delta=delta,
        error=error,
    )


@pytest.mark.asyncio
async def test_native_subagent_lifecycle_and_child_event_attribution():
    translator = MaestroSubagentEventTranslator(emit_builtin_tool_calls=True)

    parent_events = await translated(translator, invoke_step())
    assert "STEP_STARTED" not in [event.type for event in parent_events]
    assert any(
        event.type == "TOOL_CALL_START" and event.tool_call_id == "root:3"
        for event in parent_events
    )

    child_events = await translated(translator, child_step())
    started = child_events[0]
    assert started.type == "SUBAGENT_STARTED"
    assert started.subagent_run_id == "child-1"
    assert started.parent_tool_call_id == "root:3"
    assert started.parent_subagent_run_id is None
    attributable = [event for event in child_events[1:] if hasattr(event, "subagent_run_id")]
    assert attributable
    assert {event.subagent_run_id for event in attributable} == {"child-1"}

    done_events = await translated(
        translator,
        invoke_step(status=agy_types.StepStatus.DONE),
    )
    assert "SUBAGENT_FINISHED" not in [event.type for event in done_events]

    emitted = []
    hook = MaestroSubagentLifecycleHook(lambda: translator, emitted.append)
    await hook.run(
        HookContext("root"),
        agy_types.StopArgs(trajectory_id="root"),
    )
    assert [event.type for event in emitted].count("SUBAGENT_FINISHED") == 1
    finished = emitted[0]
    assert finished.subagent_run_id == "child-1"
    assert "STEP_FINISHED" not in [event.type for event in done_events]


@pytest.mark.asyncio
async def test_nested_child_links_to_parent_subagent_and_spawning_tool_call():
    translator = MaestroSubagentEventTranslator(emit_builtin_tool_calls=True)
    await translated(translator, invoke_step())
    await translated(translator, child_step())

    nested_invoke = invoke_step(trajectory="child-1", index=7, call_id="child-1:7")
    await translated(translator, nested_invoke)
    nested_events = await translated(
        translator,
        child_step(trajectory="grandchild", parent="child-1"),
    )

    started = nested_events[0]
    assert started.type == "SUBAGENT_STARTED"
    assert started.subagent_run_id == "grandchild"
    assert started.parent_subagent_run_id == "child-1"
    assert started.parent_tool_call_id == "child-1:7"

    emitted = []
    hook = MaestroSubagentLifecycleHook(lambda: translator, emitted.append)
    await hook.run(HookContext("root"), agy_types.StopArgs(trajectory_id="root"))
    assert [event.subagent_run_id for event in emitted] == ["grandchild", "child-1"]


@pytest.mark.asyncio
async def test_child_error_emits_native_error_and_is_not_later_finished():
    translator = MaestroSubagentEventTranslator(emit_builtin_tool_calls=True)
    await translated(translator, invoke_step())

    error_events = await failed(
        translator,
        child_step(status=agy_types.StepStatus.ERROR, delta="", error="child exploded"),
    )
    assert [event.type for event in error_events] == ["SUBAGENT_STARTED", "SUBAGENT_ERROR"]
    assert error_events[-1].subagent_run_id == "child-1"
    assert error_events[-1].message == "child exploded"

    done_events = await translated(
        translator,
        invoke_step(status=agy_types.StepStatus.DONE),
    )
    assert "SUBAGENT_FINISHED" not in [event.type for event in done_events]

    emitted = []
    hook = MaestroSubagentLifecycleHook(lambda: translator, emitted.append)
    await hook.run(
        HookContext("root"),
        agy_types.StopArgs(trajectory_id="root"),
    )
    assert emitted == []


@pytest.mark.asyncio
async def test_close_for_park_does_not_retire_subagent_correlation():
    translator = MaestroSubagentEventTranslator(emit_builtin_tool_calls=True)
    await translated(translator, invoke_step())

    boundary = [event async for event in translator.close()]
    assert "SUBAGENT_FINISHED" not in [event.type for event in boundary]

    child_events = await translated(translator, child_step())
    started = next(event for event in child_events if event.type == "SUBAGENT_STARTED")
    assert started.parent_tool_call_id == "root:3"

    done_events = await translated(
        translator,
        invoke_step(status=agy_types.StepStatus.DONE),
    )
    assert "SUBAGENT_FINISHED" not in [event.type for event in done_events]

    emitted = []
    hook = MaestroSubagentLifecycleHook(lambda: translator, emitted.append)
    await hook.run(
        HookContext("root"),
        agy_types.StopArgs(trajectory_id="root"),
    )
    assert [event.type for event in emitted].count("SUBAGENT_FINISHED") == 1
