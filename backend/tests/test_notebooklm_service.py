import pytest
import asyncio
from unittest.mock import AsyncMock, patch, MagicMock
from app.services.notebooklm_service import NotebookLMService

@pytest.fixture
def mock_db_session():
    return MagicMock()

@pytest.mark.anyio
async def test_get_client_creates_if_not_connected(mock_db_session):
    service = NotebookLMService(mock_db_session)
    
    with patch("app.services.notebooklm_service.NotebookLMClient") as MockClient:
        mock_context = AsyncMock()
        mock_client_instance = MagicMock()
        mock_client_instance.is_connected = True
        
        # O __aenter__ do context manager retorna a instância conectada
        mock_context.__aenter__.return_value = mock_client_instance
        
        # O from_storage retorna o context
        MockClient.from_storage.return_value = mock_context
        
        # mock da chamada lista para validar
        mock_client_instance.notebooks.list = AsyncMock()
        
        client = await service.get_client()
        
        assert client is mock_client_instance
        mock_client_instance.notebooks.list.assert_awaited_once()

@pytest.mark.anyio
async def test_get_client_fallback_to_interactive(mock_db_session):
    service = NotebookLMService(mock_db_session)
    
    with patch("app.services.notebooklm_service.NotebookLMClient") as MockClient, \
         patch("app.services.notebooklm_service.NotebookLMService._interactive_login") as mock_login:
        
        # Primeira tentativa lança erro
        mock_context_fail = AsyncMock()
        mock_context_fail.__aenter__.side_effect = Exception("No auth token")
        
        # Segunda tentativa sucesso
        mock_context_success = AsyncMock()
        mock_client_instance = MagicMock()
        mock_context_success.__aenter__.return_value = mock_client_instance
        
        MockClient.from_storage.side_effect = [mock_context_fail, mock_context_success]
        
        client = await service.get_client()
        
        mock_login.assert_awaited_once()
        assert client is mock_client_instance

@pytest.mark.anyio
async def test_get_or_create_workspace_notebook_lru(mock_db_session):
    service = NotebookLMService(mock_db_session)
    service.client = MagicMock()
    service.client.is_connected = True
    
    # Cria uma lista com 10 cadernos mock
    mock_notebooks = []
    for i in range(10):
        nb = MagicMock()
        nb.id = f"nb_{i}"
        nb.title = f"Workspace: Old Workspace {i} (id_{i})"
        mock_notebooks.append(nb)
        
    service.client.notebooks.list = AsyncMock(return_value=mock_notebooks)
    service.client.notebooks.delete = AsyncMock()
    
    new_nb = MagicMock()
    new_nb.id = "new_nb_123"
    service.client.notebooks.create = AsyncMock(return_value=new_nb)
    
    with patch.object(service, 'get_client', return_value=service.client):
        result_id = await service.get_or_create_workspace_notebook("ws_99", "New Workspace")
        
        assert result_id == "new_nb_123"
        # Deve ter deletado o último notebook (o mais antigo)
        service.client.notebooks.delete.assert_awaited_once_with("nb_9")
        service.client.notebooks.create.assert_awaited_once_with(title="Workspace: New Workspace (ws_99)")

@pytest.mark.anyio
async def test_sync_candidate_sources(mock_db_session):
    service = NotebookLMService(mock_db_session)
    service.client = MagicMock()
    service.client.is_connected = True
    
    # Configura sources existentes
    existing_source = MagicMock()
    existing_source.title = "doc1.pdf"
    existing_source.id = "src_1"
    
    service.client.sources.list = AsyncMock(return_value=[existing_source])
    
    new_source = MagicMock()
    new_source.id = "src_2"
    service.client.sources.add_file = AsyncMock(return_value=new_source)
    
    with patch.object(service, 'get_client', return_value=service.client):
        # Envia dois arquivos, um já existente e um novo
        res = await service.sync_candidate_sources("nb_123", ["/tmp/doc1.pdf", "/tmp/doc2.pdf"])
        
        assert res == ["src_1", "src_2"]
        service.client.sources.add_file.assert_awaited_once_with("nb_123", "/tmp/doc2.pdf")

@pytest.mark.anyio
async def test_query_candidate(mock_db_session):
    service = NotebookLMService(mock_db_session)
    service.client = MagicMock()
    service.client.is_connected = True
    
    mock_response = MagicMock()
    mock_response.text = '{"status": "ok"}'
    service.client.chat.ask = AsyncMock(return_value=mock_response)
    
    with patch.object(service, 'get_client', return_value=service.client):
        res = await service.query_candidate("nb_123", ["src_1", "src_2"], "Extract everything")
        
        assert res == '{"status": "ok"}'
        service.client.chat.ask.assert_awaited_once_with(
            notebook_id="nb_123",
            query="Extract everything",
            selected_sources=["src_1", "src_2"]
        )
