import asyncio
import logging
import re
from typing import List, Dict, Any, Optional

from sqlalchemy.orm import Session
from notebooklm import NotebookLMClient

logger = logging.getLogger(__name__)

def clean_json_response(text: str) -> str:
    """
    Sanitiza a resposta da LLM do NotebookLM extraindo o bloco JSON.
    Tenta primeiro localizar blocos ```json ... ``` ou ``` ... ```.
    Se não encontrar, tenta localizar do primeiro '{' até o último '}'.
    """
    if not text:
        return ""
    
    json_block_match = re.search(r"```(?:json)?\s*([\s\S]*?)\s*```", text, re.IGNORECASE)
    if json_block_match:
        extracted = json_block_match.group(1).strip()
        start = extracted.find('{')
        end = extracted.rfind('}')
        if start != -1 and end != -1 and end >= start:
            return extracted[start:end+1]
        return extracted

    start = text.find('{')
    end = text.rfind('}')
    if start != -1 and end != -1 and end >= start:
        return text[start:end+1]

    return text.strip()

class NotebookLMService:
    """
    Serviço modular para gerenciar a integração com o Google NotebookLM.
    Responsável por gerenciar o ciclo de vida dos cadernos (LRU de max 10)
    e abstrair a complexidade de fontes e consultas.
    """
    
    MAX_NOTEBOOKS = 10
    
    def __init__(self, db_session: Session):
        self.db = db_session
        self.client: Optional[NotebookLMClient] = None
        # O pool LRU será gerenciado consultando todos os notebooks via client.notebooks.list()
        
    async def get_client(self) -> NotebookLMClient:
        """
        Garante que o cliente está inicializado e autenticado.
        Em caso de falha de autenticação (token expirado ou inexistente),
        solicita login interativo via Playwright.
        """
        if self.client and self.client.is_connected:
            return self.client
            
        try:
            # Tenta instanciar o cliente via storage state existente (Profile 'default')
            # Na versão da library, precisamos de um gerenciador de contexto, mas para serviço contínuo
            # vamos criar, listar e manter a instância de alguma forma. A lib suporta __aenter__
            # Aqui simulamos a criação (o real .from_storage()._enter_ é interno).
            context = NotebookLMClient.from_storage(profile="default")
            self.client = await context.__aenter__()
            # Testa se a conexão é válida
            await self.client.notebooks.list()
            return self.client
        except Exception as e:
            logger.warning(f"Falha de autenticação ou sessão não encontrada: {e}. Solicitando login interativo.")
            await self._interactive_login()
            context = NotebookLMClient.from_storage(profile="default")
            self.client = await context.__aenter__()
            return self.client

    async def close(self):
        if self.client:
            await self.client.__aexit__(None, None, None)
            self.client = None

    async def _interactive_login(self):
        """
        Executa o fluxo de login interativo.
        Como `notebooklm_py` CLI implementa o login, importamos e aguardamos.
        """
        from notebooklm.auth import login
        logger.info("Aguardando login interativo do usuário no browser...")
        await login(profile="default")
        logger.info("Login concluído e credenciais salvas.")

    async def get_or_create_workspace_notebook(self, workspace_id: str, title: str) -> str:
        """
        Retorna o ID do NotebookLM para um dado Workspace.
        Implementa a lógica LRU de no máximo MAX_NOTEBOOKS.
        Se não existir, cria um novo, deletando o mais antigo se necessário.
        """
        client = await self.get_client()
        notebooks = await client.notebooks.list()
        
        target_title = f"Workspace: {title} ({workspace_id})"
        for nb in notebooks:
            if nb.title == target_title:
                return nb.id
                
        # Validação do Limite LRU
        if len(notebooks) >= self.MAX_NOTEBOOKS:
            logger.info(f"Limite de {self.MAX_NOTEBOOKS} notebooks atingido. Aplicando evicção LRU.")
            # A library retorna notebooks na ordem recente para antigo ou vice-versa.
            # Geralmente o último é o mais antigo modificado.
            oldest_notebook = notebooks[-1]
            logger.info(f"Deletando notebook antigo: {oldest_notebook.title}")
            await client.notebooks.delete(oldest_notebook.id)
            
        logger.info(f"Criando novo NotebookLM: {target_title}")
        new_nb = await client.notebooks.create(title=target_title)
        return new_nb.id

    async def sync_candidate_sources(self, notebook_id: str, local_pdf_paths: List[str]) -> List[str]:
        """
        Sincroniza as fontes locais com o NotebookLM.
        Retorna a lista de source_ids correspondentes às fontes após upload.
        """
        client = await self.get_client()
        current_sources = await client.sources.list(notebook_id)
        current_source_names = {s.title: s.id for s in current_sources}
        
        uploaded_source_ids = []
        import os
        
        for file_path in local_pdf_paths:
            filename = os.path.basename(file_path)
            if filename in current_source_names:
                uploaded_source_ids.append(current_source_names[filename])
            else:
                logger.info(f"Fazendo upload da fonte {filename} para o Notebook {notebook_id}...")
                new_source = await client.sources.add_file(notebook_id, file_path)
                uploaded_source_ids.append(new_source.id)
                current_source_names[filename] = new_source.id
                
        return uploaded_source_ids

    async def query_candidate(self, notebook_id: str, source_ids: List[str], prompt: str) -> str:
        """
        Faz uma query ao NotebookLM explicitamente filtrando pelos source_ids do candidato.
        Sanitiza a resposta via Regex para garantir um JSON limpo.
        """
        client = await self.get_client()
        logger.info(f"Consultando Notebook {notebook_id} com filtro para {len(source_ids)} fontes...")
        
        try:
            response = await client.chat.ask(
                notebook_id=notebook_id,
                query=prompt,
                selected_sources=source_ids
            )
            raw_text = response.text if hasattr(response, "text") else str(response)
            return clean_json_response(raw_text)
        except Exception as e:
            logger.error(f"Erro ao consultar NotebookLM: {e}")
            raise

