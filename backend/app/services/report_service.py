import os
import io
import json
import logging
import math
import statistics
from datetime import datetime
from types import SimpleNamespace
from typing import List, Dict, Any, Optional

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
from app.services.maestro_agent import MaestroAgentService, _load_skill_prompt, get_router_for_tier
from app.services.candidate_decision_service import CandidateDecisionService

logger = logging.getLogger(__name__)

def calcular_estatisticas_art23(valores: List[float], metrica_ref: str = "mediana") -> Dict[str, Any]:
    """
    Cálculo estatístico determinístico de acordo com a instrução de Pesquisa de Mercado (Art. 23 da Lei 14.133/2021).
    Retorna média, mediana, P25, P75, desvio padrão, mínimo, máximo e o valor de referência recomendado.
    """
    valores_validos = [v for v in valores if v is not None and isinstance(v, (int, float)) and not math.isnan(v) and v > 0]
    
    if not valores_validos:
        return {
            "quantidade_amostras": 0,
            "media": 0.0,
            "mediana": 0.0,
            "percentil_25": 0.0,
            "percentil_75": 0.0,
            "desvio_padrao": 0.0,
            "minimo": 0.0,
            "maximo": 0.0,
            "referencia_recomendada": 0.0,
            "metrica_referencia": metrica_ref
        }

    val_sorted = sorted(valores_validos)
    n = len(val_sorted)

    media = statistics.mean(val_sorted)
    mediana = statistics.median(val_sorted)

    if n >= 4:
        # quantiles divide em n_parts=4 -> [P25, P50, P75]
        quantiles = statistics.quantiles(val_sorted, n=4)
        p25 = quantiles[0]
        p75 = quantiles[2]
    elif n == 3:
        p25 = val_sorted[0]
        p75 = val_sorted[2]
    elif n == 2:
        p25 = val_sorted[0]
        p75 = val_sorted[1]
    else:
        p25 = val_sorted[0]
        p75 = val_sorted[0]

    stdev = statistics.stdev(val_sorted) if n > 1 else 0.0
    min_val = val_sorted[0]
    max_val = val_sorted[-1]

    ref_val = mediana if metrica_ref == "mediana" else media

    return {
        "quantidade_amostras": n,
        "media": round(media, 2),
        "mediana": round(mediana, 2),
        "percentil_25": round(p25, 2),
        "percentil_75": round(p75, 2),
        "desvio_padrao": round(stdev, 2),
        "minimo": round(min_val, 2),
        "maximo": round(max_val, 2),
        "referencia_recomendada": round(ref_val, 2),
        "metrica_referencia": metrica_ref
    }


class ReportService:
    def __init__(
        self,
        maestro_service: Optional[MaestroAgentService] = None,
        decision_service: Optional[CandidateDecisionService] = None,
    ):
        self.maestro_service = maestro_service or MaestroAgentService()
        self.decision_service = decision_service or CandidateDecisionService()

    def compilar_dados_candidatos(
        self,
        db: Session,
        workspace_id: str,
        candidate_ids: Optional[List[int]] = None,
        frozen_report_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Busca os candidatos do workspace e compila itens e citações/evidências.
        """
        frozen_report = None
        if frozen_report_id:
            frozen_report = self.decision_service.get_frozen_report(db, frozen_report_id)
            if frozen_report["workspace_id"] != workspace_id:
                raise ValueError("Relatório congelado não pertence ao workspace")
            # A frozen sample is authoritative, including its original order;
            # callers may not silently replace it with a mutable candidate list.
            candidate_ids = frozen_report["included_candidate_ids"]

        query = db.query(WorkspaceCandidate).filter(WorkspaceCandidate.workspace_id == workspace_id)
        if candidate_ids:
            query = query.filter(WorkspaceCandidate.id.in_(candidate_ids))
            candidatos = query.all()
        else:
            # The additive decision projection owns new user dispositions.  A
            # candidate with no projection still follows the legacy defaults,
            # including a pending (NULL) triage result.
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
                if state is not None:
                    if state.user_disposition != "excluded":
                        candidatos.append(candidate)
                    continue
                legacy_default = candidate.user_flag == "applicable" or (
                    candidate.user_flag is None
                    and candidate.triagem_resultado != "DISCARD"
                )
                if legacy_default:
                    candidatos.append(candidate)
        if frozen_report is not None:
            # Build the report entirely from immutable entry snapshots. This
            # keeps later candidate edits (or even candidate deletion) from
            # changing an already frozen report.
            by_id = {
                entry["candidate_id"]: entry["candidate_snapshot"]
                for entry in frozen_report["entries"]
                if entry["included"]
            }
            candidatos = [
                SimpleNamespace(
                    id=candidate_id,
                    **{
                        **by_id[candidate_id],
                        "analise_profunda_json": json.dumps(
                            by_id[candidate_id].get("analysis", {}),
                            ensure_ascii=False,
                        ),
                    },
                )
                for candidate_id in frozen_report["included_candidate_ids"]
                if candidate_id in by_id
            ]

        itens_tabela = []
        evidencias_citacoes = []
        valores_para_estatistica = []

        for cand in candidatos:
            val_est = cand.valor_estimado
            analise_data = {}
            if cand.analise_profunda_json:
                try:
                    analise_data = json.loads(cand.analise_profunda_json)
                except Exception:
                    pass

            # Preço global ou valor estimado do card
            val_global = analise_data.get("valor_global_estimado") or val_est
            if val_global and val_global > 0:
                valores_para_estatistica.append(float(val_global))

            # Extração de itens individuais precificados
            itens_precificados = analise_data.get("itens_precificados", [])
            precificacao_unit = None
            precificacao_total = None
            qtd = None
            unid = None

            if itens_precificados and isinstance(itens_precificados, list):
                first_item = itens_precificados[0]
                precificacao_unit = first_item.get("valor_unitario")
                precificacao_total = first_item.get("valor_total")
                qtd = first_item.get("quantidade")
                unid = first_item.get("unidade")

            item_info = {
                "candidate_id": cand.id,
                "numero_controle_pncp": cand.numero_controle_pncp,
                "title": cand.title or "Contratação sem título",
                "orgao_nome": cand.orgao_nome or "Órgão Não Informado",
                "uf": cand.uf or "BR",
                "data_publicacao": cand.data_publicacao or "",
                "tipo_documento": cand.tipo_documento or "edital",
                "valor_estimado": cand.valor_estimado,
                "valor_unitario": precificacao_unit,
                "valor_total": precificacao_total or val_global,
                "quantidade": qtd,
                "unidade": unid,
                "semantic_similarity": cand.semantic_similarity or 0.0,
                "triagem_resultado": cand.triagem_resultado or "N/A",
                "compatibilidade_referencia": analise_data.get("compatibilidade_referencia", "N/A")
            }
            itens_tabela.append(item_info)

            # Citações e evidências auditáveis
            escopo = analise_data.get("escopo_contratado")
            obs = analise_data.get("observacoes")
            specs = analise_data.get("especificacoes_tecnicas", [])

            spec_str = "; ".join(specs[:3]) if specs else ""
            citacao_txt = escopo or cand.description or "Sem escopo detalhado"
            justificativa = (cand.triagem_justificativa or obs or spec_str or "Alinhado ao objeto licitado")

            evidencia = {
                "candidate_id": cand.id,
                "numero_controle_pncp": cand.numero_controle_pncp,
                "orgao_nome": cand.orgao_nome or "Órgão",
                "uf": cand.uf or "BR",
                "documento_nome": f"{cand.tipo_documento.upper()} - {cand.numero_controle_pncp}",
                "trecho_citacao": citacao_txt[:500],
                "justificativa_compatibilidade": justificativa,
                "similaridade_pct": round((cand.semantic_similarity or 0.5) * 100, 1)
            }
            evidencias_citacoes.append(evidencia)

        return {
            "candidatos": candidatos,
            "itens_tabela": itens_tabela,
            "evidencias_citacoes": evidencias_citacoes,
            "valores_para_estatistica": valores_para_estatistica,
            "frozen_report": frozen_report,
        }

    async def gerar_sintese_maestro(
        self,
        descricao_necessidade: str,
        estatisticas: Dict[str, Any],
        itens_tabela: List[Dict[str, Any]],
        evidencias: List[Dict[str, Any]],
        observacoes_usuario: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Executa o Maestro LLM para produzir a síntese executiva e o parecer técnico auditável.
        """
        prompt_skill = _load_skill_prompt("gerar_relatorio")
        if not prompt_skill:
            prompt_skill = "Você é o Orquestrador de Pesquisa de Mercado (Art. 23, Lei 14.133/2021)."

        resumo_amostras = []
        for it in itens_tabela[:10]:
            val_fmt = f"R$ {it['valor_total']:,.2f}" if it.get('valor_total') else "S/Valor"
            resumo_amostras.append(
                f"- Órgão: {it['orgao_nome']} ({it['uf']}) | PNCP: {it['numero_controle_pncp']} | Valor: {val_fmt} | Similaridade: {round((it.get('semantic_similarity') or 0)*100, 1)}%"
            )

        contexto_prompt = f"""
{prompt_skill}

# NECESSIDADE / OBJETO DA PESQUISA
{descricao_necessidade}

# QUADRO ESTATÍSTICO APURADO (ART. 23)
- Amostras Válidas: {estatisticas.get('quantidade_amostras')}
- Média Aritmética: R$ {estatisticas.get('media'):,.2f}
- Mediana (P50): R$ {estatisticas.get('mediana'):,.2f}
- Percentil 25 (P25): R$ {estatisticas.get('percentil_25'):,.2f}
- Percentil 75 (P75): R$ {estatisticas.get('percentil_75'):,.2f}
- Desvio Padrão: R$ {estatisticas.get('desvio_padrao'):,.2f}
- Métrica Escolhida pelo Usuário: {estatisticas.get('metrica_referencia', 'mediana').upper()}
- Valor de Referência Adotado: R$ {estatisticas.get('referencia_recomendada'):,.2f}

# AMOSTRA DOS CANDIDATOS SELECIONADOS
{chr(10).join(resumo_amostras)}

# OBSERVAÇÕES ADICIONAIS DO USUÁRIO
{observacoes_usuario or "Nenhuma observação adicional fornecida."}

# TAREFA
Responda ESTRITAMENTE em formato JSON com as chaves:
1. "sintese_executiva": texto resumido (2-3 parágrafos) apresentando a pesquisa e a amplitude da amostragem.
2. "parecer_tecnico_auditavel": parecer fundamentado aprovando o valor de referência adotado perante o Art. 23 da Lei 14.133/2021, justificando a aceitação das amostragens e atestando a exequibilidade.
3. "boas_praticas_alertas": lista de strings contendo 3 a 5 recomendações práticas ou alertas de risco (ex: variação de preços entre UFs, regimes de execução).
"""

        try:
            raw_res = await self.maestro_service.llm.ainvoke(contexto_prompt)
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
            return {
                "sintese_executiva": parsed.get("sintese_executiva", "Síntese não gerada."),
                "parecer_tecnico_auditavel": parsed.get("parecer_tecnico_auditavel", "Parecer não gerado."),
                "boas_praticas_alertas": parsed.get("boas_praticas_alertas", ["Pesquisa realizada conforme Art. 23 da Lei 14.133/2021."])
            }
        except Exception as e:
            logger.warning(f"Erro ao chamar LLM para parecer do relatório: {e}. Usando texto determinístico fallback.")
            med_fmt = f"R$ {estatisticas.get('referencia_recomendada'):,.2f}"
            return {
                "sintese_executiva": f"Pesquisa de mercado consolidada para o objeto '{descricao_necessidade}'. A amostra compreende {estatisticas.get('quantidade_amostras')} contratações válidas no PNCP e Atas RP.",
                "parecer_tecnico_auditavel": f"Com base no Art. 23 da Lei 14.133/2021, o valor de referência estimado de {med_fmt} ({estatisticas.get('metrica_referencia', 'mediana').upper()}) reflete a justa medida praticada pela Administração Pública, garantindo exequibilidade e segurança orçamentária.",
                "boas_praticas_alertas": [
                    "Acompanhar eventuais atualizações de preços em registros de atas públicas.",
                    "Certificar o enquadramento fiscal e de encargos trabalhistas dos fornecedores da região."
                ]
            }

    async def obter_dados_relatorio_consolidado(
        self,
        db: Session,
        workspace_id: str,
        candidate_ids: Optional[List[int]] = None,
        metrica_ref: str = "mediana",
        observacoes_usuario: Optional[str] = None,
        frozen_report_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Compila todos os dados, realiza os cálculos determinísticos e obtém a análise do Maestro LLM.
        """
        ws = db.query(Workspace).filter_by(id=workspace_id).first()
        if not ws:
            raise ValueError(f"Workspace {workspace_id} não encontrado.")

        dados_compilados = self.compilar_dados_candidatos(
            db, workspace_id, candidate_ids, frozen_report_id=frozen_report_id
        )
        estatisticas = calcular_estatisticas_art23(dados_compilados["valores_para_estatistica"], metrica_ref)

        sintese_llm = await self.gerar_sintese_maestro(
            descricao_necessidade=ws.descricao_necessidade,
            estatisticas=estatisticas,
            itens_tabela=dados_compilados["itens_tabela"],
            evidencias=dados_compilados["evidencias_citacoes"],
            observacoes_usuario=observacoes_usuario
        )

        relatorio_payload = {
            "workspace_id": workspace_id,
            "descricao_necessidade": ws.descricao_necessidade,
            "data_geracao": datetime.utcnow().strftime("%d/%m/%Y %H:%M:%S"),
            "estatisticas": estatisticas,
            "sintese_executiva": sintese_llm["sintese_executiva"],
            "parecer_tecnico_auditavel": sintese_llm["parecer_tecnico_auditavel"],
            "boas_praticas_alertas": sintese_llm["boas_praticas_alertas"],
            "itens_tabela": dados_compilados["itens_tabela"],
            "evidencias_citacoes": dados_compilados["evidencias_citacoes"],
            "observacoes_usuario": observacoes_usuario or "",
        }
        if dados_compilados.get("frozen_report"):
            relatorio_payload["frozen_report"] = {
                "report_id": dados_compilados["frozen_report"]["report_id"],
                "sample_hash": dados_compilados["frozen_report"]["sample_hash"],
                "referential_revision": dados_compilados["frozen_report"]["referential_revision"],
                "candidate_ids": dados_compilados["frozen_report"]["candidate_ids"],
                "included_candidate_ids": dados_compilados["frozen_report"]["included_candidate_ids"],
                "entries": dados_compilados["frozen_report"]["entries"],
            }

        return relatorio_payload

    def gerar_planilha_excel(self, relatorio_data: Dict[str, Any]) -> io.BytesIO:
        """
        Gera um arquivo Excel (.xlsx) estruturado em 3 abas estilizadas com openpyxl.
        - Aba 1: Resumo & Estatísticas
        - Aba 2: Detalhamento dos Preços
        - Aba 3: Citações & Evidências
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
            (f"PREÇO DE REFERÊNCIA ADOTADO ({stats.get('metrica_referencia', 'mediana').upper()})", stats.get("referencia_recomendada"), True)
        ]

        row_idx = 7
        for label, val, is_currency in stat_rows:
            ws1.cell(row=row_idx, column=1, value=label).font = font_bold if "REFERÊNCIA" in label else font_normal
            ws1.merge_cells(start_row=row_idx, start_column=1, end_row=row_idx, end_column=3)
            
            c_val = ws1.cell(row=row_idx, column=4, value=val)
            c_val.font = font_bold if "REFERÊNCIA" in label else font_normal
            c_val.alignment = align_right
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
            "Nº PNCP / Ata", "Objeto / Título", "Órgão / Ente", "UF",
            "Data Publicação", "Tipo", "Valor Estimado Total", "Preço Unitário",
            "Qtd", "Unid", "Similaridade (%)", "Status Triagem", "Compatibilidade"
        ]

        for col_idx, h in enumerate(headers_aba2, 1):
            cell = ws2.cell(row=1, column=col_idx, value=h)
            cell.fill = fill_header
            cell.font = font_header
            cell.alignment = align_center

        row_idx = 2
        for item in relatorio_data.get("itens_tabela", []):
            ws2.cell(row=row_idx, column=1, value=item.get("numero_controle_pncp")).alignment = align_center
            ws2.cell(row=row_idx, column=2, value=item.get("title")).alignment = align_left
            ws2.cell(row=row_idx, column=3, value=item.get("orgao_nome")).alignment = align_left
            ws2.cell(row=row_idx, column=4, value=item.get("uf")).alignment = align_center
            ws2.cell(row=row_idx, column=5, value=item.get("data_publicacao")).alignment = align_center
            ws2.cell(row=row_idx, column=6, value=item.get("tipo_documento", "").upper()).alignment = align_center

            c_val_tot = ws2.cell(row=row_idx, column=7, value=item.get("valor_total") or item.get("valor_estimado"))
            c_val_tot.number_format = 'R$ #,##0.00'
            c_val_tot.alignment = align_right

            c_val_unit = ws2.cell(row=row_idx, column=8, value=item.get("valor_unitario"))
            if item.get("valor_unitario"):
                c_val_unit.number_format = 'R$ #,##0.00'
            c_val_unit.alignment = align_right

            ws2.cell(row=row_idx, column=9, value=item.get("quantidade")).alignment = align_right
            ws2.cell(row=row_idx, column=10, value=item.get("unidade")).alignment = align_center
            
            sim_pct = round((item.get("semantic_similarity") or 0.5) * 100, 1)
            ws2.cell(row=row_idx, column=11, value=f"{sim_pct}%").alignment = align_center
            ws2.cell(row=row_idx, column=12, value=item.get("triagem_resultado")).alignment = align_center
            ws2.cell(row=row_idx, column=13, value=item.get("compatibilidade_referencia")).alignment = align_center

            for c in range(1, 14):
                ws2.cell(row=row_idx, column=c).border = thin_border
                ws2.cell(row=row_idx, column=c).font = font_normal

            row_idx += 1

        for c in range(1, 14):
            ws2.column_dimensions[get_column_letter(c)].width = 18
        ws2.column_dimensions['B'].width = 35
        ws2.column_dimensions['C'].width = 30

        # ----------------------------------------------------
        # ABA 3: CITAÇÕES & EVIDÊNCIAS
        # ----------------------------------------------------
        ws3 = wb.create_sheet(title="Citações & Evidências")
        ws3.views.sheetView[0].showGridLines = True

        headers_aba3 = [
            "Nº PNCP / Ata", "Órgão / Ente", "Documento Fonte",
            "Trecho / Citação Literal Extraída", "Justificativa de Compatibilidade", "Similaridade"
        ]

        for col_idx, h in enumerate(headers_aba3, 1):
            cell = ws3.cell(row=1, column=col_idx, value=h)
            cell.fill = fill_header
            cell.font = font_header
            cell.alignment = align_center

        row_idx = 2
        for ev in relatorio_data.get("evidencias_citacoes", []):
            ws3.cell(row=row_idx, column=1, value=ev.get("numero_controle_pncp")).alignment = align_center
            ws3.cell(row=row_idx, column=2, value=f"{ev.get('orgao_nome')} ({ev.get('uf')})").alignment = align_left
            ws3.cell(row=row_idx, column=3, value=ev.get("documento_nome")).alignment = align_left
            ws3.cell(row=row_idx, column=4, value=ev.get("trecho_citacao")).alignment = align_left
            ws3.cell(row=row_idx, column=5, value=ev.get("justificativa_compatibilidade")).alignment = align_left
            ws3.cell(row=row_idx, column=6, value=f"{ev.get('similaridade_pct')}%").alignment = align_center

            for c in range(1, 7):
                ws3.cell(row=row_idx, column=c).border = thin_border
                ws3.cell(row=row_idx, column=c).font = font_normal

            row_idx += 1

        ws3.column_dimensions['A'].width = 22
        ws3.column_dimensions['B'].width = 28
        ws3.column_dimensions['C'].width = 25
        ws3.column_dimensions['D'].width = 45
        ws3.column_dimensions['E'].width = 40
        ws3.column_dimensions['F'].width = 15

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

        # Tabela Comparativa de Preços
        elements.append(Paragraph("2. AMAMOSTRAGEM DE CONTRATAÇÕES PESQUISADAS", h2_style))
        
        comp_headers = [
            Paragraph("PNCP / Ata", table_header_style),
            Paragraph("Órgão", table_header_style),
            Paragraph("UF", table_header_style),
            Paragraph("Valor Estimado", table_header_style),
            Paragraph("Similaridade", table_header_style)
        ]
        comp_rows = [comp_headers]

        for item in relatorio_data.get("itens_tabela", [])[:15]:
            v_fmt = f"R$ {item['valor_total']:,.2f}" if item.get("valor_total") else "N/I"
            sim_fmt = f"{round((item.get('semantic_similarity') or 0.5)*100, 1)}%"
            comp_rows.append([
                Paragraph(item.get("numero_controle_pncp", "")[:18], table_cell_style),
                Paragraph(item.get("orgao_nome", "")[:35], table_cell_style),
                Paragraph(item.get("uf", ""), table_cell_style),
                Paragraph(v_fmt, table_cell_style),
                Paragraph(sim_fmt, table_cell_style)
            ])

        t_comp = Table(comp_rows, colWidths=[110, 210, 35, 105, 60])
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
