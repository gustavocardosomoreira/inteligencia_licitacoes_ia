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

    for i in range(4):
        cand = WorkspaceCandidate(
            workspace_id="ws-test-123",
            numero_controle_pncp=f"pncp-{i}",
            title=f"Item {i}",
            triagem_resultado="DISCARD" if i == 0 else "MATCH",
            valor_estimado=1000.0,
            es_rank=i + 1,
        )
        db_session.add(cand)
    db_session.commit()

    service = WorkspaceService()
    candidates = service.get_candidates(db_session, ws.id)
    service.decision_service.record_semantic_triage(
        db_session, ws.id, candidates[0].id, "MATCH", "Atual", "rev-1"
    )
    service.decision_service.set_user_disposition(
        db_session, ws.id, candidates[0].id, "prioritized", "Usuário priorizou", "user", "rev-1"
    )
    service.decision_service.record_semantic_triage(
        db_session, ws.id, candidates[2].id, "PARTIAL", "Atual", "rev-1"
    )
    service.decision_service.record_semantic_triage(
        db_session, ws.id, candidates[3].id, "DISCARD", "Atual", "rev-1"
    )
    service.decision_service.record_quick_viability(
        db_session, ws.id, candidates[1].id, "discarded", "Sinal rápido"
    )
    stats = service.get_workspace_stats(db_session, "ws-test-123")

    assert stats["total_candidates"] == 4
    assert stats["total_avaliados"] == 3
    assert stats["total_pendentes"] == 1
    assert stats["total_matches"] == 2
    assert stats["semantic_triage_counts"] == {
        "MATCH": 1,
        "PARTIAL": 1,
        "DISCARD": 1,
        "UNKNOWN": 1,
    }
    assert stats["user_disposition_counts"] == {
        "prioritized": 1,
        "excluded": 0,
        "neutral": 3,
    }
    assert stats["quick_viability_counts"]["discarded"] == 1
    assert stats["valor_total_matches"] == 2000.0
    assert "triagem_counts" not in stats
    assert "user_flag_counts" not in stats

def test_workspace_agent_prompt_includes_correct_stats(db_session):
    ws = Workspace(
        id="ws-test-456",
        descricao_necessidade="Materiais CAIMO",
        criterios_json="{}",
        total_candidates=3
    )
    db_session.add(ws)

    for i in range(3):
        cand = WorkspaceCandidate(
            workspace_id="ws-test-456",
            numero_controle_pncp=f"pncp-{i}",
            title=f"Item {i}",
            triagem_resultado="MATCH",
            es_rank=i + 1,
        )
        db_session.add(cand)

    db_session.commit()

    mock_llm = MagicMock()
    mock_response = MagicMock()
    mock_response.content = "No workspace existem exatamente 29 contratações que deram match."
    mock_llm.invoke.return_value = mock_response

    service = WorkspaceService()
    candidates = service.get_candidates(db_session, ws.id)
    for candidate in candidates[:2]:
        service.decision_service.record_semantic_triage(
            db_session, ws.id, candidate.id, "MATCH", "Avaliação atual", "rev-1"
        )
    agent = WorkspaceAgent(workspace_service=service, llm=mock_llm)

    events = list(agent.run_task(db_session, "ws-test-456", "Quantas contratações deram match?"))

    completed_event = [e for e in events if e["step"] == "completed"]
    assert len(completed_event) == 1
    assert "29" in completed_event[0]["result"]

    # Historical candidate.triagem_resultado does not count as current assessment.
    assert mock_llm.invoke.called
    called_messages = mock_llm.invoke.call_args[0][0]
    human_msg = called_messages[1].content
    assert '"total_matches": 2' in human_msg
    assert '"MATCH": 2' in human_msg
    assert '"triagem_counts"' not in human_msg
    assert '"user_flag_counts"' not in human_msg
