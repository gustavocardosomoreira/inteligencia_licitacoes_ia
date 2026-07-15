import json
from datetime import datetime
from typing import List, Optional
from dateutil.relativedelta import relativedelta
from sqlalchemy.orm import Session

from app.integrations.pncp import PNCPClient
from app.domain.models import ContratacaoPNCP
from app.db.models import CacheContratacao

class IngestionService:
    """
    Serviço que orquestra a busca no PNCP, aplicando a regra de Cache (Time-To-Live).
    """
    def __init__(self, db_session: Session):
        self.pncp_client = PNCPClient()
        self.db = db_session
        self.CACHE_TTL_MESES = 3 # Expiração configurada pelo usuário

    def buscar_lista_contratacoes(self, termo_busca: str, data_inicial: str, data_final: Optional[str] = None) -> List[ContratacaoPNCP]:
        """
        Busca geral. Conforme definido na arquitetura, NÃO UTILIZA CACHE para garantir
        que sempre pegaremos as licitações mais novas publicadas hoje.
        """
        resultados = self.pncp_client.buscar_contratacoes_por_texto(termo_busca, data_inicial, data_final)
        contratacoes = []
        
        # Faz o parser do JSON cru para o nosso Modelo Pydantic validado
        for item in resultados.get("data", []):
            try:
                contratacao = ContratacaoPNCP(
                    numero_controle_pncp=item.get("numero_controle_pncp", ""),
                    orgao_nome=item.get("orgao_nome", ""),
                    modalidade_id=item.get("modalidade_id", 0),
                    data_publicacao_pncp=item.get("data_publicacao_pncp", ""),
                    valorTotalEstimado=item.get("valorTotalEstimado"),
                    title=item.get("title", ""),
                    description=item.get("description", "")
                )
                contratacoes.append(contratacao)
            except Exception as e:
                print(f"Erro de validação Pydantic no item: {e}")
                
        return contratacoes

    def buscar_metadados_com_cache(self, numero_controle_pncp: str) -> Optional[ContratacaoPNCP]:
        """
        Busca metadados de uma contratação específica, UTILIZANDO CACHE INTELIGENTE.
        Se os dados existirem no SQLite e forem mais novos que CACHE_TTL_MESES, não bate na API.
        Caso contrário, faz o fetch na API e salva/atualiza no Banco.
        """
        hoje = datetime.utcnow()
        limite_validade_cache = hoje - relativedelta(months=self.CACHE_TTL_MESES)

        # 1. Verifica no Banco de Dados
        cache_entry = self.db.query(CacheContratacao).filter(
            CacheContratacao.numero_controle_pncp == numero_controle_pncp
        ).first()

        # 2. Se existe e está na validade (Time Old), retorna direto do SQLite
        if cache_entry and cache_entry.updated_at >= limite_validade_cache:
            try:
                dados_dict = json.loads(cache_entry.dados_json)
                return ContratacaoPNCP(**dados_dict)
            except Exception as e:
                print(f"Erro ao ler cache: {e}")
                # Falhou leitura do cache, força busca na API

        # 3. Se não existe ou expirou, busca na API do governo
        dados_novos = self.pncp_client.buscar_metadados_contratacao(numero_controle_pncp)
        
        if not dados_novos:
            return None

        # 4. Salva ou atualiza no Banco de Dados
        if not cache_entry:
            cache_entry = CacheContratacao(
                numero_controle_pncp=numero_controle_pncp,
                dados_json=json.dumps(dados_novos)
            )
            self.db.add(cache_entry)
        else:
            cache_entry.dados_json = json.dumps(dados_novos)
            cache_entry.updated_at = hoje
            
        self.db.commit()

        # Retorna o objeto validado Pydantic
        return ContratacaoPNCP(**dados_novos)
