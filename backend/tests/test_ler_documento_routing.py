"""
Tests for ler_documento routing across document source types (Issue #47).

Seam under test: ler_documento() in create_domain_tools —
specifically, source-type inference from enrichment cache columns
(arquivos_json, atas_json, contratos_json) and correct delegation
to pncp_client.baixar_arquivo(source_type=...).
"""

import json
import pytest
from unittest.mock import patch, MagicMock
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.models import Base
from app.db.workspace_models import Workspace, WorkspaceCandidate
from app.domain.tools import create_domain_tools


@pytest.fixture
def db_session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    yield session
    session.close()


# ── Helpers ──────────────────────────────────────────────────────────────

def _make_candidate(db, ws_id, arquivos_json=None, atas_json=None, contratos_json=None):
    """Insert a WorkspaceCandidate with optional cache columns."""
    cand = WorkspaceCandidate(
        workspace_id=ws_id,
        numero_controle_pncp="80881915000192-1-000044/2026",
        orgao_nome="Org Test",
        arquivos_json=arquivos_json,
        atas_json=atas_json,
        contratos_json=contratos_json,
    )
    db.add(cand)
    db.commit()
    return cand


def _get_tools(db, ws_id):
    return {t.__name__: t for t in create_domain_tools(db=db, workspace_id=ws_id)}


# ── Source-type inference tests ──────────────────────────────────────────

class TestLerDocumentoSourceRouting:
    """Verify that ler_documento infers source_type from cache and passes
    it to pncp_client.baixar_arquivo."""

    def test_ata_file_routes_with_source_type_ata(self, db_session):
        """File found in atas_json -> source_type='ata'."""
        ws = Workspace(id="ws-1", descricao_necessidade="WS", criterios_json="{}")
        ata_file = {"id": 101, "titulo": "ata_vigente.pdf"}
        db_session.add(ws)
        db_session.commit()

        cand = _make_candidate(
            db_session, "ws-1",
            atas_json=json.dumps([ata_file]),
        )

        with patch("app.domain.tools.PNCPClient") as MockPNCP:
            mock_client = MockPNCP.return_value
            mock_client.baixar_arquivo.return_value = b"%PDF-1.4 fake"

            tools = _get_tools(db_session, "ws-1")
            result = tools["ler_documento"](
                candidate_id=cand.id,
                pergunta="Qual o prazo da ata?",
                arquivo=101,
                estrategia="full_context",
            )

            mock_client.baixar_arquivo.assert_called_once_with(
                "80881915000192-1-000044/2026",
                101,
                source_type="ata",
            )
            assert "resposta" in result

    def test_contrato_file_routes_with_source_type_contrato(self, db_session):
        """File found in contratos_json -> source_type='contrato'."""
        ws = Workspace(id="ws-1", descricao_necessidade="WS", criterios_json="{}")
        contrato_file = {"id": 202, "titulo": "contrato_001.pdf"}
        db_session.add(ws)
        db_session.commit()

        cand = _make_candidate(
            db_session, "ws-1",
            contratos_json=json.dumps([contrato_file]),
        )

        with patch("app.domain.tools.PNCPClient") as MockPNCP:
            mock_client = MockPNCP.return_value
            mock_client.baixar_arquivo.return_value = b"%PDF-1.4 fake"

            tools = _get_tools(db_session, "ws-1")
            result = tools["ler_documento"](
                candidate_id=cand.id,
                pergunta="Qual o valor contratado?",
                arquivo=202,
                estrategia="full_context",
            )

            mock_client.baixar_arquivo.assert_called_once_with(
                "80881915000192-1-000044/2026",
                202,
                source_type="contrato",
            )
            assert "resposta" in result

    def test_contratacao_file_routes_with_source_type_contratacao(self, db_session):
        """File found in arquivos_json -> source_type='contratacao'."""
        ws = Workspace(id="ws-1", descricao_necessidade="WS", criterios_json="{}")
        edital_file = {"id": 303, "titulo": "edital_principal.pdf"}
        db_session.add(ws)
        db_session.commit()

        cand = _make_candidate(
            db_session, "ws-1",
            arquivos_json=json.dumps([edital_file]),
        )

        with patch("app.domain.tools.PNCPClient") as MockPNCP:
            mock_client = MockPNCP.return_value
            mock_client.baixar_arquivo.return_value = b"%PDF-1.4 fake"

            tools = _get_tools(db_session, "ws-1")
            result = tools["ler_documento"](
                candidate_id=cand.id,
                pergunta="Qual o objeto da licitacao?",
                arquivo=303,
                estrategia="full_context",
            )

            mock_client.baixar_arquivo.assert_called_once_with(
                "80881915000192-1-000044/2026",
                303,
                source_type="contratacao",
            )
            assert "resposta" in result


# ── Cross-cache priority test ────────────────────────────────────────────

class TestLerDocumentoCachePriority:
    """When the same file_id appears in multiple caches, first-match wins
    (arquivos > atas > contratos)."""

    def test_first_cache_wins_when_id_ambiguous(self, db_session):
        """Same ID in arquivos_json and atas_json -> arquivos wins."""
        ws = Workspace(id="ws-1", descricao_necessidade="WS", criterios_json="{}")
        file_arquivos = {"id": 999, "titulo": "shared.pdf"}
        file_ata = {"id": 999, "titulo": "shared_ata.pdf"}
        db_session.add(ws)
        db_session.commit()

        cand = _make_candidate(
            db_session, "ws-1",
            arquivos_json=json.dumps([file_arquivos]),
            atas_json=json.dumps([file_ata]),
        )

        with patch("app.domain.tools.PNCPClient") as MockPNCP:
            mock_client = MockPNCP.return_value
            mock_client.baixar_arquivo.return_value = b"%PDF-1.4 fake"

            tools = _get_tools(db_session, "ws-1")
            tools["ler_documento"](
                candidate_id=cand.id,
                pergunta="Teste",
                arquivo=999,
                estrategia="full_context",
            )

            mock_client.baixar_arquivo.assert_called_once_with(
                "80881915000192-1-000044/2026",
                999,
                source_type="contratacao",  # arquivos wins
            )


# ── Error handling ──────────────────────────────────────────────────────

class TestLerDocumentoErrors:

    def test_file_id_not_found_in_any_cache(self, db_session):
        """File ID absent from all cache columns -> error dict returned."""
        ws = Workspace(id="ws-1", descricao_necessidade="WS", criterios_json="{}")
        db_session.add(ws)
        db_session.commit()

        cand = _make_candidate(db_session, "ws-1")

        tools = _get_tools(db_session, "ws-1")
        result = tools["ler_documento"](
            candidate_id=cand.id,
            pergunta="Pergunta qualquer",
            arquivo=9999,
            estrategia="full_context",
        )

        assert "erro" in result
        assert "9999" in result["erro"]

    def test_download_error_returns_error_dict(self, db_session):
        """PNCPClient.baixar_arquivo raises -> error dict returned."""
        ws = Workspace(id="ws-1", descricao_necessidade="WS", criterios_json="{}")
        ata_file = {"id": 50, "titulo": "ata_vigente.pdf"}
        db_session.add(ws)
        db_session.commit()

        cand = _make_candidate(db_session, "ws-1", atas_json=json.dumps([ata_file]))

        with patch("app.domain.tools.PNCPClient") as MockPNCP:
            mock_client = MockPNCP.return_value
            mock_client.baixar_arquivo.side_effect = ConnectionError("PNCP timeout")

            tools = _get_tools(db_session, "ws-1")
            result = tools["ler_documento"](
                candidate_id=cand.id,
                pergunta="Qual o prazo?",
                arquivo=50,
                estrategia="full_context",
            )

            assert "erro" in result
            assert "50" in result["erro"]
            assert "ata" in result["erro"]

    def test_candidate_not_found(self, db_session):
        ws = Workspace(id="ws-1", descricao_necessidade="WS", criterios_json="{}")
        db_session.add(ws)
        db_session.commit()

        tools = _get_tools(db_session, "ws-1")
        result = tools["ler_documento"](
            candidate_id=999,
            pergunta="Teste",
        )

        assert "erro" in result


# ── Fallback strategies ─────────────────────────────────────────────────

class TestLerDocumentoFallbackStrategies:
    """Fallback strategies work identically regardless of source type."""

    def test_auto_strategy_with_ata_file(self, db_session):
        ws = Workspace(id="ws-1", descricao_necessidade="WS", criterios_json="{}")
        ata_file = {"id": 10, "titulo": "ata.pdf"}
        db_session.add(ws)
        db_session.commit()

        cand = _make_candidate(db_session, "ws-1", atas_json=json.dumps([ata_file]))

        with patch("app.domain.tools.PNCPClient") as MockPNCP:
            mock_client = MockPNCP.return_value
            mock_client.baixar_arquivo.return_value = b"%PDF-1.4 fake"

            tools = _get_tools(db_session, "ws-1")
            result = tools["ler_documento"](
                candidate_id=cand.id,
                pergunta="Qual o objeto?",
                arquivo=10,
                estrategia="auto",
            )

            assert "resposta" in result
            assert "estrategia_utilizada" in result

    def test_full_context_strategy_with_contrato_file(self, db_session):
        ws = Workspace(id="ws-1", descricao_necessidade="WS", criterios_json="{}")
        contrato_file = {"id": 20, "titulo": "contrato.pdf"}
        db_session.add(ws)
        db_session.commit()

        cand = _make_candidate(
            db_session, "ws-1",
            contratos_json=json.dumps([contrato_file]),
        )

        with patch("app.domain.tools.PNCPClient") as MockPNCP:
            mock_client = MockPNCP.return_value
            mock_client.baixar_arquivo.return_value = b"%PDF-1.4 fake"

            tools = _get_tools(db_session, "ws-1")
            result = tools["ler_documento"](
                candidate_id=cand.id,
                pergunta="Qual o valor?",
                arquivo=20,
                estrategia="full_context",
            )

            assert result["estrategia_utilizada"] == "full_context"
            assert "resposta" in result

    def test_strategy_works_without_arquivo_param(self, db_session):
        """ler_documento without arquivo still works (no source routing)."""
        ws = Workspace(id="ws-1", descricao_necessidade="WS", criterios_json="{}")
        db_session.add(ws)
        db_session.commit()

        cand = _make_candidate(db_session, "ws-1")

        tools = _get_tools(db_session, "ws-1")
        result = tools["ler_documento"](
            candidate_id=cand.id,
            pergunta="Qual o objeto da licitacao?",
            estrategia="full_context",
        )

        assert "resposta" in result
