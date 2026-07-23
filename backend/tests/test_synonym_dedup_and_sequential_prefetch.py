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

def test_sequential_polite_prefetch(db_session):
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

    mock_meta = MagicMock()
    mock_meta.valorTotalEstimado = 450000.0
    mock_meta.itens = []
    mock_meta.model_dump.return_value = {"valorTotalEstimado": 450000.0}

    with patch.object(ingestion, "buscar_metadados_com_cache", return_value=mock_meta):
        start_time = time.time()
        service.prefetch_candidate_values_sequential(ws.id, fast_n=5, slow_n=30, db_session=db_session)
        elapsed = time.time() - start_time

        # Verify candidate updated
        db_session.refresh(cand)
        assert cand.valor_estimado == 450000.0
        assert cand.metadata_json is not None
        # Verify polite delay was applied (>= 0.25s)
        assert elapsed >= 0.25


def test_sequential_prefetch_three_tier_delays(db_session):
    ingestion = IngestionService(db_session=db_session)
    service = WorkspaceService(ingestion_service=ingestion)

    ws = Workspace(descricao_necessidade="Test Multi-tier", criterios_json="{}", total_candidates=35)
    db_session.add(ws)
    db_session.commit()

    # Add candidates: 0..4 (fast), 5..29 (slow), 30..34 (very slow)
    for i in range(35):
        cand = WorkspaceCandidate(
            workspace_id=ws.id,
            numero_controle_pncp=f"PNCP-{i}",
            title=f"Candidate {i}",
            valor_estimado=None
        )
        db_session.add(cand)
    db_session.commit()

    mock_meta = MagicMock()
    mock_meta.valorTotalEstimado = 1000.0
    mock_meta.itens = []
    mock_meta.model_dump.return_value = {"valorTotalEstimado": 1000.0}

    sleep_calls = []
    def mock_sleep(seconds):
        sleep_calls.append(seconds)

    with patch.object(ingestion, "buscar_metadados_com_cache", return_value=mock_meta), \
         patch("time.sleep", side_effect=mock_sleep):
        service.prefetch_candidate_values_sequential(ws.id, fast_n=5, slow_n=30, db_session=db_session)

    assert len(sleep_calls) == 35
    # First 5 items (idx 0..4) should sleep 0.3s
    assert sleep_calls[0:5] == [0.3, 0.3, 0.3, 0.3, 0.3]
    # Next 25 items (idx 5..29) should sleep 5.0s
    assert sleep_calls[5:30] == [5.0] * 25
    # Remaining items (idx 30..34) should sleep 10.0s
    assert sleep_calls[30:35] == [10.0] * 5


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
