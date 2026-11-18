import os
import zipfile
from unittest.mock import MagicMock

from app.services.workspace_document_download import WorkspaceDocumentDownloadService


def test_selected_download_packages_one_zip_per_selected_candidate():
    core = MagicMock()
    core.get_workspace.return_value = object()
    core.get_candidate.side_effect = [
        MagicMock(id=11, numero_controle_pncp="pncp-11", tem_resultado=False),
        MagicMock(id=22, numero_controle_pncp="pncp-22", tem_resultado=False),
    ]
    service = WorkspaceDocumentDownloadService(
        workspace_core=core,
        procurement_acquisition=MagicMock(),
        procurement_files=MagicMock(),
        procurement_documents=MagicMock(),
    )
    service._candidate_files = MagicMock(side_effect=[[{"id": 1}], [{"id": 2}]])
    service._add_files = MagicMock(return_value=1)

    result = service.download_selected_files_zip(
        MagicMock(),
        "workspace-12345678",
        [11, 22, 11],
    )

    assert result is not None
    path, filename = result
    assert filename == "workspace_workspac_contratacoes_selecionadas.zip"
    assert core.get_candidate.call_count == 2
    assert service._add_files.call_count == 2
    try:
        with zipfile.ZipFile(path) as archive:
            assert archive.namelist() == [
                "11_contratacao_pncp-11_arquivos.zip",
                "22_contratacao_pncp-22_arquivos.zip",
            ]
            for member in archive.namelist():
                assert archive.getinfo(member).file_size > 0
    finally:
        os.unlink(path)


def test_selected_download_returns_none_when_no_selected_candidate_has_files():
    core = MagicMock()
    core.get_workspace.return_value = object()
    service = WorkspaceDocumentDownloadService(
        workspace_core=core,
        procurement_acquisition=MagicMock(),
        procurement_files=MagicMock(),
        procurement_documents=MagicMock(),
    )
    core.get_candidate.return_value = None

    assert service.download_selected_files_zip(MagicMock(), "workspace-1", [11]) is None
