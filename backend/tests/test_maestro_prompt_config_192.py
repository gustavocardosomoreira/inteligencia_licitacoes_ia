"""Prompt contract exercised at the actual AGY/AG-UI model boundary."""
import json
import re

from app.db.workspace_models import Workspace, WorkspaceCandidate
from tests.test_maestro_agui_bridge import SubagentRouter
from tests.test_maestro_agui_product import BASE, events, payload, product


def _system(messages):
    system = [message.content for message in messages if message.type == "system"]
    assert len(system) == 1
    return system[0]


def _section(system, title):
    assert system.count(f"<{title}>") == 1
    match = re.search(fr"<{title}>\s*(.*?)\s*</{title}>", system, re.DOTALL)
    assert match is not None
    return match.group(1)


def test_public_root_snapshot_is_fixed_during_tools_and_replaced_next_turn(product):
    client, router, _, sessions = product
    with sessions() as db:
        db.add_all([
            WorkspaceCandidate(id=41, workspace_id="w", numero_controle_pncp="a", title="Alpha"),
            WorkspaceCandidate(id=42, workspace_id="w", numero_controle_pncp="b", title="Beta"),
        ])
        db.get(Workspace, "w").maestro_instructions = "FIRST INSTRUCTION"
        db.commit()

    async def read_then_reply(messages, **kwargs):
        router.calls.append(messages)
        if len(router.calls) == 1:
            yield SubagentRouter.tool("contratacoes_listar", {
                "visao": "contratacoes", "pagina": {"limite": 5, "continuacao": None},
            }, "read-candidates")
        else:
            yield {"choices": [{"delta": {"role": "assistant", "content": "OK"}, "finish_reason": "stop"}]}

    router.astream_raw = read_then_reply
    first = events(client.post(BASE + "/run", json=payload("Primeira pergunta", candidate_id=41)))
    assert first[-1]["type"] == "RUN_FINISHED", first
    assert len(router.calls) == 2
    first_system, continuation_system = map(_system, router.calls)
    assert "Você é o Maestro" in _section(first_system, "identity")
    common = _section(first_system, "MaestroCommon")
    assert "propor_revisao_referencial" in common
    assert "somente o usuário confirma" in common
    assert "item_key" in common and "catalogo_edicao" in common
    assert "Não use ask_question como confirmação paralela" in common
    assert "próximo turno" in common
    assert "itens_referencia_listar com revisao" in common
    assert "origem.revisao" in common
    assert "não copie automaticamente avaliações" in common
    assert "changed_since_previous_turn" in common
    assert "previous_conversation_revision" in common
    assert "precos_consultar com revisao" in common
    assert first_system.index("<MaestroCommon>") < first_system.index("<PriceResearch>") < first_system.index("<MaestroTurnSnapshot>")
    assert first_system.strip().endswith("</MaestroTurnSnapshot>")
    price_guidance = _section(first_system, "MaestroCommon")
    assert "Edital, termo de referência e planilha de preços médios normalmente sustentam estimado_publicado" in price_guidance
    assert "própria página de detalhes da contratação no PNCP" in price_guidance
    assert "A situação Homologado do item não muda a natureza do campo valor estimado" in price_guidance
    assert "Para confirmar o objeto e julgar comparabilidade, leia as cláusulas e os trechos técnicos" in price_guidance
    assert "Vincule as duas evidências pela contratação e pelo item" in price_guidance
    first_snapshot = json.loads(_section(first_system, "MaestroTurnSnapshot"))
    assert first_snapshot == json.loads(_section(continuation_system, "MaestroTurnSnapshot"))
    assert first_snapshot["turn"]["focused_candidate"] == "@candidate-41"
    assert first_snapshot["workspace"]["approved_instructions"] == "FIRST INSTRUCTION"

    with sessions() as db:
        workspace = db.get(Workspace, "w")
        workspace.maestro_instructions = "SECOND INSTRUCTION"
        workspace.modo_operacao = "benchmarking"
        db.commit()

    second = events(client.post(BASE + "/run", json=payload("Segunda pergunta", "u2", candidate_id=42)))
    assert second[-1]["type"] == "RUN_FINISHED", second
    assert len(router.calls) == 3
    second_system = _system(router.calls[-1])
    second_snapshot = json.loads(_section(second_system, "MaestroTurnSnapshot"))
    assert "observação factual com precos_salvar" in _section(second_system, "Benchmarking")
    assert _section(second_system, "MaestroCommon") == price_guidance
    assert second_snapshot["turn"]["focused_candidate"] == "@candidate-42"
    assert second_snapshot["workspace"]["approved_instructions"] == "SECOND INSTRUCTION"
    assert "@candidate-41" not in second_system
    assert "FIRST INSTRUCTION" not in second_system
    history = client.get(BASE + "/history").json()["messages"]
    assert [message["content"] for message in history if message["role"] == "user"] == [
        "Primeira pergunta", "Segunda pergunta",
    ]


def test_public_child_keeps_its_own_native_sections_and_scoped_focus(product, monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "DEEP_ANALYSIS_ENABLED", True)
    client, router, _, sessions = product
    with sessions() as db:
        db.add(WorkspaceCandidate(id=41, workspace_id="w", numero_controle_pncp="a", title="Alpha"))
        db.commit()
    delegate = SubagentRouter()
    router.astream_raw = delegate.astream_raw
    result = events(client.post(BASE + "/run", json=payload("delegate-child", candidate_id=41)))
    assert result[-1]["type"] == "RUN_FINISHED", result
    systems = [_system(call) for call in delegate.calls]
    child = next(system for system in systems if "<ChildAnalysis>" in system)
    child_prompt = _section(child, "ChildAnalysis")
    assert "Não inicie filhos" in child_prompt
    assert "Vincule as duas evidências pela contratação e pelo item" in child_prompt
    assert "Para confirmar o objeto e julgar comparabilidade" in child_prompt
    assert "MaestroTurnSnapshot" not in child
    focus = json.loads(_section(child, "ChildFocusSnapshot"))
    assert focus["candidate_id"] == 41
    assert focus["focus"]["candidate_ref"] == "@candidate-41"


def test_unbound_child_uses_canonical_turn_reference_without_focus_card():
    from app.services.maestro_agent import WorkspaceAgentRuntime

    snapshot = {
        "turn": {"focused_candidate": "@candidate-41"},
        "referential": {"revision": "rev-1"},
        "focus": None,
        "candidates": [{"ref": "@candidate-42", "title": "Unrelated"}],
    }
    config = WorkspaceAgentRuntime._deep_analysis_subagent(
        question="Analyze the document",
        capability="benchmarking",
        turn_snapshot=snapshot,
    )
    assert [section.title for section in config.system_instructions.sections] == [
        "ChildAnalysis", "ChildFocusSnapshot",
    ]
    focus = json.loads(config.system_instructions.sections[-1].content)
    assert focus == {
        "question": "Analyze the document",
        "candidate_id": 41,
        "focus": {"candidate_ref": "@candidate-41"},
        "referential_revision": "rev-1",
        "capability": "benchmarking",
    }


def test_public_turn_rebinds_historical_question_before_model_and_child(product, monkeypatch):
    from app.core.config import settings
    from app.db.workspace_models import ResearchReferentialRevision
    from app.investigation import InvestigationCases, InvestigationOrigin, InvestigationStartRequest
    from app.workspace_core import ExecutionContext, PermitAllAuthorizationPolicy

    monkeypatch.setattr(settings, "DEEP_ANALYSIS_ENABLED", True)
    client, router, _, sessions = product
    cases = InvestigationCases(PermitAllAuthorizationPolicy())
    context = ExecutionContext.system("w", subject="test-192")
    with sessions() as db:
        workspace = db.get(Workspace, "w")
        workspace.modo_operacao = "pesquisa_precos"
        workspace.active_referential_revision = "rev-old"
        db.add(ResearchReferentialRevision(
            workspace_id="w", revision_id="rev-old", sequence=1,
            descricao_necessidade="Old need", criterios_json="{}", confirmed_by="test",
        ))
        db.commit()
        historical = cases.start(db, context, InvestigationStartRequest(
            workspace_id="w", mission="Documentary benchmark",
            origin=InvestigationOrigin.USER_CHAT, primary_capability="benchmarking",
            summary_line="Documentary benchmark",
        ))
        historical_id = historical.id
        workspace.active_referential_revision = "rev-new"
        db.add(ResearchReferentialRevision(
            workspace_id="w", revision_id="rev-new", sequence=2,
            descricao_necessidade="New need", criterios_json="{}", confirmed_by="test",
        ))
        db.commit()

    delegate = SubagentRouter()
    router.astream_raw = delegate.astream_raw
    result = events(client.post(BASE + "/run", json=payload(
        f"delegate-child {historical_id}", investigation_id=historical_id,
    )))
    assert result[-1]["type"] == "RUN_FINISHED", result
    with sessions() as db:
        historical = cases.get(db, context, "w", historical_id)
        successor_id = historical.successor_investigation_id
        assert successor_id and successor_id != historical_id
        assert historical.referential_revision == "rev-old"
    systems = [_system(call) for call in delegate.calls]
    roots = [system for system in systems if "<MaestroTurnSnapshot>" in system]
    assert len(roots) >= 2
    snapshots = [json.loads(_section(system, "MaestroTurnSnapshot")) for system in roots]
    assert all(snapshot == snapshots[0] for snapshot in snapshots)
    snapshot = snapshots[0]
    assert snapshot["progress"]["active_question"]["id"] == successor_id
    assert historical_id in snapshot["turn"]["explicit_question_refs"]
    assert snapshot["referential"]["revision"] == "rev-new"
    assert snapshot["progress"]["active_capability"] == "BENCHMARKING"
    assert "<Benchmarking>" in roots[0]
    child = next(system for system in systems if "<ChildAnalysis>" in system)
    focus = json.loads(_section(child, "ChildFocusSnapshot"))
    assert focus["investigation_id"] == successor_id
    assert focus["referential_revision"] == "rev-new"
    assert focus["capability"] == "benchmarking"
