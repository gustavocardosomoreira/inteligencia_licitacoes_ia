"""Tests for Issue #45c: MetadataScheduler background daemon.

Seams under test:
1. set_active_workspace_id / get_active_workspace_id (thread-safe)
2. _get_delay (3-stage delay constants)
3. _determine_fetch_type (70/15/15 weighting)
4. _get_candidates_needing_enrichment (DB query)
5. _enrich_one_candidate (orchestrates one fetch cycle)
6. _poll_once (single poll iteration)
"""

import pytest
from unittest.mock import MagicMock, patch, call
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.models import Base, CacheContratacao
from app.db.workspace_models import Workspace, WorkspaceCandidate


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
    engine = create_engine("sqlite://[:memory:]")
    Base.metadata.create_all(bind=engine)
    yield engine


@pytest.fixture
def scheduler():
    """Create a MetadataScheduler with mocked dependencies."""
    from app.services.scheduler import MetadataScheduler
    return MetadataScheduler()


class TestActiveWorkspaceTracking:
    """Seam: set_active_workspace_id / get_active_workspace_id."""

    def test_initial_active_is_none(self, scheduler):
        assert scheduler.get_active_workspace_id() is None

    def test_set_and_get(self, scheduler):
        scheduler.set_active_workspace_id("ws-123")
        assert scheduler.get_active_workspace_id() == "ws-123"

    def test_set_none_clears(self, scheduler):
        scheduler.set_active_workspace_id("ws-123")
        scheduler.set_active_workspace_id(None)
        assert scheduler.get_active_workspace_id() is None

    def test_set_new_overwrites(self, scheduler):
        scheduler.set_active_workspace_id("ws-1")
        scheduler.set_active_workspace_id("ws-2")
        assert scheduler.get_active_workspace_id() == "ws-2"


class TestGetDelay:
    """Seam: _get_delay(index) → 3-stage delay constants."""

    def test_stage_1_returns_300ms(self, scheduler):
        for i in range(5):
            assert scheduler._get_delay(i) == 0.3

    def test_stage_2_returns_5s(self, scheduler):
        for i in range(5, 30):
            assert scheduler._get_delay(i) == 5.0

    def test_stage_3_returns_10s(self, scheduler):
        for i in range(30, 50):
            assert scheduler._get_delay(i) == 10.0

    def test_boundary_5_is_stage_2(self, scheduler):
        assert scheduler._get_delay(5) == 5.0

    def test_boundary_30_is_stage_3(self, scheduler):
        assert scheduler._get_delay(30) == 10.0


class TestDetermineFetchType:
    """Seam: _determine_fetch_type(random_val) → which data type to fetch."""

    def test_metadata_range(self, scheduler):
        assert scheduler._determine_fetch_type(0.5) == "metadata"

    def test_atas_range(self, scheduler):
        assert scheduler._determine_fetch_type(0.80) == "atas"

    def test_contratos_range(self, scheduler):
        assert scheduler._determine_fetch_type(0.95) == "contratos"

    def test_boundary_metadata_to_atas(self, scheduler):
        assert scheduler._determine_fetch_type(0.69) == "metadata"
        assert scheduler._determine_fetch_type(0.70) == "atas"

    def test_boundary_atas_to_contratos(self, scheduler):
        assert scheduler._determine_fetch_type(0.84) == "atas"
        assert scheduler._determine_fetch_type(0.85) == "contratos"


class TestGetCandidatesNeedingEnrichment:
    """Seam: _get_candidates_needing_enrichment(db, workspace_id) → list of candidates."""

    def _make_candidate(self, db, workspace_id, ncp, **kwargs):
        ws = db.query(Workspace).filter_by(id=workspace_id).first()
        if not ws:
            ws = Workspace(id=workspace_id, descricao_necessidade="test", criterios_json="{}")
            db.add(ws)
            db.flush()
        defaults = {
            "numero_controle_pncp": ncp,
            "tem_resultado": True,
        }
        defaults.update(kwargs)
        cand = WorkspaceCandidate(workspace_id=workspace_id, **defaults)
        db.add(cand)
        db.commit()
        return cand

    def test_returns_candidates_missing_metadata(self, scheduler, db_session):
        self._make_candidate(db_session, "ws-1", "ncp-1", metadata_json=None)

        result = scheduler._get_candidates_needing_enrichment(db_session, "ws-1")
        assert len(result) == 1

    def test_skips_fully_enriched_candidates(self, scheduler, db_session):
        self._make_candidate(
            db_session, "ws-1", "ncp-1",
            metadata_json='{"key":"val"}',
            atas_json='[{"ata": 1}]',
            contratos_json='[{"cont": 1}]',
            arquivos_json='[{"arq": 1}]',
        )

        result = scheduler._get_candidates_needing_enrichment(db_session, "ws-1")
        assert len(result) == 0

    def test_returns_partially_enriched_candidates(self, scheduler, db_session):
        """Candidate with metadata but no atas/contratos should still be queued."""
        self._make_candidate(db_session, "ws-1", "ncp-1", metadata_json='{"key":"val"}')

        result = scheduler._get_candidates_needing_enrichment(db_session, "ws-1")
        assert len(result) == 1

    def test_skips_non_resultado_candidates(self, scheduler, db_session):
        self._make_candidate(db_session, "ws-1", "ncp-1", tem_resultado=False)

        result = scheduler._get_candidates_needing_enrichment(db_session, "ws-1")
        assert len(result) == 0

    def test_orders_by_natural_pncp_rank(self, scheduler, db_session):
        self._make_candidate(db_session, "ws-1", "ncp-2", es_rank=2, blended_rank=1.0)
        self._make_candidate(db_session, "ws-1", "ncp-1", es_rank=1, blended_rank=99.0)

        result = scheduler._get_candidates_needing_enrichment(db_session, "ws-1")
        assert len(result) == 2
        assert result[0].numero_controle_pncp == "ncp-1"
        assert result[1].numero_controle_pncp == "ncp-2"

    def test_no_active_workspace_falls_back_to_most_recent(self, scheduler, db_session):
        ws_old = Workspace(id="ws-old", descricao_necessidade="old", criterios_json="{}", created_at=datetime.utcnow() - timedelta(days=1))
        ws_new = Workspace(id="ws-new", descricao_necessidade="new", criterios_json="{}", created_at=datetime.utcnow())
        db_session.add_all([ws_old, ws_new])
        db_session.flush()
        self._make_candidate(db_session, "ws-old", "ncp-old")
        self._make_candidate(db_session, "ws-new", "ncp-new")

        result = scheduler._get_candidates_needing_enrichment(db_session, None)
        assert len(result) == 2
        # new workspace should be first since updated_at is more recent
        assert result[0].workspace_id == "ws-new"


class TestWorkspaceOrdering:
    """Verify active workspace is prioritized, then by updated_at."""

    def _make_workspace_with_candidate(self, db, ws_id, ncp, updated_at):
        ws = Workspace(id=ws_id, descricao_necessidade="test", criterios_json="{}")
        ws.updated_at = updated_at
        db.add(ws)
        db.flush()
        cand = WorkspaceCandidate(
            workspace_id=ws_id,
            numero_controle_pncp=ncp,
            tem_resultado=True,
            metadata_json=None,
        )
        db.add(cand)
        db.commit()

    def test_active_workspace_comes_first(self, scheduler, db_session):
        self._make_workspace_with_candidate(db_session, "ws-old", "ncp-old", datetime.utcnow() - timedelta(days=10))
        self._make_workspace_with_candidate(db_session, "ws-active", "ncp-active", datetime.utcnow() - timedelta(days=1))

        scheduler.set_active_workspace_id("ws-active")
        result = scheduler._get_candidates_needing_enrichment(db_session, "ws-active")
        # Only returns active workspace candidates when active is set
        assert len(result) == 1
        assert result[0].workspace_id == "ws-active"


@pytest.mark.parametrize(
    ("fetch_type", "cache_field", "freshness_field"),
    [
        ("metadata", "metadata_json", "metadata_fetched_at"),
        ("atas", "atas_json", "atas_fetched_at"),
        ("contratos", "contratos_json", "contratos_fetched_at"),
    ],
)
def test_needs_fetch_accepts_postgresql_aware_freshness_timestamp(
    scheduler, fetch_type, cache_field, freshness_field
):
    """Scheduler TTL checks must accept PostgreSQL's aware timestamps."""
    candidate = SimpleNamespace(
        **{
            cache_field: '{"cached": true}',
            freshness_field: datetime.now(timezone.utc),
        }
    )

    assert scheduler._needs_fetch(candidate, fetch_type) is False
