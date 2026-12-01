import os
import io
import json
import logging
from datetime import datetime
from typing import List, Dict, Any, Optional, TYPE_CHECKING
from xml.sax.saxutils import escape

from sqlalchemy.orm import Session
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter

from reportlab.lib.pagesizes import letter, A4
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, HRFlowable

from app.db.workspace_models import Workspace, WorkspaceCandidate
from app.db.candidate_decision_models import CandidateDecisionState
from app.db.price_evidence_models import FrozenPriceObservation
from app.services.candidate_decision_service import CandidateDecisionService
from app.services.price_evidence_service import (
    PRICE_METHODOLOGICAL_GROUP_LABELS,
    PriceEvidenceService,
)
from app.workspace_core.referential import ReferentialRevisionService
from app.price_research.search_state import PriceSearchState

logger = logging.getLogger(__name__)

if TYPE_CHECKING:
    from app.services.maestro_agent import MaestroAgentService


class ReportService:
    def __init__(
        self,
        maestro_service: Optional["MaestroAgentService"] = None,
        decision_service: Optional[CandidateDecisionService] = None,
        price_evidence_service: Optional[PriceEvidenceService] = None,
    ):
        self.maestro_service = maestro_service
        self.decision_service = decision_service or CandidateDecisionService()
        self.price_evidence_service = price_evidence_service or PriceEvidenceService()

    def _get_maestro_service(self):
        if self.maestro_service is None:
            from app.services.maestro_agent import MaestroAgentService

            self.maestro_service = MaestroAgentService()
        return self.maestro_service

    def compilar_dados_candidatos(
        self,
        db: Session,
        workspace_id: str,
        candidate_ids: Optional[List[int]] = None,
        frozen_report_id: Optional[str] = None,
        referential_revision: Optional[str] = None,
        estimated_supplement_authorized: bool = False,
        objective: str = "neutral",
        objective_threshold: Optional[float] = None,
        objective_referential_revision: Optional[str] = None,
        evidence_metric: Optional[str] = None,
        research_quantity: Optional[float] = None,
        reference_target_key: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Busca os candidatos do workspace e compila itens e citações/evidências.
        """
        frozen_price_report = None
        if frozen_report_id:
            frozen_price_rows = (
                db.query(FrozenPriceObservation)
                .filter_by(report_id=frozen_report_id)
                .first()
            )
            if frozen_price_rows is None:
                raise ValueError("Relatório congelado de preços não encontrado")
            frozen_price_report = self.price_evidence_service.get_frozen_sample(
                db, workspace_id, frozen_report_id
            )
            if (
                reference_target_key is not None
                and frozen_price_report.get("reference_target_key") != reference_target_key
            ):
                raise ValueError("reference_target_key não corresponde à amostra congelada")
            referential_revision = (
                referential_revision or frozen_price_report["referential_revision"]
            )

        query = db.query(WorkspaceCandidate).filter(WorkspaceCandidate.workspace_id == workspace_id)
        if candidate_ids:
            query = query.filter(WorkspaceCandidate.id.in_(candidate_ids))
            candidatos = query.all()
        else:
            all_candidates = query.all()
            states = {
                state.candidate_id: state
                for state in db.query(CandidateDecisionState)
                .filter_by(workspace_id=workspace_id)
                .all()
            }
            candidatos = []
            for candidate in all_candidates:
                state = states.get(candidate.id)
                disposition = self.decision_service.effective_user_disposition(
                    candidate, state
                )
                if disposition != "excluded":
                    candidatos.append(candidate)
        # A revisioned Price Evidence projection is the only source for the
        # price report. Candidate records contribute descriptive metadata only.
        revision = referential_revision or self.price_evidence_service.latest_referential_revision(db, workspace_id)
        observations = self.price_evidence_service.list_observations(db, workspace_id)
        if frozen_price_report is None:
            allowed_candidates = (
                set(candidate_ids)
                if candidate_ids is not None
                else {candidate.id for candidate in candidatos}
            )
            observations = [row for row in observations if row.candidate_id in allowed_candidates]

        if frozen_price_report is not None:
            evidence_projection = frozen_price_report.get("projection")
            if not evidence_projection:
                raise ValueError(
                    "Relatório congelado sem projeção estatística completa não é suportado"
                )
            frozen_key = frozen_price_report.get("reference_target_key")
            if frozen_key is not None:
                target = ReferentialRevisionService(self.decision_service).require_target(
                    db, workspace_id, frozen_price_report["referential_revision"], frozen_key
                )
                evidence_projection = {**evidence_projection, "reference_target": target}
            return self._compile_price_evidence_report(
                candidatos,
                evidence_projection,
                frozen_price_report=frozen_price_report,
            )

        if not revision:
            raise ValueError("Relatório de preços exige uma revisão referencial ativa")
        if reference_target_key is None:
            raise ValueError("Relatório atual exige reference_target_key confirmado")

        target = ReferentialRevisionService(self.decision_service).require_target(
            db, workspace_id, revision, reference_target_key
        )
        if not target.get("included", True):
            raise ValueError("O alvo não participa da pesquisa confirmada")
        # Current reports derive policy state exclusively from persisted domain
        # state. Caller-provided fallbacks/quantities are compatibility inputs,
        # never authority.
        research_quantity = target.get("quantity")
        estimated_supplement_authorized = PriceSearchState.estimated_supplement_authorized(
            db, workspace_id, revision, reference_target_key
        )

        evidence_projection = self.price_evidence_service.report_projection(
            db,
            workspace_id,
            referential_revision=revision,
            estimated_supplement_authorized=estimated_supplement_authorized,
            objective=objective,
            objective_threshold=objective_threshold,
            objective_referential_revision=objective_referential_revision,
            metric=evidence_metric,
            candidate_ids=allowed_candidates,
            research_quantity=research_quantity,
            reference_target_key=reference_target_key,
        )
        evidence_projection["reference_target"] = target
        return self._compile_price_evidence_report(
            candidatos,
            evidence_projection,
        )

    def _compile_price_evidence_report(
        self,
        candidatos: List[Any],
        projection: Dict[str, Any],
        *,
        frozen_price_report: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Adapt ledger rows to the existing report/export contract.

        This adapter intentionally has no fallback to candidate prices.  A
        candidate can provide context and document metadata, but only the
        immutable observation plus its revisioned assessment can contribute a
        value or citation to a report.
        """
        candidate_by_id = {candidate.id: candidate for candidate in candidatos}
        itens_tabela: list[dict[str, Any]] = []
        evidencias: list[dict[str, Any]] = []
        for item in projection.get("observations", []):
            observation = item.get("observation", item)
            assessment = item.get("assessment", {})
            transformation = item.get("transformation")
            candidate_id = observation.get("candidate_id")
            candidate = candidate_by_id.get(candidate_id)
            unit_price = observation.get("unit_price")
            total_price = observation.get("total_price")
            collected_price = (
                transformation.get("source_value") if transformation else None
            )
            if collected_price is None:
                collected_price = unit_price if unit_price is not None else total_price
            comparable_price = item.get("comparable_value")
            source_unit = item.get("source_unit") or observation.get("unit")
            comparable_unit = item.get("comparable_unit") or observation.get("unit")
            item_row = {
                "candidate_id": candidate_id,
                "observation_id": observation.get("id") or item.get("observation_id"),
                "source_identity": observation.get("source_identity"),
                "source_document_id": observation.get("source_document_id"),
                "source_document_name": observation.get("source_document_name"),
                "numero_controle_pncp": getattr(candidate, "numero_controle_pncp", None),
                "title": getattr(candidate, "title", None) or observation.get("description"),
                "numero_item_original": observation.get("item_key"),
                "descricao_item": observation.get("description"),
                "orgao_nome": getattr(candidate, "orgao_nome", None) or "Órgão Não Informado",
                "uf": getattr(candidate, "uf", None) or "BR",
                "data_publicacao": getattr(candidate, "data_publicacao", None) or "",
                "tipo_documento": getattr(candidate, "tipo_documento", None) or observation.get("source_kind") or "evidence",
                "valor_estimado": None,
                "valor_unitario": unit_price,
                "valor_total": total_price,
                "preco_coletado": collected_price,
                "preco_comparavel": comparable_price,
                "quantidade": observation.get("quantity"),
                "unidade": comparable_unit,
                "unidade_coletada": source_unit,
                "unidade_comparavel": comparable_unit,
                "semantic_triage": "evidence",
                "compatibilidade_referencia": assessment.get("comparability_status", "unassessed"),
                "price_basis": observation.get("price_basis"),
                "price_origin": observation.get("price_origin"),
                "referential_revision": assessment.get("referential_revision"),
                "reference_target_key": assessment.get("reference_target_key"),
                "verification_state": observation.get("verification_state"),
                "evidence_status": assessment.get("comparability_status", "unassessed"),
                "report_visibility": assessment.get("report_visibility", "hidden"),
                "comparability_score": assessment.get("score"),
                "mismatches": assessment.get("mismatches", []),
                "price_basis_relation": assessment.get("price_basis_relation", "same_basis"),
                "methodological_group": item.get("methodological_group"),
                "price_basis_transformation": transformation,
                "transformation_source_value": (
                    transformation.get("source_value") if transformation else None
                ),
                "transformed_value": (
                    transformation.get("result") if transformation else None
                ),
                "transformation_formula": (
                    transformation.get("formula") if transformation else None
                ),
                "transformation_rationale": (
                    transformation.get("rationale") if transformation else None
                ),
                "transformation_evidence": (
                    transformation.get("evidence", []) if transformation else []
                ),
                "transformation_divisors": (
                    transformation.get("divisors", []) if transformation else []
                ),
                "transformation_source_value_field": (
                    transformation.get("source_value_field") if transformation else None
                ),
                # Regular projections explicitly mark the source-deduped
                # primary sample.  Do not infer primary membership from
                # eligibility: a second item from the same source is eligible
                # but must remain outside the distinct-source sample.
                "primary_sample": bool(item.get("primary_sample")),
            }
            itens_tabela.append(item_row)
            evidencias.append(
                {
                    "candidate_id": candidate_id,
                    "observation_id": item_row["observation_id"],
                    "source_identity": observation.get("source_identity"),
                    "reference_target_key": assessment.get("reference_target_key"),
                    "numero_controle_pncp": item_row["numero_controle_pncp"],
                    "orgao_nome": item_row["orgao_nome"],
                    "uf": item_row["uf"],
                    "documento_nome": observation.get("source_document_name")
                    or observation.get("source_reference")
                    or "Fonte não informada",
                    "source_reference": observation.get("source_reference"),
                    "source_url": observation.get("source_url"),
                    "trecho_citacao": observation.get("evidence_quote"),
                    "evidence_page": observation.get("evidence_page"),
                    "evidence_locator": observation.get("evidence_locator"),
                    "justificativa_compatibilidade": assessment.get("rationale"),
                    "similaridade_pct": assessment.get("score"),
                    "evidence_status": assessment.get("comparability_status", "unassessed"),
                    "price_basis": observation.get("price_basis"),
                    "price_origin": observation.get("price_origin"),
                    "verification_state": observation.get("verification_state"),
                    "methodological_group": item.get("methodological_group"),
                    "transformation_marker": "*" if transformation else None,
                    "transformation_formula": (
                        transformation.get("formula") if transformation else None
                    ),
                    "transformation_rationale": (
                        transformation.get("rationale") if transformation else None
                    ),
                    "transformation_evidence": (
                        transformation.get("evidence", []) if transformation else []
                    ),
                }
            )
        return {
            "candidatos": candidatos,
            "itens_tabela": itens_tabela,
            "evidencias_citacoes": evidencias,
            "frozen_price_report": frozen_price_report,
            "price_evidence": projection,
        }

    async def gerar_sintese_maestro(
        self,
        descricao_necessidade: str,
        estatisticas: Dict[str, Any],
        itens_tabela: List[Dict[str, Any]],
        evidencias: List[Dict[str, Any]],
        observacoes_usuario: Optional[str] = None,
        objective: str = "neutral",
        objective_threshold: Optional[float] = None,
        sensitivity_analysis: Optional[Dict[str, Any]] = None,
        limitation: Optional[str] = None,
        research_quantity: Optional[float] = None,
        estimated_total: Optional[float] = None,
    ) -> Dict[str, Any]:
        """
        Executa o Maestro LLM para produzir a síntese executiva e o parecer técnico auditável.
        """
        factual = self._factual_narrative(descricao_necessidade, estatisticas, limitation)
        # A limited working sample has a factual outcome, never an automatic
        # approval from prose. Its table is useful even without remote synthesis.
        if limitation:
            return factual
        from app.services.maestro_agent import _load_skill_prompt

        prompt_skill = _load_skill_prompt("gerar_relatorio")
        if not prompt_skill:
            prompt_skill = "Você é o Orquestrador de Pesquisa de Mercado (Art. 23, Lei 14.133/2021)."

        resumo_amostras = []
        for it in itens_tabela[:10]:
            relation = it.get("price_basis_relation") or "same_basis"
            collected_value = it.get("preco_coletado")
            comparable_value = it.get("preco_comparavel")
            collected_fmt = (
                f"R$ {collected_value:,.2f}" if collected_value is not None else "n/a"
            )
            comparable_fmt = (
                f"R$ {comparable_value:,.2f}" if comparable_value is not None else "n/a"
            )
            source_unit = it.get("unidade_coletada") or "n/a"
            comparable_unit = it.get("unidade_comparavel") or "n/a"
            comparability = it.get("comparability_score")
            score_fmt = (
                f"Comparabilidade: {comparability:.1f}"
                if comparability is not None
                else "Comparabilidade: n/a"
            )
            resumo_amostras.append(
                f"- Órgão: {it['orgao_nome']} ({it['uf']}) | PNCP: {it.get('numero_controle_pncp') or 'n/a'} | "
                f"Item: {it.get('numero_item_original') or 'n/a'} | Descrição: {it.get('descricao_item') or 'n/a'} | "
                f"Fonte: {it.get('source_identity') or 'n/a'} | Relação de base: {relation} | "
                f"Preço coletado: {collected_fmt} / {source_unit} | "
                f"Preço comparável: {comparable_fmt} / {comparable_unit} | {score_fmt}"
            )

        evidence_rows = list(itens_tabela)
        homologated_rows = [
            item for item in evidence_rows if item.get("price_basis") == "homologated"
        ]
        estimated_rows = [
            item for item in evidence_rows if item.get("price_basis") == "estimated"
        ]

        contexto_prompt = f"""
{prompt_skill}

# NECESSIDADE / OBJETO DA PESQUISA
{descricao_necessidade}

# QUADRO ESTATÍSTICO APURADO (ART. 23)
- Medida estatística: preço unitário na base de comparação.
- Amostras Válidas: {estatisticas.get('quantidade_amostras')}
- Média Aritmética: R$ {estatisticas.get('media'):,.2f}
- Mediana (P50): R$ {estatisticas.get('mediana'):,.2f}
- Percentil 25 (P25): R$ {estatisticas.get('percentil_25'):,.2f}
- Percentil 75 (P75): R$ {estatisticas.get('percentil_75'):,.2f}
- Desvio Padrão: R$ {estatisticas.get('desvio_padrao'):,.2f}
- Métrica Escolhida pelo Usuário: {estatisticas.get('metrica_referencia', 'mediana').upper()}
- Valor de Referência Adotado: R$ {estatisticas.get('referencia_recomendada'):,.2f}
- Quantidade requerida da pesquisa: {research_quantity if research_quantity is not None else 'não informada'}
- Valor total estimado da pesquisa: {f'R$ {estimated_total:,.2f}' if estimated_total is not None else 'não calculado'}

# POLÍTICA DE EVIDÊNCIA AUDITÁVEL
- Linhas de observações revisionadas: {len(evidence_rows)} (homologadas: {len(homologated_rows)}, estimadas publicadas: {len(estimated_rows)}).
- Observações parciais permanecem visíveis, mas não integram a amostra primária sem promoção explícita.
- Valores globais só entram nas estatísticas após transformação auditável para preço unitário; valores convertidos só entram quando admitidos conforme a revisão do referencial.
- Preserve no texto a diferença entre "Preço coletado" (fonte) e "Preço comparável" (base unitária normalizada); não resuma ambos em um único campo "Valor".
- Objetivo de pesquisa: {objective}; métrica enfatizada: {estatisticas.get('metrica_referencia', 'mediana')}.
- Limitação da amostra: {limitation or 'nenhuma'}.
- Sensibilidade: {json.dumps(sensitivity_analysis or {}, ensure_ascii=False, default=str)}.

# AMOSTRA DOS CANDIDATOS SELECIONADOS
{chr(10).join(resumo_amostras)}

# OBSERVAÇÕES ADICIONAIS DO USUÁRIO
{observacoes_usuario or "Nenhuma observação adicional fornecida."}

# TAREFA
Responda ESTRITAMENTE em formato JSON com as chaves:
1. "sintese_executiva": texto resumido (2-3 parágrafos) apresentando a pesquisa e a amplitude da amostragem.
2. "parecer_tecnico_auditavel": descrição factual do cálculo e de suas limitações. Não aprove a pesquisa, ateste exequibilidade ou ofereça garantias jurídicas/orçamentárias. A validação técnica depende de revisão humana.
3. "boas_praticas_alertas": lista de strings contendo 3 a 5 recomendações práticas ou alertas de risco (ex: variação de preços entre UFs, regimes de execução).
"""

        try:
            raw_res = await self._get_maestro_service().llm.ainvoke(contexto_prompt)
            if hasattr(raw_res, "content"):
                res_str = str(raw_res.content)
            else:
                res_str = str(raw_res)

            clean_str = res_str.strip()
            if clean_str.startswith("```"):
                lines = clean_str.splitlines()
                if lines[0].startswith("```"):
                    lines = lines[1:]
                if lines and lines[-1].startswith("```"):
                    lines = lines[:-1]
                clean_str = "\n".join(lines).strip()

            parsed = json.loads(clean_str)
            if not isinstance(parsed, dict):
                raise ValueError("síntese auxiliar deve ser um objeto JSON")

            executive_summary = parsed.get("sintese_executiva")
            if not isinstance(executive_summary, str) or not executive_summary.strip():
                executive_summary = factual["sintese_executiva"]

            alerts = parsed.get("boas_praticas_alertas")
            if not isinstance(alerts, list) or not all(
                isinstance(item, str) and item.strip() for item in alerts
            ):
                alerts = factual["boas_praticas_alertas"]
            return {
                "sintese_executiva": executive_summary,
                "parecer_tecnico_auditavel": factual["parecer_tecnico_auditavel"],
                "boas_praticas_alertas": alerts,
            }
        except Exception as e:
            logger.warning(f"Erro ao chamar LLM para parecer do relatório: {e}. Usando texto determinístico fallback.")
            return factual

    @staticmethod
    def _factual_narrative(
        description: str, statistics: Dict[str, Any], limitation: Optional[str],
    ) -> Dict[str, Any]:
        count = statistics.get("quantidade_amostras", 0)
        value = float(statistics.get("referencia_recomendada") or 0)
        metric = statistics.get("metrica_referencia", "mediana")
        status = limitation or "A meta de coleta é avaliada no quadro de acompanhamento da amostra."
        return {
            "sintese_executiva": (
                f"Relatório de trabalho para '{description}', com {count} observações na "
                f"estatística primária. {status}"
            ),
            "parecer_tecnico_auditavel": (
                f"O cálculo unitário da amostra resulta em R$ {value:,.2f} ({metric}). "
                f"{status} O valor calculado é uma referência de trabalho sujeita à revisão "
                "técnica das fontes, bases comerciais e limitações registradas. "
                "A validação da pesquisa e da adequação ao caso cabe ao responsável."
            ),
            "boas_praticas_alertas": [
                status,
                "Conferir as fontes, exclusões e transformações antes de adotar a referência.",
            ],
        }

    async def obter_dados_relatorio_consolidado(
        self,
        db: Session,
        workspace_id: str,
        candidate_ids: Optional[List[int]] = None,
        metrica_ref: str = "mediana",
        observacoes_usuario: Optional[str] = None,
        frozen_report_id: Optional[str] = None,
        referential_revision: Optional[str] = None,
        estimated_supplement_authorized: bool = False,
        objective: str = "neutral",
        objective_threshold: Optional[float] = None,
        objective_referential_revision: Optional[str] = None,
        research_quantity: Optional[float] = None,
        reference_target_key: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Compila todos os dados, realiza os cálculos determinísticos e obtém a análise do Maestro LLM.
        """
        ws = db.query(Workspace).filter_by(id=workspace_id).first()
        if not ws:
            raise ValueError(f"Workspace {workspace_id} não encontrado.")
        descricao_necessidade = ws.descricao_necessidade

        dados_compilados = self.compilar_dados_candidatos(
            db,
            workspace_id,
            candidate_ids,
            frozen_report_id=frozen_report_id,
            referential_revision=referential_revision,
            estimated_supplement_authorized=estimated_supplement_authorized,
            objective=objective,
            objective_threshold=objective_threshold,
            objective_referential_revision=objective_referential_revision,
            # Directional objectives choose their documented estimator.  The
            # neutral workflow preserves the caller's explicit mean/median
            # selection.
            evidence_metric=metrica_ref if objective == "neutral" else None,
            research_quantity=research_quantity,
            reference_target_key=reference_target_key,
        )
        price_projection = dados_compilados.get("price_evidence") or {}
        target = price_projection.get("reference_target")
        if target is not None:
            descricao_necessidade = target["description"]
        estatisticas = price_projection.get("primary_statistics")
        if not estatisticas:
            raise ValueError(
                "Relatório de preços exige uma projeção estatística revisionada e tipada"
            )

        # Everything needed by the remote synthesis is now an in-memory
        # snapshot. Do not hold an ORM transaction across inference.
        if db.in_transaction():
            db.rollback()

        try:
            sintese_llm = await self.gerar_sintese_maestro(
                descricao_necessidade=descricao_necessidade,
                estatisticas=estatisticas,
                itens_tabela=dados_compilados["itens_tabela"],
                evidencias=dados_compilados["evidencias_citacoes"],
                observacoes_usuario=observacoes_usuario,
                objective=price_projection.get("objective", objective),
                objective_threshold=price_projection.get("objective_threshold", objective_threshold),
                sensitivity_analysis=price_projection.get("sensitivity_analysis"),
                limitation=price_projection.get("limitation"),
                research_quantity=price_projection.get("research_quantity"),
                estimated_total=price_projection.get("estimated_total"),
            )
        except Exception as exc:
            logger.warning("Síntese auxiliar indisponível: %s", exc)
            sintese_llm = self._factual_narrative(
                descricao_necessidade, estatisticas, price_projection.get("limitation")
            )

        collection = price_projection.get("collection") or {}
        research_result = (
            "insufficient_sample" if collection.get("below_minimum") or collection.get("minimum_met") is False
            else "minimum_with_limitation" if collection.get("limitation_required") or price_projection.get("limitation")
            else "target_met" if collection.get("target_met")
            else "in_progress"
        )
        # A caller-supplied auxiliary narrative cannot change the canonical
        # collection outcome, even when a different synthesis adapter is used.
        factual = self._factual_narrative(descricao_necessidade, estatisticas, price_projection.get("limitation"))
        if research_result in {"insufficient_sample", "minimum_with_limitation"}:
            sintese_llm = factual

        relatorio_payload = {
            "workspace_id": workspace_id,
            "descricao_necessidade": descricao_necessidade,
            "data_geracao": datetime.utcnow().strftime("%d/%m/%Y %H:%M:%S"),
            "estatisticas": estatisticas,
            "referential_revision": collection.get("referential_revision"),
            "reference_target_key": price_projection.get("reference_target_key"),
            "reference_target": target,
            "research_unit": (target or {}).get("unit"),
            "research_result": research_result,
            "research_quantity": price_projection.get("research_quantity"),
            "estimated_total": price_projection.get("estimated_total"),
            "sintese_executiva": sintese_llm["sintese_executiva"],
            "parecer_tecnico_auditavel": factual["parecer_tecnico_auditavel"],
            "boas_praticas_alertas": sintese_llm["boas_praticas_alertas"],
            "itens_tabela": dados_compilados["itens_tabela"],
            "evidencias_citacoes": dados_compilados["evidencias_citacoes"],
            "observacoes_usuario": observacoes_usuario or "",
            "price_evidence": dados_compilados.get("price_evidence"),
            "collection": (
                dados_compilados.get("price_evidence") or {}
            ).get("collection"),
            "objective": (dados_compilados.get("price_evidence") or {}).get(
                "objective", objective
            ),
            "objective_threshold": (dados_compilados.get("price_evidence") or {}).get(
                "objective_threshold", objective_threshold
            ),
            "estimator": (dados_compilados.get("price_evidence") or {}).get(
                "estimator", metrica_ref
            ),
            "limitation": (dados_compilados.get("price_evidence") or {}).get(
                "limitation"
            ),
            "sensitivity_analysis": (dados_compilados.get("price_evidence") or {}).get(
                "sensitivity_analysis", {}
            ),
        }
        if dados_compilados.get("frozen_price_report"):
            frozen = dados_compilados["frozen_price_report"]
            relatorio_payload["frozen_price_report"] = {
                "report_id": frozen["report_id"],
                "sample_hash": frozen["sample_hash"],
                "referential_revision": frozen["referential_revision"],
                "entries": frozen["entries"],
            }

        return relatorio_payload

    def gerar_planilha_excel(self, relatorio_data: Dict[str, Any]) -> io.BytesIO:
        """
        Gera um arquivo Excel (.xlsx) estruturado em 2 abas estilizadas com openpyxl.
        - Aba 1: Resumo & Estatísticas
        - Aba 2: Detalhamento dos Preços

        Citações, notas de transformação e referências ficam ao final da aba de
        detalhamento para evitar uma terceira aba apenas de apontadores.
        """
        wb = Workbook()
        
        # Define Estilos
        fill_header = PatternFill(start_color="1E293B", end_color="1E293B", fill_type="solid") # Dark slate
        font_header = Font(name="Arial", size=11, bold=True, color="FFFFFF")
        
        fill_subheader = PatternFill(start_color="0F766E", end_color="0F766E", fill_type="solid") # Teal dark
        font_subheader = Font(name="Arial", size=10, bold=True, color="FFFFFF")
        
        font_title = Font(name="Arial", size=14, bold=True, color="1E293B")
        font_normal = Font(name="Arial", size=10, color="334155")
        font_bold = Font(name="Arial", size=10, bold=True, color="1E293B")
        
        align_left = Alignment(horizontal="left", vertical="center", wrap_text=True)
        align_right = Alignment(horizontal="right", vertical="center")
        align_center = Alignment(horizontal="center", vertical="center")
        
        thin_border_side = Side(border_style="thin", color="CBD5E1")
        thin_border = Border(left=thin_border_side, right=thin_border_side, top=thin_border_side, bottom=thin_border_side)

        # ----------------------------------------------------
        # ABA 1: RESUMO & ESTATÍSTICAS
        # ----------------------------------------------------
        ws1 = wb.active
        ws1.title = "Resumo & Estatísticas"
        ws1.views.sheetView[0].showGridLines = True

        ws1.merge_cells("A1:G1")
        ws1["A1"] = "RELATÓRIO DE PESQUISA DE MERCADO — ART. 23 (LEI 14.133/2021)"
        ws1["A1"].font = font_title
        ws1["A1"].alignment = align_left

        ws1["A3"] = "Objeto da Pesquisa:"
        ws1["A3"].font = font_bold
        ws1.merge_cells("B3:G3")
        ws1["B3"] = relatorio_data.get("descricao_necessidade", "")
        ws1["B3"].font = font_normal

        ws1["A4"] = "Data de Geracao:"
        ws1["A4"].font = font_bold
        ws1["B4"] = relatorio_data.get("data_geracao", "")
        ws1["B4"].font = font_normal

        # Tabela Estatística Art. 23
        ws1.cell(row=6, column=1, value="MÉTRICA ESTATÍSTICA (ART. 23)").fill = fill_subheader
        ws1.cell(row=6, column=1).font = font_subheader
        ws1.merge_cells("A6:C6")

        ws1.cell(row=6, column=4, value="VALOR APURADO (R$)").fill = fill_subheader
        ws1.cell(row=6, column=4).font = font_subheader
        ws1.merge_cells("D6:E6")

        stats = relatorio_data.get("estatisticas", {})
        stat_rows = [
            ("Amostras Válidas Analisadas", stats.get("quantidade_amostras"), False),
            ("Média Aritmética", stats.get("media"), True),
            ("Mediana (P50)", stats.get("mediana"), True),
            ("Percentil 25 (P25)", stats.get("percentil_25"), True),
            ("Percentil 75 (P75)", stats.get("percentil_75"), True),
            ("Desvio Padrão", stats.get("desvio_padrao"), True),
            ("Valor Mínimo Identificado", stats.get("minimo"), True),
            ("Valor Máximo Identificado", stats.get("maximo"), True),
            (f"PREÇO DE REFERÊNCIA ADOTADO ({stats.get('metrica_referencia', 'mediana').upper()})", stats.get("referencia_recomendada"), True),
        ]
        if relatorio_data.get("research_quantity") is not None:
            stat_rows.append(
                ("Quantidade requerida da pesquisa", relatorio_data.get("research_quantity"), False)
            )
        if relatorio_data.get("estimated_total") is not None:
            stat_rows.append(
                ("VALOR TOTAL ESTIMADO DA PESQUISA", relatorio_data.get("estimated_total"), True)
            )
        target = relatorio_data.get("reference_target")
        if target:
            stat_rows.extend([
                ("Chave do alvo confirmado", target["key"], False),
                ("Unidade do alvo", target.get("unit") or "Não informada", False),
            ])
        collection = relatorio_data.get("collection") or {}
        if collection:
            stat_rows.extend([
                ("Fontes distintas na amostra", collection.get("distinct_sources"), False),
                ("Mínimo de coleta", collection.get("minimum_direct_observations"), False),
                ("Meta de coleta", collection.get("target_direct_observations"), False),
            ])
        if relatorio_data.get("limitation"):
            stat_rows.append(("Limitação da amostra", relatorio_data["limitation"], False))

        row_idx = 7
        for label, val, is_currency in stat_rows:
            ws1.cell(row=row_idx, column=1, value=label).font = font_bold if "REFERÊNCIA" in label else font_normal
            ws1.merge_cells(start_row=row_idx, start_column=1, end_row=row_idx, end_column=3)
            
            c_val = ws1.cell(row=row_idx, column=4, value=val)
            c_val.font = font_bold if "REFERÊNCIA" in label else font_normal
            c_val.alignment = align_right
            if isinstance(val, str):
                c_val.alignment = align_left
                ws1.row_dimensions[row_idx].height = max(30, 15 * (len(val) // 40 + 1))
            ws1.merge_cells(start_row=row_idx, start_column=4, end_row=row_idx, end_column=5)

            if is_currency:
                c_val.number_format = 'R$ #,##0.00'

            for col in range(1, 6):
                ws1.cell(row=row_idx, column=col).border = thin_border
            row_idx += 1

        # Síntese Executiva & Parecer
        row_idx += 1
        ws1.cell(row=row_idx, column=1, value="SÍNTESE EXECUTIVA DO MAESTRO LLM").fill = fill_header
        ws1.cell(row=row_idx, column=1).font = font_header
        ws1.merge_cells(start_row=row_idx, start_column=1, end_row=row_idx, end_column=7)
        row_idx += 1

        ws1.cell(row=row_idx, column=1, value=relatorio_data.get("sintese_executiva", "")).font = font_normal
        ws1.cell(row=row_idx, column=1).alignment = align_left
        ws1.merge_cells(start_row=row_idx, start_column=1, end_row=row_idx+2, end_column=7)
        row_idx += 4

        ws1.cell(row=row_idx, column=1, value="PARECER TÉCNICO AUDITÁVEL (ART. 23)").fill = fill_header
        ws1.cell(row=row_idx, column=1).font = font_header
        ws1.merge_cells(start_row=row_idx, start_column=1, end_row=row_idx, end_column=7)
        row_idx += 1

        ws1.cell(row=row_idx, column=1, value=relatorio_data.get("parecer_tecnico_auditavel", "")).font = font_normal
        ws1.cell(row=row_idx, column=1).alignment = align_left
        ws1.merge_cells(start_row=row_idx, start_column=1, end_row=row_idx+2, end_column=7)

        # Auto-width
        ws1.column_dimensions['A'].width = 32
        ws1.column_dimensions['B'].width = 25
        ws1.column_dimensions['C'].width = 20
        ws1.column_dimensions['D'].width = 25
        ws1.column_dimensions['E'].width = 20

        # ----------------------------------------------------
        # ABA 2: DETALHAMENTO DOS PREÇOS
        # ----------------------------------------------------
        ws2 = wb.create_sheet(title="Detalhamento dos Preços")
        ws2.views.sheetView[0].showGridLines = True

        headers_aba2 = [
            "Nº PNCP / Ata", "Órgão / Ente", "UF", "Nº item original",
            "Descrição", "Unidade coletada", "Unidade comparável", "Quantidade",
            "Preço coletado", "Preço comparável", "Comparabilidade (%)",
            "Grupo Metodológico", "Fórmula / Razão", "Admissão Estatística",
            "Data Publicação", "Tipo", "Documento / Fonte"
        ]

        def write_headers(row: int) -> None:
            for col_idx, h in enumerate(headers_aba2, 1):
                cell = ws2.cell(row=row, column=col_idx, value=h)
                cell.fill = fill_header
                cell.font = font_header
                cell.alignment = align_center

        def write_price_row(item: Dict[str, Any], row: int) -> None:
            ws2.cell(row=row, column=1, value=item.get("numero_controle_pncp")).alignment = align_center
            ws2.cell(row=row, column=2, value=item.get("orgao_nome")).alignment = align_left
            ws2.cell(row=row, column=3, value=item.get("uf")).alignment = align_center
            ws2.cell(row=row, column=4, value=item.get("numero_item_original")).alignment = align_center
            ws2.cell(row=row, column=5, value=item.get("descricao_item")).alignment = align_left
            ws2.cell(row=row, column=6, value=item.get("unidade_coletada")).alignment = align_center
            ws2.cell(row=row, column=7, value=item.get("unidade_comparavel")).alignment = align_center
            ws2.cell(row=row, column=8, value=item.get("quantidade")).alignment = align_right

            c_collected = ws2.cell(row=row, column=9, value=item.get("preco_coletado"))
            c_collected.number_format = 'R$ #,##0.00'
            c_collected.alignment = align_right

            transformation = item.get("price_basis_transformation") or {}
            if transformation:
                excel_formula = f"=I{row}"
                for divisor in item.get("transformation_divisors", []):
                    excel_formula += f"/{divisor.get('value')}"
                c_comparable = ws2.cell(row=row, column=10, value=excel_formula)
            else:
                c_comparable = ws2.cell(
                    row=row,
                    column=10,
                    value=item.get("preco_comparavel"),
                )
            c_comparable.number_format = 'R$ #,##0.00'
            c_comparable.alignment = align_right
            
            comparability_score = item.get("comparability_score")
            c_score = ws2.cell(
                row=row,
                column=11,
                value=(
                    float(comparability_score)
                    if comparability_score is not None
                    else None
                ),
            )
            c_score.number_format = '0.0"%"'
            c_score.alignment = align_center
            group_key = item.get("methodological_group")
            ws2.cell(
                row=row,
                column=12,
                value=PRICE_METHODOLOGICAL_GROUP_LABELS.get(group_key, group_key),
            ).alignment = align_center
            if transformation:
                ws2.cell(
                    row=row,
                    column=13,
                    value=(
                        f"{item.get('transformation_formula')} — "
                        f"{item.get('transformation_rationale')}"
                    ),
                ).alignment = align_left
                ws2.cell(
                    row=row,
                    column=14,
                    value=transformation.get("statistical_admission_state"),
                ).alignment = align_center
            else:
                ws2.cell(
                    row=row,
                    column=14,
                    value=("incluído" if item.get("primary_sample") else "fora da amostra primária"),
                ).alignment = align_center
            ws2.cell(row=row, column=15, value=item.get("data_publicacao")).alignment = align_center
            ws2.cell(
                row=row,
                column=16,
                value=(item.get("tipo_documento") or "").upper(),
            ).alignment = align_center
            ws2.cell(
                row=row,
                column=17,
                value=item.get("source_document_name") or item.get("source_identity"),
            ).alignment = align_left

            for c in range(1, 18):
                ws2.cell(row=row, column=c).border = thin_border
                ws2.cell(row=row, column=c).font = font_normal

        items = list(relatorio_data.get("itens_tabela", []))
        group_labels = {
            key: label.upper()
            for key, label in PRICE_METHODOLOGICAL_GROUP_LABELS.items()
        }
        grouped_mode = any(item.get("methodological_group") in group_labels for item in items)

        if grouped_mode:
            row_idx = 1
            grouped_ids: set[int] = set()
            for group_key, group_label in group_labels.items():
                group_items = [
                    item for item in items if item.get("methodological_group") == group_key
                ]
                if not group_items:
                    continue
                ws2.cell(row=row_idx, column=1, value=group_label).fill = fill_subheader
                ws2.cell(row=row_idx, column=1).font = font_subheader
                ws2.merge_cells(start_row=row_idx, start_column=1, end_row=row_idx, end_column=17)
                row_idx += 1
                write_headers(row_idx)
                row_idx += 1
                for item in group_items:
                    grouped_ids.add(id(item))
                    write_price_row(item, row_idx)
                    row_idx += 1
                row_idx += 1

            ungrouped = [item for item in items if id(item) not in grouped_ids]
            if ungrouped:
                ws2.cell(row=row_idx, column=1, value="OUTRAS EVIDÊNCIAS / BASE NÃO DEFINIDA").fill = fill_subheader
                ws2.cell(row=row_idx, column=1).font = font_subheader
                ws2.merge_cells(start_row=row_idx, start_column=1, end_row=row_idx, end_column=17)
                row_idx += 1
                write_headers(row_idx)
                row_idx += 1
                for item in ungrouped:
                    write_price_row(item, row_idx)
                    row_idx += 1
        else:
            write_headers(1)
            row_idx = 2
            for item in items:
                write_price_row(item, row_idx)
                row_idx += 1

        for c in range(1, 18):
            ws2.column_dimensions[get_column_letter(c)].width = 18
        ws2.column_dimensions['B'].width = 30
        ws2.column_dimensions['E'].width = 45
        ws2.column_dimensions['M'].width = 45
        ws2.column_dimensions['Q'].width = 30

        # ----------------------------------------------------
        # REFERÊNCIAS E NOTAS — ao final da tabela, sem aba separada
        # ----------------------------------------------------
        row_idx += 1
        ws2.cell(row=row_idx, column=1, value="REFERÊNCIAS E NOTAS").fill = fill_subheader
        ws2.cell(row=row_idx, column=1).font = font_subheader
        ws2.merge_cells(start_row=row_idx, start_column=1, end_row=row_idx, end_column=17)
        row_idx += 1
        for ev in relatorio_data.get("evidencias_citacoes", []):
            reference = " — ".join(
                part
                for part in (
                    str(ev.get("numero_controle_pncp") or "").strip(),
                    f"{ev.get('orgao_nome')} ({ev.get('uf')})".strip(),
                    str(ev.get("documento_nome") or "").strip(),
                    (
                        f"p. {ev.get('evidence_page')}"
                        if ev.get("evidence_page") is not None
                        else ""
                    ),
                    str(ev.get("source_url") or ev.get("source_reference") or "").strip(),
                )
                if part
            )
            note_parts = [reference]
            if ev.get("trecho_citacao"):
                note_parts.append(str(ev.get("trecho_citacao")))
            if ev.get("transformation_formula"):
                note_parts.append(
                    f"* {ev.get('transformation_formula')} — "
                    f"{ev.get('transformation_rationale')}"
                )
                for evidence in ev.get("transformation_evidence", []):
                    locator = (
                        f"p. {evidence.get('page')}"
                        if evidence.get("page") is not None
                        else "trecho verificado"
                    )
                    note_parts.append(f"{locator}: {evidence.get('quote')}")
            note = "\n".join(part for part in note_parts if part)
            cell = ws2.cell(row=row_idx, column=1, value=note)
            cell.alignment = align_left
            cell.font = font_normal
            ws2.merge_cells(start_row=row_idx, start_column=1, end_row=row_idx, end_column=16)
            row_idx += 1

        output = io.BytesIO()
        wb.save(output)
        output.seek(0)
        return output

    def gerar_relatorio_pdf(self, relatorio_data: Dict[str, Any]) -> io.BytesIO:
        """
        Gera um relatório em PDF formatado usando ReportLab.
        """
        buffer = io.BytesIO()
        doc = SimpleDocTemplate(
            buffer,
            pagesize=A4,
            rightMargin=36,
            leftMargin=36,
            topMargin=36,
            bottomMargin=36
        )

        styles = getSampleStyleSheet()
        
        title_style = ParagraphStyle(
            'DocTitle',
            parent=styles['Heading1'],
            fontName='Helvetica-Bold',
            fontSize=16,
            leading=20,
            textColor=colors.HexColor('#1E293B'),
            spaceAfter=10
        )
        
        h2_style = ParagraphStyle(
            'SectionHeader',
            parent=styles['Heading2'],
            fontName='Helvetica-Bold',
            fontSize=12,
            leading=16,
            textColor=colors.HexColor('#0F766E'),
            spaceBefore=12,
            spaceAfter=6
        )
        
        body_style = ParagraphStyle(
            'Body',
            parent=styles['Normal'],
            fontName='Helvetica',
            fontSize=9,
            leading=13,
            textColor=colors.HexColor('#334155')
        )

        bold_style = ParagraphStyle(
            'BodyBold',
            parent=body_style,
            fontName='Helvetica-Bold'
        )

        table_header_style = ParagraphStyle(
            'TableHeader',
            parent=styles['Normal'],
            fontName='Helvetica-Bold',
            fontSize=8,
            leading=10,
            textColor=colors.white,
            alignment=1
        )

        table_cell_style = ParagraphStyle(
            'TableCell',
            parent=styles['Normal'],
            fontName='Helvetica',
            fontSize=8,
            leading=10,
            textColor=colors.HexColor('#1E293B')
        )

        elements = []

        # Título
        elements.append(Paragraph("RELATÓRIO DE PESQUISA DE MERCADO — ART. 23 (LEI 14.133/2021)", title_style))
        elements.append(HRFlowable(width="100%", thickness=2, color=colors.HexColor('#1E293B'), spaceAfter=10))

        # Objeto e Data
        elements.append(Paragraph(f"<b>Objeto da Pesquisa:</b> {relatorio_data.get('descricao_necessidade', '')}", body_style))
        elements.append(Paragraph(f"<b>Data de Emissão:</b> {relatorio_data.get('data_geracao', '')}", body_style))
        target = relatorio_data.get("reference_target")
        if target:
            elements.append(Paragraph(f"<b>Alvo confirmado:</b> {escape(target['key'])}", body_style))
            unit = target.get("unit") or "Não informada"
            elements.append(Paragraph(f"<b>Unidade do alvo:</b> {escape(str(unit))}", body_style))
        collection = relatorio_data.get("collection") or {}
        if collection:
            elements.append(Paragraph(
                f"<b>Fontes distintas:</b> {collection.get('distinct_sources')} · "
                f"<b>Mínimo de coleta:</b> {collection.get('minimum_direct_observations')} · "
                f"<b>Meta de coleta:</b> {collection.get('target_direct_observations')}",
                body_style,
            ))
        if relatorio_data.get("limitation"):
            elements.append(Paragraph(
                f"<b>Limitação da amostra:</b> {escape(relatorio_data['limitation'])}", body_style
            ))
        elements.append(Spacer(1, 10))

        # Quadro Estatístico
        elements.append(Paragraph("1. QUADRO ESTATÍSTICO APURADO", h2_style))

        stats = relatorio_data.get("estatisticas", {})
        ref_metrica = stats.get("metrica_referencia", "mediana").upper()

        stats_data = [
            [Paragraph("Métrica Estatística", table_header_style), Paragraph("Valor Apurado (R$)", table_header_style)],
            [Paragraph("Amostras Válidas Analisadas", table_cell_style), Paragraph(str(stats.get("quantidade_amostras", 0)), table_cell_style)],
            [Paragraph("Média Aritmética", table_cell_style), Paragraph(f"R$ {stats.get('media', 0):,.2f}", table_cell_style)],
            [Paragraph("Mediana (P50)", table_cell_style), Paragraph(f"R$ {stats.get('mediana', 0):,.2f}", table_cell_style)],
            [Paragraph("Percentil 25 (P25)", table_cell_style), Paragraph(f"R$ {stats.get('percentil_25', 0):,.2f}", table_cell_style)],
            [Paragraph("Percentil 75 (P75)", table_cell_style), Paragraph(f"R$ {stats.get('percentil_75', 0):,.2f}", table_cell_style)],
            [Paragraph("Desvio Padrão", table_cell_style), Paragraph(f"R$ {stats.get('desvio_padrao', 0):,.2f}", table_cell_style)],
            [Paragraph(f"<b>PREÇO DE REFERÊNCIA ({ref_metrica})</b>", table_cell_style), Paragraph(f"<b>R$ {stats.get('referencia_recomendada', 0):,.2f}</b>", table_cell_style)]
        ]
        if relatorio_data.get("research_quantity") is not None:
            stats_data.append([
                Paragraph("Quantidade requerida da pesquisa", table_cell_style),
                Paragraph(f"{float(relatorio_data['research_quantity']):,.4g}", table_cell_style),
            ])
        if relatorio_data.get("estimated_total") is not None:
            stats_data.append([
                Paragraph("<b>VALOR TOTAL ESTIMADO DA PESQUISA</b>", table_cell_style),
                Paragraph(f"<b>R$ {float(relatorio_data['estimated_total']):,.2f}</b>", table_cell_style),
            ])

        t_stats = Table(stats_data, colWidths=[300, 220])
        t_stats.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (1, 0), colors.HexColor('#0F766E')),
            ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#CBD5E1')),
            ('BACKGROUND', (0, -1), (1, -1), colors.HexColor('#F1F5F9')),
        ]))
        elements.append(t_stats)
        elements.append(Spacer(1, 12))

        # Tabelas de preços por relação de base.  O relatório de Pesquisa de
        # Preços mantém valor original e preço unitário comparável separados.
        elements.append(Paragraph("2. AMOSTRAGEM DE CONTRATAÇÕES PESQUISADAS", h2_style))
        report_items = list(relatorio_data.get("itens_tabela", []))
        group_labels = PRICE_METHODOLOGICAL_GROUP_LABELS
        grouped_mode = any(
            item.get("methodological_group") in group_labels for item in report_items
        )

        if grouped_mode:
            grouped_ids: set[int] = set()
            groups_to_render: list[tuple[str, list[dict[str, Any]]]] = []
            for group_key, group_label in group_labels.items():
                group_items = [
                    item
                    for item in report_items
                    if item.get("methodological_group") == group_key
                ]
                if group_items:
                    groups_to_render.append((group_label, group_items))
                    grouped_ids.update(id(item) for item in group_items)
            ungrouped = [item for item in report_items if id(item) not in grouped_ids]
            if ungrouped:
                groups_to_render.append(("Outras evidências / base não definida", ungrouped))

            for group_label, group_items in groups_to_render:
                elements.append(Paragraph(group_label, bold_style))
                comp_rows = [[
                    Paragraph("Contratação", table_header_style),
                    Paragraph("Item", table_header_style),
                    Paragraph("Descrição", table_header_style),
                    Paragraph("Unid. coletada", table_header_style),
                    Paragraph("Preço coletado", table_header_style),
                    Paragraph("Unid. comparável", table_header_style),
                    Paragraph("Preço comparável", table_header_style),
                    Paragraph("Comp.", table_header_style),
                    Paragraph("Fórmula / razão", table_header_style),
                ]]
                for item in group_items:
                    relation = item.get("price_basis_relation") or "same_basis"
                    collected_value = item.get("preco_coletado")
                    comparable_value = item.get("preco_comparavel")
                    collected_fmt = (
                        f"R$ {collected_value:,.2f}" if collected_value is not None else "N/I"
                    )
                    comparable_fmt = (
                        f"R$ {comparable_value:,.2f}*"
                        if comparable_value is not None
                        and relation in {"derived_from_global", "converted_basis"}
                        else (
                            f"R$ {comparable_value:,.2f}"
                            if comparable_value is not None
                            else "N/I"
                        )
                    )
                    score = item.get("comparability_score")
                    score_fmt = f"{float(score):.1f}%" if score is not None else "N/I"
                    formula_reason = " — ".join(
                        part
                        for part in (
                            str(item.get("transformation_formula") or "").strip(),
                            str(item.get("transformation_rationale") or "").strip(),
                        )
                        if part
                    ) or "—"
                    contract_text = "\n".join(
                        part
                        for part in (
                            str(item.get("numero_controle_pncp") or "").strip(),
                            str(item.get("orgao_nome") or "").strip(),
                        )
                        if part
                    ) or "N/I"
                    comp_rows.append([
                        Paragraph(contract_text, table_cell_style),
                        Paragraph(str(item.get("numero_item_original") or "N/I"), table_cell_style),
                        Paragraph(str(item.get("descricao_item") or "N/I"), table_cell_style),
                        Paragraph(str(item.get("unidade_coletada") or "N/I"), table_cell_style),
                        Paragraph(collected_fmt, table_cell_style),
                        Paragraph(str(item.get("unidade_comparavel") or "N/I"), table_cell_style),
                        Paragraph(comparable_fmt, table_cell_style),
                        Paragraph(score_fmt, table_cell_style),
                        Paragraph(formula_reason, table_cell_style),
                    ])

                t_comp = Table(comp_rows, colWidths=[78, 34, 92, 52, 58, 56, 62, 42, 52])
                t_comp.setStyle(TableStyle([
                    ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#1E293B')),
                    ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
                    ('VALIGN', (0, 0), (-1, -1), 'TOP'),
                    ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#CBD5E1')),
                ]))
                elements.append(t_comp)
                elements.append(Spacer(1, 8))
        else:
            comp_headers = [
                Paragraph("Contratação", table_header_style),
                Paragraph("Item", table_header_style),
                Paragraph("Descrição", table_header_style),
                Paragraph("Unid. coletada", table_header_style),
                Paragraph("Preço coletado", table_header_style),
                Paragraph("Unid. comparável", table_header_style),
                Paragraph("Preço comparável", table_header_style),
                Paragraph("Comparabilidade", table_header_style),
            ]
            comp_rows = [comp_headers]
            for item in report_items:
                collected = item.get("preco_coletado")
                comparable = item.get("preco_comparavel")
                collected_fmt = f"R$ {collected:,.2f}" if collected is not None else "N/I"
                comparable_fmt = f"R$ {comparable:,.2f}" if comparable is not None else "N/I"
                score = item.get("comparability_score")
                score_fmt = f"{float(score):.1f}%" if score is not None else "N/I"
                contract_text = "\n".join(
                    part
                    for part in (
                        str(item.get("numero_controle_pncp") or "").strip(),
                        str(item.get("orgao_nome") or "").strip(),
                    )
                    if part
                ) or "N/I"
                comp_rows.append([
                    Paragraph(contract_text, table_cell_style),
                    Paragraph(str(item.get("numero_item_original") or "N/I"), table_cell_style),
                    Paragraph(str(item.get("descricao_item") or "N/I"), table_cell_style),
                    Paragraph(str(item.get("unidade_coletada") or "N/I"), table_cell_style),
                    Paragraph(collected_fmt, table_cell_style),
                    Paragraph(str(item.get("unidade_comparavel") or "N/I"), table_cell_style),
                    Paragraph(comparable_fmt, table_cell_style),
                    Paragraph(score_fmt, table_cell_style),
                ])
            t_comp = Table(comp_rows, colWidths=[85, 40, 110, 60, 70, 65, 75, 55])
            t_comp.setStyle(TableStyle([
                ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#1E293B')),
                ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
                ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#CBD5E1')),
            ]))
            elements.append(t_comp)
            elements.append(Spacer(1, 12))

        # Síntese Executiva e Parecer
        elements.append(Paragraph("3. SÍNTESE EXECUTIVA", h2_style))
        elements.append(Paragraph(relatorio_data.get("sintese_executiva", ""), body_style))
        elements.append(Spacer(1, 10))

        elements.append(Paragraph("4. PARECER TÉCNICO AUDITÁVEL (ART. 23)", h2_style))
        elements.append(Paragraph(relatorio_data.get("parecer_tecnico_auditavel", ""), body_style))
        elements.append(Spacer(1, 10))

        # Boas Práticas e Alertas
        elements.append(Paragraph("5. RECOMENDAÇÕES E ALERTAS DE CONFORMIDADE", h2_style))
        for bp in relatorio_data.get("boas_praticas_alertas", []):
            elements.append(Paragraph(f"• {bp}", body_style))

        doc.build(elements)
        buffer.seek(0)
        return buffer
