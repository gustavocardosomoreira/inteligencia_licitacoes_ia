import requests
from typing import List, Dict, Any, Optional
import urllib.parse

class PNCPClient:
    """
    Cliente de integração com a API pública do Portal Nacional de Contratações Públicas (PNCP).
    Lida apenas com as chamadas HTTP cruas e tratamento de erros de rede.
    """
    BASE_URL = "https://pncp.gov.br/api/pncp/v1"

    def __init__(self, timeout: int = 30):
        self.timeout = timeout
        self.session = requests.Session()
        self.session.headers.update({
            "Accept": "application/json",
            "User-Agent": "InteligenciaLicitacoesBot/1.0"
        })

    def buscar_contratacoes_por_texto(self, query: str, data_inicial: str, data_final: Optional[str] = None, pagina: int = 1, tamanho_pagina: int = 50) -> Dict[str, Any]:
        """
        Busca licitações/contratações com base em uma string (Query) e um período.
        (Equivalente ao 'GET Lista_Contratações' do n8n).
        """
        # Nota: O endpoint exato pode variar na API do PNCP (ex: /contratacoes/busca ou /compras).
        # Este é um modelo representativo da arquitetura.
        query_safe = urllib.parse.quote(query)
        url = f"{self.BASE_URL}/contratacoes?q={query_safe}&dataInicial={data_inicial}&pagina={pagina}&tamanhoPagina={tamanho_pagina}"
        if data_final:
            url += f"&dataFinal={data_final}"

        try:
            response = self.session.get(url, timeout=self.timeout)
            response.raise_for_status()
            return response.json()
        except requests.RequestException as e:
            print(f"Erro ao buscar lista de contratações no PNCP: {e}")
            return {"data": [], "error": str(e)}

    def buscar_contagem_por_texto(self, query: str, data_inicial: str, data_final: Optional[str] = None) -> int:
        """
        Executa uma busca rápida de apenas 1 resultado para obter o totalRegistros da API do PNCP.
        Usado para exibir contagens preliminares na interface sem custo LLM.
        """
        query_safe = urllib.parse.quote(query)
        url = f"{self.BASE_URL}/contratacoes?q={query_safe}&dataInicial={data_inicial}&pagina=1&tamanhoPagina=1"
        if data_final:
            url += f"&dataFinal={data_final}"

        try:
            response = self.session.get(url, timeout=self.timeout)
            response.raise_for_status()
            data = response.json()
            # Try common field names returned by PNCP-like APIs
            return (
                data.get("totalRegistros")
                or data.get("totalElements")
                or data.get("total")
                or len(data.get("data", []))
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
