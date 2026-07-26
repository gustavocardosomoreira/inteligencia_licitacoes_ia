from typing import List, Dict, Any, Optional, Set
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.runnables import RunnableSequence

from app.domain.models import CriteriosBusca, ContratacaoPNCP, ResultadoTriagem, ResultadoTriagemBatch, ItemResultadoTriagemBatch
from app.llm.prompts import prompt_geracao_criterios, prompt_triagem, prompt_triagem_batch
from app.llm.parsers import parser_criterios, parser_triagem, parser_triagem_batch, injetar_instrucoes_de_formato
from app.llm.knowledge.rag import rag_conhecimento

import logging
logger = logging.getLogger(__name__)

def _format_item_summary(metadata_dict: Optional[Dict[str, Any]], objeto_referencia: str = "", sinonimos: Optional[List[str]] = None, max_k: int = 7) -> str:
    if not metadata_dict or not isinstance(metadata_dict, dict):
        return ""
    
    itens = metadata_dict.get("itens", [])
    if not itens or not isinstance(itens, list):
        return ""

    total_count = len(itens)
    if total_count == 0:
        return ""

    terms = [t.lower() for t in (objeto_referencia.split() + (sinonimos or [])) if len(t) > 2]

    def score_item(it: dict) -> float:
        desc = str(it.get("descricao") or "").lower()
        cat = str(it.get("materialOuServicoNome") or "").lower()
        if not terms:
            return 0.0
        return sum(1.0 for term in terms if term in desc or term in cat)

    if total_count > max_k:
        sorted_itens = sorted(itens, key=score_item, reverse=True)
        selected_itens = sorted_itens[:max_k]
    else:
        selected_itens = itens

    formatted = "; ".join([
        f"Item {it.get('numeroItem', '?')}: {it.get('descricao', '')} (Qtd: {it.get('quantidade', '')}, Valor: R$ {it.get('valorUnitarioEstimado', '')})"
        for it in selected_itens
    ])

    if total_count > max_k:
        valores = [float(it.get("valorUnitarioEstimado")) for it in itens if it.get("valorUnitarioEstimado") is not None]
        min_v = f"R$ {min(valores):.2f}" if valores else "N/I"
        max_v = f"R$ {max(valores):.2f}" if valores else "N/I"
        formatted += f" | [Resumo Estatístico: {total_count} itens cadastrados no total; faixa de valor unitário: {min_v} a {max_v}]"

    return formatted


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
        self.prompt_triagem_batch = injetar_instrucoes_de_formato(prompt_triagem_batch, parser_triagem_batch)
        
        # Cria as Chains
        self.chain_criterios = self.prompt_criterios | self.llm | parser_criterios
        self.chain_triagem = self.prompt_triagem | self.llm | parser_triagem
        self.chain_triagem_batch = self.prompt_triagem_batch | self.llm | parser_triagem_batch

    def avaliar_candidato_single(
        self,
        criterios: CriteriosBusca,
        candidate_title: Optional[str],
        candidate_description: Optional[str],
        candidate_valor: Optional[float],
        metadata_dict: Optional[Dict[str, Any]] = None,
        reasoning_effort: Optional[str] = None
    ) -> ResultadoTriagem:
        """
        Avalia um único candidato recebendo seus dados enriquecidos (incluindo metadados/itens).
        """
        contexto = rag_conhecimento.obter_contexto()
        
        # Constrói o texto descritivo enriquecido com os itens do edital se disponíveis
        descricao_full = candidate_description or candidate_title or "Sem descrição"
        resumo_itens = _format_item_summary(
            metadata_dict,
            objeto_referencia=criterios.objeto,
            sinonimos=criterios.sinonimos_tecnicos,
            max_k=7
        )
        if resumo_itens:
            descricao_full += f" | ITENS DO EDITAL: {resumo_itens}"

        sinonimos_str = ", ".join(criterios.sinonimos_tecnicos) if criterios.sinonimos_tecnicos else "Nenhum"
        tipo_val = criterios.tipo_classificacao.value if hasattr(criterios.tipo_classificacao, 'value') else int(criterios.tipo_classificacao)

        chain = (
            self.prompt_triagem | self.llm.bind(reasoning_effort=reasoning_effort) | parser_triagem
            if reasoning_effort
            else self.chain_triagem
        )

        avaliacao: ResultadoTriagem = chain.invoke({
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

    def gerar_criterios_de_busca(
        self,
        descricao_necessidade: str,
        reasoning_effort: Optional[str] = None
    ) -> CriteriosBusca:
        """
        Recebe a descrição do usuário (Ex: Termo de Referência) e gera 
        os critérios técnicos estruturados para a busca.
        """
        contexto = rag_conhecimento.obter_contexto()
        
        chain = (
            self.prompt_criterios | self.llm.bind(reasoning_effort=reasoning_effort) | parser_criterios
            if reasoning_effort
            else self.chain_criterios
        )

        resultado_pydantic = chain.invoke({
            "contexto_base_conhecimento": contexto,
            "user_input": descricao_necessidade
        })
        
        return resultado_pydantic

    def avaliar_candidatos_batch_llm(
        self,
        criterios: CriteriosBusca,
        candidates_data: List[Dict[str, Any]],
        llm_batch_size: int = 10,
        reasoning_effort: Optional[str] = None
    ) -> Dict[str, ResultadoTriagem]:
        """
        Avalia múltiplos candidatos em lote agrupando até `llm_batch_size` candidatos em uma única chamada de prompt LLM.
        
        `candidates_data` é uma lista de dicionários contendo:
          - "id": str ou int (ID único do candidato)
          - "title": Optional[str]
          - "description": Optional[str]
          - "valor": Optional[float]
          - "metadata_dict": Optional[Dict[str, Any]] (opcional)

        Retorna um dicionário mapeando `str(candidate_id)` para `ResultadoTriagem`.
        Possui fallback automático para `avaliar_candidato_single` caso um lote falhe ou omita algum candidato.
        """
        contexto = rag_conhecimento.obter_contexto()
        sinonimos_str = ", ".join(criterios.sinonimos_tecnicos) if criterios.sinonimos_tecnicos else "Nenhum"
        tipo_val = criterios.tipo_classificacao.value if hasattr(criterios.tipo_classificacao, 'value') else int(criterios.tipo_classificacao)

        chain_batch = (
            self.prompt_triagem_batch | self.llm.bind(reasoning_effort=reasoning_effort) | parser_triagem_batch
            if reasoning_effort
            else self.chain_triagem_batch
        )

        resultados_map: Dict[str, ResultadoTriagem] = {}
        batch_size = max(1, llm_batch_size)

        for i in range(0, len(candidates_data), batch_size):
            chunk = candidates_data[i:i + batch_size]
            chunk_map: Dict[str, Dict[str, Any]] = {}
            prompt_candidatos_lines = []

            for cand_dict in chunk:
                cand_id = str(cand_dict.get("id"))
                chunk_map[cand_id] = cand_dict
                
                candidate_title = cand_dict.get("title")
                candidate_description = cand_dict.get("description")
                candidate_valor = cand_dict.get("valor")
                metadata_dict = cand_dict.get("metadata_dict")

                descricao_full = candidate_description or candidate_title or "Sem descrição"
                resumo_itens = _format_item_summary(
                    metadata_dict,
                    objeto_referencia=criterios.objeto,
                    sinonimos=criterios.sinonimos_tecnicos,
                    max_k=7
                )
                if resumo_itens:
                    descricao_full += f" | ITENS DO EDITAL: {resumo_itens}"

                valor_str = str(candidate_valor) if candidate_valor is not None else "Não Informado"

                prompt_candidatos_lines.append(
                    f"- CANDIDATO ID: {cand_id}\n"
                    f"  Objeto da Licitação: {descricao_full}\n"
                    f"  Valor Estimado: R$ {valor_str}\n"
                )

            candidatos_lote_str = "\n".join(prompt_candidatos_lines)

            try:
                logger.info(f"[triage_batch] Enviando lote LLM de {len(chunk)} candidatos (IDs: {list(chunk_map.keys())})...")
                res_batch: ResultadoTriagemBatch = chain_batch.invoke({
                    "contexto_base_conhecimento": contexto,
                    "objeto_referencia": criterios.objeto,
                    "sinonimos_tecnicos": sinonimos_str,
                    "tipo_classificacao": tipo_val,
                    "criterio_completo": criterios.criterio_completo or "Não especificado",
                    "criterio_parcial": criterios.criterio_parcial or "Não especificado",
                    "candidatos_lote": candidatos_lote_str
                })

                if res_batch and getattr(res_batch, "avaliacoes", None):
                    for item in res_batch.avaliacoes:
                        cid = str(item.candidate_id)
                        if cid in chunk_map:
                            resultados_map[cid] = ResultadoTriagem(
                                analysis=item.triagem_justificativa,
                                resultado=item.triagem_resultado
                            )

            except Exception as e:
                logger.warning(f"[triage_batch] Falha na chamada em lote LLM para os candidatos {list(chunk_map.keys())}: {e}. Acionando fallback individual...")

            # Fallback individual para qualquer candidato não retornado pelo lote LLM
            for cand_id, cand_dict in chunk_map.items():
                if cand_id not in resultados_map:
                    logger.info(f"[triage_batch] Fallback individual acionado para o candidato ID: {cand_id}")
                    try:
                        res_single = self.avaliar_candidato_single(
                            criterios=criterios,
                            candidate_title=cand_dict.get("title"),
                            candidate_description=cand_dict.get("description"),
                            candidate_valor=cand_dict.get("valor"),
                            metadata_dict=cand_dict.get("metadata_dict"),
                            reasoning_effort=reasoning_effort
                        )
                        resultados_map[cand_id] = res_single
                    except Exception as fallback_err:
                        logger.error(f"[triage_batch] Erro no fallback individual para candidato {cand_id}: {fallback_err}")

        return resultados_map

    def avaliar_candidatos(
        self,
        criterios: CriteriosBusca,
        candidatos: List[ContratacaoPNCP],
        thread_id: Optional[str] = None,
        already_evaluated_ids: Optional[Set[str]] = None,
        reasoning_effort: Optional[str] = None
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
        
        chain = (
            self.prompt_triagem | self.llm.bind(reasoning_effort=reasoning_effort) | parser_triagem
            if reasoning_effort
            else self.chain_triagem
        )

        total_items = len(candidatos)
        for idx, candidato in enumerate(candidatos):

            # Skip already-evaluated candidates on resume
            if already_evaluated_ids and candidato.numero_controle_pncp in already_evaluated_ids:
                logger.debug(f"[triage] Skipping already-evaluated candidate: {candidato.numero_controle_pncp}")
                continue

            # Invoca o LLM para classificar cada candidato
            avaliacao: ResultadoTriagem = chain.invoke({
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
                "triagem_ia": avaliacao.model_dump(by_alias=True)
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
