"""
Tests for ler_documento routing across document source types (Issue #47).

Seam under test: ler_documento() in create_domain_tools —
specifically, source-type inference from enrichment cache columns
(arquivos_json, atas_json, contratos_json) and correct delegation
to pncp_client.baixar_arquivo(source_type=...).
"""

import hashlib
import json
import pytest
from types import SimpleNamespace
from unittest.mock import patch, MagicMock
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.models import Base
from app.db.workspace_models import Workspace, WorkspaceCandidate
from app.domain.tools import create_domain_tools


ATA_NCP = "80881915000192-1-000010/2026"
CONTRATO_NCP = "80881915000192-1-000020/2026"

@pytest.fixture(autouse=True)
def mock_pdf_extraction_and_llm():
    with patch("app.services.pdf_extraction.extrair_de_arquivo") as mock_ext:
        def fake_extraction(filepath, *args, **kwargs):
            with open(filepath, "rb") as source_file:
                source_hash = hashlib.sha256(source_file.read()).hexdigest()
            return {
                "texto": "A" * 100,
                "paginas_processadas": 1,
                "ocr_aplicado": False,
                "metodo": "fake",
                "source_hash": source_hash,
            }

        mock_ext.side_effect = fake_extraction
        yield


@pytest.fixture(autouse=True)
def bridge_legacy_transport_assertions(monkeypatch, tmp_path):
    """Keep Issue #47 assertions while production routes through Procurement."""
    import app.domain.tools as domain_tools
    import app.procurement.files as procurement_files

    monkeypatch.setattr(domain_tools, "PNCPClient", MagicMock(), raising=False)

    class _NoNetworkAcquisition:
        def hydrate(self, *_args, **_kwargs):
            return SimpleNamespace(resources={})

    monkeypatch.setattr(
        procurement_files,
        "get_procurement_acquisition",
        lambda: _NoNetworkAcquisition(),
    )

    class _DocumentService:
        def materialize(self, _db, ref):
            content = domain_tools.PNCPClient().baixar_arquivo(
                ref.materialization_ncp,
                ref.document_id,
                source_type=ref.source.value,
                url_direta=ref.url,
            )
            if not content:
                return None
            path = tmp_path / f"{ref.source.name}-{ref.document_id}.pdf"
            path.write_bytes(content)
            return str(path)

    monkeypatch.setattr(domain_tools, "ProcurementDocumentService", _DocumentService)



@pytest.fixture
def db_session(tmp_path):
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    from app.procurement.document_sources import DocumentSourceStore

    session.info["document_source_store"] = DocumentSourceStore(tmp_path)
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
    return {t.__name__: t for t in create_domain_tools(
        db=db, workspace_id=ws_id,
        document_source_store=db.info["document_source_store"],
    )}


# ── Source-type inference tests ──────────────────────────────────────────

class TestLerDocumentoSourceRouting:
    """Verify that ler_documento infers source_type from cache and passes
    it to pncp_client.baixar_arquivo."""

    def test_ata_file_routes_with_source_type_ata(self, db_session):
        """File found in atas_json -> source_type='ata'."""
        ws = Workspace(id="ws-1", descricao_necessidade="WS", criterios_json="{}")
        ata_file = {"id": 101, "titulo": "ata_vigente.pdf", "source_entity_id": ATA_NCP}
        db_session.add(ws)
        db_session.commit()

        cand = _make_candidate(
            db_session, "ws-1",
            atas_json=json.dumps([ata_file]),
        )

        with patch("app.domain.tools.PNCPClient") as MockPNCP:
            mock_client = MockPNCP.return_value
            mock_client.baixar_arquivo.return_value = b"%PDF-1.4 fake" + b"A" * 100

            tools = _get_tools(db_session, "ws-1")
            result = tools["ler_documento"](
                candidate_id=cand.id,
                pergunta="Qual o prazo da ata?",
                arquivo="ata__101",
                estrategia="full_context",
            )

            mock_client.baixar_arquivo.assert_called_once_with(
                ATA_NCP,
                101,
                source_type="ata", url_direta=None)
            assert "resposta" in result
            assert result["texto"] == "A" * 100

    def test_contrato_file_routes_with_source_type_contrato(self, db_session):
        """File found in contratos_json -> source_type='contrato'."""
        ws = Workspace(id="ws-1", descricao_necessidade="WS", criterios_json="{}")
        contrato_file = {"id": 202, "titulo": "contrato_001.pdf", "source_entity_id": CONTRATO_NCP}
        db_session.add(ws)
        db_session.commit()

        cand = _make_candidate(
            db_session, "ws-1",
            contratos_json=json.dumps([contrato_file]),
        )

        with patch("app.domain.tools.PNCPClient") as MockPNCP:
            mock_client = MockPNCP.return_value
            mock_client.baixar_arquivo.return_value = b"%PDF-1.4 fake" + b"A" * 100

            tools = _get_tools(db_session, "ws-1")
            result = tools["ler_documento"](
                candidate_id=cand.id,
                pergunta="Qual o valor contratado?",
                arquivo="contrato__202",
                estrategia="full_context",
            )

            mock_client.baixar_arquivo.assert_called_once_with(
                CONTRATO_NCP,
                202,
                source_type="contrato", url_direta=None)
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
            mock_client.baixar_arquivo.return_value = b"%PDF-1.4 fake" + b"A" * 100

            tools = _get_tools(db_session, "ws-1")
            result = tools["ler_documento"](
                candidate_id=cand.id,
                pergunta="Qual o objeto da licitacao?",
                arquivo="compra__303",
                estrategia="full_context",
            )

            mock_client.baixar_arquivo.assert_called_once_with(
                "80881915000192-1-000044/2026",
                303,
                source_type="contratacao", url_direta=None)
            assert "resposta" in result


# ── Cross-cache priority test ────────────────────────────────────────────

class TestLerDocumentoCachePriority:
    """When the same file_id appears in multiple caches, first-match wins
    (arquivos > atas > contratos)."""

    def test_first_cache_wins_when_id_ambiguous(self, db_session):
        """Same ID in arquivos_json and atas_json -> arquivos wins."""
        ws = Workspace(id="ws-1", descricao_necessidade="WS", criterios_json="{}")
        file_arquivos = {"id": 999, "titulo": "shared.pdf"}
        file_ata = {"id": 999, "titulo": "shared_ata.pdf", "source_entity_id": ATA_NCP}
        db_session.add(ws)
        db_session.commit()

        cand = _make_candidate(
            db_session, "ws-1",
            arquivos_json=json.dumps([file_arquivos]),
            atas_json=json.dumps([file_ata]),
        )

        with patch("app.domain.tools.PNCPClient") as MockPNCP:
            mock_client = MockPNCP.return_value
            mock_client.baixar_arquivo.return_value = b"%PDF-1.4 fake" + b"A" * 100

            tools = _get_tools(db_session, "ws-1")
            tools["ler_documento"](
                candidate_id=cand.id,
                pergunta="Teste",
                arquivo="compra__999",
                estrategia="full_context",
            )

            mock_client.baixar_arquivo.assert_called_once_with(
                "80881915000192-1-000044/2026",
                999,
                source_type="contratacao", url_direta=None)


# ── Error handling ──────────────────────────────────────────────────────

class TestLerDocumentoErrors:

    def test_file_id_not_found_in_any_cache(self, db_session):
        """Valid composite ID but PNCP returns error -> error dict returned."""
        ws = Workspace(id="ws-1", descricao_necessidade="WS", criterios_json="{}")
        db_session.add(ws)
        db_session.commit()

        cand = _make_candidate(db_session, "ws-1")

        with patch("app.domain.tools.PNCPClient") as MockPNCP:
            mock_client = MockPNCP.return_value
            mock_client.baixar_arquivo.side_effect = Exception("404 Not Found")

            tools = _get_tools(db_session, "ws-1")
            result = tools["ler_documento"](
                candidate_id=cand.id,
                pergunta="Pergunta qualquer",
                arquivo="compra__9999",
                estrategia="full_context",
            )

            assert "erro" in result
            assert "9999" in result["erro"]

    def test_candidate_not_found(self, db_session):
        ws = Workspace(id="ws-1", descricao_necessidade="WS", criterios_json="{}")
        db_session.add(ws)
        db_session.commit()

        with patch("app.domain.tools.PNCPClient") as MockPNCP:
            mock_client = MockPNCP.return_value
            mock_client.listar_arquivos_strict.return_value = [{"id": 10, "titulo": "fake.pdf"}]
            mock_client.baixar_arquivo.return_value = b"%PDF-1.4 fake" + b"A" * 100
            tools = _get_tools(db_session, "ws-1")
            result = tools["ler_documento"](
            candidate_id=999,
            pergunta="Teste",
        )

        assert "erro" in result


class TestLerDocumentoDownloadError:
    """Verify that download failures propagate as error dicts."""

    def test_download_error_returns_error_dict(self, db_session):
        """PNCPClient.baixar_arquivo raises -> error dict returned."""
        ws = Workspace(id="ws-1", descricao_necessidade="WS", criterios_json="{}")
        ata_file = {"id": 50, "titulo": "ata_vigente.pdf", "source_entity_id": ATA_NCP}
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
                arquivo="ata__50",
                estrategia="full_context",
            )

            assert "erro" in result
            assert "50" in result["erro"]
            assert "ata" in result["erro"]


class TestLerDocumentoCompositeIDRouting:
    """Verify that ler_documento routes by parsing the composite ID prefix
    (e.g., 'ata__101' -> source_type='ata', pncp_id=101)."""

    def test_composite_ata_routes_correctly(self, db_session):
        """arquivo='ata__101' -> source_type='ata', pncp_id=101."""
        ws = Workspace(id="ws-1", descricao_necessidade="WS", criterios_json="{}")
        db_session.add(ws)
        db_session.commit()

        cand = _make_candidate(
            db_session, "ws-1",
            atas_json=json.dumps([{"id": 101, "titulo": "ata.pdf", "source_entity_id": ATA_NCP}]),
        )

        with patch("app.domain.tools.PNCPClient") as MockPNCP:
            mock_client = MockPNCP.return_value
            mock_client.baixar_arquivo.return_value = b"%PDF-1.4 fake" + b"A" * 100

            tools = _get_tools(db_session, "ws-1")
            result = tools["ler_documento"](
                candidate_id=cand.id,
                pergunta="Prazo?",
                arquivo="ata__101",
                estrategia="full_context",
            )

            mock_client.baixar_arquivo.assert_called_once_with(
                ATA_NCP,
                101,
                source_type="ata", url_direta=None)
            assert "resposta" in result

    def test_composite_compra_routes_correctly(self, db_session):
        """arquivo='compra__303' -> source_type='contratacao', pncp_id=303."""
        ws = Workspace(id="ws-1", descricao_necessidade="WS", criterios_json="{}")
        db_session.add(ws)
        db_session.commit()

        cand = _make_candidate(
            db_session, "ws-1",
            arquivos_json=json.dumps([{"id": 303, "titulo": "edital.pdf"}]),
        )

        with patch("app.domain.tools.PNCPClient") as MockPNCP:
            mock_client = MockPNCP.return_value
            mock_client.baixar_arquivo.return_value = b"%PDF-1.4 fake" + b"A" * 100

            tools = _get_tools(db_session, "ws-1")
            result = tools["ler_documento"](
                candidate_id=cand.id,
                pergunta="Objeto?",
                arquivo="compra__303",
                estrategia="full_context",
            )

            mock_client.baixar_arquivo.assert_called_once_with(
                "80881915000192-1-000044/2026",
                303,
                source_type="contratacao", url_direta=None)

    def test_composite_contrato_routes_correctly(self, db_session):
        """arquivo='contrato__202' -> source_type='contrato', pncp_id=202."""
        ws = Workspace(id="ws-1", descricao_necessidade="WS", criterios_json="{}")
        db_session.add(ws)
        db_session.commit()

        cand = _make_candidate(
            db_session, "ws-1",
            contratos_json=json.dumps([{"id": 202, "titulo": "contrato.pdf", "source_entity_id": CONTRATO_NCP}]),
        )

        with patch("app.domain.tools.PNCPClient") as MockPNCP:
            mock_client = MockPNCP.return_value
            mock_client.baixar_arquivo.return_value = b"%PDF-1.4 fake" + b"A" * 100

            tools = _get_tools(db_session, "ws-1")
            result = tools["ler_documento"](
                candidate_id=cand.id,
                pergunta="Valor?",
                arquivo="contrato__202",
                estrategia="full_context",
            )

            mock_client.baixar_arquivo.assert_called_once_with(
                CONTRATO_NCP,
                202,
                source_type="contrato", url_direta=None)

    def test_no_cache_scan_needed_with_composite_id(self, db_session):
        """Composite ID 'ata__1' should route to ata even if compra also has id=1."""
        ws = Workspace(id="ws-1", descricao_necessidade="WS", criterios_json="{}")
        db_session.add(ws)
        db_session.commit()

        # Both arquivos and atas have id=1 — composite ID disambiguates
        cand = _make_candidate(
            db_session, "ws-1",
            arquivos_json=json.dumps([{"id": 1, "titulo": "edital.pdf"}]),
            atas_json=json.dumps([{"id": 1, "titulo": "ata.pdf", "source_entity_id": ATA_NCP}]),
        )

        with patch("app.domain.tools.PNCPClient") as MockPNCP:
            mock_client = MockPNCP.return_value
            mock_client.baixar_arquivo.return_value = b"%PDF-1.4 fake" + b"A" * 100

            tools = _get_tools(db_session, "ws-1")
            tools["ler_documento"](
                candidate_id=cand.id,
                pergunta="Prazo?",
                arquivo="ata__1",
                estrategia="full_context",
            )

            # Must route to ata, not contratacao (priority no longer matters)
            mock_client.baixar_arquivo.assert_called_once_with(
                ATA_NCP,
                1,
                source_type="ata", url_direta=None)

    def test_invalid_prefix_returns_error(self, db_session):
        """arquivo='bogus__1' -> error dict (unknown source prefix)."""
        ws = Workspace(id="ws-1", descricao_necessidade="WS", criterios_json="{}")
        db_session.add(ws)
        db_session.commit()

        cand = _make_candidate(
            db_session,
            "ws-1",
            arquivos_json=json.dumps([{"id": 10, "titulo": "fake.pdf"}]),
        )

        with patch("app.domain.tools.PNCPClient") as MockPNCP:
            mock_client = MockPNCP.return_value
            mock_client.baixar_arquivo.return_value = b"%PDF-1.4 fake" + b"A" * 100
            tools = _get_tools(db_session, "ws-1")
            result = tools["ler_documento"](
            candidate_id=cand.id,
            pergunta="Teste",
            arquivo="bogus__1",
            estrategia="full_context",
        )

        assert "erro" in result
        assert "bogus" in result["erro"]


# ── Legacy fallback (Issue #60) ──────────────────────────────────────────

class TestCompositeIdLegacyFallback:
    """Plain integer IDs still work via legacy fallback path."""

    def test_plain_integer_fallback(self, db_session):
        """arquivo=999 (int) -> legacy fallback, routes to PNCP."""
        ws = Workspace(id="ws-1", descricao_necessidade="WS", criterios_json="{}")
        db_session.add(ws)
        db_session.commit()

        cand = _make_candidate(db_session, "ws-1")

        with patch("app.domain.tools.PNCPClient") as MockPNCP:
            mock_client = MockPNCP.return_value
            mock_client.baixar_arquivo.return_value = b"%PDF-1.4 fake" + b"A" * 100

            tools = _get_tools(db_session, "ws-1")
            result = tools["ler_documento"](
                candidate_id=cand.id,
                pergunta="Teste",
                arquivo=999,
                estrategia="full_context",
            )

            # Should fall back to legacy: source_type=None → default "contratacao"
            assert "erro" not in result
            assert "resposta" in result

    def test_plain_integer_string_fallback(self, db_session):
        """arquivo='999' (plain string) -> legacy fallback, routes to PNCP."""
        ws = Workspace(id="ws-1", descricao_necessidade="WS", criterios_json="{}")
        db_session.add(ws)
        db_session.commit()

        cand = _make_candidate(db_session, "ws-1")

        with patch("app.domain.tools.PNCPClient") as MockPNCP:
            mock_client = MockPNCP.return_value
            mock_client.baixar_arquivo.return_value = b"%PDF-1.4 fake" + b"A" * 100

            tools = _get_tools(db_session, "ws-1")
            result = tools["ler_documento"](
                candidate_id=cand.id,
                pergunta="Teste",
                arquivo="999",
                estrategia="full_context",
            )

            assert "erro" not in result
            assert "resposta" in result

    def test_legacy_fallback_does_not_break_composite_ids(self, db_session):
        """Legacy fallback coexists with composite IDs."""
        ws = Workspace(id="ws-1", descricao_necessidade="WS", criterios_json="{}")
        db_session.add(ws)
        db_session.commit()

        cand = _make_candidate(
            db_session, "ws-1",
            arquivos_json=json.dumps([{"id": 42, "titulo": "edital.pdf"}]),
        )

        with patch("app.domain.tools.PNCPClient") as MockPNCP:
            mock_client = MockPNCP.return_value
            mock_client.baixar_arquivo.return_value = b"%PDF-1.4 fake" + b"A" * 100

            tools = _get_tools(db_session, "ws-1")

            # Composite ID still works
            result_composite = tools["ler_documento"](
                candidate_id=cand.id,
                pergunta="Objeto?",
                arquivo="compra__42",
                estrategia="full_context",
            )
            assert "erro" not in result_composite

            # Legacy integer still works
            result_legacy = tools["ler_documento"](
                candidate_id=cand.id,
                pergunta="Objeto?",
                arquivo=42,
                estrategia="full_context",
            )
            assert "erro" not in result_legacy


# ── Fallback strategies ─────────────────────────────────────────────────

class TestLerDocumentoFallbackStrategies:
    """Fallback strategies work identically regardless of source type."""

    def test_auto_strategy_with_ata_file(self, db_session):
        ws = Workspace(id="ws-1", descricao_necessidade="WS", criterios_json="{}")
        ata_file = {"id": 10, "titulo": "ata.pdf", "source_entity_id": ATA_NCP}
        db_session.add(ws)
        db_session.commit()

        cand = _make_candidate(db_session, "ws-1", atas_json=json.dumps([ata_file]))

        with patch("app.domain.tools.PNCPClient") as MockPNCP:
            mock_client = MockPNCP.return_value
            mock_client.baixar_arquivo.return_value = b"%PDF-1.4 fake" + b"A" * 100

            tools = _get_tools(db_session, "ws-1")
            result = tools["ler_documento"](
                candidate_id=cand.id,
                pergunta="Qual o objeto?",
                arquivo="ata__10",
                estrategia="auto",
            )

            assert "resposta" in result
            assert "estrategia_utilizada" in result

    def test_full_context_strategy_with_contrato_file(self, db_session):
        ws = Workspace(id="ws-1", descricao_necessidade="WS", criterios_json="{}")
        contrato_file = {"id": 20, "titulo": "contrato.pdf", "source_entity_id": CONTRATO_NCP}
        db_session.add(ws)
        db_session.commit()

        cand = _make_candidate(
            db_session, "ws-1",
            contratos_json=json.dumps([contrato_file]),
        )

        with patch("app.domain.tools.PNCPClient") as MockPNCP:
            mock_client = MockPNCP.return_value
            mock_client.baixar_arquivo.return_value = b"%PDF-1.4 fake" + b"A" * 100

            tools = _get_tools(db_session, "ws-1")
            result = tools["ler_documento"](
                candidate_id=cand.id,
                pergunta="Qual o valor?",
                arquivo="contrato__20",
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

        with patch("app.domain.tools.ProcurementFileService") as MockFiles, patch(
            "app.domain.tools.PNCPClient"
        ) as MockPNCP:
            from app.procurement.files import ProcurementFileService as RealFileService

            MockFiles.return_value.list_files.return_value.files = [
                {"id": 10, "titulo": "fake.pdf", "source_type": "contratacao"}
            ]
            MockFiles.return_value.document_ref.side_effect = RealFileService.document_ref
            mock_client = MockPNCP.return_value
            mock_client.baixar_arquivo.return_value = b"%PDF-1.4 fake" + b"A" * 100
            tools = _get_tools(db_session, "ws-1")
            result = tools["ler_documento"](
            candidate_id=cand.id,
            pergunta="Qual o objeto da licitacao?",
            estrategia="full_context",
        )

        assert "resposta" in result
