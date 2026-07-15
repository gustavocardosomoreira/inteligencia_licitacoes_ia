import pytest
from unittest.mock import MagicMock, patch
import requests
from app.integrations.pncp import PNCPClient

@pytest.fixture
def pncp_client():
    """Instancia o cliente PNCPClient para testes."""
    return PNCPClient()

def test_buscar_contratacoes_por_texto_success(pncp_client):
    """Garante que buscar_contratacoes_por_texto monta a URL correta e retorna os dados em caso de sucesso."""
    mock_response = MagicMock()
    mock_response.json.return_value = {"data": [{"id": 1, "numero_controle_pncp": "123"}]}
    mock_response.raise_for_status = MagicMock()
    
    with patch.object(pncp_client.session, 'get', return_value=mock_response) as mock_get:
        res = pncp_client.buscar_contratacoes_por_texto("test", "2026-07-01")
        
        assert res == {"data": [{"id": 1, "numero_controle_pncp": "123"}]}
        mock_get.assert_called_once()
        called_url = mock_get.call_args[0][0]
        assert "q=test" in called_url
        assert "dataInicial=2026-07-01" in called_url

def test_buscar_contratacoes_por_texto_error(pncp_client):
    """Garante que buscar_contratacoes_por_texto trata exceções HTTP e retorna dicionário de erro padronizado."""
    with patch.object(pncp_client.session, 'get', side_effect=requests.RequestException("Erro de Rede")) as mock_get:
        res = pncp_client.buscar_contratacoes_por_texto("test", "2026-07-01")
        
        assert "error" in res
        assert res["data"] == []
        mock_get.assert_called_once()

def test_buscar_metadados_contratacao_success(pncp_client):
    """Garante que buscar_metadados_contratacao monta a URL correta e retorna o payload da contratação."""
    mock_response = MagicMock()
    mock_response.json.return_value = {"numero_controle_pncp": "11111-2026-0001", "orgao_nome": "Órgão A"}
    mock_response.raise_for_status = MagicMock()
    
    with patch.object(pncp_client.session, 'get', return_value=mock_response) as mock_get:
        res = pncp_client.buscar_metadados_contratacao("11111-2026-0001")
        
        assert res == {"numero_controle_pncp": "11111-2026-0001", "orgao_nome": "Órgão A"}
        mock_get.assert_called_once_with("https://pncp.gov.br/api/pncp/v1/contratacoes/11111-2026-0001", timeout=30)

def test_buscar_metadados_contratacao_error(pncp_client):
    """Garante que buscar_metadados_contratacao retorna None quando ocorre uma falha na chamada HTTP."""
    with patch.object(pncp_client.session, 'get', side_effect=requests.RequestException("404")) as mock_get:
        res = pncp_client.buscar_metadados_contratacao("11111-2026-0001")
        
        assert res is None
        mock_get.assert_called_once()

def test_baixar_arquivo_success(pncp_client):
    """Garante que baixar_arquivo monta a URL de download correta e retorna os bytes do binário."""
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
    """Garante que baixar_arquivo retorna None se houver erro ao baixar o arquivo."""
    with patch.object(pncp_client.session, 'get', side_effect=requests.RequestException("Timeout")) as mock_get:
        res = pncp_client.baixar_arquivo("11111-2026-0001", 12)
        
        assert res is None
        mock_get.assert_called_once()
