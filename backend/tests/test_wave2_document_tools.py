"""Real acquisition and source admission through the agent tools.

Inner inference is retired. Pending items and idempotence are covered by
test_price_source_tools.py through the same public tools and real database.
"""

import uuid
from pathlib import Path

import litellm
import pytest
from reportlab.pdfgen import canvas
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.models import Base, CacheArquivo
from app.db.workspace_models import Workspace, WorkspaceCandidate
from app.domain.tools import create_domain_tools
from app.llm.router import RouterLLM
from app.procurement.document_sources import DocumentSourceStore
from app.services.candidate_decision_service import CandidateDecisionService
from app.workspace_core import ReferentialRevisionService


def _write_pdf_pages(path: Path, pages: list[str], *, font_size: int = 10) -> None:
    pdf = canvas.Canvas(str(path))
    for page in pages:
        text = pdf.beginText(72, 770)
        text.setFont("Helvetica", font_size)
        text.setLeading(font_size + 2)
        for line in page.splitlines() or [""]:
            text.textLine(line)
        pdf.drawText(text)
        pdf.showPage()
    pdf.save()


def _write_pdf(path: Path, text: str) -> None:
    _write_pdf_pages(path, [text])


@pytest.fixture
def document_tools(tmp_path, monkeypatch):
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine)
    monkeypatch.setattr("app.db.session.SessionLocal", sessions)
    session = sessions()
    pncp_id = f"00394411000109-1-{uuid.uuid4().int % 999999 + 1:06d}/2026"
    from app.procurement import HydrationResult, ResourceKind, ResourceRef, ResourceResult, ResourceState
    from app.procurement.acquisition import get_procurement_acquisition

    real_acquisition = get_procurement_acquisition()

    class Acquisition:
        def __getattr__(self, name):
            return getattr(real_acquisition, name)

        def hydrate(self, db, ncp, resources, **kwargs):
            results = {}
            for resource in resources:
                ref = resource if isinstance(resource, ResourceRef) else ResourceRef(resource)
                if ref.kind == ResourceKind.CONTRATACAO_FILES:
                    data = [{"sequencialDocumento": 1, "titulo": "ata.pdf"},
                            {"sequencialDocumento": 2, "titulo": "anexos.zip"}]
                elif ref.kind == ResourceKind.METADATA:
                    data = {"numeroControlePNCP": ncp}
                else:
                    data = []
                results[ref.key] = ResourceResult(
                    ref=ref, state=ResourceState.FRESH if data else ResourceState.EMPTY, data=data,
                )
            return HydrationResult(numero_controle_pncp=ncp, resources=results)

    acquisition = Acquisition()
    for module in ("app.candidate_dossier.cases", "app.procurement.files", "app.procurement.acquisition"):
        monkeypatch.setattr(f"{module}.get_procurement_acquisition", lambda: acquisition)
    workspace = Workspace(id="wave2-docs", descricao_necessidade="Papel A4", criterios_json="{}")
    candidate = WorkspaceCandidate(
        workspace_id=workspace.id,
        numero_controle_pncp=pncp_id,
        title="Ata de papel A4",
        arquivos_json='[{"id": 1, "titulo": "ata.pdf"}, {"id": 2, "titulo": "anexos.zip"}]',
    )
    pdf_path = tmp_path / "ata.pdf"
    _write_pdf(
        pdf_path,
        "Ata de registro de precos. Item 1: Papel A4, 10 resmas, R$ 20,00 por resma, total R$ 200,00.",
    )
    import zipfile
    archive_path = tmp_path / "anexos.zip"
    with zipfile.ZipFile(archive_path, "w") as archive:
        archive.write(pdf_path, "precos.pdf")
    session.add_all([workspace, candidate, CacheArquivo(
        numero_controle_pncp=pncp_id, id_documento=1,
        nome_arquivo="ata.pdf", caminho_disco=str(pdf_path),
    ), CacheArquivo(numero_controle_pncp=pncp_id, id_documento=2,
                    nome_arquivo="anexos.zip", caminho_disco=str(archive_path))])
    session.commit()
    ReferentialRevisionService(CandidateDecisionService()).confirm_revision(
        session, workspace.id, "rev-wave2", actor="test",
    )
    router = RouterLLM(models_config=[{"model": "openai/wave2-document-test", "api_key": "test"}])
    def unexpected_inference(**kwargs):
        raise AssertionError("Document access and admission must not call another LLM")
    monkeypatch.setattr(litellm, "completion", unexpected_inference)
    store = DocumentSourceStore(tmp_path)
    tools = {tool.__name__: tool for tool in create_domain_tools(
        session, workspace.id, router_llm=router,
        referential_revision="rev-wave2", document_source_store=store,
    )}
    yield tools, candidate.id, pdf_path, store
    session.close()
    engine.dispose()
    # The public reader persists extracted text beneath its application storage.
    # Remove only this fixture's unique file and now-empty directories.
    output = Path(__file__).parents[1] / "storage" / "downloads" / pncp_id
    extracted = output / "extracted"
    if extracted.exists():
        for text_file in extracted.glob("*.txt"):
            text_file.unlink()
        extracted.rmdir()
        output.rmdir()




def test_real_pdf_extractor_reports_small_page_limit_without_ocr(tmp_path):
    from app.services.pdf_extraction import extrair_de_arquivo

    pdf_path = tmp_path / "three-pages.pdf"
    _write_pdf_pages(
        pdf_path,
        [
            "Página 1. " + "Texto determinístico da primeira página. " * 8,
            "Página 2. " + "Texto determinístico da segunda página. " * 8,
            "Página 3. " + "Texto determinístico da terceira página. " * 8,
        ],
    )

    result = extrair_de_arquivo(str(pdf_path), max_pages=2)

    assert result["metodo"] == "pdfplumber"
    assert result["paginas_total"] == 3
    assert result["paginas_processadas"] == 2
    assert result["limite_paginas"] == 2
    assert [page["pagina"] for page in result["paginas"]] == [1, 2]
    assert "Página 1." in result["texto"]
    assert "Página 3." not in result["texto"]












def _document(tools, candidate_id, name="ata.pdf", parent=None):
    listing = tools["documentos_listar"](
        {"tipo": "contratacao", "contratacao": f"@candidate-{candidate_id}"},
        None, parent, {"limite": 50, "continuacao": None},
    )
    assert listing["estado"] in {"sucesso", "parcial"}, listing
    return next(row["referencia"] for row in listing["dados"]["documentos"] if row["nome"] == name)


def test_automatic_reader_returns_source_for_a_long_edital(document_tools):
    tools, candidate_id, pdf_path, _ = document_tools
    _write_pdf_pages(
        pdf_path,
        ["Ata de registro de precos."]
        + ["Condicoes de fornecimento: entrega em trinta dias corridos."] * 20,
    )

    document = _document(tools, candidate_id)
    result = tools["documento_ler"](document, {"tipo": "inicio"})

    assert result["estado"] == "sucesso", result
    assert result["dados"]["trechos"][-1]["pagina"] == 21
    assert any("entrega em trinta dias corridos" in row["texto"] for row in result["dados"]["trechos"])


def test_late_price_can_be_located_and_admitted_without_an_inner_inference(document_tools):
    tools, candidate_id, pdf_path, store = document_tools
    preamble = "1.2. A licitação será em lotes conforme o Termo de Referência.\n"
    quote = "LICENÇA MICROSOFT WINDOWS 11 PRO: 6 Unid. a R$ 1.249,00; total R$ 7.494,00."
    _write_pdf_pages(pdf_path, [preamble * 47] * 4 + ["TERMO DE REFERÊNCIA\nLOTE 01\n" + quote])
    read = tools["documento_ler"](_document(tools, candidate_id), {"tipo": "inicio"})
    assert read["estado"] in {"sucesso", "parcial"}, read
    selected = tools["documento_ler"](read["dados"]["documento_lido"], {"tipo": "busca_literal", "texto": "WINDOWS 11"})
    assert selected["estado"] == "sucesso", selected
    assert any(quote in part["texto"] for part in selected["dados"]["trechos"])
    result = tools["precos_salvar"](registro=dict(operacao="registrar", observacao={
        "documento": selected["dados"]["documento_lido"],
        "trechos": [part["referencia"] for part in selected["dados"]["trechos"]],
        "item_fonte": "windows", "nivel": "item",
        "descricao": "LICENÇA MICROSOFT WINDOWS 11 PRO", "unidade": "Unid.",
        "quantidade": 6, "preco_unitario": 1249, "preco_total": 7494,
        "base_preco": "estimado_publicado", "data_preco": "2026-10-01",
    }))
    assert result["estado"] == "parcial", result
    assert result["impedimentos"][0]["codigo"] == "avaliacao_pendente"
    observation = result["dados"]["observacao"]
    assert observation["preco_unitario"] == 1249
    proof = store.resolve(observation["documento"], workspace_id="wave2-docs", passage_ids=observation["trechos"])
    assert proof["evidence_page"] == 5
    assert "LOTE 01" in proof["evidence_quote"]
    assert proof["pdf_path"] != str(pdf_path)
    assert Path(proof["pdf_path"]).read_bytes() == pdf_path.read_bytes()


def test_archive_member_remains_usable_with_its_own_page(document_tools):
    tools, candidate_id, _, store = document_tools
    archive = _document(tools, candidate_id, "anexos.zip")
    member = _document(tools, candidate_id, "precos.pdf", parent=archive)
    read = tools["documento_ler"](member, {"tipo": "inicio"})
    assert read["estado"] == "sucesso", read
    assert read["dados"]["documento"]["membro_de"] == archive
    result = tools["precos_salvar"](registro=dict(operacao="registrar", observacao={
        "documento": read["dados"]["documento_lido"],
        "trechos": [part["referencia"] for part in read["dados"]["trechos"]],
        "item_fonte": "papel", "nivel": "item", "descricao": "Papel A4",
        "unidade": "resma", "quantidade": 10, "preco_unitario": 20, "preco_total": 200,
        "base_preco": "homologado", "data_preco": "2026-10-01",
    }))
    assert result["estado"] == "parcial", result
    assert result["impedimentos"][0]["codigo"] == "avaliacao_pendente"
    observation = result["dados"]["observacao"]
    assert observation["preco_unitario"] == 20
    proof = store.resolve(observation["documento"], workspace_id="wave2-docs", passage_ids=observation["trechos"])
    assert proof["source_document_name"] == "precos.pdf"
    assert proof["evidence_page"] == 1
