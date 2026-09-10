"""
Tests for FileEnrichmentService (Issue #56).

Seam: FileEnrichmentService.enrich_candidate_files(candidate) → list[dict]

Mocks:
- PNCPClient (system boundary — external API)
- DB session (in-memory SQLite, no mock needed — real seam)
"""

import json
import pytest
from datetime import datetime, timezone
from unittest.mock import MagicMock, patch
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.models import Base
from app.db.workspace_models import Workspace, WorkspaceCandidate


ATA_NCP = "80881915000192-1-000010/2026"
CONTRATO_NCP = "80881915000192-1-000020/2026"


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def db_session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    yield session
    session.close()


@pytest.fixture
def mock_pncp_client():
    client = MagicMock()
    client.buscar_atas_por_compra_strict.return_value = []
    client.buscar_contratos_por_compra_strict.return_value = []
    client.listar_arquivos_strict.return_value = []
    return client


@pytest.fixture
def enrichment_service(mock_pncp_client, db_session):
    from app.services.file_enrichment import FileEnrichmentService
    return FileEnrichmentService(pncp_client=mock_pncp_client, db=db_session)


def _make_candidate(db_session, **kwargs):
    """Helper to create a Workspace + WorkspaceCandidate and return the candidate."""
    ws = Workspace(id="ws-test", descricao_necessidade="Teste", criterios_json="{}")
    db_session.add(ws)
    db_session.flush()

    defaults = {
        "workspace_id": "ws-test",
        "numero_controle_pncp": "80881915000192-1-000044/2026",
        "tem_resultado": False,
    }
    defaults.update(kwargs)
    cand = WorkspaceCandidate(**defaults)
    db_session.add(cand)
    db_session.commit()
    return cand


# ===========================================================================
# TICKET 56a — Cache-only enrichment
# ===========================================================================

class TestCacheOnlyEnrichment:
    """Enrichment from pre-warmed DB caches — no PNCP calls."""

    def test_merges_arquivos_and_atas(self, enrichment_service, db_session):
        """All three caches populated → merged into one unified list."""
        arquivos = [
            {"id": 1, "titulo": "Edital.pdf", "tipo_documento_id": 1},
            {"id": 2, "titulo": "TR.pdf", "tipo_documento_id": 4},
        ]
        atas = [
            {"id": 10, "titulo": "Ata_01.pdf", "tipo_documento_id": 8, "source_entity_id": ATA_NCP},
        ]
        contratos = [
            {"id": 20, "titulo": "Contrato_01.pdf", "tipo_documento_id": 3, "source_entity_id": CONTRATO_NCP},
        ]
        cand = _make_candidate(
            db_session,
            arquivos_json=json.dumps(arquivos),
            atas_json=json.dumps(atas),
            contratos_json=json.dumps(contratos),
        )

        result = enrichment_service.enrich_candidate_files(cand)

        assert len(result) == 4
        ids = {f["id"] for f in result}
        assert ids == {"compra__1", "compra__2", "ata__10", "contrato__20"}

        # Verify source field is annotated
        sources = {f["id"]: f["source"] for f in result}
        assert sources["compra__1"] == "compra"
        assert sources["compra__2"] == "compra"
        assert sources["ata__10"] == "ata"
        assert sources["contrato__20"] == "contrato"

    def test_deduplicates_by_id(self, enrichment_service, db_session):
        """Same file id in two caches → appears once."""
        arquivos = [{"id": 1, "titulo": "Edital.pdf", "tipo_documento_id": 1}]
        atas = [{"id": 1, "titulo": "Edital_v2.pdf", "tipo_documento_id": 1, "source_entity_id": ATA_NCP}]
        cand = _make_candidate(
            db_session,
            arquivos_json=json.dumps(arquivos),
            atas_json=json.dumps(atas),
        )

        result = enrichment_service.enrich_candidate_files(cand)

        # Composite IDs: compra__1 and ata__1 are different
        assert len(result) == 2
        ids = {f["id"] for f in result}
        assert ids == {"compra__1", "ata__1"}

    def test_annotates_tipo_documento_nome(self, enrichment_service, db_session):
        """Each file gets tipo_documento_nome from the enum mapping."""
        arquivos = [
            {"id": 1, "titulo": "Aviso.pdf", "tipo_documento_id": 1},
            {"id": 2, "titulo": "Desconhecido.pdf", "tipo_documento_id": 999},
            {"id": 3, "titulo": "SemTipo.pdf", "tipo_documento_id": None},
        ]
        cand = _make_candidate(db_session, arquivos_json=json.dumps(arquivos))

        result = enrichment_service.enrich_candidate_files(cand)

        names = {f["id"]: f["tipo_documento_nome"] for f in result}
        # tipo_documento_id=1 → "Aviso de Contratação Direta" (via TipoDocumentoId/Nome enums)
        assert names["compra__1"] == "Aviso de Contratação Direta"
        # unmapped id → "Outros"
        assert names["compra__2"] == "Outros"
        # None → "Outros"
        assert names["compra__3"] == "Outros"

    def test_empty_caches_returns_empty_list(self, enrichment_service, db_session):
        """All caches empty → empty result, no errors."""
        cand = _make_candidate(db_session)

        result = enrichment_service.enrich_candidate_files(cand)

        assert result == []

    def test_strips_agent_internal_tags(self, enrichment_service, db_session):
        """Files with agent-internal 'tag' field → tag stripped per ADR-001."""
        arquivos = [
            {"id": 1, "titulo": "Edital.pdf", "tipo_documento_id": 1, "tag": "agent_internal"},
            {"id": 2, "titulo": "TR.pdf", "tipo_documento_id": 4, "tag": {"type": "internal"}}
        ]
        atas = [
            {"id": 10, "titulo": "Ata.pdf", "tipo_documento_id": 8, "tag": "ata_tag", "source_entity_id": ATA_NCP}
        ]
        cand = _make_candidate(
            db_session,
            arquivos_json=json.dumps(arquivos),
            atas_json=json.dumps(atas),
        )

        result = enrichment_service.enrich_candidate_files(cand)

        assert len(result) == 3
        for f in result:
            assert "tag" not in f

    def test_only_arquivos_populated(self, enrichment_service, db_session):
        """Only arquivos_json has data, atas/contratos empty → just arquivos."""
        arquivos = [{"id": 1, "titulo": "Edital.pdf", "tipo_documento_id": 1}]
        cand = _make_candidate(db_session, arquivos_json=json.dumps(arquivos))

        result = enrichment_service.enrich_candidate_files(cand)

        assert len(result) == 1
        assert result[0]["titulo"] == "Edital.pdf"

    def test_normalizes_real_pncp_file_shape_before_building_composite_id(
        self, enrichment_service, db_session
    ):
        """Raw PNCP /arquivos records expose sequencialDocumento/tipoDocumentoId."""
        arquivos = [
            {
                "sequencialDocumento": 3,
                "titulo": "EDITAL 278-25.pdf",
                "tipoDocumentoId": 2,
                "tipoDocumentoNome": "Edital",
            }
        ]
        cand = _make_candidate(db_session, arquivos_json=json.dumps(arquivos))

        result = enrichment_service.enrich_candidate_files(cand)

        assert result == [
            {
                "sequencialDocumento": 3,
                "titulo": "EDITAL 278-25.pdf",
                "tipoDocumentoId": 2,
                "tipoDocumentoNome": "Edital",
                "source": "compra",
                "id": "compra__3",
                "tipo_documento_nome": "Edital",
            }
        ]

    def test_does_not_call_pncp_when_cache_populated(self, enrichment_service, mock_pncp_client, db_session):
        """When all caches are warm, PNCPClient is never called."""
        arquivos = [{"id": 1, "titulo": "Edital.pdf", "tipo_documento_id": 1}]
        atas = [{"id": 10, "titulo": "Ata.pdf", "tipo_documento_id": 8, "source_entity_id": ATA_NCP}]
        contratos = [{"id": 20, "titulo": "Contrato.pdf", "tipo_documento_id": 3, "source_entity_id": CONTRATO_NCP}]
        cand = _make_candidate(
            db_session,
            arquivos_json=json.dumps(arquivos),
            atas_json=json.dumps(atas),
            contratos_json=json.dumps(contratos),
        )

        enrichment_service.enrich_candidate_files(cand)

        mock_pncp_client.buscar_atas_por_compra_strict.assert_not_called()
        mock_pncp_client.buscar_contratos_por_compra_strict.assert_not_called()
        mock_pncp_client.listar_arquivos_strict.assert_not_called()


# ===========================================================================
# TICKET 56b — PNCP fallback + cache write
# ===========================================================================

class TestPNCPFallback:
    """When cache is empty and tem_resultado=True, fall back to PNCP."""

    def test_fetches_atas_when_cache_empty(self, enrichment_service, mock_pncp_client, db_session):
        """Empty atas_json + tem_resultado=True → fetch from PNCP."""
        ata_ncp = "80881915000192-1-000010/2026"
        mock_pncp_client.buscar_atas_por_compra_strict.return_value = [
            {"numeroControlePNCP": ata_ncp},
        ]
        mock_pncp_client.listar_arquivos_strict.side_effect = [
            [],
            [{"id": 10, "titulo": "Ata_fetched.pdf", "tipo_documento_id": 8}],
        ]
        cand = _make_candidate(db_session, tem_resultado=True)

        result = enrichment_service.enrich_candidate_files(cand)

        mock_pncp_client.buscar_atas_por_compra_strict.assert_called_once()
        mock_pncp_client.listar_arquivos_strict.assert_any_call(
            ata_ncp, source_type="ata"
        )
        assert any(f["id"] == "ata__10" for f in result)

    def test_fetches_contratos_when_cache_empty(self, enrichment_service, mock_pncp_client, db_session):
        """Empty contratos_json + tem_resultado=True → fetch from PNCP."""
        contrato_ncp = "80881915000192-1-000020/2026"
        mock_pncp_client.buscar_contratos_por_compra_strict.return_value = [
            {"numeroControlePNCP": contrato_ncp},
        ]
        mock_pncp_client.listar_arquivos_strict.side_effect = [
            [],
            [{"id": 20, "titulo": "Contrato_fetched.pdf", "tipo_documento_id": 3}],
        ]
        cand = _make_candidate(db_session, tem_resultado=True)

        result = enrichment_service.enrich_candidate_files(cand)

        mock_pncp_client.buscar_contratos_por_compra_strict.assert_called_once()
        mock_pncp_client.listar_arquivos_strict.assert_any_call(
            contrato_ncp, source_type="contrato"
        )
        assert any(f["id"] == "contrato__20" for f in result)

    def test_no_fetch_when_tem_resultado_false(self, enrichment_service, mock_pncp_client, db_session):
        """Empty cache + tem_resultado=False → no PNCP call."""
        cand = _make_candidate(db_session, tem_resultado=False)

        result = enrichment_service.enrich_candidate_files(cand)

        mock_pncp_client.buscar_atas_por_compra_strict.assert_not_called()
        mock_pncp_client.buscar_contratos_por_compra_strict.assert_not_called()
        assert result == []

    def test_writes_cache_after_fetch(self, enrichment_service, mock_pncp_client, db_session):
        """After PNCP fetch, atas_json/contratos_json are written to DB."""
        atas_ncp = [{"numeroControlePNCP": "80881915000192-1-000010/2026"}]
        atas_files = [{"id": 10, "titulo": "Ata.pdf", "tipo_documento_id": 8}]
        contratos_ncp = [{"numeroControlePNCP": "80881915000192-1-000020/2026"}]
        contratos_files = [{"id": 20, "titulo": "Contrato.pdf", "tipo_documento_id": 3}]

        mock_pncp_client.buscar_atas_por_compra_strict.return_value = atas_ncp
        mock_pncp_client.listar_arquivos_strict.side_effect = [
            [],  # contratação files
            atas_files,   # first call: atas
            contratos_files,  # second call: contratos (if triggered)
        ]
        mock_pncp_client.buscar_contratos_por_compra_strict.return_value = contratos_ncp

        # Set atas_json empty but contratos_json pre-filled to test only atas path
        cand = _make_candidate(db_session, tem_resultado=True)
        enrichment_service.enrich_candidate_files(cand)

        # Re-read candidate from DB
        db_cand = db_session.query(WorkspaceCandidate).filter_by(id=cand.id).first()
        assert db_cand.atas_json is not None
        cached_atas = json.loads(db_cand.atas_json)
        assert len(cached_atas) == 1
        assert cached_atas[0]["id"] == 10
        assert db_cand.atas_fetched_at is not None

    def test_annotates_fetched_files_with_tipo_documento_nome(self, enrichment_service, mock_pncp_client, db_session):
        """Files fetched from PNCP also get tipo_documento_nome."""
        mock_pncp_client.buscar_atas_por_compra_strict.return_value = [
            {"numeroControlePNCP": "80881915000192-1-000010/2026"},
        ]
        mock_pncp_client.listar_arquivos_strict.side_effect = [
            [],
            [
                {"id": 10, "titulo": "Ata.pdf", "tipo_documento_id": 8},
                {"id": 11, "titulo": "Desconhecido.pdf", "tipo_documento_id": 999},
            ],
        ]
        cand = _make_candidate(db_session, tem_resultado=True)

        result = enrichment_service.enrich_candidate_files(cand)

        ata_file = next(f for f in result if f["id"] == "ata__10")
        unknown_file = next(f for f in result if f["id"] == "ata__11")
        assert "tipo_documento_nome" in ata_file
        assert "tipo_documento_nome" in unknown_file
        assert unknown_file["tipo_documento_nome"] == "Outros"

    def test_no_fetch_when_cache_already_populated(self, enrichment_service, mock_pncp_client, db_session):
        """If atas_json already has data, no PNCP call even with tem_resultado=True."""
        atas = [{"id": 10, "titulo": "Ata_cached.pdf", "tipo_documento_id": 8, "source_entity_id": ATA_NCP}]
        cand = _make_candidate(
            db_session,
            tem_resultado=True,
            atas_json=json.dumps(atas),
        )

        enrichment_service.enrich_candidate_files(cand)

        mock_pncp_client.buscar_atas_por_compra_strict.assert_not_called()
        mock_pncp_client.listar_arquivos_strict.assert_called_once_with(
            "80881915000192-1-000044/2026", source_type="contratacao"
        )

    def test_ambiguous_related_cache_refreshes_without_overwriting_legacy_data(
        self, enrichment_service, mock_pncp_client, db_session
    ):
        legacy_entities = [{"numeroControlePNCP": ATA_NCP, "numeroAta": "1/2026"}]
        mock_pncp_client.buscar_atas_por_compra_strict.return_value = legacy_entities
        mock_pncp_client.listar_arquivos_strict.side_effect = [
            [],
            [{"id": 10, "titulo": "Ata.pdf", "tipo_documento_id": 11}],
        ]
        cand = _make_candidate(
            db_session,
            tem_resultado=True,
            atas_json=json.dumps(legacy_entities),
        )

        result = enrichment_service.enrich_candidate_files_result(cand)

        ata = next(item for item in result.files if item["source"] == "ata")
        assert ata["source_entity_id"] == ATA_NCP
        assert json.loads(cand.atas_json) == legacy_entities
        mock_pncp_client.buscar_atas_por_compra_strict.assert_called_once()


# ===========================================================================
# TICKET 57 — Composite ID (file_id collision fix)
# ===========================================================================

class TestCompositeIDs:
    """When the same PNCP integer id appears in multiple source caches,
    the merged list preserves both files with unique composite string IDs
    like 'compra__1' and 'ata__1'."""

    def test_duplicate_pncp_ids_produce_composite_ids(self, enrichment_service, db_session):
        """Same PNCP id=1 in arquivos and atas -> two distinct composite IDs."""
        arquivos = [{"id": 1, "titulo": "Edital.pdf", "tipo_documento_id": 2}]
        atas = [{"id": 1, "titulo": "Ata.pdf", "tipo_documento_id": 11, "source_entity_id": ATA_NCP}]
        cand = _make_candidate(
            db_session,
            arquivos_json=json.dumps(arquivos),
            atas_json=json.dumps(atas),
        )

        result = enrichment_service.enrich_candidate_files(cand)

        # Both files must survive — no dedup loss
        assert len(result) == 2
        ids = {f["id"] for f in result}
        assert ids == {"compra__1", "ata__1"}

        # source annotation is preserved
        sources = {f["id"]: f["source"] for f in result}
        assert sources["compra__1"] == "compra"
        assert sources["ata__1"] == "ata"

    def test_composite_ids_from_contratos(self, enrichment_service, db_session):
        """Contrato files get 'contrato__<id>' prefix."""
        contratos = [{"id": 1, "titulo": "Contrato.pdf", "tipo_documento_id": 12, "source_entity_id": CONTRATO_NCP}]
        cand = _make_candidate(
            db_session,
            contratos_json=json.dumps(contratos),
        )

        result = enrichment_service.enrich_candidate_files(cand)

        assert len(result) == 1
        assert result[0]["id"] == "contrato__1"
        assert result[0]["source"] == "contrato"
