from types import SimpleNamespace

import pytest
from ag_ui.core import RunAgentInput
from google.antigravity import types as agy

from app.services.maestro_agui_history import (
    HistoryMismatch,
    completed_final_answer,
    project_completed_history,
)


def step(**kwargs):
    return agy.Step(**kwargs)


def test_completed_history_uses_only_agy_public_text_and_reasoning():
    conversation = SimpleNamespace(is_idle=True, history=[
        step(id="u", type="TEXT_RESPONSE", source="USER", content="find alpha"),
        step(id="r", type="THINKING", source="MODEL", thinking="checking"),
        step(id="tool", type="TOOL_CALL", source="MODEL", tool_calls=[
            agy.ToolCall(id="sdk-call", name="lookup", args={"q": "alpha"}),
        ]),
        step(id="child", type="TEXT_RESPONSE", source="MODEL", target="TARGET_USER",
             parent_trajectory_id="root", content="child internals"),
        step(id="hidden", type="TEXT_RESPONSE", source="MODEL", content="internal"),
        step(id="a", type="TEXT_RESPONSE", source="MODEL", target="TARGET_USER", content="found"),
    ])

    result = project_completed_history(conversation, "conversation")

    assert result == {
        "threadId": "conversation",
        "running": False,
        "messages": [
            {"id": "u", "role": "user", "content": "find alpha"},
            {"id": "r", "role": "reasoning", "content": "checking"},
            {"id": "a", "role": "assistant", "content": "found"},
        ],
    }


def test_completed_history_remains_valid_agui_input_without_tool_sidecar():
    conversation = SimpleNamespace(is_idle=True, history=[
        step(id="u", type="TEXT_RESPONSE", source="USER", content="question"),
        step(id="reason", type="THINKING", source="MODEL", thinking="checking"),
        step(id="reply", type="TEXT_RESPONSE", source="MODEL", target="TARGET_USER", content="answer"),
    ])
    snapshot = project_completed_history(conversation, "conversation")

    validated = RunAgentInput.model_validate({
        "threadId": snapshot["threadId"], "runId": "next", "messages": snapshot["messages"],
        "tools": [], "context": [], "state": {}, "forwardedProps": {},
    })

    assert [message.role for message in validated.messages] == ["user", "reasoning", "assistant"]


def test_active_history_is_not_reported_as_completed():
    with pytest.raises(HistoryMismatch, match="not idle"):
        project_completed_history(SimpleNamespace(history=[], is_idle=False), "conversation")


def test_duplicate_public_message_id_is_rejected():
    conversation = SimpleNamespace(is_idle=True, history=[
        step(id="same", type="TEXT_RESPONSE", source="USER", content="question"),
        step(id="same", type="TEXT_RESPONSE", source="MODEL", target="TARGET_USER", content="answer"),
    ])
    with pytest.raises(HistoryMismatch, match="Duplicate"):
        project_completed_history(conversation, "conversation")


def test_final_answer_uses_only_completed_root_text_in_selected_native_turn():
    conversation = SimpleNamespace(is_idle=True, history=[
        step(id="u1", type="TEXT_RESPONSE", source="USER", content="first"),
        step(id="a1", type="TEXT_RESPONSE", source="MODEL", target="TARGET_USER",
             status="DONE", is_complete_response=True, content="first answer"),
        step(id="u2", type="TEXT_RESPONSE", source="USER", content="second"),
        step(id="child", parent_trajectory_id="root", type="TEXT_RESPONSE", source="MODEL",
             target="TARGET_USER", is_complete_response=True, content="child answer"),
        step(id="partial", type="TEXT_RESPONSE", source="MODEL", target="TARGET_USER",
             status="CANCELED", is_complete_response=False, content="partial"),
    ])
    assert completed_final_answer(conversation) is None
    assert completed_final_answer(conversation, "u1") == "first answer"
    with pytest.raises(HistoryMismatch, match="no authoritative"):
        completed_final_answer(conversation, "legacy-turn")
    conversation.history.append(step(id="a2", type="TEXT_RESPONSE", source="MODEL",
        target="TARGET_USER", status="DONE", is_complete_response=True, content="second answer"))
    assert completed_final_answer(conversation) == "second answer"
    assert completed_final_answer(conversation, "u2") == "second answer"
    conversation.is_idle = False
    with pytest.raises(HistoryMismatch, match="not idle"):
        completed_final_answer(conversation)
