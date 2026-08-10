import pytest
import time
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from unittest.mock import patch, MagicMock

from app.db.models import Base as AppBase
from app.db.workspace_models import Base as WorkspaceBase, Workspace, WorkspaceCandidate
from app.domain.models import CriteriosBusca, TipoClassificacao, ContratacaoPNCP, AtaRegistroPrecoPNCP
from app.services.ingestion import IngestionService
from app.services.workspace_service import WorkspaceService

@pytest.fixture
def db_session():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    AppBase.metadata.create_all(bind=engine)
    WorkspaceBase.metadata.create_all(bind=engine)
    TestingSessionLocal = sessionmaker(bind=engine)
    db = TestingSessionLocal()
    yield db
    db.close()

def test_synonym_dedup_and_multi_term_search(db_session):
    ingestion = IngestionService(db_session=db_session)
    service = WorkspaceService(ingestion_service=ingestion)

    mock_criterios = CriteriosBusca(
        objeto="uniformes",
        sinonimos_tecnicos=["fardamento", "vestuário"],
        tipo_classificacao=TipoClassificacao.SIMPLES,
        criterio_completo="Fornecimento de uniformes",
        criterio_parcial="Camisetas"
    )

    # Mock return values for primary search and synonyms containing overlap item
    edital_1 = ContratacaoPNCP(numero_controle_pncp="111", modalidade_id=14, title="Edital Uniformes 1", description="Uniformes", valorTotalEstimado=100.0, orgao_nome="Org A", uf="SP", data_publicacao_pncp="2026-01-01")
    edital_2 = ContratacaoPNCP(numero_controle_pncp="222", modalidade_id=14, title="Edital Fardamento 2", description="Fardamento", valorTotalEstimado=200.0, orgao_nome="Org B", uf="RJ", data_publicacao_pncp="2026-01-02")

    def mock_buscar(termo_busca, max_resultados=100, **kwargs):
        if "uniformes" in termo_busca:
            return [edital_1]
        elif "fardamento" in termo_busca:
            return [edital_1, edital_2] # edital_1 is duplicate
        return [edital_2]

    with patch.object(service.triage_service, "gerar_criterios_de_busca", return_value=mock_criterios), \
         patch.object(ingestion, "buscar_lista_contratacoes", side_effect=mock_buscar), \
         patch("threading.Thread"):

        ws = service.create_workspace(
            db=db_session,
            descricao_necessidade="Compra de uniformes escolares e fardamento",
            criterios={},
            max_pncp_results=50,
            tipo_busca="editais"
        )

        assert ws.total_candidates == 2
        candidates = service.get_candidates(db_session, ws.id)
        pncp_numbers = [c.numero_controle_pncp for c in candidates]
        assert len(pncp_numbers) == 2
        assert "111" in pncp_numbers
        assert "222" in pncp_numbers

def test_sequential_polite_prefetch_is_now_noop(db_session):
    """prefetch_candidate_values_sequential is now a no-op (replaced by MetadataScheduler)."""
    ingestion = IngestionService(db_session=db_session)
    service = WorkspaceService(ingestion_service=ingestion)

    ws = Workspace(descricao_necessidade="Test", criterios_json="{}", total_candidates=1)
    db_session.add(ws)
    db_session.commit()

    cand = WorkspaceCandidate(
        workspace_id=ws.id,
        numero_controle_pncp="333",
        title="Candidate 333",
        valor_estimado=None
    )
    db_session.add(cand)
    db_session.commit()

    # Should be a no-op now
    service.prefetch_candidate_values_sequential(ws.id, fast_n=5, slow_n=30, db_session=db_session)

    # Verify candidate was NOT modified
    db_session.refresh(cand)
    assert cand.valor_estimado is None
    assert cand.metadata_json is None


def test_sequential_prefetch_three_tier_delays_is_now_noop(db_session):
    """The three-tier delay logic now lives in MetadataScheduler._get_delay."""
    ingestion = IngestionService(db_session=db_session)
    service = WorkspaceService(ingestion_service=ingestion)

    ws = Workspace(descricao_necessidade="Test Multi-tier", criterios_json="{}", total_candidates=35)
    db_session.add(ws)
    db_session.commit()

    for i in range(35):
        cand = WorkspaceCandidate(
            workspace_id=ws.id,
            numero_controle_pncp=f"PNCP-{i}",
            title=f"Candidate {i}",
            valor_estimado=None
        )
        db_session.add(cand)
    db_session.commit()

    # Should be a no-op - no sleep calls should be made
    service.prefetch_candidate_values_sequential(ws.id, fast_n=5, slow_n=30, db_session=db_session)

    # Verify no candidates were modified
    for i in range(35):
        c = db_session.query(WorkspaceCandidate).filter_by(numero_controle_pncp=f"PNCP-{i}").first()
        assert c.valor_estimado is None
    
    # Verify three-tier logic is now in MetadataScheduler
    from app.services.scheduler import MetadataScheduler
    s = MetadataScheduler()
    assert s._get_delay(0) == 0.3
    assert s._get_delay(5) == 5.0
    assert s._get_delay(30) == 10.0



def test_search_scope_atas(db_session):
    ingestion = IngestionService(db_session=db_session)
    service = WorkspaceService(ingestion_service=ingestion)

    ata_mock = AtaRegistroPrecoPNCP(
        numero_controle_pncp_ata="ATA-999",
        numero_ata="999/2026",
        objeto="Ata de Registro de Preço de Computadores",
        valor_estimado=120000.0,
        orgao_nome="Órgão X",
        uf="DF",
        vigencia_inicio="2026-03-01",
        permite_adesao=True
    )


    with patch.object(ingestion, "buscar_atas_rp", return_value=[ata_mock]), \
         patch.object(service.triage_service, "gerar_criterios_de_busca", return_value=None), \
         patch("threading.Thread"):

        ws = service.create_workspace(
            db=db_session,
            descricao_necessidade="Aquisição de computadores via ata",
            criterios={"objeto": "computadores"},
            tipo_busca="atas"
        )

        assert ws.tipo_busca == "atas"
        cands = service.get_candidates(db_session, ws.id)
        assert len(cands) == 1
        assert cands[0].tipo_documento == "ata"
        assert cands[0].permite_adesao is True
