from typing import List, Dict, Any, Optional
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.runnables import RunnableSequence

from app.domain.models import CriteriosBusca, ContratacaoPNCP, ResultadoTriagem
from app.llm.prompts import prompt_geracao_criterios, prompt_triagem
from app.llm.parsers import parser_criterios, parser_triagem, injetar_instrucoes_de_formato
from app.llm.knowledge.rag import rag_conhecimento

class TriageService:
    """
    Serviço que orquestra a lógica de inteligência artificial (LangChain) 
    para gerar critérios de busca e avaliar (triar) os candidatos do PNCP.
    """
    def __init__(self, llm: BaseChatModel):
        self.llm = llm
        
        # Prepara os prompts injetando as instruções Pydantic
        self.prompt_criterios = injetar_instrucoes_de_formato(prompt_geracao_criterios, parser_criterios)
        self.prompt_triagem = injetar_instrucoes_de_formato(prompt_triagem, parser_triagem)
        
        # Cria as Chains
        self.chain_criterios = self.prompt_criterios | self.llm | parser_criterios
        self.chain_triagem = self.prompt_triagem | self.llm | parser_triagem

    def gerar_criterios_de_busca(self, descricao_necessidade: str) -> CriteriosBusca:
        """
        Recebe a descrição do usuário (Ex: Termo de Referência) e gera 
        os critérios técnicos estruturados para a busca.
        """
        contexto = rag_conhecimento.obter_contexto()
        
        resultado_pydantic = self.chain_criterios.invoke({
            "contexto_base_conhecimento": contexto,
            "user_input": descricao_necessidade
        })
        
        return resultado_pydantic

    def avaliar_candidatos(
        self,
        criterios: CriteriosBusca,
        candidatos: List[ContratacaoPNCP],
        thread_id: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        """
        Avalia uma lista de contratações do PNCP contra os critérios gerados.
        Retorna a lista anotada com a classificação (MATCH, COMPLETO, PARCIAL, DISCARD).
        """
        contexto = rag_conhecimento.obter_contexto()
        resultados_finais = []
        
        total_items = len(candidatos)
        for idx, candidato in enumerate(candidatos):
            # Invoca o LLM para classificar cada candidato
            avaliacao: ResultadoTriagem = self.chain_triagem.invoke({
                "contexto_base_conhecimento": contexto,
                "objeto_referencia": criterios.objeto,
                "sinonimos_tecnicos": ", ".join(criterios.sinonimos_tecnicos),
                "tipo_classificacao": criterios.tipo_classificacao.value,
                "criterio_completo": criterios.criterio_completo,
                "criterio_parcial": criterios.criterio_parcial,
                "candidato_objeto": candidato.description or candidato.title or "Sem descrição",
                "candidato_valor": candidato.valorTotalEstimado or "Não Informado"
            })
            
            # Anexa o resultado da IA ao candidato
            resultados_finais.append({
                "contratacao": candidato.model_dump(),
                "triagem_ia": avaliacao.model_dump()
            })
            
            # Incrementa o progresso na base
            if thread_id:
                try:
                    from app.db.session import SessionLocal
                    from app.db.models import WorkflowProgress
                    db = SessionLocal()
                    try:
                        db.query(WorkflowProgress).filter(WorkflowProgress.thread_id == thread_id).update({
                            "processed_items": idx + 1,
                            "total_items": total_items
                        })
                        db.commit()
                    finally:
                        db.close()
                except Exception as e:
                    import logging
                    logging.getLogger(__name__).error(f"Error updating progress in loop: {e}")
            
        return resultados_finais

