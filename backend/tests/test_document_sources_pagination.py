"""Resumable public reads and extraction ranges, without real OCR providers."""

from types import SimpleNamespace

import pdf2image
import pytesseract
import pytest
from google.cloud import vision

from app.procurement.document_sources import DocumentSourceError, DocumentSourceStore
from app.services.pdf_extraction import extrair_de_arquivo
from tests.test_document_sources import ELEVATOR_LINES, WORKSPACE, make_pdf, publish_pdf


def test_paginated_read_resumes_after_restart_without_losing_text_or_headers(tmp_path):
    lines = ["TABELA DE PRECOS - VALORES PELO CONJUNTO"] + [
        f"Linha {index:03}: manutencao dos dois elevadores; valor e condicoes do conjunto."
        for index in range(35)
    ]
    path = make_pdf(tmp_path / "tabela.pdf", [lines, ELEVATOR_LINES])
    store = DocumentSourceStore(tmp_path)
    source_ref = publish_pdf(store, path)["source_ref"]
    full = store.read(source_ref, workspace_id=WORKSPACE)
    batch = store.read(source_ref, workspace_id=WORKSPACE, max_chars=450)
    assert batch["next_cursor"] is not None
    assert batch["cobertura"]["extracao"]["completa"] is True
    assert batch["cobertura"]["leitura"]["completa"] is False
    collected = []
    cursors = set()
    while True:
        assert 0 < len(batch["texto"]) <= 450
        assert batch["cobertura"]["caracteres_contexto"] <= 450
        for part in batch["trechos_selecionados"]:
            if part["pagina"] == 1 and part["char_offset"] > 0:
                assert "VALORES PELO CONJUNTO" in part["cabecalho"]
            collected.append(part)
            resolved = store.resolve(source_ref, workspace_id=WORKSPACE, passage_ids=[part["passage_id"]])
            assert resolved["evidence_quote"] == part["texto"]
        if batch["next_cursor"] is None:
            break
        assert batch["next_cursor"] not in cursors
        cursors.add(batch["next_cursor"])
        batch = DocumentSourceStore(tmp_path).read(
            source_ref, workspace_id=WORKSPACE, cursor=batch["next_cursor"], max_chars=450,
        )
    for page in (1, 2):
        expected = next(part["texto"] for part in full["trechos_selecionados"] if part["pagina"] == page)
        assert "".join(part["texto"] for part in collected if part["pagina"] == page) == expected


def test_page_and_literal_selection_keep_context_and_truthful_coverage(tmp_path):
    lines = ["PLANILHA: PRECO MENSAL DO CONJUNTO DE DOIS ELEVADORES"] + [
        f"Condicao {index:03} de execucao e manutencao dos equipamentos."
        for index in range(45)
    ] + ["Preco mensal conjunto: R$ 3.200,00", "Prazo contratual: 30 meses."]
    path = make_pdf(tmp_path / "tabela.pdf", [ELEVATOR_LINES, lines])
    store = DocumentSourceStore(tmp_path)
    source_ref = publish_pdf(store, path)["source_ref"]
    selected = store.read(source_ref, workspace_id=WORKSPACE, paginas=[2])
    assert {part["pagina"] for part in selected["trechos_selecionados"]} == {2}
    assert "R$ 38.400,00" not in selected["texto"]
    found = store.read(source_ref, workspace_id=WORKSPACE, busca_literal="R$ 3.200,00", max_chars=600)
    assert "R$ 3.200,00" in found["texto"]
    while found["next_cursor"]:
        found = store.read(source_ref, workspace_id=WORKSPACE, cursor=found["next_cursor"], max_chars=600)
    assert any(
        "R$ 3.200,00" in part["texto"] and "DOIS ELEVADORES" in part["cabecalho"]
        for part in found["trechos_selecionados"] if part["pagina"] == 2
    )
    missing = store.read(source_ref, workspace_id=WORKSPACE, busca_literal="inexistente")
    assert missing["trechos_selecionados"] == []
    assert missing["cobertura"]["leitura"]["escopo_busca"] == "texto_extraido"
    assert missing["cobertura"]["completa"] is False


@pytest.mark.parametrize("selectors", [
    {"paginas": [1], "busca_literal": "preco"},
    {"cursor": "x", "paginas": [1]},
    {"cursor": "x", "busca_literal": "preco"},
    {"cursor": ""}, {"cursor": "../../segredo"},
    {"paginas": []}, {"paginas": [True]}, {"paginas": [0]}, {"paginas": "1"},
    {"busca_literal": ""}, {"busca_literal": True},
    {"max_chars": 0}, {"max_chars": True}, {"max_chars": 100001},
])
def test_invalid_or_mixed_selectors_are_public_typed_errors(tmp_path, selectors):
    path = make_pdf(tmp_path / "contrato.pdf", [ELEVATOR_LINES])
    store = DocumentSourceStore(tmp_path)
    source_ref = publish_pdf(store, path)["source_ref"]
    with pytest.raises(DocumentSourceError) as error:
        store.read(source_ref, workspace_id=WORKSPACE, **selectors)
    assert error.value.code == "invalid_source_ref"


def test_cursor_cannot_be_moved_to_another_source_or_modified(tmp_path):
    store = DocumentSourceStore(tmp_path)
    path = make_pdf(tmp_path / "contrato.pdf", [ELEVATOR_LINES])
    first = publish_pdf(store, path)["source_ref"]
    second = publish_pdf(store, path, candidate_id=5348)["source_ref"]
    cursor = store.read(first, workspace_id=WORKSPACE, max_chars=100)["next_cursor"]
    assert cursor
    for source_ref, token in [(second, cursor), (first, cursor + "x")]:
        with pytest.raises(DocumentSourceError) as error:
            store.read(source_ref, workspace_id=WORKSPACE, cursor=token)
        assert error.value.code == "invalid_source_ref"


def test_pending_pdf_pages_extend_a_new_snapshot_and_keep_old_refs_usable(tmp_path):
    path = make_pdf(tmp_path / "longo.pdf", [
        [f"Pagina {page:03}: condicoes e precos mensais pelo conjunto de dois elevadores."]
        for page in range(1, 206)
    ])
    initial = extrair_de_arquivo(str(path))
    assert initial["paginas_processadas"] == 100
    store = DocumentSourceStore(tmp_path)
    first_ref = publish_pdf(store, path, extraction=initial)["source_ref"]
    first = store.read(first_ref, workspace_id=WORKSPACE)
    old_passage = first["trechos_selecionados"][0]["passage_id"]
    assert first["cobertura"]["paginas_nao_extraidas"] == [[101, 205]]
    assert first["next_cursor"]

    second = DocumentSourceStore(tmp_path).read(first_ref, workspace_id=WORKSPACE, cursor=first["next_cursor"])
    assert second["source_ref"] != first_ref
    assert second["previous_source_ref"] == first_ref
    assert second["source_hash"] == first["source_hash"]
    assert [part["pagina"] for part in second["trechos_selecionados"]] == list(range(101, 201))
    assert second["cobertura"]["paginas_nao_extraidas"] == [[201, 205]]
    third = store.read(second["source_ref"], workspace_id=WORKSPACE, cursor=second["next_cursor"])
    assert [part["pagina"] for part in third["trechos_selecionados"]] == [201, 202, 203, 204, 205]
    assert third["cobertura"]["extracao"]["completa"] is True
    assert third["next_cursor"] is None
    old = store.read(first_ref, workspace_id=WORKSPACE)
    assert len(old["trechos_selecionados"]) == 100
    assert old["cobertura"]["paginas_nao_extraidas"] == [[101, 205]]
    assert "Pagina 001" in store.resolve(first_ref, workspace_id=WORKSPACE, passage_ids=[old_passage])["evidence_quote"]
    with pytest.raises(DocumentSourceError) as error:
        store.resolve(third["source_ref"], workspace_id=WORKSPACE, passage_ids=[old_passage])
    assert error.value.code == "invalid_passage_ref"


def test_explicit_pending_page_reads_the_requested_range_without_restarting_at_one(tmp_path):
    path = make_pdf(tmp_path / "longo.pdf", [
        [f"Pagina {page:03}: condicoes e precos mensais pelo conjunto de dois elevadores."]
        for page in range(1, 106)
    ])
    store = DocumentSourceStore(tmp_path)
    source_ref = publish_pdf(store, path)["source_ref"]
    selected = store.read(source_ref, workspace_id=WORKSPACE, paginas=[105, 103])
    assert [part["pagina"] for part in selected["trechos_selecionados"]] == [103, 105]
    assert "Pagina 001" not in selected["texto"]
    assert selected["source_ref"] != source_ref
    assert selected["cobertura"]["paginas_nao_extraidas"] == [[101, 102], [104, 104]]


def test_ocr_range_preserves_physical_pages_including_blank_page(tmp_path, monkeypatch):
    path = make_pdf(tmp_path / "digitalizado.pdf", [[] for _ in range(105)])
    rendered_ranges = []

    def no_remote_client(*_args, **_kwargs):
        raise RuntimeError("remote OCR deliberately disabled in this local test")

    def render(_path, *, first_page, last_page, **_kwargs):
        rendered_ranges.append((first_page, last_page))
        return [SimpleNamespace(number=number, close=lambda: None) for number in range(first_page, last_page + 1)]

    monkeypatch.setattr(vision, "ImageAnnotatorClient", no_remote_client)
    monkeypatch.setattr(pdf2image, "convert_from_path", render)
    monkeypatch.setattr(pytesseract, "get_languages", lambda **_kwargs: ["por"])
    monkeypatch.setattr(pytesseract, "image_to_string", lambda image, **_kwargs: (
        "" if image.number == 102 else f"Pagina OCR {image.number}; preco mensal pelo conjunto de dois elevadores."
    ))
    extraction = extrair_de_arquivo(str(path), first_page=101, max_pages=3)
    assert extraction["metodo"] == "tesseract"
    assert extraction["paginas_total"] == 105
    assert [page["pagina"] for page in extraction["paginas"]] == [101, 102, 103]
    assert extraction["paginas"][1]["texto"] == ""
    assert all(first >= 101 and last <= 103 for first, last in rendered_ranges)
    store = DocumentSourceStore(tmp_path)
    source_ref = publish_pdf(store, path, extraction=extraction)["source_ref"]
    blank = store.read(source_ref, workspace_id=WORKSPACE, paginas=[102])
    assert blank["texto"] == ""
    assert blank["cobertura"]["paginas_sem_texto"] == [102]
    assert blank["cobertura"]["completa"] is False
    found = store.read(source_ref, workspace_id=WORKSPACE, paginas=[103])
    assert found["trechos_selecionados"][0]["pagina"] == 103
    initial = extrair_de_arquivo(str(path))
    first_ref = publish_pdf(store, path, extraction=initial)["source_ref"]
    first = store.read(first_ref, workspace_id=WORKSPACE)
    assert first["cobertura"]["paginas_nao_extraidas"] == [[101, 105]]
    rendered_ranges.clear()
    continued = store.read(first_ref, workspace_id=WORKSPACE, cursor=first["next_cursor"])
    assert continued["source_ref"] != first_ref
    assert {part["pagina"] for part in continued["trechos_selecionados"]} == {101, 103, 104, 105}
    assert continued["cobertura"]["paginas_nao_extraidas"] == []
    assert continued["cobertura"]["paginas_sem_texto"] == [102]
    assert continued["cobertura"]["completa"] is False
    assert all(first >= 101 for first, _last in rendered_ranges)
    mixed_path = make_pdf(tmp_path / "misto.pdf", [ELEVATOR_LINES for _ in range(100)] + [[]])
    mixed_ref = publish_pdf(store, mixed_path)["source_ref"]
    mixed = store.read(mixed_ref, workspace_id=WORKSPACE)
    assert mixed["metodo_extracao"] == "pdfplumber"
    mixed_extended = store.read(mixed_ref, workspace_id=WORKSPACE, cursor=mixed["next_cursor"])
    assert mixed_extended["metodo_extracao"] == "pdfplumber+tesseract"
    assert mixed_extended["ocr_aplicado"] is True
