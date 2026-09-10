from unittest.mock import MagicMock

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.session import Base
from app.db.workspace_models import Workspace, WorkspaceCandidate, WorkspaceChat
from app.domain.models import ContratacaoPNCP
from app.services.candidate_decision_service import CandidateDecisionService
from app.workspace_core import (
    ExecutionContext,
    PermitAllAuthorizationPolicy,
    ReferentialRevisionService,
    WorkspaceCoreService,
    WorkspaceLifecycleCases,
)


@pytest.fixture
def db_session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)
    session = sessionmaker(bind=engine)()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture
def workspace_stack():
    ingestion = MagicMock()
    ingestion.buscar_lista_contratacoes.return_value = [
        ContratacaoPNCP(
            numero_controle_pncp="00000000000191-1-000001/2026",
            orgao_nome="Prefeitura de SP",
            title="Aquisição de Água",
            description="Fornecimento de água mineral 20L",
            valorTotalEstimado=50000.0,
            data_publicacao_pncp="2026-07-01",
            modalidade_id=1,
            uf="SP",
        ),
        ContratacaoPNCP(
            numero_controle_pncp="00000000000191-1-000002/2026",
            orgao_nome="Prefeitura de SP",
            title="Locação de Caminhão Pipa",
            description="Caminhão pipa para transporte de água bruta",
            valorTotalEstimado=200000.0,
            data_publicacao_pncp="2026-07-02",
            modalidade_id=1,
            uf="SP",
        ),
    ]
    decisions = CandidateDecisionService()
    core = WorkspaceCoreService(
        ingestion_service=ingestion,
        decision_service=decisions,
    )
    cases = WorkspaceLifecycleCases(
        core,
        PermitAllAuthorizationPolicy(),
        ReferentialRevisionService(decisions),
    )
    return core, decisions, cases


def test_workspace_lifecycle_persists_discovery_in_natural_order(
    db_session, workspace_stack
):
    core, _, cases = workspace_stack
    workspace = cases.create(
        db_session,
        ExecutionContext.http(),
        descricao_necessidade="Água mineral para consumo",
        criterios={"objeto": "água mineral", "sinonimos_tecnicos": ["água potável"]},
        max_pncp_results=10,
    )

    candidates = core.get_candidates(db_session, workspace.id)
    assert workspace.status == "ready"
    assert workspace.total_candidates == 2
    assert [candidate.numero_controle_pncp for candidate in candidates] == [
        "00000000000191-1-000001/2026",
        "00000000000191-1-000002/2026",
    ]


def test_quick_viability_remains_separate_from_user_and_semantic_decisions(
    db_session, workspace_stack
):
    core, decisions, cases = workspace_stack
    core.get_ingestion_service().buscar_lista_contratacoes.return_value = [
        ContratacaoPNCP(
            numero_controle_pncp="00000000000191-1-000099/2026",
            orgao_nome="Prefeitura de SP",
            title="Aquisição de água mineral",
            description="Fornecimento de água mineral",
            valorTotalEstimado=50000.0,
            data_publicacao_pncp="2026-07-01",
            modalidade_id=1,
            uf="SP",
            situacao="CANCELADA",
        )
    ]
    workspace = cases.create(
        db_session,
        ExecutionContext.http(),
        descricao_necessidade="Água mineral",
        criterios={"objeto": "água mineral"},
        max_pncp_results=10,
    )
    candidate = db_session.query(WorkspaceCandidate).filter_by(
        workspace_id=workspace.id
    ).one()
    state = decisions.get_state(db_session, workspace.id, candidate.id)

    assert state is not None
    assert state.quick_viability == "discarded"
    assert state.quick_viability_reason
    assert core.get_candidates(
        db_session, workspace.id, exclude_discarded=True
    ) == []


def test_chat_history_rejects_invalid_sdk_identity(db_session):
    core = WorkspaceCoreService()
    workspace = Workspace(
        id="workspace-chat-invalid-identity",
        descricao_necessidade="Água mineral",
        criterios_json="{}",
    )
    db_session.add(workspace)
    db_session.commit()

    with pytest.raises(ValueError, match="inválida"):
        core.save_workspace_chat_history(
            db_session,
            workspace.id,
            [WorkspaceChat(role="user", content="oi")],
            sdk_conversation_id="x" * 31 + "_",
        )

    assert db_session.get(Workspace, workspace.id).sdk_conversation_id is None
