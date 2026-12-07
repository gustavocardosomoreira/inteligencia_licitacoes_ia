"""Product AG-UI route contracts on an isolated database and local harness."""
import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.models import Base
from app.db.workspace_models import Workspace, WorkspaceConversation
from app.db.session import get_db
from app.api.execution_dependencies import get_authorization_policy
from app.workspace_core import AuthorizationDenied, PermitAllAuthorizationPolicy


@pytest.fixture
def product(tmp_path):
    from app.api.agui_endpoints import create_product_agui_router
    from app.services.maestro_agui_runtime import MaestroAguiRuntime
    from app.services.maestro_agent import MaestroAgentService
    from tests.test_maestro_agui_bridge import LocalRouter

    engine = create_engine(f"sqlite:///{tmp_path / 'product.db'}")
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine)
    with sessions() as db:
        db.add_all([Workspace(id="w", descricao_necessidade="demo", criterios_json="{}"),
                    Workspace(id="other", descricao_necessidade="other", criterios_json="{}")])
        db.add(WorkspaceConversation(id="c", workspace_id="w", sdk_storage_path=str(tmp_path / "history")))
        db.commit()
    router = LocalRouter()
    runtime = MaestroAguiRuntime(service_factory=lambda **kw: MaestroAgentService(llm=router, **kw),
                                 app_data_dir=str(tmp_path / "home"))
    from app.api.workspace_endpoints import router as workspace_router

    app = FastAPI()
    app.state.maestro_agui_runtime = runtime
    app.include_router(workspace_router)
    app.include_router(create_product_agui_router())
    app.router.add_event_handler("shutdown", runtime.close)

    def db_dependency():
        with sessions() as db:
            yield db

    app.dependency_overrides[get_db] = db_dependency
    with TestClient(app) as client:
        yield client, router, app, sessions
    engine.dispose()


def payload(text="hello", message_id="u1", **config):
    return {"threadId": "c", "runId": message_id, "messages": [{"role": "user", "id": message_id, "content": text}],
            "forwardedProps": {"runConfig": {"workspace_id": "w", "conversation_id": "c",
                 "client_message_id": message_id, "candidate_ids": [], **config}}}


BASE = "/api/workspace/w/conversations/c/agui"


def events(response):
    assert response.status_code == 200, response.text
    return [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")]


def test_cold_product_runtime_is_shared_by_history_and_next_run(product, monkeypatch):
    from unittest.mock import Mock
    from app.services import maestro_agui_runtime

    client, _, app, _ = product
    runtime = app.state.maestro_agui_runtime
    app.state.maestro_agui_runtime = None
    factory = Mock(wraps=maestro_agui_runtime.MaestroAguiRuntime, return_value=runtime)
    monkeypatch.setattr(maestro_agui_runtime, "MaestroAguiRuntime", factory)
    assert client.get(BASE + "/history").json()["messages"] == []
    assert events(client.post(BASE + "/run", json=payload()))[-1]["type"] == "RUN_FINISHED"
    assert client.get(BASE + "/history").json()["messages"][-1]["role"] == "assistant"
    assert app.state.maestro_agui_runtime is runtime
    factory.assert_called_once_with()


def test_scope_and_references_are_validated_before_starting_agent(product):
    client, router, app, _ = product
    assert client.post(BASE.replace("/w/", "/other/") + "/run", json=payload(workspace_id="other")).status_code == 404
    assert client.post(BASE + "/run", json=payload(workspace_id="other")).status_code == 400
    assert client.post(BASE + "/run", json=payload(candidate_ids=[99999])).status_code == 404
    assert client.post(BASE + "/run", json=payload(investigation_id="missing")).status_code == 404

    class Deny(PermitAllAuthorizationPolicy):
        def authorize(self, context, **kw):
            raise AuthorizationDenied("denied")

    app.dependency_overrides[get_authorization_policy] = Deny
    assert client.get(BASE + "/history").status_code == 403
    assert client.post(BASE + "/run", json=payload()).status_code == 403
    assert client.post(BASE + "/runs/u1/cancel").status_code == 403
    assert not router.calls


def test_completed_history_and_new_turn_use_durable_identity_and_fresh_product_context(product):
    client, router, _, sessions = product
    assert client.get(BASE + "/history").json() == {"threadId": "c", "messages": [], "running": False}
    assert events(client.post(BASE + "/run", json=payload()))[-1]["type"] == "RUN_FINISHED"
    with sessions() as db:
        identity = db.get(WorkspaceConversation, "c").sdk_conversation_id
        assert identity
        db.get(Workspace, "w").maestro_instructions = "NEW PRODUCT INSTRUCTION"
        db.commit()
    snapshot = client.get(BASE + "/history").json()
    assert [m["content"] for m in snapshot["messages"] if m["role"] == "user"] == ["hello"]
    second = payload("second", "u2")
    second["messages"] = snapshot["messages"] + second["messages"]
    assert events(client.post(BASE + "/run", json=second))[-1]["type"] == "RUN_FINISHED"
    assert len(router.calls) == 2
    assert "NEW PRODUCT INSTRUCTION" in str(router.calls[-1])
    with sessions() as db:
        assert db.get(WorkspaceConversation, "c").sdk_conversation_id == identity
    snapshot = client.get(BASE + "/history").json()
    assert [m["content"] for m in snapshot["messages"] if m["role"] == "user"] == ["hello", "second"]


def test_frontend_tool_parks_resumes_and_accepts_only_pending_result(product):
    client, router, _, sessions = product

    async def tool_then_reply(messages, **kwargs):
        router.calls.append(messages)
        if len(router.calls) == 1:
            yield {"choices": [{"delta": {"role": "assistant", "tool_calls": [{
                "index": 0, "id": "choose-1", "type": "function", "function": {
                    "name": "choose", "arguments": '{"value":"x"}'}}]}, "finish_reason": "tool_calls"}]}
        else:
            yield {"choices": [{"delta": {"role": "assistant", "content": "chosen"}, "finish_reason": "stop"}]}

    router.astream_raw = tool_then_reply
    first = payload()
    first["tools"] = [{"name": "choose", "description": "Choose a value", "parameters": {
        "type": "object", "properties": {"value": {"type": "string"}}, "required": ["value"]}}]
    initial = events(client.post(BASE + "/run", json=first))
    assert initial[-1]["type"] == "RUN_FINISHED", initial
    call = next(e for e in initial if e["type"] == "TOOL_CALL_START" and e["toolCallName"] == "choose")
    assert client.get(BASE + "/history").status_code == 409
    changed = {**first, "runId": "changed", "forwardedProps": {"runConfig": {
        **first["forwardedProps"]["runConfig"], "candidate_ids": [999]}}}
    assert client.post(BASE + "/run", json=changed).status_code == 409
    assert client.post(BASE + "/run", json=payload("new", "new")).status_code == 409
    resumed = {**first, "runId": "resume", "messages": [*first["messages"],
        {"id": "bogus", "role": "tool", "toolCallId": "unknown", "content": "bad"},
        {"id": "accepted", "role": "tool", "toolCallId": call["toolCallId"], "content": '"yes"'}]}
    done = events(client.post(BASE + "/run", json=resumed))
    assert done[-1]["type"] == "RUN_FINISHED", done
    assert "yes" in str(router.calls[-1])
    assert "bad" not in str(router.calls[-1])
    snapshot = client.get(BASE + "/history")
    assert snapshot.status_code == 200, snapshot.text
    assert not [m for m in snapshot.json()["messages"] if m["role"] == "tool"]
    assert client.post(BASE + "/runs/u1/cancel").status_code == 404
def test_parked_cancel_releases_runtime_and_history(product):
    client, router, _, _ = product

    async def tool_then_reply(messages, **kwargs):
        router.calls.append(messages)
        if len(router.calls) == 1:
            yield {"choices": [{"delta": {"role": "assistant", "tool_calls": [{
                "index": 0, "id": "choose-1", "type": "function", "function": {
                    "name": "choose", "arguments": "{}"}}]}, "finish_reason": "tool_calls"}]}
        else:
            yield {"choices": [{"delta": {"role": "assistant", "content": "next"}, "finish_reason": "stop"}]}

    router.astream_raw = tool_then_reply
    first = payload()
    first["tools"] = [{"name": "choose", "description": "Choose", "parameters": {
        "type": "object", "properties": {}}}]
    initial = events(client.post(BASE + "/run", json=first))
    assert initial[-1]["type"] == "RUN_FINISHED", initial
    assert client.get(BASE + "/history").status_code == 409
    assert client.post(BASE + "/runs/wrong/cancel").status_code == 404
    assert client.post(BASE + "/runs/u1/cancel").json() == {"cancelled": True}
    assert client.post(BASE + "/runs/u1/cancel").status_code == 404
    assert events(client.post(BASE + "/run", json=payload("next", "u2")))[-1]["type"] == "RUN_FINISHED"
    snapshot = client.get(BASE + "/history")
    assert snapshot.status_code == 200, snapshot.text
    assert [m["content"] for m in snapshot.json()["messages"] if m["role"] == "user"] == ["hello", "next"]


def test_identical_frontend_calls_across_turns_resume_without_reload_sidecar(product):
    client, router, _, _ = product

    async def tool_then_reply(messages, **kwargs):
        router.calls.append(messages)
        if len(router.calls) % 2:
            yield {"choices": [{"delta": {"role": "assistant", "tool_calls": [{
                "index": 0, "id": f"choose-{len(router.calls)}", "type": "function", "function": {
                    "name": "choose", "arguments": "{}"}}]}, "finish_reason": "tool_calls"}]}
        else:
            yield {"choices": [{"delta": {"role": "assistant", "content": "chosen"}, "finish_reason": "stop"}]}

    router.astream_raw = tool_then_reply
    for i in range(2):
        first = payload(f"choose {i}", f"user-{i}")
        first["tools"] = [{"name": "choose", "description": "Choose", "parameters": {
            "type": "object", "properties": {}}}]
        initial = events(client.post(BASE + "/run", json=first))
        call = next(e for e in initial if e["type"] == "TOOL_CALL_START" and e["toolCallName"] == "choose")
        answer = {"id": f"answer-{i}", "role": "tool", "toolCallId": call["toolCallId"], "content": str(i)}
        resumed = {**first, "runId": f"resume-{i}", "messages": [*first["messages"], answer]}
        assert events(client.post(BASE + "/run", json=resumed))[-1]["type"] == "RUN_FINISHED"
        assert str(i) in str(router.calls[-1])
        snapshot = client.get(BASE + "/history")
        assert snapshot.status_code == 200, snapshot.text
        assert not [m for m in snapshot.json()["messages"] if m["role"] == "tool"]
        assert [m["content"] for m in snapshot.json()["messages"] if m["role"] == "user"] == [
            f"choose {j}" for j in range(i + 1)
        ]

def test_native_question_resume_and_domain_tool_stays_live_protocol_state(product):
    client, router, _, _ = product

    async def question_then_lookup(messages, **kwargs):
        router.calls.append(messages)
        n = len(router.calls)
        if n <= 2:
            name = "ask_question" if n == 1 else "listar_fontes_referenciais"
            args = {"Questions": [{"Question": "Choose the demo option.", "Options": ["Alpha", "Beta"], "IsMultiSelect": False}]} if n == 1 else {}
            yield {"choices": [{"delta": {"role": "assistant", "tool_calls": [{
                "index": 0, "id": f"call-{n}", "type": "function", "function": {
                    "name": name, "arguments": json.dumps(args)}}]}, "finish_reason": "tool_calls"}]}
        else:
            yield {"choices": [{"delta": {"role": "assistant", "content": "completed"}, "finish_reason": "stop"}]}

    router.astream_raw = question_then_lookup
    first = payload("question")
    initial = events(client.post(BASE + "/run", json=first))
    assert initial[-1]["type"] == "RUN_FINISHED", initial
    interrupt = initial[-1]["outcome"]["interrupts"][0]
    assert interrupt["reason"] == "ask_question"
    assert client.get(BASE + "/history").status_code == 409
    resumed = {**first, "runId": "question-resume", "resume": [
        {"interruptId": interrupt["id"], "status": "resolved", "payload": "Alpha"}]}
    done = events(client.post(BASE + "/run", json=resumed))
    assert done[-1]["type"] == "RUN_FINISHED", done
    assert "Alpha" in str(router.calls[1])
    call = next(e for e in done if e["type"] == "TOOL_CALL_START" and e["toolCallName"] == "listar_fontes_referenciais")
    result = next(e for e in done if e["type"] == "TOOL_CALL_RESULT" and e["toolCallId"] == call["toolCallId"])
    assert result["content"]
    snapshot = client.get(BASE + "/history")
    assert snapshot.status_code == 200, snapshot.text
    assert not [m for m in snapshot.json()["messages"] if m["role"] == "tool"]
    assert [m["content"] for m in snapshot.json()["messages"] if m["role"] == "assistant"] == ["completed"]


def test_delete_blocks_active_and_parked_native_runs_then_allows_cancelled_conversation(product):
    import asyncio
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event

    client, router, _, sessions = product
    entered, release = Event(), Event()

    async def tool_after_wait(messages, **kwargs):
        entered.set()
        await asyncio.to_thread(release.wait, 15)
        yield {"choices": [{"delta": {"role": "assistant", "tool_calls": [{
            "index": 0, "id": "choose-1", "type": "function", "function": {
                "name": "choose", "arguments": "{}"}}]}, "finish_reason": "tool_calls"}]}

    router.astream_raw = tool_after_wait
    first = payload()
    first["tools"] = [{"name": "choose", "description": "Choose",
                       "parameters": {"type": "object", "properties": {}}}]
    path = BASE.removesuffix("/agui")
    with ThreadPoolExecutor(max_workers=1) as pool:
        pending = pool.submit(client.post, BASE + "/run", json=first)
        try:
            assert entered.wait(15)
            assert client.delete(path).status_code == 409
        finally:
            release.set()
        assert events(pending.result(timeout=30))[-1]["type"] == "RUN_FINISHED"
    assert client.delete(path).status_code == 409
    with sessions() as db:
        assert db.get(WorkspaceConversation, "c") is not None
    assert client.post(BASE + "/runs/u1/cancel").status_code == 200
    assert client.delete(path).status_code == 200
    assert client.post(BASE + "/run", json=payload("after delete", "u2")).status_code == 404
    with sessions() as db:
        assert db.get(WorkspaceConversation, "c") is None


def test_evaluation_capture_uses_cold_native_history_without_replaying_prompt(product, monkeypatch, tmp_path):
    from app.price_research.evaluation_export import capture_evaluation_packet_payload
    from app.services import maestro_agui_runtime
    from app.services.maestro_agent import MaestroAgentService
    from app.services.candidate_decision_service import CandidateDecisionService
    from app.workspace_core.referential import ReferentialRevisionService

    client, router, _, sessions = product

    async def reply(messages, **kwargs):
        router.calls.append(messages)
        text = "first answer" if len(router.calls) == 1 else "second answer"
        yield {"choices": [{"delta": {"role": "assistant", "content": text}, "finish_reason": "stop"}]}

    router.astream_raw = reply
    assert events(client.post(BASE + "/run", json=payload()))[-1]["type"] == "RUN_FINISHED"
    snapshot = client.get(BASE + "/history").json()
    first_user_id = next(m["id"] for m in snapshot["messages"] if m["role"] == "user")
    assert events(client.post(BASE + "/run", json=payload("second", "u2")))[-1]["type"] == "RUN_FINISHED"

    runtime_class = maestro_agui_runtime.MaestroAguiRuntime
    monkeypatch.setattr(maestro_agui_runtime, "MaestroAguiRuntime",
        lambda: runtime_class(service_factory=lambda **kw: MaestroAgentService(llm=router, **kw),
                              app_data_dir=str(tmp_path / "home")))
    with sessions() as db:
        workspace = db.get(Workspace, "w")
        workspace.criterios_json = json.dumps({"entry_reference": {"itens": [
            {"numero": "1", "descricao": "demo", "unidade": "UN", "quantidade": 1}]}})
        db.commit()
        ReferentialRevisionService(CandidateDecisionService()).confirm_revision(db, "w", "rev-1", actor="test")
        common = dict(workspace_id="w", case_id="case", run_id="eval-run", conversation_id="c")
        assert capture_evaluation_packet_payload(db, **common)["final_answer"] == "second answer"
        assert capture_evaluation_packet_payload(db, **common, turn_id=first_user_id)["final_answer"] == "first answer"
    assert len(router.calls) == 2
