import pytest
from unittest.mock import MagicMock
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.models import Base
from app.db.workspace_models import Workspace, WorkspaceCandidate, WorkspaceChat
from app.domain.models import ContratacaoPNCP
from app.services.workspace_service import WorkspaceService

@pytest.fixture
def db_session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    yield session
    session.close()

@pytest.fixture
def mock_ingestion():
    mock = MagicMock()
    mock.buscar_lista_contratacoes.return_value = [
        ContratacaoPNCP(
            numero_controle_pncp="00000000000191-1-000001/2026",
            orgao_nome="Prefeitura de SP",
            title="Aquisição de Água",
            description="Fornecimento de água mineral 20L",
            valorTotalEstimado=50000.0,
            data_publicacao_pncp="2026-07-01",
            modalidade_id=1,
            uf="SP"
        ),
        ContratacaoPNCP(
            numero_controle_pncp="00000000000191-1-000002/2026",
            orgao_nome="Prefeitura de SP",
            title="Locação de Caminhão Pipa",
            description="Caminhão pipa para transporte de água bruta",
            valorTotalEstimado=200000.0,
            data_publicacao_pncp="2026-07-02",
            modalidade_id=1,
            uf="SP"
        )
    ]
    return mock

def test_create_workspace(db_session, mock_ingestion):
    service = WorkspaceService(ingestion_service=mock_ingestion)
    
    ws = service.create_workspace(
        db=db_session,
        descricao_necessidade="Água mineral para consumo",
        criterios={"objeto": "água mineral", "sinonimos_tecnicos": ["água potável"]},
        max_pncp_results=10
    )

    assert ws is not None
    assert ws.status == "ready"
    assert ws.total_candidates == 2

    candidates = service.get_candidates(db_session, ws.id)
    assert len(candidates) == 2
    assert candidates[0].numero_controle_pncp == "00000000000191-1-000001/2026"


def test_create_workspace_quick_discard_stays_separate_from_semantic_triage(db_session):
    ingestion = MagicMock()
    ingestion.buscar_lista_contratacoes.return_value = [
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
    service = WorkspaceService(ingestion_service=ingestion)

    ws = service.create_workspace(
        db=db_session,
        descricao_necessidade="Água mineral",
        criterios={"objeto": "água mineral"},
        max_pncp_results=10,
    )

    candidate = db_session.query(WorkspaceCandidate).filter_by(workspace_id=ws.id).one()
    state = service.decision_service.get_state(db_session, ws.id, candidate.id)
    assert state is not None
    assert state.quick_viability == "discarded"
    assert state.quick_viability_reason
    assert candidate.triagem_resultado is None

def test_save_workspace_chat_history_rejects_invalid_sdk_identity(db_session, mock_ingestion):
    service = WorkspaceService(ingestion_service=mock_ingestion)
    ws = Workspace(
        id="workspace-chat-invalid-identity",
        descricao_necessidade="Água mineral",
        criterios_json="{}",
    )
    db_session.add(ws)
    db_session.commit()

    with pytest.raises(ValueError, match="inválida"):
        service.save_workspace_chat_history(
            db_session,
            ws.id,
            [WorkspaceChat(role="user", content="oi")],
            sdk_conversation_id="x" * 31 + "_",
        )

    assert db_session.query(Workspace).filter_by(id=ws.id).one().sdk_conversation_id is None

def test_flag_candidate_and_active_learning(db_session, mock_ingestion):
    service = WorkspaceService(ingestion_service=mock_ingestion)
    
    ws = service.create_workspace(
        db=db_session,
        descricao_necessidade="Água mineral",
        criterios={"objeto": "água mineral"},
        max_pncp_results=10
    )

    candidates = service.get_candidates(db_session, ws.id)
    first_cand = candidates[0]

    # Flag first candidate as applicable
    updated = service.flag_candidate(db_session, ws.id, first_cand.id, "applicable")
    assert updated.user_flag == "applicable"

    # Verify candidates can be filtered by flag
    flagged = service.get_candidates(db_session, ws.id, user_flag="applicable")
    assert len(flagged) == 1
    assert flagged[0].id == first_cand.id


def test_candidate_directory_keeps_user_exclusion_visible_while_focus_queue_omits_it(
    db_session, mock_ingestion
):
    service = WorkspaceService(ingestion_service=mock_ingestion)
    ws = service.create_workspace(
        db=db_session,
        descricao_necessidade="Água mineral",
        criterios={"objeto": "água mineral"},
        max_pncp_results=10,
    )
    candidates = service.get_candidates(db_session, ws.id)
    excluded_id = candidates[0].id

    service.decision_service.set_user_disposition(
        db_session,
        ws.id,
        excluded_id,
        disposition="excluded",
        reason="Fora do escopo confirmado",
        actor="user",
        referential_revision="rev-1",
    )

    visible_ids = [candidate.id for candidate in service.get_candidates(db_session, ws.id)]
    focus_ids = [candidate.id for candidate in service.decision_service.get_focus_queue(db_session, ws.id)]

    assert excluded_id in visible_ids
    assert len(visible_ids) == 2
    assert excluded_id not in focus_ids

def test_update_criteria(db_session, mock_ingestion):
    service = WorkspaceService(ingestion_service=mock_ingestion)
    
    ws = service.create_workspace(
        db=db_session,
        descricao_necessidade="Água mineral",
        criterios={"objeto": "água mineral"},
        max_pncp_results=10
    )

    new_crit = {"objeto": "água potável 20L", "sinonimos_tecnicos": []}
    updated_ws = service.update_criteria(db_session, ws.id, new_crit)

    assert updated_ws is not None
    assert "água potável 20L" in updated_ws.criterios_json

def test_evaluate_batch(db_session, mock_ingestion):
    mock_triage = MagicMock()
    mock_eval = MagicMock()
    mock_eval.resultado.value = "MATCH"
    mock_eval.analysis = "Escopo compatível com fornecimento de água"
    mock_triage.avaliar_candidato_single.return_value = mock_eval

    service = WorkspaceService(ingestion_service=mock_ingestion, triage_service=mock_triage)
    
    ws = service.create_workspace(
        db=db_session,
        descricao_necessidade="Água mineral",
        criterios={"objeto": "água mineral"},
        max_pncp_results=10
    )

    evaluated = service.evaluate_batch(db_session, ws.id, limit=2)
    assert len(evaluated) == 2
    assert evaluated[0].triagem_resultado == "MATCH"


def test_evaluate_batch_with_llm_batching(db_session, mock_ingestion):
    mock_triage = MagicMock()
    mock_eval = MagicMock()
    mock_eval.resultado.value = "MATCH"
    mock_eval.analysis = "Escopo compatível em lote"

    # Mock das respostas retornadas pelo método batch da triage_service
    mock_triage.avaliar_candidatos_batch_llm.return_value = {
        "1": mock_eval,
        "2": mock_eval
    }

    service = WorkspaceService(ingestion_service=mock_ingestion, triage_service=mock_triage)
    
    ws = service.create_workspace(
        db=db_session,
        descricao_necessidade="Água mineral",
        criterios={"objeto": "água mineral"},
        max_pncp_results=10
    )
    ws.llm_batch_enabled = True
    ws.llm_batch_size = 5
    db_session.commit()

    evaluated = service.evaluate_batch(db_session, ws.id, limit=2)
    assert len(evaluated) == 2
    assert evaluated[0].triagem_resultado == "MATCH"

    # Garante que o serviço chamou o método de batching LLM e não o método single
    mock_triage.avaliar_candidatos_batch_llm.assert_called_once()
    mock_triage.avaliar_candidato_single.assert_not_called()
    assert evaluated[0].triagem_justificativa == "Escopo compatível em lote"

