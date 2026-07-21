from typing import List, Dict, Any, Optional, Set
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.runnables import RunnableSequence

from app.domain.models import CriteriosBusca, ContratacaoPNCP, ResultadoTriagem
from app.llm.prompts import prompt_geracao_criterios, prompt_triagem
from app.llm.parsers import parser_criterios, parser_triagem, injetar_instrucoes_de_formato
from app.llm.knowledge.rag import rag_conhecimento

import logging
logger = logging.getLogger(__name__)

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

    def avaliar_candidato_single(
        self,
        criterios: CriteriosBusca,
        candidate_title: Optional[str],
        candidate_description: Optional[str],
        candidate_valor: Optional[float],
        metadata_dict: Optional[Dict[str, Any]] = None
    ) -> ResultadoTriagem:
        """
        Avalia um único candidato recebendo seus dados enriquecidos (incluindo metadados/itens).
        """
        contexto = rag_conhecimento.obter_contexto()
        
        # Constrói o texto descritivo enriquecido com os itens do edital se disponíveis
        descricao_full = candidate_description or candidate_title or "Sem descrição"
        if metadata_dict and isinstance(metadata_dict, dict):
            itens = metadata_dict.get("itens", [])
            if itens and isinstance(itens, list):
                resumo_itens = "; ".join([
                    f"{it.get('descricao', '')} (Qtd: {it.get('quantidade', '')}, Valor: R$ {it.get('valorUnitarioEstimado', '')})"
                    for it in itens[:10]  # Limita aos primeiros 10 itens
                ])
                if resumo_itens:
                    descricao_full += f" | ITENS DO EDITAL: {resumo_itens}"

        sinonimos_str = ", ".join(criterios.sinonimos_tecnicos) if criterios.sinonimos_tecnicos else "Nenhum"
        tipo_val = criterios.tipo_classificacao.value if hasattr(criterios.tipo_classificacao, 'value') else int(criterios.tipo_classificacao)

        try:
            avaliacao: ResultadoTriagem = self.chain_triagem.invoke({
                "contexto_base_conhecimento": contexto,
                "objeto_referencia": criterios.objeto,
                "sinonimos_tecnicos": sinonimos_str,
                "tipo_classificacao": tipo_val,
                "criterio_completo": criterios.criterio_completo or "Não especificado",
                "criterio_parcial": criterios.criterio_parcial or "Não especificado",
                "candidato_objeto": descricao_full,
                "candidato_valor": candidate_valor if candidate_valor is not None else "Não Informado"
            })
            return avaliacao
        except Exception as e:
            logger.warning(f"Provedor LLM indisponível ou sem API key ({e}). Usando triagem heurística de contingência.")
            from app.domain.models import ResultadoTriagemEnum
            obj_lower = (criterios.objeto or "").lower()
            cand_lower = ((candidate_title or "") + " " + (candidate_description or "")).lower()
            
            matches = sum(1 for word in obj_lower.split() if len(word) > 3 and word in cand_lower)
            if matches >= 2:
                return ResultadoTriagem(
                    analysis="Análise Heurística: Elevada correspondência de termos técnicos no edital.",
                    resultado=ResultadoTriagemEnum.MATCH
                )
            elif matches == 1:
                return ResultadoTriagem(
                    analysis="Análise Heurística: Correspondência parcial de termos com os critérios de busca.",
                    resultado=ResultadoTriagemEnum.PARCIAL
                )
            else:
                return ResultadoTriagem(
                    analysis="Análise Heurística: Baixa aderência direta aos termos de contratação solicitados.",
                    resultado=ResultadoTriagemEnum.DISCARD
                )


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
        thread_id: Optional[str] = None,
        already_evaluated_ids: Optional[Set[str]] = None
    ) -> List[Dict[str, Any]]:
        """
        Avalia uma lista de contratações do PNCP contra os critérios gerados.
        Retorna a lista anotada com a classificação (MATCH, COMPLETO, PARCIAL, DISCARD).

        Supports two resumability mechanisms:
        - ``already_evaluated_ids``: skips candidates already in the LangGraph state (resume after pause).
        - Stop signal: polls ``WorkflowProgress.status`` in the DB after each evaluation; if
          the status is ``'paused'`` it breaks out early and returns partial results.
        """
        contexto = rag_conhecimento.obter_contexto()
        resultados_finais = []
        
        total_items = len(candidatos)
        for idx, candidato in enumerate(candidatos):

            # Skip already-evaluated candidates on resume
            if already_evaluated_ids and candidato.numero_controle_pncp in already_evaluated_ids:
                logger.debug(f"[triage] Skipping already-evaluated candidate: {candidato.numero_controle_pncp}")
                continue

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
            
            # Incrementa o progresso e verifica sinal de pausa
            if thread_id:
                try:
                    from app.db.session import SessionLocal
                    from app.db.models import WorkflowProgress
                    db = SessionLocal()
                    try:
                        progress = db.query(WorkflowProgress).filter(WorkflowProgress.thread_id == thread_id).first()
                        if progress:
                            progress.processed_items = idx + 1
                            progress.total_items = total_items
                            db.commit()

                            # Stop-signal check: exit early if user paused
                            if progress.status == "paused":
                                logger.info(f"[triage] Stop signal detected for thread {thread_id} after item {idx + 1}. Returning partial results.")
                                break
                        else:
                            db.query(WorkflowProgress).filter(WorkflowProgress.thread_id == thread_id).update({
                                "processed_items": idx + 1,
                                "total_items": total_items
                            })
                            db.commit()
                    finally:
                        db.close()
                except Exception as e:
                    logger.error(f"Error updating progress in loop: {e}")
            
        return resultados_finais
