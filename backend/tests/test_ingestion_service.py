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
    # /api/search/ returns {'items': [...], 'total': N}
    mock_payload = {
        "items": [
            {
                "numero_controle_pncp": "11111-2026-0001",
                "orgao_nome": "Órgão Teste 1",
                "modalidade_licitacao_id": 5,       # search-API key
                "data_publicacao_pncp": "2026-07-01",
                "valor_global": 10000.0,             # search-API key
                "title": "Compra de Notebooks",
                "description": "Notebooks i7 16GB"
            },
            {
                "numero_controle_pncp": "22222-2026-0002",
                "orgao_nome": "Órgão Teste 2",
                "modalidade_licitacao_id": 1,
                "data_publicacao_pncp": "2026-07-02",
                "valor_global": 25000.0,
                "title": "Serviços de Internet",
                "description": "Link dedicado 100Mbps"
            }
        ],
        "total": 2
    }

    with patch.object(ingestion_service.pncp_client, "buscar_contratacoes_por_texto", return_value=mock_payload) as mock_api:
        resultados = ingestion_service.buscar_lista_contratacoes("notebook", "2026-07-01")

        mock_api.assert_called_once_with(query="notebook", data_inicial="2026-07-01", data_final=None, pagina=1, tamanho_pagina=20, status="todos")
        assert len(resultados) == 2
        assert resultados[0].numero_controle_pncp == "11111-2026-0001"
        assert resultados[0].orgao_nome == "Órgão Teste 1"
        assert resultados[1].numero_controle_pncp == "22222-2026-0002"
        assert resultados[1].orgao_nome == "Órgão Teste 2"

def test_buscar_lista_contratacoes_com_status(ingestion_service):
    """Garante que status é repassado ao PNCPClient e que os itens do /api/search/ são mapeados corretamente."""
    mock_payload = {
        "items": [
            {
                "numero_controle_pncp": "33333-2026-0003",
                "orgao_nome": "Ministério da Ciência",
                "modalidade_licitacao_id": 6,       # mapped  → modalidade_id
                "data_publicacao_pncp": "2026-07-10",
                "valor_global": 50000.0,             # mapped  → valorTotalEstimado
                "item_url": "/compras/12345/2026/3",  # used to build linkSistemaOrigem
                "title": "Serviços de TI",
                "description": "Suporte infraestrutura",
                "unidade_nome": "CGTI",
                "esfera_nome": "Federal",
                "uf": "DF",
            }
        ],
        "total": 1
    }

    with patch.object(ingestion_service.pncp_client, "buscar_contratacoes_por_texto", return_value=mock_payload) as mock_api:
        resultados = ingestion_service.buscar_lista_contratacoes(
            "ar condicionado", "2026-07-01", status="recebendo_proposta"
        )

        # status must be forwarded to the PNCP client
        mock_api.assert_called_once_with(query="ar condicionado", data_inicial="2026-07-01", data_final=None, pagina=1, tamanho_pagina=20, status="recebendo_proposta")


        assert len(resultados) == 1
        c = resultados[0]
        assert c.numero_controle_pncp == "33333-2026-0003"
        assert c.modalidade_id == 6                            # correctly mapped from modalidade_licitacao_id
        assert c.valorTotalEstimado == 50000.0                 # correctly mapped from valor_global
        assert "pncp.gov.br/app/compras" in (c.linkSistemaOrigem or "")
        assert c.unidade_nome == "CGTI"
        assert c.esfera_nome == "Federal"
        assert c.uf == "DF"


def test_buscar_lista_contratacoes_backward_compat_data_key(ingestion_service):
    """Garante que a chave legada 'data' ainda é aceita (compatibilidade com respostas antigas)."""
    mock_payload = {
        "data": [
            {
                "numero_controle_pncp": "44444-2026-0004",
                "orgao_nome": "Autarquia X",
                "modalidade_id": 2,
                "data_publicacao_pncp": "2026-07-05",
            }
        ]
    }

    with patch.object(ingestion_service.pncp_client, "buscar_contratacoes_por_texto", return_value=mock_payload):
        resultados = ingestion_service.buscar_lista_contratacoes("impressora", "2026-07-01")

        assert len(resultados) == 1
        assert resultados[0].numero_controle_pncp == "44444-2026-0004"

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


def test_buscar_metadados_com_cache_hit_accepts_postgresql_aware_timestamp():
    """A PostgreSQL cache hit must not compare aware and naive datetimes."""
    numero_controle = "aware-cache-2026"
    cached_payload = {
        "numero_controle_pncp": numero_controle,
        "orgao_nome": "Órgão UTC",
        "modalidade_id": 1,
        "data_publicacao_pncp": "2026-07-12",
        "valorTotalEstimado": 80000.0,
        "title": "Cache PostgreSQL",
        "description": "Metadado com timestamp UTC",
    }
    cache_entry = MagicMock(
        updated_at=datetime.now(timezone.utc),
        dados_json=json.dumps(cached_payload),
    )
    db = MagicMock()
    db.query.return_value.filter.return_value.first.return_value = cache_entry
    pncp_client = MagicMock()

    result = IngestionService(
        db_session=db, pncp_client=pncp_client
    ).buscar_metadados_com_cache(numero_controle)

    pncp_client.buscar_metadados_contratacao.assert_not_called()
    assert result.valorTotalEstimado == 80000.0


def test_metadata_cache_ignores_ata_cache_with_same_pncp_key(db_session):
    """Metadata reads must not deserialize a same-key Ata document cache."""
    numero_controle = "metadata-and-ata-2026"
    db_session.add_all(
        [
            CacheContratacao(
                numero_controle_pncp=numero_controle,
                source_type="atas",
                dados_json=json.dumps([{"id": 12, "titulo": "ata.pdf"}]),
            ),
            CacheContratacao(
                numero_controle_pncp=numero_controle,
                source_type="metadata",
                dados_json=json.dumps(
                    {
                        "numero_controle_pncp": numero_controle,
                        "orgao_nome": "Órgão correto",
                        "modalidade_id": 1,
                        "data_publicacao_pncp": "2026-07-12",
                        "valorTotalEstimado": 80000.0,
                        "title": "Metadado correto",
                        "description": "Não é uma lista de arquivos",
                    }
                ),
            ),
        ]
    )
    db_session.commit()
    pncp_client = MagicMock()

    result = IngestionService(
        db_session=db_session, pncp_client=pncp_client
    ).buscar_metadados_com_cache(numero_controle)

    pncp_client.buscar_metadados_contratacao.assert_not_called()
    assert result.orgao_nome == "Órgão correto"
    assert result.valorTotalEstimado == 80000.0


def test_document_cache_hit_accepts_postgresql_aware_timestamp():
    """The Ata/Contrato cache path shares the PostgreSQL TTL contract."""
    cached_files = [{"id": 12, "titulo": "ata.pdf"}]
    cache_entry = MagicMock(
        updated_at=datetime.now(timezone.utc),
        dados_json=json.dumps(cached_files),
    )
    db = MagicMock()
    db.query.return_value.filter.return_value.first.return_value = cache_entry
    api_fetcher = MagicMock()

    result = IngestionService(
        db_session=db, pncp_client=MagicMock()
    )._fetch_with_cache(
        numero_controle_pncp="aware-ata-cache-2026",
        source_type="atas",
        api_fetcher=api_fetcher,
    )

    api_fetcher.assert_not_called()
    assert result == cached_files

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
