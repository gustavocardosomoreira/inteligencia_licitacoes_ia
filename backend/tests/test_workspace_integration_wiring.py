"""Integration seams for the additive workspace intelligence projections."""

import json
import os

os.environ.setdefault("DATABASE_URL", "sqlite://")

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.models import Base
from app.db.workspace_models import Workspace, WorkspaceCandidate
from app.services.workspace_service import WorkspaceService
from app.domain.agent_contract import AgentInputContext
from app.services.maestro_agent import MaestroAgentService
from app.api.workspace_endpoints import _workspace_agent_context


def _database():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)()


def test_shared_session_registers_candidate_decision_tables():
    from app.db.session import Base as SessionBase

    expected = {
        "candidate_decision_states",
        "candidate_decision_events",
        "research_cohorts",
        "research_cohort_members",
        "frozen_reports",
        "frozen_report_entries",
    }
    assert expected.issubset(SessionBase.metadata.tables)


def test_workspace_service_builds_directory_and_only_focuses_requested_candidate():
    db = _database()
    workspace = Workspace(
        id="workspace-1",
        descricao_necessidade="Computadores",
        criterios_json=json.dumps({"objeto": "computadores"}),
    )
    db.add(workspace)
    db.add_all(
        [
            WorkspaceCandidate(
                id=1,
                workspace_id=workspace.id,
                numero_controle_pncp="pncp-1",
                title="Primeiro",
                description="Resumo 1",
                es_rank=2,
                metadata_json=json.dumps({"itens": [{"descricao": "raw"}]}),
            ),
            WorkspaceCandidate(
                id=2,
                workspace_id=workspace.id,
                numero_controle_pncp="pncp-2",
                title="Segundo",
                description="Resumo 2",
                es_rank=1,
                metadata_json=json.dumps({"itens": [{"descricao": "raw"}]}),
            ),
        ]
    )
    db.commit()

    context = WorkspaceService().build_workspace_turn_context(db, workspace.id)
    assert [card.candidate_id for card in context.directory.candidates] == ["2", "1"]
    assert context.focus_packet is None
    assert "raw" not in context.to_prompt()

    focused = WorkspaceService().build_workspace_turn_context(
        db, workspace.id, selected_candidate_id=1
    )
    assert focused.focus_packet is not None
    assert focused.focus_packet.candidate["candidate_id"] == "1"
    assert focused.focus_packet.items == [{"descricao": "raw"}]

    agent_context = _workspace_agent_context(
        workspace,
        "@candidate-1 confira os itens",
        db=db,
        service=WorkspaceService(),
    )
    assert agent_context.metadata["workspace_context"].focus_packet.candidate["candidate_id"] == "1"


def test_workspace_directory_normalizes_legacy_decision_fields():
    db = _database()
    workspace = Workspace(
        id="workspace-legacy-state",
        descricao_necessidade="Cadeiras",
        criterios_json="{}",
    )
    db.add(
        WorkspaceCandidate(
            id=9,
            workspace_id=workspace.id,
            numero_controle_pncp="pncp-9",
            user_flag="unapplicable",
            analise_profunda_status="pending",
        )
    )
    db.add(workspace)
    db.commit()

    context = WorkspaceService().build_workspace_turn_context(db, workspace.id)
    card = context.directory.candidates[0].to_dict()
    assert card["user_disposition"] == "excluded"
    assert card["analysis_status"] == "not_started"


def test_workspace_candidate_queue_uses_independent_decision_priority():
    db = _database()
    workspace = Workspace(
        id="workspace-priority-queue",
        descricao_necessidade="Monitores",
        criterios_json="{}",
    )
    db.add(workspace)
    db.add_all(
        [
            WorkspaceCandidate(
                id=21,
                workspace_id=workspace.id,
                numero_controle_pncp="pncp-21",
                es_rank=1,
                blended_rank=1,
            ),
            WorkspaceCandidate(
                id=22,
                workspace_id=workspace.id,
                numero_controle_pncp="pncp-22",
                es_rank=2,
                blended_rank=2,
            ),
        ]
    )
    db.commit()
    service = WorkspaceService()
    service.decision_service.set_user_disposition(
        db,
        workspace.id,
        22,
        "prioritized",
        "Usuário pediu revisão primeiro",
        "user-1",
        "rev-1",
    )

    assert [candidate.id for candidate in service.get_candidates(db, workspace.id)] == [22, 21]


def test_maestro_prompt_receives_one_safe_workspace_context_projection():
    context = AgentInputContext(
        workspace_id="workspace-1",
        workspace_type="pesquisa_precos",
        descricao_necessidade="Computadores",
        criterios={},
        maestro_instructions="",
        user_message="liste candidatos",
        metadata={
            "workspace_context": {
                "directory": {"candidates": [{"candidate_id": "1"}]},
                "focus_packet": None,
            }
        },
    )

    prompt = MaestroAgentService(llm=object()).build_system_prompt(context)

    assert "DIRETÓRIO E FOCO DO WORKSPACE" in prompt
    assert '"candidate_id":"1"' in prompt
    assert "metadata_json" not in prompt
