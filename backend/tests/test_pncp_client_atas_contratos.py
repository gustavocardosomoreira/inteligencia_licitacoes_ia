import pytest
from unittest.mock import MagicMock, patch
import requests
from app.integrations.pncp import PNCPClient, SEARCH_BASE_URL, PNCP_BASE_URL

@pytest.fixture
def pncp_client():
    """Instancia o cliente PNCPClient para testes."""
    return PNCPClient()


# ──────────────────────────────────────────────────────────────────────────────
# 1. listar_arquivos
# ──────────────────────────────────────────────────────────────────────────────

def test_listar_arquivos_contratacao_default(pncp_client):
    """Garante que listar_arquivos com source_type='contratacao' aciona a URL correta de compras."""
    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.json.return_value = [
        {"sequencialDocumento": 1, "titulo": "Edital Contratação", "url": "https://pncp.gov.br/doc/1"}
    ]

    with patch.object(pncp_client, '_request_with_retry', return_value=mock_response) as mock_req:
        res = pncp_client.listar_arquivos("80881915000192-1-000044/2026", source_type="contratacao")
        assert len(res) == 1
        assert res[0]["titulo"] == "Edital Contratação"
        called_url = mock_req.call_args[0][2]
        assert called_url == f"{PNCP_BASE_URL}/orgaos/80881915000192/compras/2026/44/arquivos"


def test_listar_arquivos_ata(pncp_client):
    """Garante que listar_arquivos com source_type='ata' aciona a URL de arquivos da ata."""
    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.json.return_value = [
        {"sequencialDocumento": 2, "titulo": "Ata RP nº 05", "url": "https://pncp.gov.br/doc/ata2"}
    ]

    with patch.object(pncp_client, '_request_with_retry', return_value=mock_response) as mock_req:
        res = pncp_client.listar_arquivos("80881915000192-1-000044/2026", source_type="ata", id_secundario=5)
        assert len(res) == 1
        assert res[0]["titulo"] == "Ata RP nº 05"
        called_url = mock_req.call_args[0][2]
        assert "compras/2026/atas/5/arquivos" in called_url


def test_listar_arquivos_contrato(pncp_client):
    """Garante que listar_arquivos com source_type='contrato' aciona a URL de arquivos de contrato."""
    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.json.return_value = [
        {"sequencialDocumento": 3, "titulo": "Termo de Contrato 10/2026", "url": "https://pncp.gov.br/doc/contrato3"}
    ]

    with patch.object(pncp_client, '_request_with_retry', return_value=mock_response) as mock_req:
        res = pncp_client.listar_arquivos("80881915000192-1-000044/2026", source_type="contrato")
        assert len(res) == 1
        assert res[0]["titulo"] == "Termo de Contrato 10/2026"
        called_url = mock_req.call_args[0][2]
        assert "contratos/2026/44/arquivos" in called_url


def test_listar_arquivos_status_204_and_404(pncp_client):
    """Garante que listar_arquivos responde com lista vazia para 204 e 404 sem lançar exceções."""
    for status_code in (204, 404):
        mock_response = MagicMock()
        mock_response.status_code = status_code
        with patch.object(pncp_client, '_request_with_retry', return_value=mock_response):
            res = pncp_client.listar_arquivos("80881915000192-1-000044/2026", source_type="ata")
            assert res == []


# ──────────────────────────────────────────────────────────────────────────────
# 2. baixar_arquivo
# ──────────────────────────────────────────────────────────────────────────────

def test_baixar_arquivo_ata_success(pncp_client):
    """Garante que baixar_arquivo com source_type='ata' redireciona para a URL de download de ata."""
    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.content = b"PDF_BYTES_ATA"

    with patch.object(pncp_client, '_request_with_retry', return_value=mock_response) as mock_req:
        res = pncp_client.baixar_arquivo("80881915000192-1-000044/2026", 1, source_type="ata", id_secundario=5)
        assert res == b"PDF_BYTES_ATA"
        called_url = mock_req.call_args[0][2]
        assert "compras/2026/atas/5/arquivos/1" in called_url


def test_baixar_arquivo_contrato_success(pncp_client):
    """Garante que baixar_arquivo com source_type='contrato' redireciona para a URL de download de contrato."""
    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.content = b"PDF_BYTES_CONTRATO"

    with patch.object(pncp_client, '_request_with_retry', return_value=mock_response) as mock_req:
        res = pncp_client.baixar_arquivo("80881915000192-1-000044/2026", "2", source_type="contrato")
        assert res == b"PDF_BYTES_CONTRATO"
        called_url = mock_req.call_args[0][2]
        assert "contratos/2026/44/arquivos/2" in called_url


def test_baixar_arquivo_404_returns_none(pncp_client):
    """Garante que baixar_arquivo retorna None em erros HTTP 404 / 204."""
    mock_response = MagicMock()
    mock_response.status_code = 404

    with patch.object(pncp_client, '_request_with_retry', return_value=mock_response):
        res = pncp_client.baixar_arquivo("80881915000192-1-000044/2026", 99, source_type="contrato")
        assert res is None


# ──────────────────────────────────────────────────────────────────────────────
# 3. buscar_atas_por_compra
# ──────────────────────────────────────────────────────────────────────────────

def test_buscar_atas_por_compra_success(pncp_client):
    """Garante que buscar_atas_por_compra aciona GET /orgaos/{cnpj}/compras/{ano}/{sequencial}/atas."""
    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.json.return_value = [
        {"id": 10, "numeroAta": "01/2026", "objeto": "Aquisicao de equipamentos"}
    ]

    with patch.object(pncp_client, '_request_with_retry', return_value=mock_response) as mock_req:
        res = pncp_client.buscar_atas_por_compra("80881915000192", 2026, 44)
        assert len(res) == 1
        assert res[0]["numeroAta"] == "01/2026"
        called_url = mock_req.call_args[0][2]
        assert called_url == f"{PNCP_BASE_URL}/orgaos/80881915000192/compras/2026/44/atas"


def test_buscar_atas_por_compra_empty_or_404(pncp_client):
    """Garante que buscar_atas_por_compra retorna list vazia para status 404."""
    mock_response = MagicMock()
    mock_response.status_code = 404

    with patch.object(pncp_client, '_request_with_retry', return_value=mock_response):
        res = pncp_client.buscar_atas_por_compra("80881915000192", 2026, 44)
        assert res == []


# ──────────────────────────────────────────────────────────────────────────────
# 4. buscar_contratos_por_compra
# ──────────────────────────────────────────────────────────────────────────────

def test_buscar_contratos_por_compra_primary_success(pncp_client):
    """Garante que buscar_contratos_por_compra usa endpoint primario /api/search/."""
    mock_search_resp = MagicMock()
    mock_search_resp.status_code = 200
    mock_search_resp.json.return_value = {
        "items": [{"numeroContrato": "20/2026", "tipo": "contrato"}]
    }
    mock_pncp_resp = MagicMock()

    with patch.object(pncp_client, '_request_with_retry', side_effect=[mock_search_resp, mock_pncp_resp]) as mock_req:
        res = pncp_client.buscar_contratos_por_compra("80881915000192", 2026, 44)
        assert len(res) == 1
        assert res[0]["numeroContrato"] == "20/2026"
        # First call is search
        called_url_search = mock_req.call_args_list[0][0][2]
        assert "api/search" in called_url_search
        assert mock_req.call_args_list[0][1].get("params", {}).get("q", "") == "80881915000192-1-000044/2026"
        assert mock_req.call_args_list[0][1].get("params", {}).get("tipos_documento") == "contrato"


def test_buscar_contratos_por_compra_fallback_success(pncp_client):
    """Garante que buscar_contratos_por_compra usa fallback direto quando o primario retorna vazio."""
    mock_search_fail = MagicMock()
    mock_search_fail.status_code = 200
    mock_search_fail.json.return_value = {"items": []}

    mock_pncp_resp = MagicMock()
    mock_pncp_resp.status_code = 200
    mock_pncp_resp.json.return_value = [
        {"id": 100, "numeroContrato": "20/2026", "objetoContrato": "Prestação de serviços"}
    ]

    with patch.object(pncp_client, '_request_with_retry', side_effect=[mock_search_fail, mock_pncp_resp]) as mock_req:
        res = pncp_client.buscar_contratos_por_compra("80881915000192", 2026, 44)
        assert len(res) == 1
        assert res[0]["numeroContrato"] == "20/2026"
        assert mock_req.call_count == 2
        called_url_pncp = mock_req.call_args_list[1][0][2]
        assert "compras/2026/44/contratos" in called_url_pncp


def test_buscar_contratos_por_compra_404_returns_empty(pncp_client):
    """Garante que se primario e fallback falharem ou derem 404, retorna lista vazia."""
    resp_primary = MagicMock()
    resp_primary.status_code = 404

    resp_fallback = MagicMock()
    resp_fallback.status_code = 404

    with patch.object(pncp_client, '_request_with_retry', side_effect=[resp_primary, resp_fallback]):
        res = pncp_client.buscar_contratos_por_compra("80881915000192", 2026, 44)
        assert res == []
