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
        res = pncp_client.listar_arquivos(
            "80881915000192-1-000044/2026-000005",
            source_type="ata",
        )
        assert len(res) == 1
        assert res[0]["titulo"] == "Ata RP nº 05"
        called_url = mock_req.call_args[0][2]
        assert called_url == (
            f"{PNCP_BASE_URL}/orgaos/80881915000192/compras/2026/44/atas/5/arquivos"
        )


def test_listar_arquivos_ata_requires_full_ata_identity(pncp_client):
    with patch.object(pncp_client, '_request_with_retry') as mock_req:
        assert pncp_client.listar_arquivos(
            "80881915000192-1-000044/2026",
            source_type="ata",
        ) == []
        mock_req.assert_not_called()

    with pytest.raises(ValueError, match="ata"):
        pncp_client.listar_arquivos_strict(
            "80881915000192-1-000044/2026",
            source_type="ata",
        )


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
            res = pncp_client.listar_arquivos(
                "80881915000192-1-000044/2026-000005",
                source_type="ata",
            )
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
        res = pncp_client.baixar_arquivo(
            "80881915000192-1-000044/2026-000005",
            1,
            source_type="ata",
        )
        assert res == b"PDF_BYTES_ATA"
        called_url = mock_req.call_args[0][2]
        assert "compras/2026/44/atas/5/arquivos/1" in called_url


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


def test_buscar_contratos_por_ata_success(pncp_client):
    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.json.return_value = [
        {
            "numeroControlePNCP": "80881915000192-2-000347/2026",
            "numeroContratoEmpenho": "347/2026",
        }
    ]

    with patch.object(pncp_client, '_request_with_retry', return_value=mock_response) as mock_req:
        res = pncp_client.buscar_contratos_por_ata(
            "80881915000192-1-000044/2026-000005"
        )

    assert res[0]["numeroContratoEmpenho"] == "347/2026"
    assert mock_req.call_args[0][2] == (
        f"{PNCP_BASE_URL}/orgaos/80881915000192/compras/2026/44/atas/5/contratos"
    )


def test_buscar_contratos_por_ata_strict_rejects_purchase_identity(pncp_client):
    with pytest.raises(ValueError, match="ata"):
        pncp_client.buscar_contratos_por_ata_strict(
            "80881915000192-1-000044/2026"
        )


def test_buscar_partes_por_ata_supports_paginated_data_envelope(pncp_client):
    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.json.return_value = {
        "data": [
            {
                "tipoParteEnvolvida": {"id": 1, "nome": "Gerenciadora"},
                "orgao": {"cnpj": "80881915000192", "nome": "Órgão"},
            }
        ],
        "totalRegistros": 1,
    }

    with patch.object(pncp_client, '_request_with_retry', return_value=mock_response) as mock_req:
        res = pncp_client.buscar_partes_por_ata_strict(
            "80881915000192-1-000044/2026-000005"
        )

    assert res[0]["tipoParteEnvolvida"]["nome"] == "Gerenciadora"
    assert mock_req.call_args[0][2] == (
        f"{PNCP_BASE_URL}/orgaos/80881915000192/compras/2026/44/atas/5/partesenvolvidas"
    )


# ──────────────────────────────────────────────────────────────────────────────
# 4. buscar_contratos_por_compra
# ──────────────────────────────────────────────────────────────────────────────

def test_buscar_contratos_por_compra_uses_official_paginated_endpoint(pncp_client):
    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.json.return_value = {
        "data": [
            {
                "numeroControlePNCP": "80881915000192-2-000001/2026",
                "numeroControlePncpCompra": "80881915000192-1-000044/2026",
                "numeroControlePncpAta": "80881915000192-1-000044/2026-000005",
            }
        ],
        "totalPaginas": 1,
        "paginasRestantes": 0,
    }

    with patch.object(pncp_client, '_request_with_retry', return_value=mock_response) as mock_req:
        res = pncp_client.buscar_contratos_por_compra("80881915000192", 2026, 44)
        assert len(res) == 1
        assert res[0]["numeroControlePncpAta"].endswith("-000005")
        called_url = mock_req.call_args[0][2]
        assert called_url == (
            f"{PNCP_BASE_URL}/orgaos/80881915000192/contratos/contratacao/2026/44"
        )
        called_params = mock_req.call_args[1]["params"]
        assert called_params == {"pagina": 1, "tamanhoPagina": 50}


def test_buscar_contratos_por_compra_paginates_all_pages(pncp_client):
    first = MagicMock()
    first.status_code = 200
    first.json.return_value = {
        "data": [{"numeroControlePNCP": "contrato-1"}],
        "totalPaginas": 2,
        "paginasRestantes": 1,
    }
    second = MagicMock()
    second.status_code = 200
    second.json.return_value = {
        "data": [{"numeroControlePNCP": "contrato-2"}],
        "totalPaginas": 2,
        "paginasRestantes": 0,
    }

    with patch.object(pncp_client, '_request_with_retry', side_effect=[first, second]) as mock_req:
        res = pncp_client.buscar_contratos_por_compra_strict(
            "80881915000192", 2026, 44
        )

    assert [row["numeroControlePNCP"] for row in res] == ["contrato-1", "contrato-2"]
    assert [call.kwargs["params"]["pagina"] for call in mock_req.call_args_list] == [1, 2]


def test_buscar_contratos_por_compra_404_returns_empty(pncp_client):
    """Garante que a coleção inexistente retorna lista vazia."""
    response = MagicMock()
    response.status_code = 404

    with patch.object(pncp_client, '_request_with_retry', return_value=response):
        res = pncp_client.buscar_contratos_por_compra("80881915000192", 2026, 44)
        assert res == []
