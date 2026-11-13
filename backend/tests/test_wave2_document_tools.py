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
    pncp_id = f"wave2-document-{uuid.uuid4().hex}"
    workspace = Workspace(id="wave2-docs", descricao_necessidade="Papel A4", criterios_json="{}")
    candidate = WorkspaceCandidate(
        workspace_id=workspace.id,
        numero_controle_pncp=pncp_id,
        title="Ata de papel A4",
        arquivos_json='[{"id": 1, "titulo": "ata.pdf"}]',
    )
    pdf_path = tmp_path / "ata.pdf"
    _write_pdf(
        pdf_path,
        "Ata de registro de precos. Item 1: Papel A4, 10 resmas, R$ 20,00 por resma, total R$ 200,00.",
    )
    session.add_all([workspace, candidate, CacheArquivo(
        numero_controle_pncp=pncp_id, id_documento=1,
        nome_arquivo="ata.pdf", caminho_disco=str(pdf_path),
    )])
    session.commit()
    ReferentialRevisionService(CandidateDecisionService()).confirm_revision(
        session, workspace.id, "rev-wave2", actor="test",
    )
    router = RouterLLM(models_config=[{"model": "openai/wave2-document-test", "api_key": "test"}])
    def unexpected_inference(**kwargs):
        raise AssertionError("Document access and admission must not call another LLM")
    monkeypatch.setattr(litellm, "completion", unexpected_inference)
    tools = {tool.__name__: tool for tool in create_domain_tools(
        session, workspace.id, router_llm=router,
        referential_revision="rev-wave2", document_source_store=DocumentSourceStore(tmp_path),
    )}
    yield tools, candidate.id, pdf_path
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












def test_automatic_reader_returns_source_for_a_long_edital(document_tools):
    tools, candidate_id, pdf_path = document_tools
    _write_pdf_pages(
        pdf_path,
        ["Ata de registro de precos."]
        + ["Condicoes de fornecimento: entrega em trinta dias corridos."] * 20,
    )

    result = tools["ler_documento"](
        candidate_id=candidate_id, arquivo="compra__1", pergunta="Qual o prazo de entrega?",
    )

    assert result["status"] == "sucesso"
    assert result["paginas_processadas"] == 21
    assert "entrega em trinta dias corridos" in result["texto"]


def test_late_price_can_be_located_and_admitted_without_an_inner_inference(document_tools):
    tools, candidate_id, pdf_path = document_tools
    preamble = "1.2. A licitação será em lotes conforme o Termo de Referência.\n"
    quote = "LICENÇA MICROSOFT WINDOWS 11 PRO: 6 Unid. a R$ 1.249,00; total R$ 7.494,00."
    _write_pdf_pages(pdf_path, [preamble * 47] * 4 + ["TERMO DE REFERÊNCIA\nLOTE 01\n" + quote])
    read = tools["ler_documento"](candidate_id=candidate_id, arquivo="compra__1")
    selected = tools["ler_documento"](source_ref=read["source_ref"], busca_literal="WINDOWS 11")
    assert quote in selected["texto"]
    result = tools["registrar_observacao_preco"](selected["source_ref"], {
        "item_key": "windows", "observation_level": "item",
        "description": "LICENÇA MICROSOFT WINDOWS 11 PRO", "unit": "Unid.",
        "quantity": 6, "unit_price": 1249, "total_price": 7494,
        "price_basis": "estimated",
        "passage_ids": [part["passage_id"] for part in selected["trechos_selecionados"]],
    })
    assert result["status"] == "recorded"
    assert result["observation"]["evidence_page"] == 5
    assert result["observation"]["unit_price"] == 1249
    assert "LOTE 01" in result["observation"]["evidence_quote"]
    assert result["observation"]["evidence_pdf_path"] != str(pdf_path)
    assert Path(result["observation"]["evidence_pdf_path"]).read_bytes() == pdf_path.read_bytes()


def test_archive_member_remains_usable_without_a_fabricated_page(document_tools):
    import zipfile

    tools, candidate_id, pdf_path = document_tools
    content = pdf_path.read_bytes()
    with zipfile.ZipFile(pdf_path, "w") as archive:
        archive.writestr("precos.pdf", content)
    read = tools["ler_documento"](candidate_id=candidate_id, arquivo="compra__1")
    assert read["status"] == "sucesso"
    assert read["trechos_selecionados"][0]["arquivo_membro"] == "precos.pdf"
    result = tools["registrar_observacao_preco"](read["source_ref"], {
        "item_key": "papel", "observation_level": "item", "description": "Papel A4",
        "unit": "resma", "quantity": 10, "unit_price": 20, "total_price": 200,
        "price_basis": "homologated",
        "passage_ids": [part["passage_id"] for part in read["trechos_selecionados"]],
    })
    assert result["status"] == "recorded"
    assert result["observation"]["evidence_page"] is None
    assert result["observation"]["unit_price"] == 20
