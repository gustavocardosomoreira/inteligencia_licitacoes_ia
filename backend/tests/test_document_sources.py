"""Public source-store contracts, using local PDFs and actual text extraction."""

from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import os
import tempfile
import zipfile

import pytest
from reportlab.pdfgen import canvas

from app.procurement.document_sources import DocumentSourceError, DocumentSourceStore
from app.services.pdf_extraction import extrair_de_arquivo


WORKSPACE = "workspace-elevadores"
SOURCE = {
    "source_identity": "pncp:12345678000100-1-000001/2026:contrato:12345678000100-2-000004/2026:4",
    "arquivo_id": 4,
    "source_type": "contrato",
    "source_entity_id": "12345678000100-2-000004/2026",
    "source_document_name": "Contrato de manutencao dos elevadores.pdf",
    "numero_controle_pncp": "12345678000100-1-000001/2026",
}
ELEVATOR_LINES = [
    "CONTRATO - MANUTENCAO DOS DOIS ELEVADORES",
    "Objeto: servico conjunto de manutencao preventiva e corretiva de 2 elevadores.",
    "Valor mensal pelo conjunto: R$ 3.200,00.",
    "Valor anual pelo conjunto: R$ 38.400,00.",
    "Prazo de 30 meses; valor global: R$ 96.000,00.",
]


def make_pdf(path: Path, pages: list[list[str]]) -> Path:
    document = canvas.Canvas(str(path))
    for lines in pages:
        text = document.beginText(40, 790)
        for line in lines:
            text.textLine(line)
        document.drawText(text)
        document.showPage()
    document.save()
    return path


def publish_pdf(store, path, **kwargs):
    extraction = kwargs.pop("extraction") if "extraction" in kwargs else extrair_de_arquivo(str(path))
    return store.publish(
        workspace_id=kwargs.pop("workspace_id", WORKSPACE),
        candidate_id=kwargs.pop("candidate_id", 5347),
        source=kwargs.pop("source", SOURCE),
        extraction=extraction,
        pdf_path=str(path),
        **kwargs,
    )


def test_source_5347_survives_restart_with_literal_joint_basis_and_matching_proof(tmp_path):
    path = make_pdf(tmp_path / "elevadores.pdf", [ELEVATOR_LINES])
    original_bytes = path.read_bytes()
    extraction = extrair_de_arquivo(str(path))
    published = publish_pdf(DocumentSourceStore(tmp_path), path, extraction=extraction)

    restarted = DocumentSourceStore(str(tmp_path))
    read = restarted.read(published["source_ref"], workspace_id=WORKSPACE)
    resolved = restarted.resolve(
        published["source_ref"],
        workspace_id=WORKSPACE,
        passage_ids=[part["passage_id"] for part in read["trechos_selecionados"]],
    )

    assert read["status"] == "sucesso"
    assert read["source_hash"] == published["source_hash"] == resolved["source_hash"]
    assert read["texto"] == extraction["texto"] == resolved["texto"]
    assert resolved["evidence_quote"] == extraction["texto"]
    assert resolved["evidence_page"] == read["trechos_selecionados"][0]["pagina"] == 1
    assert resolved["candidate_id"] == 5347
    assert all(resolved[key] == value for key, value in SOURCE.items())
    assert "source" not in resolved
    assert Path(resolved["pdf_path"]).read_bytes() == original_bytes
    assert Path(resolved["pdf_path"]) != path
    assert "2 elevadores" in resolved["evidence_quote"]
    assert "R$ 3.200,00" in resolved["evidence_quote"]
    assert "R$ 38.400,00" in resolved["evidence_quote"]
    assert "R$ 96.000,00" in resolved["evidence_quote"]
    assert not {"unit", "quantity", "unit_price"}.intersection(resolved)
    assert publish_pdf(restarted, path, extraction=extraction)["source_ref"] == read["source_ref"]


@pytest.mark.parametrize("changes", [
    {"workspace_id": ""}, {"workspace_id": None},
    {"candidate_id": True}, {"candidate_id": "5347"}, {"candidate_id": 0},
    {"source": {**SOURCE, "source_identity": ""}},
    {"source": {**SOURCE, "source_type": "outro"}},
    {"source": {**SOURCE, "arquivo_id": None}},
    {"extraction": {"texto": "", "paginas_processadas": 0}},
    {"extraction": {"texto": "outro texto", "paginas": [{"pagina": 1, "texto": "divergente"}]}},
    {"extraction": {"texto": "Texto legivel", "paginas_total": "uma"}},
    {"extraction": {"texto": "Texto legivel", "paginas_processadas": True}},
    {"extraction": {"texto": "Texto legivel", "paginas": False}},
    {"extraction": {"texto": "Texto legivel", "arquivos_extraidos": [None]}},
])
def test_publish_rejects_unscoped_or_unreadable_source(tmp_path, changes):
    path = make_pdf(tmp_path / "contrato.pdf", [ELEVATOR_LINES])
    if "extraction" in changes:
        changes = {**changes, "extraction": {
            **changes["extraction"], "source_hash": extrair_de_arquivo(str(path))["source_hash"],
        }}
    with pytest.raises(DocumentSourceError) as error:
        publish_pdf(DocumentSourceStore(tmp_path), path, **changes)
    assert error.value.code in {"invalid_source_ref", "source_unavailable"}
    assert str(tmp_path) not in str(error.value)


@pytest.mark.parametrize("passage_ids", [None, [], "not-a-list", [None], ["../../secret"]])
def test_resolve_requires_actual_passage_references(tmp_path, passage_ids):
    path = make_pdf(tmp_path / "contrato.pdf", [ELEVATOR_LINES])
    store = DocumentSourceStore(tmp_path)
    source_ref = publish_pdf(store, path)["source_ref"]
    with pytest.raises(DocumentSourceError) as error:
        store.resolve(source_ref, workspace_id=WORKSPACE, passage_ids=passage_ids)
    assert error.value.code == "invalid_passage_ref"


def test_resolve_rejects_fabricated_valid_offsets_but_keeps_emitted_passage_after_restart(tmp_path):
    path = make_pdf(tmp_path / "contrato.pdf", [ELEVATOR_LINES])
    store = DocumentSourceStore(tmp_path)
    source_ref = publish_pdf(store, path)["source_ref"]
    emitted = store.read(source_ref, workspace_id=WORKSPACE)["trechos_selecionados"][0]

    # Valid source/offsets are insufficient: admission accepts only a passage
    # that the read boundary actually issued and persisted.
    fabricated = f"{source_ref}:p:0:{emitted['char_offset']}:{emitted['char_end']}"
    with pytest.raises(DocumentSourceError) as error:
        store.resolve(source_ref, workspace_id=WORKSPACE, passage_ids=[fabricated])
    assert error.value.code == "invalid_passage_ref"

    restarted = DocumentSourceStore(tmp_path)
    resolved = restarted.resolve(
        source_ref, workspace_id=WORKSPACE, passage_ids=[emitted["passage_id"]],
    )
    assert resolved["evidence_quote"] == emitted["texto"]


def test_source_and_passages_are_bound_to_workspace_candidate_and_version(tmp_path):
    store = DocumentSourceStore(tmp_path)
    path = make_pdf(tmp_path / "contrato.pdf", [ELEVATOR_LINES])
    old_ref = publish_pdf(store, path)["source_ref"]
    old_passage = store.read(old_ref, workspace_id=WORKSPACE)["trechos_selecionados"][0]["passage_id"]
    other_path = make_pdf(tmp_path / "outro.pdf", [["Outro objeto: R$ 280,00 e R$ 385,00, em outra contratacao, outra base comercial."]])
    other_ref = publish_pdf(store, other_path, candidate_id=5348, source={**SOURCE, "source_identity": "pncp:outro"})["source_ref"]
    with pytest.raises(DocumentSourceError, match="outra fonte") as error:
        store.resolve(other_ref, workspace_id=WORKSPACE, passage_ids=[old_passage])
    assert error.value.code == "invalid_passage_ref"
    with pytest.raises(DocumentSourceError) as error:
        store.read(old_ref, workspace_id="outro-workspace")
    assert error.value.code == "invalid_source_ref"
    with pytest.raises(DocumentSourceError) as error:
        store.resolve(old_ref, workspace_id="outro-workspace", passage_ids=[old_passage])
    assert error.value.code == "invalid_source_ref"
    assert "280,00" not in store.resolve(old_ref, workspace_id=WORKSPACE, passage_ids=[old_passage])["evidence_quote"]


def test_replaced_download_does_not_replace_previous_text_or_evidence(tmp_path):
    store = DocumentSourceStore(tmp_path)
    path = make_pdf(tmp_path / "contrato.pdf", [ELEVATOR_LINES])
    old_bytes = path.read_bytes()
    old_ref = publish_pdf(store, path)["source_ref"]
    old_read = store.read(old_ref, workspace_id=WORKSPACE)
    make_pdf(path, [["Retificacao: objeto, preco e demais condicoes alterados nesta nova versao."]])
    new_ref = publish_pdf(store, path)["source_ref"]
    assert new_ref != old_ref
    old = DocumentSourceStore(tmp_path).resolve(
        old_ref, workspace_id=WORKSPACE,
        passage_ids=[old_read["trechos_selecionados"][0]["passage_id"]],
    )
    assert old["texto"] == old_read["texto"]
    assert Path(old["pdf_path"]).read_bytes() == old_bytes
    assert old["source_hash"] != store.read(new_ref, workspace_id=WORKSPACE)["source_hash"]


def test_publish_rejects_extraction_of_another_binary_version(tmp_path):
    path = make_pdf(tmp_path / "contrato.pdf", [ELEVATOR_LINES])
    extraction = {**extrair_de_arquivo(str(path)), "source_hash": "0" * 64}
    with pytest.raises(DocumentSourceError) as error:
        publish_pdf(DocumentSourceStore(tmp_path), path, extraction=extraction)
    assert error.value.code == "source_changed"


def test_publish_requires_the_extractor_binary_version_stamp(tmp_path):
    path = make_pdf(tmp_path / "contrato.pdf", [ELEVATOR_LINES])
    extraction = extrair_de_arquivo(str(path))
    extraction.pop("source_hash")
    with pytest.raises(DocumentSourceError) as error:
        publish_pdf(DocumentSourceStore(tmp_path), path, extraction=extraction)
    assert error.value.code == "source_unavailable"


def test_real_extraction_cannot_be_published_with_a_download_replaced_after_extraction(tmp_path):
    path = make_pdf(tmp_path / "contrato.pdf", [ELEVATOR_LINES])
    extraction = extrair_de_arquivo(str(path))
    make_pdf(path, [["Documento retificado depois da extracao; outro preco e outro contexto comercial."]])
    with pytest.raises(DocumentSourceError) as error:
        publish_pdf(DocumentSourceStore(tmp_path), path, extraction=extraction)
    assert error.value.code == "source_changed"


def test_zip_preserves_member_and_coverage_limit_without_inventing_global_pages(tmp_path):
    path = make_pdf(tmp_path / "contrato.pdf", [ELEVATOR_LINES])
    other = make_pdf(tmp_path / "anexo.pdf", [["Anexo: periodo de 30 meses de manutencao preventiva e corretiva para os dois elevadores."]])
    archive = tmp_path / "documentos.zip"
    with zipfile.ZipFile(archive, "w") as bundle:
        bundle.write(path, "contratos/contrato.pdf")
        bundle.write(other, "anexos/anexo.pdf")
    store = DocumentSourceStore(tmp_path)
    extraction = extrair_de_arquivo(str(archive))
    source_ref = publish_pdf(store, archive, extraction=extraction, source={**SOURCE, "source_document_name": "documentos.zip"})["source_ref"]
    read = store.read(source_ref, workspace_id=WORKSPACE)
    assert {part["arquivo_membro"] for part in read["trechos_selecionados"]} == {"contrato.pdf", "anexo.pdf"}
    assert all(part["pagina"] is None for part in read["trechos_selecionados"])
    assert read["cobertura"]["completa"] is False
    assert "arquivo_compactado" in read["cobertura"]["limitacoes"]
    assert "identidade_membro_limitada" in read["cobertura"]["limitacoes"]
    passage = next(part for part in read["trechos_selecionados"] if part["arquivo_membro"] == "contrato.pdf")
    resolved = store.resolve(source_ref, workspace_id=WORKSPACE, passage_ids=[passage["passage_id"]])
    assert resolved["texto"] == extraction["texto"]
    assert resolved["evidence_page"] is None
    assert resolved["trechos_selecionados"][0]["arquivo_membro"] == "contrato.pdf"
    assert Path(resolved["pdf_path"]).read_bytes() == archive.read_bytes()
    with pytest.raises(DocumentSourceError) as error:
        store.read(source_ref, workspace_id=WORKSPACE, paginas=[1])
    assert error.value.code == "source_unavailable"


def test_legacy_ocr_without_page_map_never_gains_an_invented_page(tmp_path):
    path = make_pdf(tmp_path / "contrato.pdf", [ELEVATOR_LINES])
    extraction = extrair_de_arquivo(str(path))
    extraction.pop("paginas")
    extraction["metodo"] = "tesseract"
    store = DocumentSourceStore(tmp_path)
    source_ref = publish_pdf(store, path, extraction=extraction)["source_ref"]
    read = store.read(source_ref, workspace_id=WORKSPACE)
    assert read["cobertura"]["metadados_pagina_completos"] is False
    assert read["cobertura"]["completa"] is False
    assert read["trechos_selecionados"][0]["pagina"] is None
    resolved = store.resolve(source_ref, workspace_id=WORKSPACE, passage_ids=[read["trechos_selecionados"][0]["passage_id"]])
    assert resolved["evidence_page"] is None


@pytest.mark.parametrize("source_ref", [None, True, "../../segredo", "C:/secret/document.pdf", "ds1_" + "0" * 64])
def test_ref_is_never_a_user_supplied_path_and_errors_are_typed(tmp_path, source_ref):
    with pytest.raises(DocumentSourceError) as error:
        DocumentSourceStore(tmp_path).read(source_ref, workspace_id=WORKSPACE)
    assert error.value.code in {"invalid_source_ref", "source_unavailable"}
    assert "secret" not in str(error.value)


def test_publish_accepts_only_paths_in_the_server_downloads_root(tmp_path):
    path = make_pdf(tmp_path / "out-of-store.pdf", [ELEVATOR_LINES])
    with pytest.raises(DocumentSourceError) as error:
        publish_pdf(DocumentSourceStore(tmp_path / "downloads"), path)
    assert error.value.code == "source_unavailable"
    assert str(path) not in str(error.value)


@pytest.mark.parametrize("damage", ["changed", "unavailable"])
def test_proof_integrity_is_rechecked_by_read_and_resolve(tmp_path, damage):
    path = make_pdf(tmp_path / "contrato.pdf", [ELEVATOR_LINES])
    store = DocumentSourceStore(tmp_path)
    source_ref = publish_pdf(store, path)["source_ref"]
    passage_ids = [store.read(source_ref, workspace_id=WORKSPACE)["trechos_selecionados"][0]["passage_id"]]
    resolved = store.resolve(source_ref, workspace_id=WORKSPACE, passage_ids=passage_ids)
    proof = Path(resolved["pdf_path"])
    if damage == "changed":
        proof.write_bytes(b"changed-version-sensitive-test-marker")
    else:
        proof.rename(proof.with_suffix(".temporarily-unavailable"))
    for operation in [
        lambda: store.read(source_ref, workspace_id=WORKSPACE),
        lambda: store.resolve(source_ref, workspace_id=WORKSPACE, passage_ids=passage_ids),
    ]:
        with pytest.raises(DocumentSourceError) as error:
            operation()
        assert error.value.code == ("source_changed" if damage == "changed" else "source_unavailable")
        assert "sensitive-test-marker" not in str(error.value)
        assert str(tmp_path) not in str(error.value)


def test_failed_atomic_publication_leaves_previous_snapshot_usable_and_can_retry(tmp_path, monkeypatch):
    path = make_pdf(tmp_path / "contrato.pdf", [ELEVATOR_LINES])
    store = DocumentSourceStore(tmp_path)
    old_ref = publish_pdf(store, path)["source_ref"]
    old_text = store.read(old_ref, workspace_id=WORKSPACE)["texto"]
    make_pdf(path, [["Nova versao: servico do conjunto com clausula contratual retificada e outros precos."]])
    original_link = os.link
    attempted_refs = []

    def interrupted_link(src, dst, **kwargs):
        if Path(dst).suffix == ".json":
            attempted_refs.append(Path(dst).stem)
            raise OSError("sensitive-filesystem-error-marker")
        return original_link(src, dst, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(os, "link", interrupted_link)
        with pytest.raises(DocumentSourceError) as error:
            publish_pdf(store, path)
        assert error.value.code == "source_unavailable"
        assert "sensitive-filesystem-error-marker" not in str(error.value)
        assert store.read(old_ref, workspace_id=WORKSPACE)["texto"] == old_text
        with pytest.raises(DocumentSourceError) as error:
            store.read(attempted_refs[0], workspace_id=WORKSPACE)
        assert error.value.code == "source_unavailable"
    new_ref = publish_pdf(DocumentSourceStore(tmp_path), path)["source_ref"]
    assert new_ref == attempted_refs[0]
    assert store.read(new_ref, workspace_id=WORKSPACE)["texto"] != old_text


def test_concurrent_publication_of_same_version_has_one_stable_reference(tmp_path):
    path = make_pdf(tmp_path / "contrato.pdf", [ELEVATOR_LINES])
    extraction = extrair_de_arquivo(str(path))
    with ThreadPoolExecutor(max_workers=4) as pool:
        publications = list(pool.map(
            lambda _: publish_pdf(DocumentSourceStore(tmp_path), path, extraction=extraction),
            range(8),
        ))
    assert len({published["source_ref"] for published in publications}) == 1
    read = DocumentSourceStore(tmp_path).read(publications[0]["source_ref"], workspace_id=WORKSPACE)
    assert read["texto"] == extraction["texto"]


def test_interrupted_snapshot_write_never_publishes_partial_text(tmp_path, monkeypatch):
    control = tmp_path / "control"
    target = tmp_path / "target"
    control.mkdir()
    target.mkdir()
    path = make_pdf(control / "contrato.pdf", [ELEVATOR_LINES])
    extraction = extrair_de_arquivo(str(path))
    expected_ref = publish_pdf(DocumentSourceStore(control), path, extraction=extraction)["source_ref"]
    copy = target / "contrato.pdf"
    copy.write_bytes(path.read_bytes())
    store = DocumentSourceStore(target)
    original_temporary_file = tempfile.NamedTemporaryFile

    def interrupted_file(*args, **kwargs):
        staged = original_temporary_file(*args, **kwargs)
        if kwargs.get("prefix") == ".snapshot-":
            original_write = staged.write

            def write_then_fail(content):
                original_write(content[:8])
                raise OSError("simulated-storage-write-interruption")

            staged.write = write_then_fail
        return staged

    with monkeypatch.context() as patch:
        patch.setattr(tempfile, "NamedTemporaryFile", interrupted_file)
        with pytest.raises(DocumentSourceError) as error:
            publish_pdf(store, copy, extraction=extraction)
        assert error.value.code == "source_unavailable"
    with pytest.raises(DocumentSourceError) as error:
        store.read(expected_ref, workspace_id=WORKSPACE)
    assert error.value.code == "source_unavailable"
    assert publish_pdf(store, copy, extraction=extraction)["source_ref"] == expected_ref
    assert store.read(expected_ref, workspace_id=WORKSPACE)["texto"] == extraction["texto"]


def test_document_publication_enforces_the_existing_document_byte_limit(tmp_path):
    path = make_pdf(tmp_path / "contrato.pdf", [ELEVATOR_LINES])
    extraction = extrair_de_arquivo(str(path))
    oversized = tmp_path / "oversized.pdf"
    with oversized.open("wb") as stream:
        stream.write(b"%PDF-1.7\n")
        stream.truncate(25 * 1024 * 1024 + 1)
    with pytest.raises(DocumentSourceError, match="limite") as error:
        publish_pdf(DocumentSourceStore(tmp_path), oversized, extraction=extraction)
    assert error.value.code == "source_unavailable"
