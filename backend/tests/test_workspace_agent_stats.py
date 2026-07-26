import pytest
from unittest.mock import MagicMock, patch
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.workspace_models import Base, Workspace, WorkspaceCandidate
from app.services.workspace_service import WorkspaceService
from app.services.workspace_agent import WorkspaceAgent

@pytest.fixture
def db_session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    yield session
    session.close()

def test_get_workspace_stats_calculation(db_session):
    ws = Workspace(
        id="ws-test-123",
        descricao_necessidade="Materiais CAIMO",
        criterios_json="{}",
        total_candidates=34
    )
    db_session.add(ws)

    # Add 29 MATCH candidates, 5 DISCARD candidates, 10 PENDENTE candidates
    for i in range(29):
        cand = WorkspaceCandidate(
            workspace_id="ws-test-123",
            numero_controle_pncp=f"pncp-match-{i}",
            title=f"Item Match {i}",
            triagem_resultado="MATCH",
            valor_estimado=1000.0,
            user_flag="applicable" if i < 5 else None
        )
        db_session.add(cand)

    for i in range(5):
        cand = WorkspaceCandidate(
            workspace_id="ws-test-123",
            numero_controle_pncp=f"pncp-discard-{i}",
            title=f"Item Discard {i}",
            triagem_resultado="DISCARD",
            valor_estimado=500.0
        )
        db_session.add(cand)

    for i in range(10):
        cand = WorkspaceCandidate(
            workspace_id="ws-test-123",
            numero_controle_pncp=f"pncp-pending-{i}",
            title=f"Item Pending {i}",
            triagem_resultado=None
        )
        db_session.add(cand)

    db_session.commit()

    service = WorkspaceService()
    stats = service.get_workspace_stats(db_session, "ws-test-123")

    assert stats["total_candidates"] == 44
    assert stats["total_avaliados"] == 34
    assert stats["total_pendentes"] == 10
    assert stats["total_matches"] == 29
    assert stats["triagem_counts"]["MATCH"] == 29
    assert stats["triagem_counts"]["DISCARD"] == 5
    assert stats["triagem_counts"]["PENDENTE"] == 10
    assert stats["user_flag_counts"]["applicable"] == 5
    assert stats["valor_total_matches"] == 29000.0

def test_workspace_agent_prompt_includes_correct_stats(db_session):
    ws = Workspace(
        id="ws-test-456",
        descricao_necessidade="Materiais CAIMO",
        criterios_json="{}",
        total_candidates=29
    )
    db_session.add(ws)

    for i in range(29):
        cand = WorkspaceCandidate(
            workspace_id="ws-test-456",
            numero_controle_pncp=f"pncp-{i}",
            title=f"Item {i}",
            triagem_resultado="MATCH"
        )
        db_session.add(cand)

    db_session.commit()

    mock_llm = MagicMock()
    mock_response = MagicMock()
    mock_response.content = "No workspace existem exatamente 29 contratações que deram match."
    mock_llm.invoke.return_value = mock_response

    service = WorkspaceService()
    agent = WorkspaceAgent(workspace_service=service, llm=mock_llm)

    events = list(agent.run_task(db_session, "ws-test-456", "Quantas contratações deram match?"))

    completed_event = [e for e in events if e["step"] == "completed"]
    assert len(completed_event) == 1
    assert "29" in completed_event[0]["result"]

    # Verify prompt sent to LLM contains the global stats JSON with total_matches = 29
    assert mock_llm.invoke.called
    called_messages = mock_llm.invoke.call_args[0][0]
    human_msg = called_messages[1].content
    assert '"total_matches": 29' in human_msg
    assert '"MATCH": 29' in human_msg
