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
def product(tmp_path, monkeypatch):
    from app.api.agui_endpoints import create_product_agui_router
    from app.core.config import settings
    from app.investigation import progress_persistence
    from app.services.maestro_agui_runtime import MaestroAguiRuntime
    from app.services.maestro_agent import MaestroAgentService
    from tests.test_maestro_agui_bridge import LocalRouter

    monkeypatch.setattr(settings, "AGY_STORAGE_DIR", str(tmp_path / "agy"))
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
    assert client.post(BASE + "/run", json=payload("Verifique @candidate-99999")).status_code == 404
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


def test_analysis_criteria_are_shared_by_conversations_and_frozen_on_resume(product):
    from jsonschema import Draft202012Validator

    from app.domain.maestro_tool_schema import tool_schema
    from app.services.candidate_decision_service import CandidateDecisionService
    from app.workspace_core.referential import ReferentialRevisionService
    from tests.test_maestro_agui_bridge import SubagentRouter

    client, router, _, sessions = product
    workspace = "/api/workspace/w"
    criteria = workspace + "/analysis-criteria"
    with sessions() as db:
        ReferentialRevisionService(CandidateDecisionService()).confirm_initial(db, "w", actor="fixture")
    revisions = client.get(workspace + "/referential-revisions").json()
    created = client.post(workspace + "/conversations", json={"title": "Conversa B"})
    assert created.status_code == 201, created.text
    second_id = created.json()["id"]
    second_base = f"{workspace}/conversations/{second_id}/agui"
    first_text = "Elevadores: aceitar até cinco paradas."
    next_text = "Elevadores: aceitar até seis paradas."

    def second_payload(message, message_id):
        request = payload(message, message_id, conversation_id=second_id)
        request["threadId"] = second_id
        return request

    def snapshot(messages):
        system = next(message.content for message in messages if message.type == "system")
        return json.loads(system.split("<MaestroTurnSnapshot>", 1)[1].split("</MaestroTurnSnapshot>", 1)[0])

    def reply(text):
        return {"choices": [{"delta": {"role": "assistant", "content": text}, "finish_reason": "stop"}]}

    def result(stream, tool_name):
        assert stream[-1]["type"] == "RUN_FINISHED", json.dumps(stream, ensure_ascii=False)
        start = next(event for event in stream if event.get("toolCallName") == tool_name)
        content = next(event["content"] for event in stream if event["type"] == "TOOL_CALL_RESULT"
                       and event["toolCallId"] == start["toolCallId"])
        output = json.loads(content)
        Draft202012Validator(tool_schema(tool_name, "output")).validate(output)
        return output

    seen = []

    async def model(messages, **kwargs):
        admitted = snapshot(messages)["analysis_criteria"]
        user_text = [message.content for message in messages if message.type == "human"][-1]
        seen.append(admitted)
        if messages[-1].type == "tool":
            if "Daqui em diante" in user_text:
                # AGY wraps the JSON payload in a model-facing tool transcript.
                content = messages[-1].content
                receipt, _ = json.JSONDecoder().raw_decode(content[content.index("{"):])
                row = receipt["dados"]
                yield reply(f"Salvei a versão {row['version']}. {row['text']}")
            else:
                yield reply(f"Usei a versão {admitted['version']}. {admitted['text']}")
        elif "Daqui em diante" in user_text:
            text = first_text if "cinco" in user_text else next_text
            yield SubagentRouter.tool(
                "criterios_analise_salvar", {"texto": text, "versao_esperada": admitted["version"]},
                f"save-{admitted['version']}",
            )
        elif "Se fosse" in user_text:
            yield SubagentRouter.tool("ask_question", {"Questions": [{
                "Question": "Qual escopo você quer testar?",
                "Options": ["Só neste caso", "Nesta simulação inteira"], "IsMultiSelect": False,
            }]}, "scope")
        else:
            yield SubagentRouter.tool("criterios_analise_consultar", {"versao": 1}, "old-criteria")

    router.astream_raw = model
    initial = client.get(criteria)
    assert initial.status_code == 200, initial.text
    assert initial.json()["version"] == 0
    first = events(client.post(BASE + "/run", json=payload("Daqui em diante, aceite cinco paradas.")))
    saved = result(first, "criterios_analise_salvar")
    assert saved["recibo"] == {"alterado": True}
    assert saved["dados"] == client.get(criteria).json()
    assert (saved["dados"]["version"], saved["dados"]["text"], saved["dados"]["referential_revision"]) == (
        1, first_text, "rev-1",
    )
    assert seen[0] == seen[1] == {"version": 0, "text": ""}
    assert f"Salvei a versão 1. {first_text}" in client.get(BASE + "/history").text

    hold_request = second_payload("Se fosse outro caso, o que mudaria?", "b1")
    parked = events(client.post(second_base + "/run", json=hold_request))
    interrupt = parked[-1]["outcome"]["interrupts"][0]
    assert interrupt["reason"] == "ask_question"
    assert seen[-1] == {"version": 1, "text": first_text}
    assert client.get(criteria).json() == saved["dados"]

    update = events(client.post(BASE + "/run", json=payload("Daqui em diante, aceite seis paradas.", "u2")))
    updated = result(update, "criterios_analise_salvar")["dados"]
    assert (updated["version"], updated["text"]) == (2, next_text)
    assert seen[-2:] == [{"version": 1, "text": first_text}] * 2

    resumed = {**hold_request, "runId": "resume-b1", "resume": [
        {"interruptId": interrupt["id"], "status": "resolved", "payload": "Só neste caso"},
    ]}
    assert events(client.post(second_base + "/run", json=resumed))[-1]["type"] == "RUN_FINISHED"
    assert seen[-1] == {"version": 1, "text": first_text}
    assert client.get(criteria).json() == updated

    read = events(client.post(second_base + "/run", json=second_payload("Consulte a versão anterior.", "b2")))
    assert result(read, "criterios_analise_consultar")["dados"] == saved["dados"]
    assert seen[-2:] == [{"version": 2, "text": next_text}] * 2
    assert client.get(criteria + "/1").json() == saved["dados"]
    assert client.get(workspace + "/referential-revisions").json() == revisions

    switched = client.patch(workspace + "/capability", json={"modo_operacao": "benchmarking"})
    assert switched.status_code == 200, switched.text
    benchmark_snapshots = []

    async def benchmark_model(messages, **kwargs):
        benchmark_snapshots.append(snapshot(messages))
        yield reply("Quais condições contratuais são mais comuns?")

    router.astream_raw = benchmark_model
    benchmark = events(client.post(second_base + "/run", json=second_payload("Liste perguntas de benchmarking.", "b3")))
    assert benchmark[-1]["type"] == "RUN_FINISHED", benchmark[-1]
    assert benchmark_snapshots and all("analysis_criteria" not in packet for packet in benchmark_snapshots)
    assert client.get(criteria).json() == updated


def test_analysis_criteria_api_preserves_winner_across_conflict_retry_and_denial(product):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    from app.services.candidate_decision_service import CandidateDecisionService
    from app.workspace_core.referential import ReferentialRevisionService
    from tests.test_maestro_agui_bridge import SubagentRouter

    client, router, app, sessions = product
    criteria = "/api/workspace/w/analysis-criteria"
    with sessions() as db:
        referentials = ReferentialRevisionService(CandidateDecisionService())
        referentials.confirm_initial(db, "w", actor="fixture")
        referentials.confirm_initial(db, "other", actor="fixture")

    start = Barrier(2)

    def save(text):
        start.wait(timeout=10)
        return client.put(criteria, json={"text": text, "expected_version": 0})

    with ThreadPoolExecutor(max_workers=2) as workers:
        responses = list(workers.map(save, ("Aceitar cinco paradas.", "Aceitar seis paradas.")))
    assert sorted(response.status_code for response in responses) == [200, 409]
    winner = next(response.json() for response in responses if response.status_code == 200)
    conflict = next(response.json()["detail"] for response in responses if response.status_code == 409)
    assert conflict == {"code": "versao_criterios_desatualizada", "current": winner}
    assert winner["version"] == 1
    assert client.get(criteria + "/2").status_code == 404
    for expected in (0, 1):
        repeated = client.put(criteria, json={"text": f"\n{winner['text']}  ", "expected_version": expected})
        assert repeated.status_code == 200 and repeated.json() == winner
    assert client.get(criteria + "/2").status_code == 404
    assert client.get("/api/workspace/other/analysis-criteria/1").status_code == 404

    class Restricted(PermitAllAuthorizationPolicy):
        def authorize(self, context, **kwargs):
            action = kwargs["action"]
            if action == "workspace.analysis_criteria.write" or (
                action == "workspace.analysis_criteria.read" and kwargs["workspace_id"] == "other"
            ):
                raise AuthorizationDenied("Acesso negado")

    app.dependency_overrides[get_authorization_policy] = Restricted
    assert client.get("/api/workspace/other/analysis-criteria").status_code == 403
    assert client.get("/api/workspace/other/analysis-criteria/1").status_code == 403
    denied = client.put(criteria, json={"text": "", "expected_version": 1})
    assert denied.status_code == 403

    async def requested_write(messages, **kwargs):
        if messages[-1].type == "tool":
            yield {"choices": [{"delta": {"content": "Alteração recusada."}, "finish_reason": "stop"}]}
        else:
            yield SubagentRouter.tool("criterios_analise_salvar", {"texto": "", "versao_esperada": 1}, "deny")

    router.astream_raw = requested_write
    done = events(client.post(BASE + "/run", json=payload("Remova o critério vigente.")))
    assert done[-1]["type"] == "RUN_FINISHED", done
    rejection = json.loads(next(event["content"] for event in done if event["type"] == "TOOL_CALL_RESULT"))
    assert rejection["impedimentos"][0]["codigo"] == "acesso_negado"
    assert client.get(criteria).json() == winner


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
    assert all(getattr(message, "content", None) != "bad" for message in router.calls[-1])
    snapshot = client.get(BASE + "/history")
    assert snapshot.status_code == 200, snapshot.text
    assert not [m for m in snapshot.json()["messages"] if m["role"] == "tool"]
    assert client.post(BASE + "/runs/u1/cancel").status_code == 404
def test_parked_cancel_releases_runtime_and_history(product):
    from app.services.workspace_activity import acquire_workspace_activity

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
    assert acquire_workspace_activity("w", exclusive=True, maestro=True) is None
    # Older processes only know the general guard.
    assert acquire_workspace_activity("w", exclusive=True) is None
    assert client.post(BASE + "/runs/wrong/cancel").status_code == 404
    assert client.post(BASE + "/runs/u1/cancel").json() == {"cancelled": True}
    guard = acquire_workspace_activity("w", exclusive=True, maestro=True)
    assert guard is not None
    guard.close()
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
            name = "ask_question" if n == 1 else "contratacoes_listar"
            args = {"Questions": [{"Question": "Choose the demo option.", "Options": ["Alpha", "Beta"], "IsMultiSelect": False}]} if n == 1 else {
                "visao": "contratacoes", "pagina": {"limite": 5, "continuacao": None},
            }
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
    call = next(e for e in done if e["type"] == "TOOL_CALL_START" and e["toolCallName"] == "contratacoes_listar")
    result = next(e for e in done if e["type"] == "TOOL_CALL_RESULT" and e["toolCallId"] == call["toolCallId"])
    assert result["content"]
    snapshot = client.get(BASE + "/history")
    assert snapshot.status_code == 200, snapshot.text
    assert not [m for m in snapshot.json()["messages"] if m["role"] == "tool"]
    assert [m["content"] for m in snapshot.json()["messages"] if m["role"] == "assistant"] == ["completed"]


@pytest.mark.parametrize("explicit", [True, False])
def test_expansion_uses_user_decision_before_ingestion(product, monkeypatch, explicit):
    from types import SimpleNamespace
    from app.db.workspace_models import WorkspaceCandidate, WorkspaceExpansionReceipt
    from app.services.ingestion import IngestionService
    from tests.test_maestro_agui_bridge import SubagentRouter

    client, router, _, sessions = product
    contract = SimpleNamespace(
        numero_controle_pncp="00394411000109-1-000001/2026",
        title="Água mineral", description="Água mineral", valorTotalEstimado=1000,
        valorTotalHomologado=800, orgao_nome="Prefeitura", uf="RJ",
        data_publicacao_pncp="2026-10-01",
    )
    queries = []

    def contracts(self, term, **kwargs):
        queries.append(term)
        return {"items": [contract], "raw_count": 1, "has_more": False, "total": 1}

    monkeypatch.setattr(IngestionService, "buscar_pagina_contratacoes", contracts)
    monkeypatch.setattr("app.hydration_gateway.wake_after_candidate_commit", lambda _: None)

    async def expand_then_reply(messages, **kwargs):
        router.calls.append(messages)
        if len(router.calls) == 1:
            system = next(message.content for message in messages if message.type == "system")
            assert "Um pedido explícito de expansão PNCP autoriza pncp_expandir" in system
            assert "perguntar se vale a pena ampliar exige avaliação e resposta antes da expansão" in system
            assert "aguarde a resposta e então retome o objetivo original" in system
            expansion = next(tool["function"] for tool in kwargs["tools"]
                             if tool["function"]["name"] == "pncp_expandir")
            assert "propor uma ampliação não autoriza" in expansion["description"]
            if not explicit:
                yield SubagentRouter.tool("ask_question", {"Questions": [{
                    "Question": "Autoriza ampliar o acervo para água mineral?",
                    "Options": ["Autorizar", "Manter acervo"], "IsMultiSelect": False,
                }]}, "expansion-decision")
                return
        if len(router.calls) == (1 if explicit else 2):
            if not explicit:
                assert "Autorizar" in str(messages)
            yield SubagentRouter.tool("pncp_expandir", {
                "consulta": "água mineral", "origem": "contratacoes",
                "valor_informado": "sem_restricao", "pagina": 1, "tamanho_pagina": 5,
                "alvo": None, "filtros": None, "incorporar": True,
            }, "expand-acervo")
            return
        yield {"choices": [{"delta": {"role": "assistant", "content": "Acervo ampliado."},
                            "finish_reason": "stop"}]}

    router.astream_raw = expand_then_reply
    initial = payload("Amplie o acervo com água mineral." if explicit else "Avalie o acervo atual.")
    done = events(client.post(BASE + "/run", json=initial))
    if not explicit:
        assert done[-1]["outcome"]["interrupts"][0]["reason"] == "ask_question"
        assert not queries
        with sessions() as db:
            assert db.query(WorkspaceCandidate).count() == 0
            assert db.query(WorkspaceExpansionReceipt).count() == 0
        interrupt = done[-1]["outcome"]["interrupts"][0]
        resumed = {**initial, "runId": "expansion-resume", "resume": [{
            "interruptId": interrupt["id"], "status": "resolved", "payload": "Autorizar",
        }]}
        done = events(client.post(BASE + "/run", json=resumed))
    assert done[-1]["type"] == "RUN_FINISHED", done
    assert not done[-1].get("outcome", {}).get("interrupts"), done
    assert queries == ["água mineral"]
    with sessions() as db:
        assert db.query(WorkspaceCandidate).count() == 1
        assert db.query(WorkspaceExpansionReceipt).count() == 1


def test_active_catalog_read_and_multiple_references_do_not_open_question(product):
    from app.db.workspace_models import WorkspaceCandidate
    from app.investigation.persistence import WorkspaceInvestigation
    from app.domain.maestro_tool_schema import tool_schema
    from jsonschema import Draft202012Validator

    client, router, _, sessions = product
    with sessions() as db:
        db.add_all([
            WorkspaceCandidate(id=41, workspace_id="w", numero_controle_pncp="a", title="Água"),
            WorkspaceCandidate(id=42, workspace_id="w", numero_controle_pncp="b", title="Água mineral"),
        ])
        db.commit()

    async def read_then_reply(messages, **kwargs):
        router.calls.append(messages)
        if len(router.calls) == 1:
            names = {tool["function"]["name"] for tool in kwargs["tools"]}
            assert {
                "contratacoes_listar", "contratacao_detalhes", "itens_referencia_listar",
                "documentos_listar", "documento_ler", "pncp_expandir", "pergunta_iniciar",
                "progresso_consultar", "progresso_registrar", "pergunta_concluir",
                "precos_consultar", "precos_salvar",
                "precos_observacao_excluir_registro_indevido",
            } <= names
            assert not names.intersection({
                "consultar_pesquisa_precos", "salvar_analise", "registrar_sintese_pesquisa_precos",
                "contratacao_analise_registrar", "aprendizado_propor", "web_pesquisar", "web_ler",
                "precos_observacao_registrar", "precos_base_transformar",
            })
            assert "@candidate-41" in str(messages) and "@candidate-42" in str(messages)
            yield {"choices": [{"delta": {"role": "assistant", "tool_calls": [{
                "index": 0, "id": "read-acervo", "type": "function", "function": {
                    "name": "contratacoes_listar", "arguments": json.dumps({
                        "visao": "contratacoes", "pagina": {"limite": 5, "continuacao": None},
                    })}}]}, "finish_reason": "tool_calls"}]}
        else:
            yield {"choices": [{"delta": {"role": "assistant", "content": "Duas contratações."}, "finish_reason": "stop"}]}

    router.astream_raw = read_then_reply
    done = events(client.post(BASE + "/run", json=payload("Quantas contratações? @candidate-42", candidate_ids=[41])))
    assert done[-1]["type"] == "RUN_FINISHED", done
    result = next(event for event in done if event["type"] == "TOOL_CALL_RESULT")
    content = json.loads(result["content"])
    Draft202012Validator(tool_schema("contratacoes_listar", "output")).validate(content)
    assert content["dados"]["colecao"]["total"] == 2
    with sessions() as db:
        assert db.query(WorkspaceInvestigation).count() == 0


def test_price_correction_and_conversion_through_public_agui(product, monkeypatch, tmp_path):
    from reportlab.pdfgen import canvas

    from app.db.workspace_models import WorkspaceCandidate
    from app.domain.maestro_acervo import reference_item_id
    from app.procurement import document_sources
    from app.services.candidate_decision_service import CandidateDecisionService
    from app.services.pdf_extraction import extrair_de_arquivo
    from app.workspace_core.referential import ReferentialRevisionService
    from tests.test_maestro_agui_bridge import SubagentRouter

    client, router, _, sessions = product
    referentials = ReferentialRevisionService(CandidateDecisionService())
    with sessions() as db:
        db.add(WorkspaceCandidate(id=41, workspace_id="w", numero_controle_pncp="a", title="Água"))
        db.get(Workspace, "w").criterios_json = json.dumps({"entry_reference": {"itens": [
            {"numero": "1", "descricao": "Água", "unidade": "UN", "quantidade": 1},
        ]}})
        db.commit()
        referentials.confirm_revision(db, "w", "rev-1", actor="test")
        scale = referentials.comparability_scale(db, "w", "rev-1")["referencia"]

    monkeypatch.setattr(document_sources, "DEFAULT_DOCUMENT_STORAGE", tmp_path)
    path = tmp_path / "contrato.pdf"
    pdf = canvas.Canvas(str(path))
    pdf.drawString(40, 760, "Caixa com 10 unidades. Preco por caixa: R$ 100,00.")
    pdf.save()
    document = document_sources.DocumentSourceStore().publish(
        workspace_id="w", candidate_id=41,
        source={"source_identity": "pncp:a:contrato:1:1", "arquivo_id": 1,
                "source_type": "contrato", "numero_controle_pncp": "a"},
        extraction=extrair_de_arquivo(str(path)), pdf_path=str(path),
    )
    target = reference_item_id("w", "rev-1:item:1")
    report_args = {"visao": "relatorio", "alvos": [target], "contratacao": None,
                   "observacao": None, "pagina": {"limite": 5, "continuacao": None},
                   "transformacao": None, "incluir_historico": False}
    fact = {"item_fonte": "1", "nivel": "item", "descricao": "Água em caixa",
            "base_preco": "homologado", "unidade": "CAIXA", "quantidade": 1,
            "preco_unitario": 100, "preco_total": 100, "data_preco": "2026-10-01",
            "observacoes": "Unidade de fornecimento inferida do preço por caixa."}
    evaluation = {"alvo": target, "escala": scale, "grau": "Alta",
                  "justificativa": "Mesma água em embalagem identificada. Base ajustada para unidade.",
                  "uso": "principal", "unidade_compreendida": True,
                  "relacao_base": "convertida"}
    references = {}
    async def research(messages, **kwargs):
        router.calls.append(messages)
        step = len(router.calls)
        if step > 1:
            result = json.loads(messages[-1].content.split("```json", 1)[-1].split("```", 1)[0])
            assert result["estado"] in {"sucesso", "parcial", "vazio"}, result
            data = result["dados"]
        if step == 1:
            name = "documento_ler"
            args = {"documento": document["source_ref"], "selecao": {"tipo": "inicio"}}
        elif step == 2:
            fact.update(documento=data["documento_lido"], trechos=[row["referencia"] for row in data["trechos"]])
            evaluation["conversao"] = {
                "base_origem": "caixa", "base_destino": "unidade", "campo_valor": "unitario",
                "divisores": [{"nome": "conteúdo", "valor": 10,
                               "suporte": [{"documento": fact["documento"], "trechos": fact["trechos"]}]}],
                "justificativa": "A caixa contém 10 unidades.",
            }
            name, args = "precos_salvar", {"registro": {
                "operacao": "registrar", "observacao": {**fact, "preco_unitario": 120},
                "avaliacoes": [evaluation],
            }}
        elif step == 3:
            references["observacao"] = data["observacao"]["referencia"]
            references["avaliacao"] = data["avaliacoes"][0]["avaliacao"]
            assert data["avaliacoes"][0]["transformacao"]["valor_resultante"] == 12
            name, args = "precos_salvar", {"registro": {
                "operacao": "avaliar", "referencia": references["observacao"],
                "avaliacoes": [{**evaluation, "grau": "Muito alta", "substitui": references["avaliacao"]}],
            }}
        elif step == 4:
            assert data["observacao"]["preco_unitario"] == 120
            assert data["avaliacoes"][0]["avaliacao"] == references["avaliacao"]
            assert data["avaliacoes"][0]["transformacao"]["valor_resultante"] == 12
            name = "precos_salvar"
            args = {"registro": {"operacao": "corrigir", "referencia": references["observacao"],
                                  "observacao": fact, "avaliacoes": [evaluation]}}
        elif step == 5:
            assert data["observacao"]["referencia"] == references["observacao"]
            assert data["observacao"]["observacoes"] == fact["observacoes"]
            name, args = "precos_consultar", report_args
        elif step == 6:
            assert data["relatorios"][0]["estatisticas"]["mediana"] == 10
            assert data["transformacoes"][0]["valor_original"] == 100
            assert data["transformacoes"][0]["valor_resultante"] == 10
            name = "precos_observacao_excluir_registro_indevido"
            args = {"observacao": references["observacao"], "justificativa": "Conferência identificou duplicidade."}
        elif step == 7:
            name, args = "precos_consultar", report_args
        else:
            assert data["relatorios"][0]["estatisticas"]["quantidade"] == 0
            yield {"choices": [{"delta": {"role": "assistant", "content": "Conferência concluída."},
                                "finish_reason": "stop"}]}
            return
        yield SubagentRouter.tool(name, args, f"price-{step}")

    router.astream_raw = research
    done = events(client.post(BASE + "/run", json=payload("Confira o preço deste item e corrija duplicatas.")))
    assert done[-1]["type"] == "RUN_FINISHED", done
    assert len(router.calls) == 8


def test_price_assessment_uses_only_the_turn_snapshot_or_its_successful_criteria_save(product):
    from jsonschema import Draft202012Validator

    from app.db.workspace_models import WorkspaceCandidate
    from app.domain.maestro_acervo import reference_item_id
    from app.domain.maestro_tool_schema import tool_schema
    from app.services.candidate_decision_service import CandidateDecisionService
    from app.services.price_evidence_service import PriceEvidenceService
    from app.workspace_core.referential import ReferentialRevisionService
    from tests.test_maestro_agui_bridge import SubagentRouter

    client, router, _, sessions = product
    workspace_url = "/api/workspace/w"
    criteria_url = workspace_url + "/analysis-criteria"
    target_key = "rev-1:item:1"
    first = "Elevadores com até cinco paradas."
    external = "Elevadores com até quatro paradas."
    own = "Elevadores com até três paradas."
    with sessions() as db:
        workspace = db.get(Workspace, "w")
        workspace.criterios_json = json.dumps({"entry_reference": {"itens": [
            {"descricao": "Elevador", "unidade": "mês", "quantidade": 12, "incluir_na_pesquisa": True},
        ]}})
        candidate = WorkspaceCandidate(workspace_id="w", numero_controle_pncp="fixture", title="Elevador")
        db.add(candidate)
        db.commit()
        referentials = ReferentialRevisionService(CandidateDecisionService())
        referentials.confirm_initial(db, "w", actor="fixture")
        scale = referentials.comparability_scale(db, "w", "rev-1")["referencia"]
        observation = PriceEvidenceService().create_observation(
            db, "w", candidate.id, source_identity="fixture", item_key="1", description="Elevador",
            source_document_id="doc", unit="mês", quantity=12, unit_price=300, total_price=3600,
            evidence_quote="Elevador com cinco paradas, R$ 300 por mês.", verification_state="verified",
            evidence_locator=json.dumps({"source_ref": "docl_fixture", "passage_ids": ["trecho_fixture"]}),
        )
        observation_id = observation.id

    def update_criteria(text, expected):
        response = client.put(criteria_url, json={"text": text, "expected_version": expected})
        assert response.status_code == 200, response.text

    def evaluation(version, phrase, *, supersedes=None, use="principal"):
        return {"registro": {"operacao": "avaliar", "referencia": observation_id, "avaliacoes": [{
            "alvo": reference_item_id("w", target_key), "escala": scale,
            "grau": "Alta" if use == "principal" else "Baixa", "uso": use,
            "unidade_compreendida": True, "relacao_base": "mesma_base",
            "justificativa": "O contrato documenta cinco paradas.",
            "criterios_analise": {"version": version, "phrases": [phrase]},
            **({"substitui": supersedes} if supersedes else {}),
        }]}}

    def tool_results(stream, names):
        assert stream[-1]["type"] == "RUN_FINISHED", stream
        results = [json.loads(event["content"]) for event in stream if event["type"] == "TOOL_CALL_RESULT"]
        assert len(results) == len(names)
        for result, name in zip(results, names, strict=True):
            Draft202012Validator(tool_schema(name, "output")).validate(result)
        return results

    update_criteria(first, 0)
    calls = []

    async def initial_turn(messages, **kwargs):
        calls.append(messages)
        if len(calls) == 1:
            update_criteria(external, 1)
            yield SubagentRouter.tool(
                "criterios_analise_salvar", {"texto": external, "versao_esperada": 1}, "external-retry",
            )
        elif len(calls) == 2:
            yield SubagentRouter.tool("precos_salvar", evaluation(2, external), "outside-turn")
        elif len(calls) == 3:
            yield SubagentRouter.tool("precos_salvar", evaluation(1, first), "frozen-turn")
        else:
            yield {"choices": [{"delta": {"content": "Avaliação registrada."}, "finish_reason": "stop"}]}

    router.astream_raw = initial_turn
    unchanged, rejected, saved = tool_results(
        events(client.post(BASE + "/run", json=payload("Avalie o preço documentado."))),
        ["criterios_analise_salvar", "precos_salvar", "precos_salvar"],
    )
    assert unchanged["recibo"] == {"alterado": False}
    assert rejected["estado"] == "rejeitado"
    details = saved["dados"]["avaliacoes"][0]["detalhes"]
    assert details["criterios_analise"] == {"version": 1, "phrases": [first]}

    calls.clear()

    async def update_turn(messages, **kwargs):
        calls.append(messages)
        if len(calls) == 1:
            yield SubagentRouter.tool("precos_consultar", {
                "visao": "observacoes", "alvos": [reference_item_id("w", target_key)],
                "observacao": observation_id, "pagina": {"limite": 5, "continuacao": None}, "incluir_historico": False,
            }, "read-prior-assessment")
        elif len(calls) == 2:
            yield SubagentRouter.tool(
                "criterios_analise_salvar", {"texto": own, "versao_esperada": 2}, "own-save",
            )
        elif len(calls) == 3:
            yield SubagentRouter.tool(
                "precos_salvar", evaluation(3, own, supersedes=details["referencia"], use="complementar"),
                "material-change",
            )
        else:
            yield {"choices": [{"delta": {"content": "Preço mantido como complementar."}, "finish_reason": "stop"}]}

    router.astream_raw = update_turn
    consulted, criteria_saved, revised = tool_results(
        events(client.post(BASE + "/run", json=payload("Aceite até três paradas daqui em diante.", "u2"))),
        ["precos_consultar", "criterios_analise_salvar", "precos_salvar"],
    )
    assert consulted["dados"]["avaliacoes"][0]["criterios_analise"] == details["criterios_analise"]
    assert criteria_saved["dados"]["version"] == 3
    assert revised["dados"]["observacao"]["referencia"] == observation_id
    assert revised["dados"]["observacao"]["preco_unitario"] == 300
    assert revised["dados"]["avaliacoes"][0]["detalhes"]["criterios_analise"] == {"version": 3, "phrases": [own]}
    report = client.post(workspace_url + "/relatorio/preview", json={"reference_target_key": target_key})
    assert report.status_code == 200, report.text
    assert report.json()["analysis_criteria"]["applied"] == []
    assert report.json()["estatisticas"]["quantidade_amostras"] == 0
    manual = client.post(workspace_url + "/relatorio/preview", json={
        "reference_target_key": target_key, "report_observation_ids": [observation_id],
    })
    assert manual.status_code == 200, manual.text
    assert manual.json()["analysis_criteria"]["applied"] == [{
        "version": 3, "phrases": [own], "assessment_ids": [details["referencia"]],
    }]


def test_explicit_questions_and_price_progress_share_product_catalog(product):
    from app.investigation.persistence import WorkspaceInvestigation
    from app.db.workspace_models import WorkspaceCandidate
    from app.services.candidate_decision_service import CandidateDecisionService
    from app.workspace_core.referential import ReferentialRevisionService
    from tests.test_maestro_agui_bridge import SubagentRouter

    client, router, _, sessions = product
    with sessions() as db:
        db.add(WorkspaceCandidate(id=41, workspace_id="w", numero_controle_pncp="a", title="Água"))
        db.get(Workspace, "w").criterios_json = json.dumps({"entry_reference": {"itens": [
            {"numero": "1", "descricao": "Água", "unidade": "UN", "quantidade": 1}]}})
        db.commit()
        ReferentialRevisionService(CandidateDecisionService()).confirm_revision(db, "w", "rev-1", actor="test")

    page = {"limite": 5, "continuacao": None}
    question_refs = []
    question_bases = []
    price_scope = {"tipo": "pesquisa_precos"}

    async def scripted_research(messages, **kwargs):
        router.calls.append(messages)
        step = len(router.calls)
        if step > 1:
            result = json.loads(messages[-1].content.split("```json", 1)[-1].split("```", 1)[0])
            assert result["estado"] in {"sucesso", "vazio"}, result
            data = result["dados"]
            if step in (2, 3):
                question_refs.append(data["pergunta"])
                question_bases.append(data["base_progresso"])
        if step in (1, 2):
            name = "pergunta_iniciar"
            args = {"pergunta": ["Prazo de entrega?", "Critérios de seleção?"][step - 1],
                    "finalidade": "benchmarking", "contratacoes": ["@candidate-41"], "alvos": []}
        elif step in (3, 4):
            i = step - 3
            name = "progresso_registrar"
            args = {"escopo": {"tipo": "pergunta", "pergunta": question_refs[i]},
                    "base_progresso": question_bases[i], "anotacao": f"Análise {i + 1}",
                    "pendencias": ["Conferir edital"], "cobertura": None, "achados": []}
        elif step == 5:
            name = "precos_consultar"
            args = {"visao": "resumo", "alvos": None, "contratacao": None, "observacao": None,
                    "pagina": page, "transformacao": None, "incluir_historico": False}
        elif step == 6:
            assert len(data["alvos"]) == 1
            name = "progresso_consultar"
            args = {"escopo": price_scope, "contratacoes": None, "pagina": page,
                    "populacao": None, "visao": "resumo"}
        elif step == 7:
            name = "progresso_registrar"
            args = {"escopo": price_scope, "base_progresso": data["base_progresso"],
                    "anotacao": "Preços ainda não localizados", "pendencias": None,
                    "cobertura": None, "achados": []}
        elif step == 8:
            name = "pergunta_concluir"
            args = {"pergunta": question_refs[0], "resultado": "concluida_com_limitacoes",
                    "justificativa": "Edital incompleto", "achados": []}
        else:
            yield {"choices": [{"delta": {"role": "assistant", "content": "Resultado parcial."},
                                "finish_reason": "stop"}]}
            return
        yield SubagentRouter.tool(name, args, f"research-{step}")

    router.astream_raw = scripted_research
    done = events(client.post(BASE + "/run", json=payload("Investigue as duas perguntas e consulte preços.")))
    assert done[-1]["type"] == "RUN_FINISHED", (done, len(router.calls), router.calls[-1][-1])
    assert len(router.calls) == 9
    assert len(set(question_refs)) == 2
    with sessions() as db:
        assert db.query(WorkspaceInvestigation).filter_by(status="completed").count() == 1
        assert db.query(WorkspaceInvestigation).filter_by(status="open").count() == 1


@pytest.mark.parametrize("open_question", [False, True])
def test_price_response_can_finish_without_compulsory_synthesis(product, open_question):
    from app.investigation.persistence import WorkspaceInvestigation
    from app.investigation.progress_persistence import WorkspaceProgressRevision
    from app.services.candidate_decision_service import CandidateDecisionService
    from app.workspace_core.referential import ReferentialRevisionService
    from tests.test_maestro_agui_bridge import SubagentRouter

    client, router, _, sessions = product
    with sessions() as db:
        db.get(Workspace, "w").modo_operacao = "pesquisa_precos"
        db.commit()
        ReferentialRevisionService(CandidateDecisionService()).confirm_revision(
            db, "w", "rev-1", actor="test",
        )

    async def scripted_research(messages, **kwargs):
        router.calls.append(messages)
        if len(router.calls) == 1:
            if open_question:
                yield SubagentRouter.tool("pergunta_iniciar", {
                    "pergunta": "Quais preços existem?", "finalidade": "pesquisa_precos",
                    "contratacoes": [], "alvos": [],
                }, "price-question")
            else:
                yield SubagentRouter.tool("precos_consultar", {
                    "visao": "resumo", "alvos": None, "contratacao": None,
                    "observacao": None, "pagina": {"limite": 5, "continuacao": None},
                    "transformacao": None, "incluir_historico": False,
                }, "price-read")
            return
        result = json.loads(messages[-1].content.split("```json", 1)[-1].split("```", 1)[0])
        assert result["estado"] in {"sucesso", "vazio"}, result
        yield {"choices": [{"delta": {"role": "assistant", "content": "Resultado parcial."},
                            "finish_reason": "stop"}]}

    router.astream_raw = scripted_research
    done = events(client.post(BASE + "/run", json=payload("Consulte os preços.")))
    assert done[-1]["type"] == "RUN_FINISHED", done
    assert len(router.calls) == 2
    with sessions() as db:
        assert db.query(WorkspaceInvestigation).filter_by(status="open").count() == int(open_question)
        assert db.query(WorkspaceProgressRevision).count() == int(open_question)


@pytest.mark.parametrize("structured", [True, False])
def test_explicit_price_collection_goals_are_scoped_to_the_user_turn(product, structured):
    from app.api.workspace_endpoints import _validated_price_collection_goals
    from app.domain.maestro_acervo import reference_item_id
    from app.services.candidate_decision_service import CandidateDecisionService
    from app.workspace_core.referential import ReferentialRevisionService
    from tests.test_maestro_agui_bridge import SubagentRouter

    client, router, _, sessions = product
    with sessions() as db:
        db.get(Workspace, "w").criterios_json = json.dumps({"entry_reference": {"itens": [
            {"numero": "1", "descricao": "Água", "unidade": "UN", "quantidade": 1},
            {"numero": "2", "descricao": "Copo", "unidade": "UN", "quantidade": 1},
        ]}})
        db.commit()
        ReferentialRevisionService(CandidateDecisionService()).confirm_revision(db, "w", "rev-1", actor="test")
    target = reference_item_id("w", "rev-1:item:1")
    other = reference_item_id("w", "rev-1:item:2")
    with sessions() as db:
        assert _validated_price_collection_goals(db, "w", {}, "Busque 8 referências por item.") == {
            target: 8, other: 8,
        }
        assert _validated_price_collection_goals(db, "w", {}, "Quero 4 preços para o item 2.") == {other: 4}
        for message in (
            "Temos 4 preços de água?", "Não quero 4 preços de água.",
            "Quero 4 preços.", "Quero 4 preços de água ou 7 de copos.",
            "Quero 4 preços de água e 7 de água.", "Quero 4 preços de outro objeto.",
        ):
            assert _validated_price_collection_goals(db, "w", {}, message) == {}, message
    assert client.post(BASE + "/run", json=payload(
        "Consulta", price_collection_goals={"refitem_invalid": 2},
    )).status_code == 422
    assert client.post(BASE + "/run", json=payload(
        "Consulta", price_collection_goals={"todos": True},
    )).status_code == 422

    async def consult_then_reply(messages, **kwargs):
        router.calls.append(messages)
        if len(router.calls) % 2:
            yield SubagentRouter.tool("precos_consultar", {
                "visao": "resumo", "alvos": None, "contratacao": None, "observacao": None,
                "pagina": {"limite": 5, "continuacao": None}, "transformacao": None,
                "incluir_historico": False,
            }, f"consult-{len(router.calls)}")
        else:
            yield {"choices": [{"delta": {"role": "assistant", "content": "Consulta feita."},
                                "finish_reason": "stop"}]}

    router.astream_raw = consult_then_reply
    config = {"price_collection_goals": {"todos": 7, target: 2}} if structured else {}
    first = events(client.post(BASE + "/run", json=payload(
        "Quero dois preços de água e sete de copos.", **config,
    )))
    assert first[-1]["type"] == "RUN_FINISHED"
    result = json.loads(next(event["content"] for event in first if event["type"] == "TOOL_CALL_RESULT"))
    assert {row["alvo"]: row["meta"] for row in result["dados"]["alvos"]} == {target: 2, other: 7}
    assert all(row["minimo"] == 3 for row in result["dados"]["alvos"])
    second = events(client.post(BASE + "/run", json=payload("Consulte novamente.", "u2")))
    assert second[-1]["type"] == "RUN_FINISHED"
    result = json.loads(next(event["content"] for event in second if event["type"] == "TOOL_CALL_RESULT"))
    assert {row["alvo"]: row["meta"] for row in result["dados"]["alvos"]} == {target: 5, other: 5}


def test_delete_blocks_active_and_parked_native_runs_then_allows_cancelled_conversation(product):
    import asyncio
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event
    from app.services.workspace_activity import acquire_workspace_activity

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
            assert acquire_workspace_activity("w", exclusive=True, maestro=True) is None
            assert client.delete(path).status_code == 409
            blocked = client.delete("/api/workspace/w")
            assert blocked.status_code == 409
            assert "Maestro" in blocked.json()["detail"]
        finally:
            release.set()
        assert events(pending.result(timeout=30))[-1]["type"] == "RUN_FINISHED"
    assert client.delete(path).status_code == 409
    blocked = client.delete("/api/workspace/w")
    assert blocked.status_code == 409
    assert "Maestro" in blocked.json()["detail"]
    with sessions() as db:
        assert db.get(WorkspaceConversation, "c") is not None
        assert db.get(Workspace, "w").deleted_at is None
    assert client.post(BASE + "/runs/u1/cancel").status_code == 200
    guard = acquire_workspace_activity("w", exclusive=True, maestro=True)
    assert guard is not None
    guard.close()
    assert client.delete(path).status_code == 200
    assert client.post(BASE + "/run", json=payload("after delete", "u2")).status_code == 404
    with sessions() as db:
        assert db.get(WorkspaceConversation, "c") is None
    assert client.delete("/api/workspace/w").status_code == 204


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


def test_conversations_signal_confirmed_revision_changes_without_rebinding_parked_turns(product):
    from collections import defaultdict
    from jsonschema import Draft202012Validator
    from app.domain.maestro_tool_schema import tool_schema
    from app.services.candidate_decision_service import CandidateDecisionService
    from app.workspace_core.referential import ReferentialRevisionService
    from tests.test_maestro_agui_bridge import SubagentRouter

    client, router, _, sessions = product
    workspace = "/api/workspace/w"
    with sessions() as db:
        db.get(Workspace, "w").descricao_necessidade = "Banco antigo"
        ReferentialRevisionService(CandidateDecisionService()).confirm_initial(db, "w", actor="fixture")
    created = client.post(workspace + "/conversations", json={"title": "Conversa B"})
    assert created.status_code == 201, created.text
    b = created.json()["id"]
    b_url = f"{workspace}/conversations/{b}/agui"
    seen = defaultdict(list)

    def request(text, message_id, conversation="c"):
        data = payload(text, message_id, conversation_id=conversation)
        data["threadId"] = conversation
        return data

    async def model(messages, **kwargs):
        system = next(message.content for message in messages if message.type == "system")
        snapshot = json.loads(system.split("<MaestroTurnSnapshot>", 1)[1].split("</MaestroTurnSnapshot>", 1)[0])
        # AGY may wrap the literal user request; keep the fixture keyed to the
        # original request rather than the SDK's serialization details.
        prompts = ("B espera", "A propõe", "A continua", "B consulta anterior", "B continua")
        text = next(prompt for message in reversed(messages) if message.type == "human"
                    for prompt in prompts if prompt in str(message.content))
        seen[text].append(snapshot["referential"])
        count = len(seen[text])
        if text == "B espera" and count == 1:
            yield SubagentRouter.tool("ask_question", {"Questions": [{"Question": "Continuar?",
                "Options": ["Sim", "Não"], "IsMultiSelect": False}]}, "b-wait")
        elif text == "A propõe" and count == 1:
            yield SubagentRouter.tool("interface_navegar", {"destino": {"acao": "propor_revisao_referencial",
                "base_revision": "rev-1", "descricao_necessidade": "Banco novo"}}, "a-propose")
        elif (text == "B espera" and count == 2) or (text == "B consulta anterior" and count == 1):
            args = {"busca": None, "referencias": None, "pagina": {"limite": 5, "continuacao": None}}
            if text == "B consulta anterior":
                args["revisao"] = "rev-1"
            yield SubagentRouter.tool("itens_referencia_listar", args, f"read-{count}-{text[0]}")
        else:
            yield {"choices": [{"delta": {"role": "assistant", "content": "Concluído"}, "finish_reason": "stop"}]}

    def read_result(stream):
        start = next(event for event in stream if event.get("toolCallName") == "itens_referencia_listar")
        result = json.loads(next(event["content"] for event in stream if event["type"] == "TOOL_CALL_RESULT"
                                 and event["toolCallId"] == start["toolCallId"]))
        Draft202012Validator(tool_schema("itens_referencia_listar", "output")).validate(result)
        return result["dados"]

    router.astream_raw = model
    hold = request("B espera", "b1", b)
    parked = events(client.post(b_url + "/run", json=hold))
    interrupt = parked[-1]["outcome"]["interrupts"][0]
    assert interrupt["reason"] == "ask_question"
    propose = request("A propõe", "a1")
    propose["tools"] = [{"name": "interface_navegar", "description": "Editar referencial",
                         "parameters": tool_schema("interface_navegar")}]
    proposed = events(client.post(BASE + "/run", json=propose))
    call = next(event for event in proposed if event.get("toolCallName") == "interface_navegar")
    edit = client.get(workspace + "/referential-edit").json()
    assert edit["base_revision"] == "rev-1"
    confirmed = client.post(workspace + "/referential-revisions/confirm", json={"base_revision": "rev-1",
        "command_id": "confirm-agui-a", "descricao_necessidade": "Banco novo", "criterios": edit["criterios"]})
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json() == {"revision_id": "rev-2", "changed": True}
    receipt = {"estado": "sucesso", "dados": {"entrega": "aplicada", "mensagem": None,
        "resultado_revisao": "confirmada", "revisao_confirmada": confirmed.json()}, "impedimentos": [], "recibo": None}
    Draft202012Validator(tool_schema("interface_navegar", "output")).validate(receipt)
    resume_a = {**propose, "runId": "a-resume", "messages": [*propose["messages"],
        {"id": "confirmed-a", "role": "tool", "toolCallId": call["toolCallId"], "content": json.dumps(receipt)}]}
    assert events(client.post(BASE + "/run", json=resume_a))[-1]["type"] == "RUN_FINISHED"
    resume_b = {**hold, "runId": "b-resume", "resume": [
        {"interruptId": interrupt["id"], "status": "resolved", "payload": "Sim"}]}
    resumed = events(client.post(b_url + "/run", json=resume_b))
    assert resumed[-1]["type"] == "RUN_FINISHED", resumed
    old = read_result(resumed)
    assert old["revisao"] == "rev-1" and old["orientacoes"]["objeto"] == "Banco antigo"
    # Both parked turns, including the one that confirmed the successor, remain on rev-1.
    for message in ("A propõe", "B espera"):
        assert len(seen[message]) >= 2
        assert all(snapshot == seen[message][0] for snapshot in seen[message])
        assert seen[message][0]["revision"] == "rev-1"
        assert seen[message][0]["previous_conversation_revision"] is None
        assert seen[message][0]["changed_since_previous_turn"] is None

    # Only send the new message; the comparison signal does not come from chat text.
    assert events(client.post(BASE + "/run", json=request("A continua", "a2")))[-1]["type"] == "RUN_FINISHED"
    history = events(client.post(b_url + "/run", json=request("B consulta anterior", "b2", b)))
    assert history[-1]["type"] == "RUN_FINISHED", history
    assert read_result(history)["orientacoes"]["objeto"] == "Banco antigo"
    for message in ("A continua", "B consulta anterior"):
        for snapshot in seen[message]:
            assert snapshot["revision"] == "rev-2" and snapshot["summary"] == "Banco novo"
            assert snapshot["previous_conversation_revision"] == "rev-1"
            assert snapshot["changed_since_previous_turn"] is True
    assert events(client.post(b_url + "/run", json=request("B continua", "b3", b)))[-1]["type"] == "RUN_FINISHED"
    assert seen["B continua"][0]["previous_conversation_revision"] == "rev-2"
    assert seen["B continua"][0]["changed_since_previous_turn"] is False
    assert [m["content"] for m in client.get(b_url + "/history").json()["messages"] if m["role"] == "user"] == [
        "B espera", "B consulta anterior", "B continua"]
