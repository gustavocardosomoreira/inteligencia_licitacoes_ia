"""Tests for Issue #45b: IngestionService Cache-Aware Methods.

Verifies that:
1. buscar_arquivos_com_cache delegates to PNCPClient.listar_arquivos on cache miss.
2. buscar_atas_com_cache delegates to PNCPClient.buscar_atas_por_compra on cache miss.
3. buscar_contratos_com_cache delegates to PNCPClient.buscar_contratos_por_compra on cache miss.
4. Cache hit returns cached data without calling PNCPClient.
5. Each method uses the correct source_type for CacheContratacao.
"""

import pytest
from unittest.mock import MagicMock, patch
from datetime import datetime, timedelta
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.models import Base, CacheContratacao
from app.services.ingestion import IngestionService


@pytest.fixture
def db_session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    yield session
    session.close()


@pytest.fixture
def mock_pncp():
    client = MagicMock()
    return client


@pytest.fixture
def ingestion_service(db_session, mock_pncp):
    svc = IngestionService(db_session=db_session)
    svc.pncp_client = mock_pncp
    return svc


class TestBuscarArquivosComCache:
    """buscar_arquivos_com_cache: cache miss → PNCPClient, cache hit → return cached."""

    def test_cache_miss_calls_pncp_client(self, ingestion_service, mock_pncp):
        ncp = "00000000000191-1-000001/2026"
        mock_pncp.listar_arquivos.return_value = [
            {"sequencialDocumento": 1, "titulo": "Edital", "url": "https://ex.com/edital.pdf", "tipoDocumentoId": 2}
        ]

        result = ingestion_service.buscar_arquivos_com_cache(ncp)

        mock_pncp.listar_arquivos.assert_called_once_with(ncp, source_type="contratacao")
        assert len(result) == 1
        assert result[0]["titulo"] == "Edital"

    def test_cache_hit_returns_cached_data(self, ingestion_service, mock_pncp, db_session):
        ncp = "00000000000191-1-000001/2026"
        cached_data = [{"id": 1, "titulo": "Cached File"}]
        cache = CacheContratacao(
            numero_controle_pncp=ncp,
            source_type="arquivos",
            dados_json='[{"id": 1, "titulo": "Cached File"}]',
        )
        db_session.add(cache)
        db_session.commit()

        result = ingestion_service.buscar_arquivos_com_cache(ncp)

        mock_pncp.listar_arquivos.assert_not_called()
        assert result == cached_data

    def test_cache_expired_calls_pncp(self, ingestion_service, mock_pncp, db_session):
        ncp = "00000000000191-1-000001/2026"
        old_data = [{"id": 1, "titulo": "Old"}]
        cache = CacheContratacao(
            numero_controle_pncp=ncp,
            source_type="arquivos",
            dados_json='[{"id": 1, "titulo": "Old"}]',
            updated_at=datetime.utcnow() - timedelta(days=120),  # > 3 months
        )
        db_session.add(cache)
        db_session.commit()

        mock_pncp.listar_arquivos.return_value = [{"sequencialDocumento": 2, "titulo": "New", "url": "https://ex.com/new.pdf", "tipoDocumentoId": 2}]

        result = ingestion_service.buscar_arquivos_com_cache(ncp)

        mock_pncp.listar_arquivos.assert_called_once()
        assert result[0]["titulo"] == "New"


class TestBuscarAtasComCache:
    """buscar_atas_com_cache: cache miss → PNCPClient, cache hit → return cached."""

    def test_cache_miss_calls_pncp_client(self, ingestion_service, mock_pncp):
        cnpj = "19100000000191"
        ano = 2026
        seq = 1
        mock_pncp.buscar_atas_por_compra.return_value = [
            {"numeroAtaRegistroPreco": "ATA-001", "objeto": "Água mineral"}
        ]

        result = ingestion_service.buscar_atas_com_cache(cnpj, ano, seq)

        mock_pncp.buscar_atas_por_compra.assert_called_once_with(cnpj, ano, seq)
        assert len(result) == 1
        assert result[0]["numeroAtaRegistroPreco"] == "ATA-001"

    def test_cache_hit_returns_cached_data(self, ingestion_service, mock_pncp, db_session):
        ncp_key = "19100000000191-2026-1"  # composite key format: cnpj-ano-seq
        cached = [{"numeroAtaRegistroPreco": "CACHED-ATA"}]
        cache = CacheContratacao(
            numero_controle_pncp=ncp_key,
            source_type="atas",
            dados_json='[{"numeroAtaRegistroPreco": "CACHED-ATA"}]',
        )
        db_session.add(cache)
        db_session.commit()

        result = ingestion_service.buscar_atas_com_cache("19100000000191", 2026, 1)

        mock_pncp.buscar_atas_por_compra.assert_not_called()
        assert result == cached


class TestBuscarContratosComCache:
    """buscar_contratos_com_cache: cache miss → PNCPClient, cache hit → return cached."""

    def test_cache_miss_calls_pncp_client(self, ingestion_service, mock_pncp):
        cnpj = "19100000000191"
        ano = 2026
        seq = 1
        mock_pncp.buscar_contratos_por_compra.return_value = [
            {"numeroContrato": "CONTRATO-001", "objeto": "Fornecimento"}
        ]

        result = ingestion_service.buscar_contratos_com_cache(cnpj, ano, seq)

        mock_pncp.buscar_contratos_por_compra.assert_called_once_with(cnpj, ano, seq)
        assert len(result) == 1
        assert result[0]["numeroContrato"] == "CONTRATO-001"

    def test_cache_hit_returns_cached_data(self, ingestion_service, mock_pncp, db_session):
        ncp_key = "19100000000191-2026-1"  # composite key format: cnpj-ano-seq
        cached = [{"numeroContrato": "CACHED-CONTRATO"}]
        cache = CacheContratacao(
            numero_controle_pncp=ncp_key,
            source_type="contratos",
            dados_json='[{"numeroContrato": "CACHED-CONTRATO"}]',
        )
        db_session.add(cache)
        db_session.commit()

        result = ingestion_service.buscar_contratos_com_cache("19100000000191", 2026, 1)

        mock_pncp.buscar_contratos_por_compra.assert_not_called()
        assert result == cached


class TestCachePersistence:
    """Verify cache entries are written to DB after PNCP fetch."""

    def test_arquivos_cache_written_to_db(self, ingestion_service, mock_pncp, db_session):
        ncp = "00000000000191-1-000001/2026"
        mock_pncp.listar_arquivos.return_value = [
            {"sequencialDocumento": 1, "titulo": "Teste", "url": "https://x.com/t.pdf", "tipoDocumentoId": 2}
        ]

        ingestion_service.buscar_arquivos_com_cache(ncp)

        cache = db_session.query(CacheContratacao).filter_by(
            numero_controle_pncp=ncp, source_type="arquivos"
        ).first()
        assert cache is not None
        assert "Teste" in cache.dados_json

    def test_atas_cache_written_to_db(self, ingestion_service, mock_pncp, db_session):
        mock_pncp.buscar_atas_por_compra.return_value = [
            {"numeroAtaRegistroPreco": "ATA-NEW"}
        ]

        ingestion_service.buscar_atas_com_cache("19100000000191", 2026, 1)

        cache = db_session.query(CacheContratacao).filter_by(
            numero_controle_pncp="19100000000191-2026-1", source_type="atas"
        ).first()
        assert cache is not None
        assert "ATA-NEW" in cache.dados_json

    def test_contratos_cache_written_to_db(self, ingestion_service, mock_pncp, db_session):
        mock_pncp.buscar_contratos_por_compra.return_value = [
            {"numeroContrato": "CONT-NEW"}
        ]

        ingestion_service.buscar_contratos_com_cache("19100000000191", 2026, 1)

        cache = db_session.query(CacheContratacao).filter_by(
            numero_controle_pncp="19100000000191-2026-1", source_type="contratos"
        ).first()
        assert cache is not None
        assert "CONT-NEW" in cache.dados_json
