"""Tests for Issue #45a: Schema & Cache Migration for Metadata Pre-fetch.

Verifies that:
1. WorkspaceCandidate has the 5 new columns (atas_json, atas_fetched_at,
   contratos_json, contratos_fetched_at, arquivos_fetched_at).
2. CacheContratacao has the source_type column.
3. Columns can be read/written via SQLAlchemy (round-trip).
"""

import pytest
from datetime import datetime
from sqlalchemy import create_engine, inspect
from sqlalchemy.orm import sessionmaker

from app.db.models import Base, CacheContratacao
from app.db.workspace_models import Workspace, WorkspaceCandidate, WorkspaceChat


@pytest.fixture
def db_session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    yield session
    session.close()


@pytest.fixture
def db_engine():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)
    yield engine


class TestWorkspaceCandidateNewColumns:
    """Verify the 5 new columns exist on WorkspaceCandidate."""

    def test_atas_json_column_exists(self, db_engine):
        inspector = inspect(db_engine)
        columns = [c["name"] for c in inspector.get_columns("workspace_candidates")]
        assert "atas_json" in columns

    def test_atas_fetched_at_column_exists(self, db_engine):
        inspector = inspect(db_engine)
        columns = [c["name"] for c in inspector.get_columns("workspace_candidates")]
        assert "atas_fetched_at" in columns

    def test_contratos_json_column_exists(self, db_engine):
        inspector = inspect(db_engine)
        columns = [c["name"] for c in inspector.get_columns("workspace_candidates")]
        assert "contratos_json" in columns

    def test_contratos_fetched_at_column_exists(self, db_engine):
        inspector = inspect(db_engine)
        columns = [c["name"] for c in inspector.get_columns("workspace_candidates")]
        assert "contratos_fetched_at" in columns

    def test_arquivos_fetched_at_column_exists(self, db_engine):
        inspector = inspect(db_engine)
        columns = [c["name"] for c in inspector.get_columns("workspace_candidates")]
        assert "arquivos_fetched_at" in columns


class TestWorkspaceCandidateColumnRoundTrip:
    """Verify new columns can store and retrieve data."""

    def test_write_and_read_atas_json(self, db_session):
        ws = Workspace(descricao_necessidade="test", criterios_json="{}")
        db_session.add(ws)
        db_session.flush()

        cand = WorkspaceCandidate(
            workspace_id=ws.id,
            numero_controle_pncp="00000000000191-1-000001/2026",
            atas_json='[{"id": 1, "titulo": "Ata de Registro de Preço"}]',
        )
        db_session.add(cand)
        db_session.commit()

        loaded = db_session.query(WorkspaceCandidate).first()
        assert loaded.atas_json is not None
        assert "Ata de Registro de Preço" in loaded.atas_json

    def test_write_and_read_atas_fetched_at(self, db_session):
        ws = Workspace(descricao_necessidade="test", criterios_json="{}")
        db_session.add(ws)
        db_session.flush()

        now = datetime.utcnow()
        cand = WorkspaceCandidate(
            workspace_id=ws.id,
            numero_controle_pncp="00000000000191-1-000001/2026",
            atas_fetched_at=now,
        )
        db_session.add(cand)
        db_session.commit()

        loaded = db_session.query(WorkspaceCandidate).first()
        assert loaded.atas_fetched_at is not None

    def test_write_and_read_contratos_json(self, db_session):
        ws = Workspace(descricao_necessidade="test", criterios_json="{}")
        db_session.add(ws)
        db_session.flush()

        cand = WorkspaceCandidate(
            workspace_id=ws.id,
            numero_controle_pncp="00000000000191-1-000001/2026",
            contratos_json='[{"id": 10, "numero": "2026/001"}]',
        )
        db_session.add(cand)
        db_session.commit()

        loaded = db_session.query(WorkspaceCandidate).first()
        assert loaded.contratos_json is not None
        assert "2026/001" in loaded.contratos_json

    def test_write_and_read_contratos_fetched_at(self, db_session):
        ws = Workspace(descricao_necessidade="test", criterios_json="{}")
        db_session.add(ws)
        db_session.flush()

        now = datetime.utcnow()
        cand = WorkspaceCandidate(
            workspace_id=ws.id,
            numero_controle_pncp="00000000000191-1-000001/2026",
            contratos_fetched_at=now,
        )
        db_session.add(cand)
        db_session.commit()

        loaded = db_session.query(WorkspaceCandidate).first()
        assert loaded.contratos_fetched_at is not None

    def test_write_and_read_arquivos_fetched_at(self, db_session):
        ws = Workspace(descricao_necessidade="test", criterios_json="{}")
        db_session.add(ws)
        db_session.flush()

        now = datetime.utcnow()
        cand = WorkspaceCandidate(
            workspace_id=ws.id,
            numero_controle_pncp="00000000000191-1-000001/2026",
            arquivos_fetched_at=now,
        )
        db_session.add(cand)
        db_session.commit()

        loaded = db_session.query(WorkspaceCandidate).first()
        assert loaded.arquivos_fetched_at is not None


class TestCacheContratacaoSourceType:
    """Verify CacheContratacao has source_type column."""

    def test_source_type_column_exists(self, db_engine):
        inspector = inspect(db_engine)
        columns = [c["name"] for c in inspector.get_columns("cache_contratacoes")]
        assert "source_type" in columns

    def test_source_type_default_value(self, db_session):
        cache = CacheContratacao(
            numero_controle_pncp="00000000000191-1-000001/2026",
            dados_json="{}",
        )
        db_session.add(cache)
        db_session.commit()

        loaded = db_session.query(CacheContratacao).first()
        assert loaded.source_type == "metadata"

    def test_source_type_variants(self, db_session):
        for st in ["metadata", "arquivos", "atas", "contratos"]:
            cache = CacheContratacao(
                numero_controle_pncp=f"test-{st}",
                dados_json="{}",
                source_type=st,
            )
            db_session.add(cache)
        db_session.commit()

        rows = db_session.query(CacheContratacao).all()
        assert len(rows) == 4
        assert {r.source_type for r in rows} == {"metadata", "arquivos", "atas", "contratos"}


class TestExistingColumnsUnaffected:
    """Verify existing columns still work after migration."""

    def test_metadata_json_still_works(self, db_session):
        ws = Workspace(descricao_necessidade="test", criterios_json="{}")
        db_session.add(ws)
        db_session.flush()

        cand = WorkspaceCandidate(
            workspace_id=ws.id,
            numero_controle_pncp="00000000000191-1-000001/2026",
            metadata_json='{"key": "value"}',
            metadata_fetched_at=datetime.utcnow(),
            arquivos_json='[{"id": 1}]',
        )
        db_session.add(cand)
        db_session.commit()

        loaded = db_session.query(WorkspaceCandidate).first()
        assert loaded.metadata_json is not None
        assert loaded.metadata_fetched_at is not None
        assert loaded.arquivos_json is not None
