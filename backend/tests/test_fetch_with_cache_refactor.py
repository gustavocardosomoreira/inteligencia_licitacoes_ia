import json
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


class TestFetchWithCacheGeneric:
    """Verify the _fetch_with_cache generic method works for all source types."""

    def test_cache_miss_calls_api(self, db_session):
        ingestion = IngestionService(db_session=db_session)
        mock_api = MagicMock(return_value=[{"id": 1}, {"id": 2}])

        result = ingestion._fetch_with_cache(
            numero_controle_pncp="TEST-NC-001",
            source_type="arquivos",
            api_fetcher=mock_api,
        )

        mock_api.assert_called_once()
        assert result == [{"id": 1}, {"id": 2}]

        # Verify cache was written
        cache_entry = db_session.query(CacheContratacao).filter(
            CacheContratacao.numero_controle_pncp == "TEST-NC-001",
            CacheContratacao.source_type == "arquivos",
        ).first()
        assert cache_entry is not None
        assert json.loads(cache_entry.dados_json) == [{"id": 1}, {"id": 2}]

    def test_cache_hit_returns_cached(self, db_session):
        ingestion = IngestionService(db_session=db_session)

        # Pre-populate cache
        cache_entry = CacheContratacao(
            numero_controle_pncp="TEST-NC-002",
            source_type="atas",
            dados_json=json.dumps([{"ata": "cached"}]),
            updated_at=datetime.utcnow(),
        )
        db_session.add(cache_entry)
        db_session.commit()

        mock_api = MagicMock()

        result = ingestion._fetch_with_cache(
            numero_controle_pncp="TEST-NC-002",
            source_type="atas",
            api_fetcher=mock_api,
        )

        # API should NOT be called
        mock_api.assert_not_called()
        assert result == [{"ata": "cached"}]

    def test_cache_expired_calls_api(self, db_session):
        ingestion = IngestionService(db_session=db_session)

        # Pre-populate expired cache
        cache_entry = CacheContratacao(
            numero_controle_pncp="TEST-NC-003",
            source_type="contratos",
            dados_json=json.dumps([{"old": True}]),
            updated_at=datetime.utcnow() - timedelta(days=120),
        )
        db_session.add(cache_entry)
        db_session.commit()

        mock_api = MagicMock(return_value=[{"new": True}])

        result = ingestion._fetch_with_cache(
            numero_controle_pncp="TEST-NC-003",
            source_type="contratos",
            api_fetcher=mock_api,
        )

        mock_api.assert_called_once()
        assert result == [{"new": True}]

        # Verify cache was updated
        db_session.refresh(cache_entry)
        assert json.loads(cache_entry.dados_json) == [{"new": True}]

    def test_normalize_fn_applied(self, db_session):
        ingestion = IngestionService(db_session=db_session)
        mock_api = MagicMock(return_value={"raw": "data"})
        normalize = MagicMock(return_value=[{"normalized": True}])

        result = ingestion._fetch_with_cache(
            numero_controle_pncp="TEST-NC-004",
            source_type="arquivos",
            api_fetcher=mock_api,
            normalize_fn=normalize,
        )

        normalize.assert_called_once_with({"raw": "data"})
        assert result == [{"normalized": True}]

    def test_wrapper_methods_delegate_to_generic(self, db_session):
        """Verify the three wrapper methods correctly delegate."""
        ingestion = IngestionService(db_session=db_session)

        with patch.object(ingestion, '_fetch_with_cache', return_value=[{"test": True}]) as mock_generic:
            result = ingestion.buscar_arquivos_com_cache("NCP-001")
            mock_generic.assert_called_once()

        with patch.object(ingestion, '_fetch_with_cache', return_value=[{"test": True}]) as mock_generic:
            result = ingestion.buscar_atas_com_cache("CNPJ", 2026, 1)
            mock_generic.assert_called_once()

        with patch.object(ingestion, '_fetch_with_cache', return_value=[{"test": True}]) as mock_generic:
            result = ingestion.buscar_contratos_com_cache("CNPJ", 2026, 1)
            mock_generic.assert_called_once()
