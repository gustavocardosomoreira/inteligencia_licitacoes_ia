import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from unittest.mock import patch, MagicMock

from app.db.workspace_models import Base, Workspace, WorkspaceCandidate
from app.domain.models import ResultadoTriagem, ResultadoTriagemEnum
from app.services.ingestion import IngestionService
from app.services.workspace_service import WorkspaceService

@pytest.fixture
def db_session():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    TestingSessionLocal = sessionmaker(bind=engine)
    db = TestingSessionLocal()
    yield db
    db.close()

def test_evaluate_batch_candidate_highlight_and_slm_tier(db_session):
    ingestion = IngestionService(db_session=db_session)
    service = WorkspaceService(ingestion_service=ingestion)

    ws = Workspace(descricao_necessidade="Compra de materiais de escritório", criterios_json='{"objeto": "materiais de escritório"}', total_candidates=2)

    db_session.add(ws)
    db_session.commit()

    cand1 = WorkspaceCandidate(
        workspace_id=ws.id,
        numero_controle_pncp="CARD-001",
        title="Canetas e Papel A4",
        description="Forncimento de canetas esferográficas",
        triagem_resultado=None
    )
    cand2 = WorkspaceCandidate(
        workspace_id=ws.id,
        numero_controle_pncp="CARD-002",
        title="Construção de Ponte",
        description="Obras civis pesadas",
        triagem_resultado=None
    )
    db_session.add_all([cand1, cand2])
    db_session.commit()

    mock_resultado = ResultadoTriagem(
        analysis="Atende plenamente aos requisitos de material de escritório.",
        resultado=ResultadoTriagemEnum.MATCH
    )

    with patch.object(service.triage_service, "avaliar_candidato_single", return_value=mock_resultado):

        # Trigger batch evaluation for top 1 candidate
        evaluated = service.evaluate_batch(db_session, ws.id, limit=1)
        assert len(evaluated) == 1
        assert evaluated[0].id == cand1.id
        
        # Verify candidate1 was updated with triage result
        db_session.refresh(cand1)
        assert cand1.triagem_resultado == "MATCH"
        assert cand1.triagem_justificativa == "Atende plenamente aos requisitos de material de escritório."

        # Verify candidate2 remains unevaluated in queue
        db_session.refresh(cand2)
        assert cand2.triagem_resultado is None
