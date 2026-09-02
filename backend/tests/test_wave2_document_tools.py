"""Document tools as called by the AGY runtime, using its real RouterLLM."""

import json
import uuid
from pathlib import Path

import fitz
import litellm
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.models import Base, CacheArquivo
from app.db.workspace_models import Workspace, WorkspaceCandidate
from app.domain.tools import create_domain_tools
from app.llm.router import RouterLLM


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
    with fitz.open() as pdf:
        pdf.new_page().insert_text((72, 72), "Ata de registro de precos. Item 1: Papel A4, 10 resmas, R$ 20,00 por resma, total R$ 200,00.")
        pdf.save(pdf_path)
    session.add_all([workspace, candidate, CacheArquivo(
        numero_controle_pncp=pncp_id, id_documento=1,
        nome_arquivo="ata.pdf", caminho_disco=str(pdf_path),
    )])
    session.commit()
    router = RouterLLM(models_config=[{"model": "openai/wave2-document-test", "api_key": "test"}])
    tools = {tool.__name__: tool for tool in create_domain_tools(
        session, workspace.id, router_llm=router,
    )}
    yield tools, candidate.id, pdf_path
    session.close()
    engine.dispose()
    # The public reader persists extracted text beneath its application storage.
    # Remove only this fixture's unique file and now-empty directories.
    output = Path(__file__).parents[1] / "storage" / "downloads" / pncp_id
    text_file = output / "extracted" / "1.txt"
    if text_file.exists():
        text_file.unlink()
        text_file.parent.rmdir()
        output.rmdir()


def test_extraction_uses_the_runtime_router_and_verifies_source_prices(document_tools, monkeypatch):
    tools, candidate_id, _ = document_tools
    provider_calls = []

    def completion(**kwargs):
        provider_calls.append(kwargs)
        return litellm.ModelResponse(choices=[{"message": {"role": "assistant", "content": json.dumps({
            "itens": [{
                "descricao": "Papel A4", "quantidade": 10, "unidade": "resma",
                "valor_unitario": 20, "valor_total": 200, "modo_adjudicacao": "Por Item",
                "evidence_quote": "Papel A4, 10 resmas, R$ 20,00 por resma, total R$ 200,00.",
            }],
        })}}])

    monkeypatch.setattr(litellm, "completion", completion)
    result = tools["extrair_tabela_de_precos"](candidate_id=candidate_id, arquivo="compra__1")

    assert result["status"] == "sucesso"
    assert result["todos_verificados"] is True
    assert result["itens"][0]["valor_unitario"] == 20
    assert len(provider_calls) == 1


def test_price_extraction_reuses_document_text_read_earlier_in_the_same_tool_session(
    document_tools, monkeypatch
):
    tools, candidate_id, _ = document_tools
    from app.services import pdf_extraction

    original_extract = pdf_extraction.extrair_de_arquivo
    extraction_calls = []

    def counting_extract(path):
        extraction_calls.append(path)
        return original_extract(path)

    def completion(**kwargs):
        return litellm.ModelResponse(choices=[{"message": {"role": "assistant", "content": json.dumps({
            "itens": [{
                "descricao": "Papel A4", "quantidade": 10, "unidade": "resma",
                "valor_unitario": 20, "valor_total": 200, "modo_adjudicacao": "Por Item",
                "evidence_quote": "Papel A4, 10 resmas, R$ 20,00 por resma, total R$ 200,00.",
            }],
        })}}])

    monkeypatch.setattr(pdf_extraction, "extrair_de_arquivo", counting_extract)
    monkeypatch.setattr(litellm, "completion", completion)

    first = tools["ler_documento"](
        candidate_id=candidate_id,
        arquivo="compra__1",
        pergunta="Quais preços aparecem no documento?",
        estrategia="full_context",
    )
    second = tools["extrair_tabela_de_precos"](
        candidate_id=candidate_id,
        arquivo="compra__1",
    )

    assert first["status"] == "sucesso"
    assert second["status"] == "sucesso"
    assert len(extraction_calls) == 1


def test_extracted_candidate_can_be_compared_with_the_runtime_router(document_tools, monkeypatch):
    tools, candidate_id, _ = document_tools
    responses = iter([
        {"itens": [{
            "descricao": "Papel A4", "quantidade": 10, "unidade": "resma",
            "valor_unitario": 20, "valor_total": 200,
            "evidence_quote": "Papel A4, 10 resmas, R$ 20,00 por resma, total R$ 200,00.",
        }]},
        {"score": 90, "usable_item_filter": ["Item 1 -> VALID"],
         "justificativa": "Mesma especificacao e unidade de fornecimento.",
         "analise_item_a_item": "Papel A4 em resmas."},
    ])

    def completion(**kwargs):
        return litellm.ModelResponse(choices=[{"message": {
            "role": "assistant", "content": json.dumps(next(responses)),
        }}])

    monkeypatch.setattr(litellm, "completion", completion)
    tools["extrair_tabela_de_precos"](candidate_id=candidate_id, arquivo="compra__1")
    result = tools["comparar_candidato"](candidate_id=candidate_id, criterios_atuais={"objeto": "Papel A4"})

    assert result["status"] == "sucesso"
    assert result["score"] == 90
    assert result["usable_item_filter"] == ["Item 1 -> VALID"]


def test_automatic_reader_returns_source_for_a_long_edital(document_tools):
    tools, candidate_id, pdf_path = document_tools
    with fitz.open(pdf_path) as pdf:
        for _ in range(20):
            pdf.new_page().insert_text((72, 72), "Condicoes de fornecimento: entrega em trinta dias corridos.")
        pdf.saveIncr()

    result = tools["ler_documento"](
        candidate_id=candidate_id, arquivo="compra__1", pergunta="Qual o prazo de entrega?",
    )

    assert result["status"] == "sucesso"
    assert result["paginas_processadas"] == 21
    assert "entrega em trinta dias corridos" in result["texto"]
