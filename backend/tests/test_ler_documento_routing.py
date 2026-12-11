"""Regression coverage for PNCP document identities and routing (Issue #47)."""

from unittest.mock import Mock

import pytest

from app.procurement.documents import PNCPDocumentTransport
from app.procurement.files import ProcurementFileService


COMPRA = "80881915000192-1-000044/2026"
ATA = "80881915000192-1-000010/2026"
CONTRATO = "80881915000192-1-000020/2026"


@pytest.fixture
def discovered_files():
    return [
        {"id": "compra__101", "source": "compra", "source_type": "contratacao",
         "pncp_document_id": 101, "titulo": "edital.pdf"},
        {"id": "ata__101", "source": "ata", "source_type": "ata",
         "pncp_document_id": 101, "source_entity_id": ATA, "titulo": "ata.pdf"},
        {"id": "contrato__101", "source": "contrato", "source_type": "contrato",
         "pncp_document_id": 101, "source_entity_id": CONTRATO,
         "titulo": "contrato.pdf", "url": "https://example.test/contrato.pdf"},
    ]


@pytest.mark.parametrize("file_id, parent, source, url", [
    ("compra__101", COMPRA, "contratacao", None),
    ("ata__101", ATA, "ata", None),
    ("contrato__101", CONTRATO, "contrato", "https://example.test/contrato.pdf"),
    (101, COMPRA, "contratacao", None),
    ("101", COMPRA, "contratacao", None),
])
def test_discovered_document_routes_to_its_own_pncp_entity(discovered_files, file_id, parent, source, url):
    ref = ProcurementFileService.resolve_document_ref(COMPRA, discovered_files, file_id)
    pncp = Mock()
    pncp.baixar_arquivo.return_value = b"%PDF-1.4"
    assert PNCPDocumentTransport(pncp).download(ref) == b"%PDF-1.4"
    pncp.baixar_arquivo.assert_called_once_with(parent, 101, source_type=source, url_direta=url)


@pytest.mark.parametrize("file_id", ["compra__999", 999, "999"])
def test_historical_purchase_identity_can_still_be_resolved(file_id):
    ref = ProcurementFileService.resolve_document_ref(COMPRA, [], file_id)
    assert ref.materialization_ncp == COMPRA
    assert ref.document_id == 999
    assert ref.source_type == "contratacao"


@pytest.mark.parametrize("file_id", ["ata__999", "contrato__999", "unknown__999"])
def test_unknown_related_or_invalid_file_identity_is_rejected(file_id):
    with pytest.raises(ValueError):
        ProcurementFileService.resolve_document_ref(COMPRA, [], file_id)


def test_equal_document_ids_across_sources_keep_distinct_identity(discovered_files):
    refs = [ProcurementFileService.resolve_document_ref(COMPRA, discovered_files, item["id"])
            for item in discovered_files]
    assert len({ref.source_identity for ref in refs}) == 3


def test_transport_preserves_download_failure(discovered_files):
    ref = ProcurementFileService.resolve_document_ref(COMPRA, discovered_files, "ata__101")
    pncp = Mock()
    pncp.baixar_arquivo.side_effect = ConnectionError("PNCP timeout")
    with pytest.raises(ConnectionError, match="PNCP timeout"):
        PNCPDocumentTransport(pncp).download(ref)
    pncp.baixar_arquivo.assert_called_once_with(ATA, 101, source_type="ata", url_direta=None)

def test_public_document_reader_routes_each_discovered_source(monkeypatch, tmp_path):
    import json

    from reportlab.pdfgen import canvas
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from app.db.models import Base
    from app.db.workspace_models import Workspace, WorkspaceCandidate
    from app.domain.tools import create_domain_tools
    from app.procurement import HydrationResult, ResourceKind, ResourceRef, ResourceResult, ResourceState
    from app.procurement.acquisition import get_procurement_acquisition
    from app.procurement.document_sources import DocumentSourceStore
    from app.procurement.documents import ProcurementDocumentService

    real_acquisition = get_procurement_acquisition()

    class Acquisition:
        def __getattr__(self, name):
            return getattr(real_acquisition, name)

        def hydrate(self, db, ncp, resources, **kwargs):
            results = {}
            for resource in resources:
                ref = resource if isinstance(resource, ResourceRef) else ResourceRef(resource)
                data = {"numeroControlePNCP": ncp} if ref.kind == ResourceKind.METADATA else []
                results[ref.key] = ResourceResult(
                    ref=ref, state=ResourceState.FRESH if data else ResourceState.EMPTY, data=data,
                )
            return HydrationResult(numero_controle_pncp=ncp, resources=results)

    acquisition = Acquisition()
    for module in ("app.candidate_dossier.cases", "app.procurement.files", "app.procurement.acquisition"):
        monkeypatch.setattr(f"{module}.get_procurement_acquisition", lambda: acquisition)

    paths = {}
    for kind in ("contratacao", "ata", "contrato"):
        path = tmp_path / f"{kind}.pdf"
        writer = canvas.Canvas(str(path))
        writer.drawString(30, 780, f"Documento da origem {kind}.")
        writer.drawString(30, 760, "Termos de fornecimento e condições contratuais verificáveis.")
        writer.showPage()
        writer.save()
        paths[kind] = path

    calls = []

    def materialize(self, db, ref, *, max_bytes):
        calls.append((ref.materialization_ncp, ref.document_id, ref.source_type))
        return str(paths[ref.source_type])

    monkeypatch.setattr(ProcurementDocumentService, "materialize_bounded", materialize)
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine, expire_on_commit=False)
    with sessions() as db:
        db.add(Workspace(id="routing", descricao_necessidade="Documentos", criterios_json="{}"))
        candidate = WorkspaceCandidate(
            workspace_id="routing", numero_controle_pncp=COMPRA,
            arquivos_json=json.dumps([{"id": 101, "titulo": "edital.pdf"}]),
            atas_json=json.dumps([{"id": 101, "titulo": "ata.pdf", "source_entity_id": ATA}]),
            contratos_json=json.dumps([{"id": 101, "titulo": "contrato.pdf", "source_entity_id": CONTRATO}]),
        )
        db.add(candidate)
        db.commit()
        store = DocumentSourceStore(tmp_path)
        tools = {tool.__name__: tool for tool in create_domain_tools(
            db, "routing", document_source_store=store,
        )}
        origin = {"tipo": "contratacao", "contratacao": f"@candidate-{candidate.id}"}
        listed = tools["documentos_listar"](origin, None, None, {"limite": 50, "continuacao": None})
        assert listed["estado"] in {"sucesso", "parcial"}, listed
        references = {row["nome"]: row["referencia"] for row in listed["dados"]["documentos"]}
        assert len(set(references.values())) == 3
        for name, parent, source in (("edital.pdf", COMPRA, "contratacao"),
                                     ("ata.pdf", ATA, "ata"),
                                     ("contrato.pdf", CONTRATO, "contrato")):
            read = tools["documento_ler"](references[name], {"tipo": "inicio"})
            assert read["estado"] == "sucesso", read
            assert f"Documento da origem {source}." in read["dados"]["trechos"][0]["texto"]
            assert calls[-1] == (parent, 101, source)
            proof = store.resolve(read["dados"]["documento_lido"], workspace_id="routing",
                                  passage_ids=[read["dados"]["trechos"][0]["referencia"]])
            assert proof["source_document_name"] == name
        assert len(calls) == 3
    engine.dispose()
