import io
import json
import os
import time
import zipfile
from unittest.mock import MagicMock

import pytest

from app.procurement import DocumentSizeLimitExceeded
from app.services.workspace_document_download import (
    SelectedZipLimitExceeded,
    WorkspaceDocumentDownloadService,
)


class _BoundedDocuments:
    def __init__(self, tmp_path, payloads):
        self.tmp_path = tmp_path
        self.payloads = list(payloads)
        self.max_bytes = []

    def materialize_bounded(self, _db, _ref, *, max_bytes):
        self.max_bytes.append(max_bytes)
        payload = self.payloads.pop(0)
        if len(payload) > max_bytes:
            raise DocumentSizeLimitExceeded("too large")
        path = self.tmp_path / f"document-{len(self.max_bytes)}.pdf"
        path.write_bytes(payload)
        return str(path)


def _service(tmp_path, *, payloads, candidates, max_document=1024, max_package=8192):
    core = MagicMock()
    core.get_workspace.return_value = object()
    core.get_candidate.side_effect = candidates
    files = MagicMock()
    files.document_ref.side_effect = lambda _pncp, item: (item["id"], item.get("titulo"))
    documents = _BoundedDocuments(tmp_path, payloads)
    service = WorkspaceDocumentDownloadService(
        workspace_core=core,
        procurement_acquisition=MagicMock(),
        procurement_files=files,
        procurement_documents=documents,
        selected_max_document_bytes=max_document,
        selected_max_package_bytes=max_package,
        prepared_dir=tmp_path / "prepared",
    )
    return service, core, documents


def _db():
    db = MagicMock()
    db.in_transaction.return_value = False
    return db


def test_selected_download_prepares_one_inner_zip_per_unique_candidate(tmp_path):
    candidates = [
        MagicMock(id=11, numero_controle_pncp="pncp-11"),
        MagicMock(id=22, numero_controle_pncp="pncp-22"),
    ]
    service, core, documents = _service(
        tmp_path,
        payloads=[b"first", b"second"],
        candidates=candidates,
    )
    service._candidate_files = MagicMock(side_effect=[
        [{"id": 1, "titulo": "edital.pdf"}],
        [{"id": 2, "titulo": "termo.pdf"}],
    ])

    result = service.prepare_selected_files_zip(_db(), "workspace-12345678", [11, 22, 11])

    assert result is not None
    token, filename = result
    assert filename == "workspace_workspac_contratacoes_selecionadas.zip"
    assert core.get_candidate.call_count == 2
    assert documents.max_bytes == [1024, 1024]
    path = service.resolve_prepared_selected_zip("workspace-12345678", token)
    assert path is not None
    with zipfile.ZipFile(path) as outer:
        assert outer.namelist() == [
            "11_contratacao_pncp-11_arquivos.zip",
            "22_contratacao_pncp-22_arquivos.zip",
        ]
        with zipfile.ZipFile(io.BytesIO(outer.read(outer.namelist()[0]))) as inner:
            assert inner.namelist() == ["1_edital.pdf"]


def test_selected_download_omits_oversized_document_and_keeps_other_files(tmp_path):
    service, _core, documents = _service(
        tmp_path,
        payloads=[b"0123456789", b"ok"],
        candidates=[MagicMock(id=11, numero_controle_pncp="pncp-11")],
        max_document=4,
    )
    service._candidate_files = MagicMock(return_value=[
        {"id": 1, "titulo": "grande.pdf"},
        {"id": 2, "titulo": "pequeno.pdf"},
    ])

    token, _filename = service.prepare_selected_files_zip(_db(), "workspace-1", [11])
    path = service.resolve_prepared_selected_zip("workspace-1", token)
    with zipfile.ZipFile(path) as outer:
        with zipfile.ZipFile(io.BytesIO(outer.read(outer.namelist()[0]))) as inner:
            assert "2_pequeno.pdf" in inner.namelist()
            omitted = json.loads(inner.read("omitted_files.json"))["omitted_files"]
            assert omitted == [{
                "id": 1,
                "name": "grande.pdf",
                "source_type": None,
                "source_entity_id": None,
                "pncp_document_id": None,
                "reason": "Documento excede o limite de tamanho permitido para o pacote selecionado",
            }]
    assert documents.max_bytes == [4, 4]


def test_selected_download_rejects_package_above_hard_output_budget_and_cleans_temp_files(tmp_path):
    service, _core, _documents = _service(
        tmp_path,
        payloads=[b"x" * 64],
        candidates=[MagicMock(id=11, numero_controle_pncp="pncp-11")],
        max_document=64,
        max_package=128,
    )
    service._candidate_files = MagicMock(return_value=[{"id": 1, "titulo": "arquivo.pdf"}])

    with pytest.raises(SelectedZipLimitExceeded):
        service.prepare_selected_files_zip(_db(), "workspace-1", [11])

    assert list((tmp_path / "prepared").glob("*.zip")) == []


def test_prepared_selected_zip_is_workspace_scoped_and_expires(tmp_path):
    service, _core, _documents = _service(
        tmp_path,
        payloads=[b"ok"],
        candidates=[MagicMock(id=11, numero_controle_pncp="pncp-11")],
    )
    service._candidate_files = MagicMock(return_value=[{"id": 1, "titulo": "arquivo.pdf"}])
    service._prepared_ttl_seconds = 1

    token, _filename = service.prepare_selected_files_zip(_db(), "workspace-1", [11])
    path = service.resolve_prepared_selected_zip("workspace-1", token)
    assert path is not None
    assert service.resolve_prepared_selected_zip("workspace-2", token) is None

    old = time.time() - 5
    os.utime(path, (old, old))
    assert service.resolve_prepared_selected_zip("workspace-1", token) is None
    assert not os.path.exists(path)
