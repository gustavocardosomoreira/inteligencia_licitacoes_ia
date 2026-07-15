import pytest
from unittest.mock import MagicMock, patch
import requests
from app.integrations.pncp import PNCPClient, SEARCH_BASE_URL, PNCP_STATUS_VALUES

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
    mock_response.json.return_value = {"items": [{"id": 1, "numero_controle_pncp": "123"}], "total": 1}
    mock_response.raise_for_status = MagicMock()

    with patch.object(pncp_client.session, 'get', return_value=mock_response) as mock_get:
        res = pncp_client.buscar_contratacoes_por_texto("test", "2026-07-01")

        assert res == {"items": [{"id": 1, "numero_controle_pncp": "123"}], "total": 1}
        mock_get.assert_called_once()
        # Verify the call target is the search endpoint
        called_url = mock_get.call_args[0][0]
        assert called_url == SEARCH_BASE_URL
        # Verify params
        called_params = mock_get.call_args[1]["params"]
        assert called_params["q"] == "test"
        assert called_params["status"] == "todos"
        assert called_params["tipos_documento"] == "edital"


def test_buscar_contratacoes_por_texto_com_status_encerradas(pncp_client):
    """Garante que status='encerradas' é passado corretamente nos parâmetros da URL."""
    mock_response = MagicMock()
    mock_response.json.return_value = {"items": [], "total": 0}
    mock_response.raise_for_status = MagicMock()

    with patch.object(pncp_client.session, 'get', return_value=mock_response) as mock_get:
        pncp_client.buscar_contratacoes_por_texto("notebook", "2026-07-01", status="encerradas")

        called_params = mock_get.call_args[1]["params"]
        assert called_params["status"] == "encerradas"


def test_buscar_contratacoes_por_texto_com_status_recebendo_proposta(pncp_client):
    """Garante que status='recebendo_proposta' é passado corretamente nos parâmetros."""
    mock_response = MagicMock()
    mock_response.json.return_value = {"items": [], "total": 0}
    mock_response.raise_for_status = MagicMock()

    with patch.object(pncp_client.session, 'get', return_value=mock_response) as mock_get:
        pncp_client.buscar_contratacoes_por_texto("ar condicionado", "2026-07-01", status="recebendo_proposta")

        called_params = mock_get.call_args[1]["params"]
        assert called_params["status"] == "recebendo_proposta"


def test_buscar_contratacoes_por_texto_status_invalido_usa_todos(pncp_client):
    """Garante que um status inválido é substituído por 'todos'."""
    mock_response = MagicMock()
    mock_response.json.return_value = {"items": [], "total": 0}
    mock_response.raise_for_status = MagicMock()

    with patch.object(pncp_client.session, 'get', return_value=mock_response) as mock_get:
        pncp_client.buscar_contratacoes_por_texto("test", "2026-07-01", status="invalido_xyz")

        called_params = mock_get.call_args[1]["params"]
        assert called_params["status"] == "todos"


def test_buscar_contratacoes_por_texto_error(pncp_client):
    """Garante que erros HTTP retornam dicionário de erro padronizado."""
    with patch.object(pncp_client.session, 'get', side_effect=requests.RequestException("Erro de Rede")):
        res = pncp_client.buscar_contratacoes_por_texto("test", "2026-07-01")

        assert "error" in res
        assert res["items"] == []
        assert res["total"] == 0


# ──────────────────────────────────────────────────────────────────────────────
# buscar_contagem_por_texto
# ──────────────────────────────────────────────────────────────────────────────

def test_buscar_contagem_por_texto_todos(pncp_client):
    """Garante que buscar_contagem_por_texto usa /api/search/ e retorna o campo 'total'."""
    mock_response = MagicMock()
    mock_response.json.return_value = {"items": [], "total": 42}
    mock_response.raise_for_status = MagicMock()

    with patch.object(pncp_client.session, 'get', return_value=mock_response) as mock_get:
        count = pncp_client.buscar_contagem_por_texto("notebook", "2026-07-01")

        assert count == 42
        called_url = mock_get.call_args[0][0]
        assert called_url == SEARCH_BASE_URL
        called_params = mock_get.call_args[1]["params"]
        assert called_params["tam_pagina"] == 1   # efficient — only 1 result needed
        assert called_params["status"] == "todos"


def test_buscar_contagem_por_texto_com_status_recebendo_proposta(pncp_client):
    """Garante que status='recebendo_proposta' aparece no params de buscar_contagem_por_texto."""
    mock_response = MagicMock()
    mock_response.json.return_value = {"items": [], "total": 99}
    mock_response.raise_for_status = MagicMock()

    with patch.object(pncp_client.session, 'get', return_value=mock_response) as mock_get:
        count = pncp_client.buscar_contagem_por_texto("servidor", "2026-07-01", status="recebendo_proposta")

        assert count == 99
        called_params = mock_get.call_args[1]["params"]
        assert called_params["status"] == "recebendo_proposta"


def test_buscar_contagem_por_texto_com_status_propostas_encerradas(pncp_client):
    """Garante que status='propostas_encerradas' é aceito corretamente."""
    mock_response = MagicMock()
    mock_response.json.return_value = {"items": [], "total": 7}
    mock_response.raise_for_status = MagicMock()

    with patch.object(pncp_client.session, 'get', return_value=mock_response) as mock_get:
        count = pncp_client.buscar_contagem_por_texto("cimento", "2026-07-01", status="propostas_encerradas")

        assert count == 7
        called_params = mock_get.call_args[1]["params"]
        assert called_params["status"] == "propostas_encerradas"


def test_buscar_contagem_por_texto_error(pncp_client):
    """Garante que erros HTTP em buscar_contagem retornam 0."""
    with patch.object(pncp_client.session, 'get', side_effect=requests.RequestException("Timeout")):
        count = pncp_client.buscar_contagem_por_texto("test", "2026-07-01")
        assert count == 0


# ──────────────────────────────────────────────────────────────────────────────
# buscar_metadados_contratacao  (unchanged behavior — regression tests)
# ──────────────────────────────────────────────────────────────────────────────

def test_buscar_metadados_contratacao_success(pncp_client):
    """Garante que buscar_metadados_contratacao monta a URL correta e retorna o payload."""
    mock_response = MagicMock()
    mock_response.json.return_value = {"numero_controle_pncp": "11111-2026-0001", "orgao_nome": "Órgão A"}
    mock_response.raise_for_status = MagicMock()

    with patch.object(pncp_client.session, 'get', return_value=mock_response) as mock_get:
        res = pncp_client.buscar_metadados_contratacao("11111-2026-0001")

        assert res == {"numero_controle_pncp": "11111-2026-0001", "orgao_nome": "Órgão A"}
        mock_get.assert_called_once_with(
            "https://pncp.gov.br/api/pncp/v1/contratacoes/11111-2026-0001",
            timeout=30
        )


def test_buscar_metadados_contratacao_error(pncp_client):
    """Garante que buscar_metadados_contratacao retorna None quando ocorre falha HTTP."""
    with patch.object(pncp_client.session, 'get', side_effect=requests.RequestException("404")):
        res = pncp_client.buscar_metadados_contratacao("11111-2026-0001")
        assert res is None


# ──────────────────────────────────────────────────────────────────────────────
# baixar_arquivo (regression)
# ──────────────────────────────────────────────────────────────────────────────

def test_baixar_arquivo_success(pncp_client):
    """Garante que baixar_arquivo monta a URL de download correta e retorna bytes."""
    mock_response = MagicMock()
    mock_response.content = b"PDF_BINARIO_TEST"
    mock_response.raise_for_status = MagicMock()

    with patch.object(pncp_client.session, 'get', return_value=mock_response) as mock_get:
        res = pncp_client.baixar_arquivo("11111-2026-0001", 12)

        assert res == b"PDF_BINARIO_TEST"
        mock_get.assert_called_once_with(
            "https://pncp.gov.br/api/pncp/v1/contratacoes/11111-2026-0001/documentos/12/download",
            timeout=30
        )


def test_baixar_arquivo_error(pncp_client):
    """Garante que baixar_arquivo retorna None se houver erro."""
    with patch.object(pncp_client.session, 'get', side_effect=requests.RequestException("Timeout")):
        res = pncp_client.baixar_arquivo("11111-2026-0001", 12)
        assert res is None
