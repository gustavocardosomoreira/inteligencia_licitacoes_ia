import pytest
from unittest.mock import MagicMock
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.workspace_models import Base, Workspace, WorkspaceCandidate
from app.domain.models import ContratacaoPNCP
from app.domain.procurement_repository import PNCPProcurementRepository
from app.services.embeddings import HelBERTAEmbeddingProvider

@pytest.fixture
def in_memory_db():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    yield session
    session.close()

def test_procurement_repository_fetch_deduplicate_and_rank(in_memory_db):
    """
    Test PNCPProcurementRepository deep interface method:
    Verifies multi-query derivation, deduplication, atomic DB persistence, and helBERTA re-ranking.
    """
    # Create workspace in memory DB
    ws = Workspace(
        id="ws-test-repo-100",
        descricao_necessidade="Aquisição de papel toalha para a prefeitura",
        criterios_json='{"objeto": "papel toalha", "sinonimos_tecnicos": ["guardanapo de papel", "papel higienico"]}'
    )
    in_memory_db.add(ws)
    in_memory_db.commit()

    # Mock IngestionService returning duplicate candidates across different queries
    mock_ingestion = MagicMock()
    mock_ingestion.buscar_editais_pncp.side_effect = lambda query, limit=50: [
        ContratacaoPNCP(
            id=1,
            numero_controle_pncp="13096029000160-1-000100/2026",
            title="Edital nº 100/2026 - Papel Toalha",
            description="Aquisição de Papel Toalha 100% Celulose",
            orgao_nome="PREFEITURA DE ARACAJU",
            uf="SE",
            valor_estimado=15000.0,
            modalidade_id=1,
            data_publicacao_pncp="2026-07-30T10:00:00"
        ),
        ContratacaoPNCP(
            id=2,
            numero_controle_pncp="13096029000160-1-000200/2026",
            title="Edital nº 200/2026 - Serviço de Segurança Armada",
            description="Contratação de Vigilância Armada",
            orgao_nome="PREFEITURA DE SOCORRO",
            uf="SE",
            valor_estimado=90000.0,
            modalidade_id=1,
            data_publicacao_pncp="2026-07-30T10:00:00"
        )
    ]

    embedding_provider = HelBERTAEmbeddingProvider()
    repo = PNCPProcurementRepository(ingestion_service=mock_ingestion, embedding_provider=embedding_provider)

    criterios = {
        "objeto": "papel toalha",
        "sinonimos_tecnicos": ["guardanapo de papel", "papel higienico"]
    }

    # Call deep interface method
    results = repo.fetch_and_rank_sample(
        db=in_memory_db,
        workspace_id="ws-test-repo-100",
        criteria=criterios,
        max_results=50
    )

    # 1. Deduplication check: even though 3 queries were run returning 6 total candidates, only 2 unique candidates should exist!
    assert len(results) == 2

    # 2. Persistence check: candidates should be saved in SQLite database
    db_candidates = in_memory_db.query(WorkspaceCandidate).filter_by(workspace_id="ws-test-repo-100").all()
    assert len(db_candidates) == 2

    # 3. Ranking check: Candidate 1 (Papel Toalha) should rank above Candidate 2 (Vigilância Armada) for a paper query!
    assert results[0].numero_controle_pncp == "13096029000160-1-000100/2026"
    assert results[0].blended_rank < results[1].blended_rank
