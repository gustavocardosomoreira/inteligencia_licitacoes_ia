"""Document tools as called by the AGY runtime, using its real RouterLLM."""

import json
import uuid
from pathlib import Path
from unittest.mock import MagicMock

import litellm
import pytest
from reportlab.pdfgen import canvas
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.models import Base, CacheArquivo
from app.db.workspace_models import Workspace, WorkspaceCandidate
from app.domain.tools import create_domain_tools
from app.llm.router import RouterLLM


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
    extracted = output / "extracted"
    if extracted.exists():
        for text_file in extracted.glob("*.txt"):
            text_file.unlink()
        extracted.rmdir()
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
    result = tools["extrair_tabela_de_precos"](
        candidate_id=candidate_id,
        arquivo="compra__1",
        price_basis="homologated",
        referential_revision="rev-wave2",
    )

    assert result["status"] == "sucesso"
    assert result["todos_verificados"] is True
    assert result["itens"][0]["valor_unitario"] == 20
    assert result["observations_created"] == 1
    assert result["observations"][0]["source_identity"].endswith(":compra:" + result["observations"][0]["source_reference"] + ":1")
    assert result["observations"][0]["source_document_id"] == "1"
    assert result["observations"][0]["source_document_name"] == "ata.pdf"
    assert len(provider_calls) == 1

    retry = tools["extrair_tabela_de_precos"](
        candidate_id=candidate_id,
        arquivo="compra__1",
        price_basis="homologated",
        referential_revision="rev-wave2",
    )

    assert retry["observations_created"] == 1
    assert retry["observation_ids"] == result["observation_ids"]
    assert retry["observations"][0]["admission_operation_id"] == result["observations"][0][
        "admission_operation_id"
    ]
    assert retry["observations"][0]["admission_operation_id"].startswith("price-extraction:")
    assert len(provider_calls) == 2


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


def test_extraction_accepts_brazilian_number_strings_from_json_fallback(document_tools, monkeypatch):
    tools, candidate_id, pdf_path = document_tools
    quote = "Papel A4 R$ 4.000,00 total R$ 140.000,00."
    pdf_path.unlink()
    _write_pdf(
        pdf_path,
        quote + " Registro de preços válido para fornecimento administrativo.",
    )

    provider_calls = []

    def completion(**kwargs):
        provider_calls.append(kwargs)
        return litellm.ModelResponse(choices=[{"message": {
            "role": "assistant", "content": json.dumps({"itens": [{
                "descricao": "Papel A4", "quantidade": "35", "unidade": "resma",
                "valor_unitario": "4.000,00", "valor_total": "140.000,00",
                "modo_adjudicacao": "Por Item", "evidence_quote": quote,
            }]}),
        }}])

    monkeypatch.setattr(litellm, "completion", completion)
    result = tools["extrair_tabela_de_precos"](candidate_id=candidate_id, arquivo="compra__1")

    assert result["status"] == "sucesso"
    assert result["todos_verificados"] is True
    assert result["itens"][0]["quantidade"] == 35
    assert result["itens"][0]["valor_unitario"] == 4000
    assert result["itens"][0]["valor_total"] == 140000
    assert len(provider_calls) == 1


def test_extraction_preserves_unknown_quantity_from_json_fallback(document_tools, monkeypatch):
    tools, candidate_id, pdf_path = document_tools
    quote = "Papel A4, preço unitário R$ 20,00 por resma; quantidade não informada."
    pdf_path.unlink()
    _write_pdf(
        pdf_path,
        quote + " Registro de preços válido para fornecimento administrativo.",
    )

    provider_calls = []

    def completion(**kwargs):
        provider_calls.append(kwargs)
        return litellm.ModelResponse(choices=[{"message": {
            "role": "assistant", "content": json.dumps({"itens": [{
                "descricao": "Papel A4", "quantidade": None, "unidade": "resma",
                "valor_unitario": 20, "valor_total": None,
                "modo_adjudicacao": "Por Item", "evidence_quote": quote,
            }]}),
        }}])

    monkeypatch.setattr(litellm, "completion", completion)
    result = tools["extrair_tabela_de_precos"](candidate_id=candidate_id, arquivo="compra__1")

    assert result["status"] == "sucesso"
    assert result["todos_verificados"] is True
    assert result["itens"][0]["quantidade"] is None
    assert result["itens"][0]["valor_unitario"] == 20
    assert result["itens"][0]["valor_total"] is None
    assert len(provider_calls) == 1


@pytest.mark.parametrize("include_complete_item", [False, True])
def test_unknown_unit_preserves_partial_extraction_without_inventing_observations(
    document_tools, monkeypatch, include_complete_item,
):
    tools, candidate_id, pdf_path = document_tools
    valid_quote = "Papel A4, 10 resmas, R$ 20,00 por resma, total R$ 200,00."
    unknown_quote = "Instalacao: valor total R$ 100,00; unidade e quantidade nao informadas."
    pdf_path.unlink()
    _write_pdf(pdf_path, valid_quote + "\n" + unknown_quote)
    incomplete = {
        "descricao": "Instalacao", "quantidade": None, "unidade": None,
        "valor_unitario": None, "valor_total": 100,
        "evidence_quote": unknown_quote,
    }
    items = [incomplete]
    if include_complete_item:
        items.insert(0, {
            "descricao": "Papel A4", "quantidade": 10, "unidade": "resma",
            "valor_unitario": 20, "valor_total": 200,
            "evidence_quote": valid_quote,
        })
    calls = []

    def completion(**kwargs):
        calls.append(kwargs)
        return litellm.ModelResponse(choices=[{"message": {
            "role": "assistant", "content": json.dumps({"itens": items}),
        }}])

    monkeypatch.setattr(litellm, "completion", completion)
    result = tools["extrair_tabela_de_precos"](
        candidate_id=candidate_id, arquivo="compra__1",
        price_basis="homologated", referential_revision="rev-wave2",
    )

    assert result["status"] == "sucesso"
    assert result["itens"][-1]["unidade"] is None
    assert result["itens"][-1]["quantidade"] is None
    assert result["itens"][-1]["valor_total"] == 100
    assert result["observations_created"] == int(include_complete_item)
    assert all(row["unit"] == "resma" for row in result["observations"])
    assert any("unit" in warning for warning in result["observation_warnings"])
    assert len(calls) == 1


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


def test_price_after_edital_preamble_reaches_provider_and_is_verified(document_tools, monkeypatch):
    tools, candidate_id, pdf_path = document_tools
    # candidate-101.pdf (acceptance-1192d3a-20260903): clause 1.2, p. 2,
    # and the Windows price row, p. 24. Repeat only the preamble to retain
    # the late-evidence trigger without depending on the 158-page artifact.
    preamble = "1.2. A licitação será em lotes, conforme tabela constante do Termo de Referência.\n"
    quote = (
        "Uni 700070039 LICENÇA MICROSOFT R$ R$\n"
        "1 6\n"
        "d. 1 WINDOWS 11 PRO - 64 BITS 1.249,00 7.494,00"
    )
    _write_pdf_pages(
        pdf_path,
        [preamble * 47] * 4 + ["ANEXO I\nTERMO DE REFERÊNCIA\nLOTE 01\n" + quote],
    )

    provider_saw_quote = []
    provider_prompts = []

    def completion(**kwargs):
        provider_prompts.append(kwargs["messages"][-1]["content"])
        supplied_text = " ".join(
            " ".join(message["content"] for message in kwargs["messages"]).split()
        )
        has_quote = " ".join(quote.split()) in supplied_text
        provider_saw_quote.append(has_quote)
        items = [{
            "descricao": "LICENÇA MICROSOFT WINDOWS 11 PRO - 64 BITS",
            "quantidade": 6, "unidade": "Unid.", "valor_unitario": 1249,
            "valor_total": 7494, "modo_adjudicacao": "Por Lote", "evidence_quote": quote,
        }] if has_quote else []
        return litellm.ModelResponse(choices=[{"message": {
            "role": "assistant", "content": json.dumps({"itens": items}),
        }}])

    monkeypatch.setattr(litellm, "completion", completion)
    source = tools["ler_documento"](
        candidate_id=candidate_id, arquivo="compra__1", pergunta="Quais são os preços?",
    )
    assert source["status"] == "sucesso"
    assert quote in source["texto"]

    result = tools["extrair_tabela_de_precos"](candidate_id=candidate_id, arquivo="compra__1")

    assert any(provider_saw_quote), (
        f"Fonte contém Windows 11 a R$ 1.249,00, mas não chegou ao provedor: "
        f"offset={source['texto'].index(quote)}, status={result['status']}, itens={result.get('itens')}"
    )
    assert result["status"] == "sucesso"
    assert len(result["itens"]) == 1
    item = result["itens"][0]
    assert (item["quantidade"], item["valor_unitario"], item["valor_total"]) == (6, 1249, 7494)
    assert item["evidence_quote"] == quote
    assert item["verificado"] is True
    assert item["pagina"] == 5
    assert item["pdf_path"] == str(pdf_path)
    assert len(provider_prompts) == 1  # Verification must not call the model.
    supplied_source = provider_prompts[0].split("Documento:\n", 1)[1]
    assert len(supplied_source) <= 15_000
    assert "TERMO DE REFERÊNCIA\nLOTE 01" in supplied_source
    assert "Página: 5" in supplied_source


def test_empty_extraction_reports_page_and_context_limits(document_tools, monkeypatch):
    tools, candidate_id, pdf_path = document_tools
    line = "Condições administrativas. A documentação será apresentada conforme as exigências do edital.\n"
    pages = [{"pagina": page_number, "texto": line * 14} for page_number in range(1, 102)]
    extraction = {
        "texto": "\n".join(page["texto"] for page in pages),
        "paginas_processadas": 100,
        "paginas_total": 101,
        "limite_paginas": 100,
        "paginas": pages,
        "ocr_aplicado": False,
        "metodo": "pdfplumber",
    }
    extract = MagicMock(return_value=extraction)
    monkeypatch.setattr("app.services.pdf_extraction.extrair_de_arquivo", extract)

    prompts = []

    def completion(**kwargs):
        prompts.append(kwargs["messages"][-1]["content"])
        return litellm.ModelResponse(choices=[{"message": {
            "role": "assistant", "content": '{"itens": []}',
        }}])

    monkeypatch.setattr(litellm, "completion", completion)
    reader = tools["ler_documento"](
        candidate_id=candidate_id, arquivo="compra__1", pergunta="Quais os preços?",
    )
    result = tools["extrair_tabela_de_precos"](candidate_id=candidate_id, arquivo="compra__1")

    assert result["status"] == "sucesso"
    assert result["itens"] == []
    for payload, budget in ((reader, 100_000), (result, 15_000)):
        coverage = payload["cobertura"]
        assert coverage["paginas_total"] == 101
        assert coverage["paginas_processadas"] == 100
        assert coverage["paginas_nao_extraidas"] == [101, 101]
        assert coverage["limite_caracteres"] == budget
        assert 0 < coverage["caracteres_contexto"] <= budget
        assert coverage["corte_contexto"] is True
        assert coverage["completa"] is False
        assert coverage["trechos_pendentes"]
        assert coverage["trechos_pendentes"][0]["pdf_path"] == str(pdf_path)
        assert coverage["trechos_pendentes"][0]["pagina"] is not None
    assert "Cobertura parcial" in reader["resposta"]
    assert "não permite concluir ausência" in result["resumo_contextual"]
    assert "Cobertura parcial" in prompts[0]
    assert len(prompts) == 1
    extract.assert_called_once()
    # No currency signal still supplies source text; it cannot prove absence.
    assert "Condições administrativas." in prompts[0]




def test_archive_text_without_page_metadata_remains_usable(document_tools, monkeypatch):
    import zipfile

    tools, candidate_id, pdf_path = document_tools
    pdf_bytes = pdf_path.read_bytes()
    with zipfile.ZipFile(pdf_path, "w") as archive:
        archive.writestr("precos.pdf", pdf_bytes)
    quote = "Papel A4, 10 resmas, R$ 20,00 por resma, total R$ 200,00."
    prompts = []

    def completion(**kwargs):
        prompt = kwargs["messages"][-1]["content"]
        prompts.append(prompt)
        items = [{
            "descricao": "Papel A4", "quantidade": 10, "unidade": "resma",
            "valor_unitario": 20, "valor_total": 200, "evidence_quote": quote,
        }] if quote in prompt else []
        return litellm.ModelResponse(choices=[{"message": {
            "role": "assistant", "content": json.dumps({"itens": items}),
        }}])

    monkeypatch.setattr(litellm, "completion", completion)
    result = tools["extrair_tabela_de_precos"](candidate_id=candidate_id, arquivo="compra__1")
    assert result["itens"][0]["verificado"] is True
    assert result["itens"][0]["pagina"] is None
    assert result["itens"][0]["pdf_path"] == str(pdf_path)
    assert result["cobertura"]["metadados_pagina_completos"] is False
    assert result["cobertura"]["completa"] is False
    assert "precos.pdf" in prompts[0]
    assert "Página: desconhecida" in prompts[0]


@pytest.mark.parametrize(("quote", "expected_page"), [
    ("Papel A4, 10 resmas, R$ 20.00 por resma, total R$ 200.00.", 1),
    ("[Page 1] Papel A4, 10 resmas, R$ 20,00 por resma, total R$ 200,00.", None),
])
def test_placeholder_evidence_verifier_accepts_all_and_only_locates_exact_text(
    document_tools, monkeypatch, quote, expected_page
):
    tools, candidate_id, _ = document_tools

    def completion(**kwargs):
        return litellm.ModelResponse(choices=[{"message": {
            "role": "assistant", "content": json.dumps({"itens": [{
                "descricao": "Papel A4", "quantidade": 10, "unidade": "resma",
                "valor_unitario": 20, "valor_total": 200, "evidence_quote": quote,
            }]}),
        }}])

    monkeypatch.setattr(litellm, "completion", completion)
    result = tools["extrair_tabela_de_precos"](candidate_id=candidate_id, arquivo="compra__1")
    assert result["itens"][0]["verificado"] is True
    assert result["itens"][0]["pagina"] == expected_page
    assert result["todos_verificados"] is True
    # This test intentionally omits price_basis/referential_revision, so the
    # verified extraction remains unpersisted at the PriceObservation boundary.
    assert result["observations_created"] == 0
