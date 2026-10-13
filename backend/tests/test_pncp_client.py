import pytest
from unittest.mock import MagicMock, patch
import requests
from app.integrations.pncp import PNCPClient, SEARCH_BASE_URL, CONSULTA_BASE_URL, PNCP_BASE_URL, PNCP_STATUS_VALUES

@pytest.fixture
def pncp_client():
    """Instancia o cliente PNCPClient para testes."""
    return PNCPClient()


# ──────────────────────────────────────────────────────────────────────────────
# buscar_contratacoes_por_texto
# ──────────────────────────────────────────────────────────────────────────────

def test_buscar_contratacoes_por_texto_success(pncp_client):
    """Garante que buscar_contratacoes_por_texto usa /api/search/ com status=todos por padrão."""
    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.json.return_value = {"items": [{"id": 1, "numero_controle_pncp": "123"}], "total": 1}
    mock_response.raise_for_status = MagicMock()

    with patch.object(pncp_client, '_request_with_retry', return_value=mock_response) as mock_req:
        res = pncp_client.buscar_contratacoes_por_texto("test", "2026-07-01")

        assert res == {"items": [{"id": 1, "numero_controle_pncp": "123"}], "total": 1}
        mock_req.assert_called_once()
        # Verify the call target is the search endpoint
        called_url = mock_req.call_args[0][2]
        assert called_url == SEARCH_BASE_URL
        # Verify params
        called_params = mock_req.call_args[1]["params"]
        assert called_params["q"] == "test"
        assert called_params["status"] == "todos"
        assert called_params["tipos_documento"] == "edital"


def test_buscar_contratacoes_por_texto_com_status_encerradas(pncp_client):
    """Garante que status='encerradas' é passado corretamente nos parâmetros da URL."""
    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.json.return_value = {"items": [], "total": 0}
    mock_response.raise_for_status = MagicMock()

    with patch.object(pncp_client, '_request_with_retry', return_value=mock_response) as mock_req:
        pncp_client.buscar_contratacoes_por_texto("notebook", "2026-07-01", status="encerradas")

        called_params = mock_req.call_args[1]["params"]
        assert called_params["status"] == "encerradas"


def test_buscar_contratacoes_por_texto_status_invalido_usa_todos(pncp_client):
    """Garante que um status inválido é substituído por 'todos'."""
    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.json.return_value = {"items": [], "total": 0}
    mock_response.raise_for_status = MagicMock()

    with patch.object(pncp_client, '_request_with_retry', return_value=mock_response) as mock_req:
        pncp_client.buscar_contratacoes_por_texto("test", "2026-07-01", status="invalido_xyz")

        called_params = mock_req.call_args[1]["params"]
        assert called_params["status"] == "todos"


# ──────────────────────────────────────────────────────────────────────────────
# search_atas_rp
# ──────────────────────────────────────────────────────────────────────────────

def test_search_atas_rp_success(pncp_client):
    """Garante que search_atas_rp aciona /api/search/ com tipos_documento=ata."""
    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.json.return_value = {
        "items": [
            {
                "numero_controle_pncp": "111-1-1/2026-000001",
                "title": "Ata nº 01/2026",
                "description": "Aquisicao de software",
                "cancelado": False,
                "data_fim_vigencia": "2099-12-31"
            }
        ],
        "total": 1
    }

    with patch.object(pncp_client, '_request_with_retry', return_value=mock_response) as mock_req:
        res = pncp_client.search_atas_rp(palavra_chave="software", permite_adesao=True)
        assert len(res["items"]) == 1
        assert res["total"] == 1
        called_params = mock_req.call_args[1]["params"]
        assert called_params["tipos_documento"] == "ata"
        assert called_params["permite_adesao"] == "true"


def test_search_atas_rp_preserves_raw_page_count_before_local_current_filter(pncp_client):
    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.json.return_value = {
        "items": [
            {
                "numero_controle_pncp": "111-1-1/2026-000001",
                "cancelado": True,
                "data_fim_vigencia": "2099-12-31",
            },
            {
                "numero_controle_pncp": "111-1-1/2026-000002",
                "cancelado": False,
                "data_fim_vigencia": "2000-01-01",
            },
        ],
        "total": 2,
    }

    with patch.object(pncp_client, "_request_with_retry", return_value=mock_response):
        result = pncp_client.search_atas_rp(
            palavra_chave="software",
            somente_vigentes=True,
        )

    assert result["items"] == []
    assert result["raw_count"] == 2



# ──────────────────────────────────────────────────────────────────────────────
# buscar_metadados_contratacao
# ──────────────────────────────────────────────────────────────────────────────

def test_buscar_metadados_contratacao_success(pncp_client):
    """Garante que buscar_metadados_contratacao retorna o dicionario retornado pela API."""
    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.json.return_value = {"numero_controle_pncp": "80881915000192-1-000044/2026", "orgao_nome": "Órgão A"}

    with patch.object(pncp_client, '_request_with_retry', return_value=mock_response):
        res = pncp_client.buscar_metadados_contratacao("80881915000192-1-000044/2026")
        assert res["numero_controle_pncp"] == "80881915000192-1-000044/2026"


# ──────────────────────────────────────────────────────────────────────────────
# list_licitacao_arquivos
# ──────────────────────────────────────────────────────────────────────────────

def test_list_licitacao_arquivos_success(pncp_client):
    """Garante que list_licitacao_arquivos retorna a lista de arquivos."""
    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.json.return_value = [{"sequencialDocumento": 1, "titulo": "Edital"}]

    with patch.object(pncp_client, '_request_with_retry', return_value=mock_response):
        res = pncp_client.list_licitacao_arquivos("80881915000192-1-000044/2026")
        assert len(res) == 1
        assert res[0]["titulo"] == "Edital"


# ──────────────────────────────────────────────────────────────────────────────
# list_licitacao_itens
# ──────────────────────────────────────────────────────────────────────────────

def test_list_licitacao_itens_success(pncp_client):
    """Garante que list_licitacao_itens aciona /api/pncp/v1/.../itens e retorna os itens estruturados."""
    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.json.return_value = [
        {"numeroItem": 1, "descricao": "Balão Látex", "quantidade": 100, "valorUnitarioEstimado": 5.0, "valorTotal": 500.0}
    ]

    with patch.object(pncp_client, '_request_with_retry', return_value=mock_response) as mock_req:
        res = pncp_client.list_licitacao_itens("13096029000160-1-000026/2026")
        assert len(res) == 1
        assert res[0]["descricao"] == "Balão Látex"
        called_url = mock_req.call_args[0][2]
        assert "13096029000160/compras/2026/26/itens" in called_url


# ──────────────────────────────────────────────────────────────────────────────
# baixar_arquivo
# ──────────────────────────────────────────────────────────────────────────────

def test_baixar_arquivo_success(pncp_client):
    """Garante que baixar_arquivo retorna bytes."""
    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.content = b"PDF_BINARIO_TEST"

    with patch.object(pncp_client, '_request_with_retry', return_value=mock_response):
        res = pncp_client.baixar_arquivo("80881915000192-1-000044/2026", 1)
        assert res == b"PDF_BINARIO_TEST"
