import json
from datetime import datetime, timezone
from unittest.mock import MagicMock, patch
import pytest
from dateutil.relativedelta import relativedelta
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.models import Base, CacheContratacao
from app.domain.models import ContratacaoPNCP
from app.services.ingestion import IngestionService

@pytest.fixture
def db_session():
    """Cria uma sessão de banco de dados SQLite em memória para isolamento dos testes."""
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool
    )
    Base.metadata.create_all(bind=engine)
    TestingSessionLocal = sessionmaker(bind=engine)
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()

@pytest.fixture
def ingestion_service(db_session):
    """Instancia o IngestionService injetando a sessão de testes."""
    return IngestionService(db_session=db_session)

def test_buscar_lista_contratacoes_sucesso(ingestion_service):
    """Garante que a busca de lista de contratações faz o parse correto de itens válidos e ignora inválidos."""
    mock_payload = {
        "data": [
            {
                "numero_controle_pncp": "11111-2026-0001",
                "orgao_nome": "Órgão Teste 1",
                "modalidade_id": 5,
                "data_publicacao_pncp": "2026-07-01",
                "valorTotalEstimado": 10000.0,
                "title": "Compra de Notebooks",
                "description": "Notebooks i7 16GB"
            },
            {
                "numero_controle_pncp": "invalid-item",
                "orgao_nome": "Órgão Inválido",
                "modalidade_id": "not-an-integer",  # Deve falhar na validação do Pydantic por tipo incompatível
                "data_publicacao_pncp": "2026-07-02"
            },
            {
                "numero_controle_pncp": "22222-2026-0002",
                "orgao_nome": "Órgão Teste 2",
                "modalidade_id": 1,
                "data_publicacao_pncp": "2026-07-02",
                "valorTotalEstimado": 25000.0,
                "title": "Serviços de Internet",
                "description": "Link dedicado 100Mbps"
            }
        ]
    }

    with patch.object(ingestion_service.pncp_client, "buscar_contratacoes_por_texto", return_value=mock_payload) as mock_api:
        resultados = ingestion_service.buscar_lista_contratacoes("notebook", "2026-07-01")
        
        mock_api.assert_called_once_with("notebook", "2026-07-01")
        assert len(resultados) == 2
        assert resultados[0].numero_controle_pncp == "11111-2026-0001"
        assert resultados[0].orgao_nome == "Órgão Teste 1"
        assert resultados[1].numero_controle_pncp == "22222-2026-0002"
        assert resultados[1].orgao_nome == "Órgão Teste 2"

def test_buscar_metadados_com_cache_miss(ingestion_service, db_session):
    """Verifica comportamento quando o item não está no cache: bate na API e salva no SQLite."""
    numero_controle = "33333-2026-0003"
    mock_dados = {
        "numero_controle_pncp": numero_controle,
        "orgao_nome": "Ministério da Inovação",
        "modalidade_id": 3,
        "data_publicacao_pncp": "2026-07-10",
        "valorTotalEstimado": 50000.0,
        "title": "Serviço de Nuvem",
        "description": "Servidores Cloud"
    }

    with patch.object(ingestion_service.pncp_client, "buscar_metadados_contratacao", return_value=mock_dados) as mock_api:
        # Garante que não há registro inicial no DB
        assert db_session.query(CacheContratacao).filter_by(numero_controle_pncp=numero_controle).first() is None
        
        resultado = ingestion_service.buscar_metadados_com_cache(numero_controle)
        
        mock_api.assert_called_once_with(numero_controle)
        assert resultado is not None
        assert resultado.numero_controle_pncp == numero_controle
        assert resultado.orgao_nome == "Ministério da Inovação"

        # Verifica se o cache foi gravado no banco de dados
        entry = db_session.query(CacheContratacao).filter_by(numero_controle_pncp=numero_controle).first()
        assert entry is not None
        assert json.loads(entry.dados_json) == mock_dados

def test_buscar_metadados_com_cache_hit(ingestion_service, db_session):
    """Verifica comportamento no Cache Hit: retorna diretamente do SQLite sem bater na API."""
    numero_controle = "44444-2026-0004"
    mock_dados = {
        "numero_controle_pncp": numero_controle,
        "orgao_nome": "Tribunal de Contas",
        "modalidade_id": 1,
        "data_publicacao_pncp": "2026-07-12",
        "valorTotalEstimado": 80000.0,
        "title": "Licenciamento de Software",
        "description": "Licenças Office 365"
    }

    # Salva no cache com data de atualização recente (hoje)
    cache_entry = CacheContratacao(
        numero_controle_pncp=numero_controle,
        dados_json=json.dumps(mock_dados),
        updated_at=datetime.utcnow()
    )
    db_session.add(cache_entry)
    db_session.commit()

    with patch.object(ingestion_service.pncp_client, "buscar_metadados_contratacao") as mock_api:
        resultado = ingestion_service.buscar_metadados_com_cache(numero_controle)
        
        mock_api.assert_not_called() # Não deve bater na API
        assert resultado is not None
        assert resultado.numero_controle_pncp == numero_controle
        assert resultado.orgao_nome == "Tribunal de Contas"

def test_buscar_metadados_com_cache_expirado(ingestion_service, db_session):
    """Verifica comportamento com Cache Expirado (> 3 meses): bate na API para atualizar."""
    numero_controle = "55555-2026-0005"
    dados_antigos = {
        "numero_controle_pncp": numero_controle,
        "orgao_nome": "Prefeitura de Teste (Nome Antigo)",
        "modalidade_id": 1,
        "data_publicacao_pncp": "2026-01-01",
        "valorTotalEstimado": 10000.0,
        "title": "Reforma do Prédio",
        "description": "Fase 1"
    }
    dados_novos = {
        "numero_controle_pncp": numero_controle,
        "orgao_nome": "Prefeitura de Teste (Nome Novo)",
        "modalidade_id": 1,
        "data_publicacao_pncp": "2026-01-01",
        "valorTotalEstimado": 12000.0,
        "title": "Reforma do Prédio",
        "description": "Fase 1 - Aditivo"
    }

    # Salva no cache com data antiga (4 meses atrás)
    quatro_meses_atras = datetime.utcnow() - relativedelta(months=4)
    cache_entry = CacheContratacao(
        numero_controle_pncp=numero_controle,
        dados_json=json.dumps(dados_antigos),
        updated_at=quatro_meses_atras
    )
    db_session.add(cache_entry)
    db_session.commit()

    with patch.object(ingestion_service.pncp_client, "buscar_metadados_contratacao", return_value=dados_novos) as mock_api:
        resultado = ingestion_service.buscar_metadados_com_cache(numero_controle)
        
        mock_api.assert_called_once_with(numero_controle) # Deve bater na API pois expirou
        assert resultado is not None
        assert resultado.orgao_nome == "Prefeitura de Teste (Nome Novo)"
        assert resultado.valorTotalEstimado == 12000.0

        # Verifica se o cache no banco de dados foi atualizado
        db_session.refresh(cache_entry)
        assert json.loads(cache_entry.dados_json) == dados_novos
        assert cache_entry.updated_at > quatro_meses_atras

def test_buscar_metadados_com_cache_corrompido(ingestion_service, db_session):
    """Garante resiliência: se o JSON do cache estiver corrompido, refaz a busca na API."""
    numero_controle = "66666-2026-0006"
    mock_dados = {
        "numero_controle_pncp": numero_controle,
        "orgao_nome": "Secretaria de Saúde",
        "modalidade_id": 2,
        "data_publicacao_pncp": "2026-07-14",
        "valorTotalEstimado": 200000.0,
        "title": "Aquisição de Vacinas",
        "description": "Doses variadas"
    }

    # Salva JSON corrompido no banco
    cache_entry = CacheContratacao(
        numero_controle_pncp=numero_controle,
        dados_json="{corrupt-json...",
        updated_at=datetime.utcnow()
    )
    db_session.add(cache_entry)
    db_session.commit()

    with patch.object(ingestion_service.pncp_client, "buscar_metadados_contratacao", return_value=mock_dados) as mock_api:
        resultado = ingestion_service.buscar_metadados_com_cache(numero_controle)
        
        mock_api.assert_called_once_with(numero_controle) # Forçou API pelo erro de parse
        assert resultado is not None
        assert resultado.numero_controle_pncp == numero_controle
        assert resultado.orgao_nome == "Secretaria de Saúde"

        # O cache no banco de dados deve ter sido sobrescrito com JSON válido
        db_session.refresh(cache_entry)
        assert json.loads(cache_entry.dados_json) == mock_dados
