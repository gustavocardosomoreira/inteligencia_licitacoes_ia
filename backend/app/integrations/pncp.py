import requests
from typing import List, Dict, Any, Optional
import urllib.parse

# Allowed status values for PNCP /api/search/ endpoint
PNCP_STATUS_VALUES = frozenset({"todos", "encerradas", "propostas_encerradas", "recebendo_proposta"})
SEARCH_BASE_URL = "https://pncp.gov.br/api/search/"

class PNCPClient:
    """
    Cliente de integração com a API pública do Portal Nacional de Contratações Públicas (PNCP).
    Lida apenas com as chamadas HTTP cruas e tratamento de erros de rede.

    Endpoints utilizados:
      • /api/search/           – busca textual com filtro de status (Elasticsearch-backed)
      • /api/pncp/v1/...       – consulta estruturada de contratações e documentos
    """
    BASE_URL = "https://pncp.gov.br/api/pncp/v1"

    def __init__(self, timeout: int = 30):
        self.timeout = timeout
        self.session = requests.Session()
        # Browser-like headers are required — the PNCP /api/search/ endpoint enforces
        # Cloudflare-style bot protection and resets connections on bare user-agents.
        self.session.headers.update({
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/120.0.0.0 Safari/537.36"
            ),
            "Accept": "application/json, text/plain, */*",
            "Accept-Language": "pt-BR,pt;q=0.9,en-US;q=0.8,en;q=0.7",
            "Referer": "https://pncp.gov.br/app/editais"
        })

    def buscar_contratacoes_por_texto(
        self,
        query: str,
        data_inicial: str,
        data_final: Optional[str] = None,
        pagina: int = 1,
        tamanho_pagina: int = 50,
        status: str = "todos"
    ) -> Dict[str, Any]:
        """
        Busca licitações/contratações com base em uma string (Query) e um período,
        usando o endpoint de busca textual do PNCP.

        Parâmetros:
            status: filtro de situação — um de {todos, encerradas,
                    propostas_encerradas, recebendo_proposta}.

        Retorna um dicionário com chaves:
            - ``items``: lista de resultados
            - ``total``: número total de registros encontrados
        """
        if status not in PNCP_STATUS_VALUES:
            status = "todos"

        params = {
            "q": query,
            "tipos_documento": "edital",
            "ordenacao": "-data",
            "status": status,
            "pagina": pagina,
            "tam_pagina": tamanho_pagina,
        }

        try:
            response = self.session.get(SEARCH_BASE_URL, params=params, timeout=self.timeout)
            response.raise_for_status()
            return response.json()
        except requests.RequestException as e:
            print(f"Erro ao buscar lista de contratações no PNCP: {e}")
            return {"items": [], "total": 0, "error": str(e)}

    def buscar_contagem_por_texto(
        self,
        query: str,
        data_inicial: str,
        data_final: Optional[str] = None,
        status: str = "todos"
    ) -> int:
        """
        Executa uma busca rápida de apenas 1 resultado para obter o campo ``total``
        do endpoint /api/search/.  Usado para exibir contagens preliminares na
        interface sem custo LLM.

        Parâmetros:
            status: filtro de situação — um de {todos, encerradas,
                    propostas_encerradas, recebendo_proposta}.
        """
        if status not in PNCP_STATUS_VALUES:
            status = "todos"

        params = {
            "q": query,
            "tipos_documento": "edital",
            "ordenacao": "-data",
            "status": status,
            "pagina": 1,
            "tam_pagina": 1,
        }

        try:
            response = self.session.get(SEARCH_BASE_URL, params=params, timeout=self.timeout)
            response.raise_for_status()
            data = response.json()
            # /api/search/ returns {"items": [...], "total": N}
            return (
                data.get("total")
                or data.get("totalRegistros")
                or data.get("totalElements")
                or len(data.get("items", []))
            )
        except requests.RequestException as e:
            print(f"Erro ao buscar contagem no PNCP para '{query}': {e}")
            return 0

    def buscar_metadados_contratacao(self, numero_controle_pncp: str) -> Optional[Dict[str, Any]]:
        """
        Busca os detalhes completos de uma contratação específica.
        (Equivalente ao 'GET Metada_contratacao' do n8n).
        """
        url = f"{self.BASE_URL}/contratacoes/{numero_controle_pncp}"
        try:
            response = self.session.get(url, timeout=self.timeout)
            response.raise_for_status()
            return response.json()
        except requests.RequestException as e:
            print(f"Erro ao buscar metadados para {numero_controle_pncp}: {e}")
            return None

    def baixar_arquivo(self, numero_controle_pncp: str, id_documento: int) -> Optional[bytes]:
        """
        Faz o download do binário do arquivo (Edital, TR, etc).
        (Equivalente ao 'GET Arquivo' do n8n).
        """
        url = f"{self.BASE_URL}/contratacoes/{numero_controle_pncp}/documentos/{id_documento}/download"
        try:
            response = self.session.get(url, timeout=self.timeout)
            response.raise_for_status()
            return response.content
        except requests.RequestException as e:
            print(f"Erro ao baixar documento {id_documento} de {numero_controle_pncp}: {e}")
            return None
