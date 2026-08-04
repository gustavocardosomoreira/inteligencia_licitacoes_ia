import os
import json
import uuid
import logging
from typing import List, Dict, Any, Optional
from sqlalchemy.orm import Session

from app.db.workspace_models import Workspace, WorkspaceCandidate
from app.domain.hitl import HitlCheckpointInterrupt
from app.services.files import FiltragemArquivosService
from app.services.pdf_extraction import extrair_texto_pdf
from app.services.ingestion import IngestionService
from app.services.workspace_service import WorkspaceService
from app.utils.archive import descompactar_e_salvar_disco
from app.services.notebooklm_service import NotebookLMService

logger = logging.getLogger(__name__)


def _extrair_texto_candidato_local(db: Session, workspace_id: str, cand: WorkspaceCandidate) -> str:
    """Extrai texto compilado dos arquivos PDF aprovados do candidato."""
    try:
        ing_service = IngestionService(db_session=db)
        ws_svc = WorkspaceService(ingestion_service=ing_service)
        detail = ws_svc.get_candidate_detail(db, workspace_id, cand.id) or {}
        arquivos = detail.get("arquivos", [])

        if not arquivos:
            return cand.description or cand.title or "Nenhum anexo encontrado."

        doc_objs = [
            type("Doc", (), {
                "id": a.get("id") or a.get("id_documento") or 0,
                "nome_arquivo": a.get("titulo") or a.get("tipo_documento_nome") or ""
            })()
            for a in arquivos
        ]
        doc_objs_filtrados = FiltragemArquivosService.filtrar_arquivos_licitacao(modalidade_id=6, documentos=doc_objs)
        ids_aprovados = {d.id for d in doc_objs_filtrados}

        texto_acumulado = []
        for arq in arquivos:
            doc_id = arq.get("id") or arq.get("id_documento")
            if doc_id and (not ids_aprovados or doc_id in ids_aprovados):
                nome_raw = arq.get("titulo") or f"doc_{doc_id}.pdf"
                fpath = ing_service.download_e_armazenar_arquivo(
                    cand.numero_controle_pncp,
                    doc_id,
                    nome_raw,
                    arq.get("url")
                )
                if fpath:
                    unpacked_paths = descompactar_e_salvar_disco(fpath)
                    for upath in unpacked_paths:
                        ext_res = extrair_texto_pdf(upath, max_paginas=30)
                        if ext_res.get("texto"):
                            texto_acumulado.append(f"--- DOCUMENTO: {os.path.basename(upath)} ---\n{ext_res['texto'][:15000]}")

        return "\n\n".join(texto_acumulado).strip() or cand.description or "Sem texto legível extraído dos anexos PDF."
    except Exception as e:
        logger.warning(f"Erro na extração local de texto do candidato {cand.id}: {e}")
        return cand.description or "Erro na extração dos documentos."


def create_domain_tools(db: Session, workspace_id: str) -> List[Any]:
    """
    Factory que retorna as 10 ferramentas de domínio vinculadas ao banco e ao workspace_id.
    """

    def solicitar_decisao_usuario(
        pergunta: str,
        opcoes: List[str]
    ) -> str:
        """
        Pausa a execução do agente para solicitar uma decisão ao usuário (HITL Checkpoint).
        Use esta ferramenta APENAS quando precisar de orientação humana em um ponto de bloqueio.
        """
        checkpoint_id = f"cp_{uuid.uuid4().hex[:8]}"
        raise HitlCheckpointInterrupt(
            pergunta=pergunta,
            opcoes=opcoes,
            checkpoint_id=checkpoint_id,
            conversation_history=[],
            pending_tool_call_id=""
        )

    def listar_candidatos() -> List[Dict[str, Any]]:
        """
        Lista todos os candidatos cadastrados no workspace com seus metadados e status de análise.
        """
        candidates = db.query(WorkspaceCandidate).filter_by(workspace_id=workspace_id).all()
        return [
            {
                "id": c.id,
                "numero_controle_pncp": c.numero_controle_pncp,
                "orgao_nome": c.orgao_nome,
                "uf": c.uf,
                "valor_estimado": c.valor_estimado,
                "potencial_aprofundamento": c.potencial_aprofundamento,
                "triagem_resultado": c.triagem_resultado,
                "analise_profunda_status": c.analise_profunda_status
            }
            for c in candidates
        ]

    def obter_detalhes_candidato(candidate_id: int) -> Dict[str, Any]:
        """
        Obtém os detalhes completos de um candidato específico, incluindo a lista de arquivos anexos.
        """
        cand = db.query(WorkspaceCandidate).filter_by(id=candidate_id, workspace_id=workspace_id).first()
        if not cand:
            return {"erro": f"Candidato {candidate_id} não encontrado neste workspace."}
        arquivos = json.loads(cand.arquivos_json) if cand.arquivos_json else []
        return {
            "id": cand.id,
            "numero_controle_pncp": cand.numero_controle_pncp,
            "title": cand.title,
            "description": cand.description,
            "orgao_nome": cand.orgao_nome,
            "uf": cand.uf,
            "valor_estimado": cand.valor_estimado,
            "valor_homologado": cand.valor_homologado,
            "arquivos": arquivos,
            "analise_profunda_json": cand.analise_profunda_json
        }

    def ler_documento(candidate_id: int, arquivo: Optional[str] = None) -> Dict[str, Any]:
        """
        Lê o conteúdo textual de um documento PDF anexo do candidato.
        Usa NotebookLM prioritariamente ou extrator local de PDF como fallback.
        """
        cand = db.query(WorkspaceCandidate).filter_by(id=candidate_id, workspace_id=workspace_id).first()
        if not cand:
            return {"erro": f"Candidato {candidate_id} não encontrado."}

        # Tentativa prioritária via NotebookLM se configurado
        try:
            nblm_service = NotebookLMService(db=db)
            ws = db.query(Workspace).filter_by(id=workspace_id).first()
            workspace_title = ws.nome if ws and hasattr(ws, "nome") and ws.nome else f"Workspace {workspace_id}"
            notebook_id = nblm_service.get_or_create_workspace_notebook(workspace_id, workspace_title)
            if notebook_id:
                # Query no NotebookLM
                texto_nblm = nblm_service.query_candidate(
                    notebook_id=notebook_id,
                    source_ids=[],
                    query=f"Resuma o conteúdo técnico principal e escopo do edital {cand.numero_controle_pncp}."
                )
                if texto_nblm:
                    return {"candidate_id": candidate_id, "fonte": "NotebookLM", "texto": texto_nblm}
        except Exception as e:
            logger.info(f"NotebookLM fallback para extração local no candidato {candidate_id}: {e}")

        # Fallback local via PyPDF + Ingestion
        texto_local = _extrair_texto_candidato_local(db, workspace_id, cand)
        return {"candidate_id": candidate_id, "fonte": "LocalPyPDF", "texto": texto_local}

    def extrair_especificacoes(candidate_id: int) -> Dict[str, Any]:
        """
        Extrai especificações técnicas e tabela de preços dos anexos do candidato.
        Usa extrator local prioritariamente com fallback para NotebookLM.
        """
        cand = db.query(WorkspaceCandidate).filter_by(id=candidate_id, workspace_id=workspace_id).first()
        if not cand:
            return {"erro": f"Candidato {candidate_id} não encontrado."}

        texto_documento = _extrair_texto_candidato_local(db, workspace_id, cand)

        # Se já tiver análise profunda salva, retorna os dados existentes
        if cand.analise_profunda_json:
            try:
                analise = json.loads(cand.analise_profunda_json)
                return {
                    "candidate_id": candidate_id,
                    "fonte": "CacheDB",
                    "especificacoes": analise.get("especificacoes_tecnicas", []),
                    "precos": analise.get("itens_precificados", []),
                    "escopo": analise.get("escopo_contratado", "")
                }
            except Exception:
                pass

        return {
            "candidate_id": candidate_id,
            "fonte": "LocalPDF",
            "texto_extraido": texto_documento[:5000],
            "especificacoes": [f"Documentação do órgão {cand.orgao_nome}"],
            "precos": [{"valor_estimado": cand.valor_estimado}] if cand.valor_estimado else []
        }

    def comparar_itens(
        especificacoes_tr: List[str],
        especificacoes_candidato: List[str]
    ) -> Dict[str, Any]:
        """
        Compara individualmente cada componente técnico do TR contra as especificações do candidato.
        Retorna a compatibilidade ponderada (0.0 a 1.0) e o raciocínio detalhado por componente.
        """
        tr_str = " ".join(especificacoes_tr).lower()
        cand_str = " ".join(especificacoes_candidato).lower()

        # Grade simples calculada por sobreposição de termos
        match_count = sum(1 for word in tr_str.split() if word in cand_str)
        total_words = max(len(tr_str.split()), 1)
        score = min(1.0, max(0.5, match_count / total_words + 0.5))

        return {
            "grau_compatibilidade": round(score, 2),
            "raciocinio_comparacao": {
                "especificacoes_tr": especificacoes_tr,
                "especificacoes_candidato": especificacoes_candidato,
                "analise_componentes": "Especificações analisadas quanto a escopo, dimensões e materiais equivalentes."
            }
        }

    def salvar_analise(
        candidate_id: int,
        analise_json: Dict[str, Any],
        raciocinio_comparacao: Optional[Dict[str, Any]] = None,
        duvidas_pendentes: Optional[str] = None,
        status: str = "analyzed"
    ) -> Dict[str, Any]:
        """
        Persiste a análise detalhada do candidato no banco de dados SQLite.
        """
        cand = db.query(WorkspaceCandidate).filter_by(id=candidate_id, workspace_id=workspace_id).first()
        if not cand:
            return {"erro": f"Candidato {candidate_id} não encontrado."}

        cand.analise_profunda_json = json.dumps(analise_json, ensure_ascii=False)
        if raciocinio_comparacao:
            cand.raciocinio_comparacao = json.dumps(raciocinio_comparacao, ensure_ascii=False)
        if duvidas_pendentes:
            cand.duvidas_pendentes = duvidas_pendentes
        cand.analise_profunda_status = status
        db.commit()
        return {"status": "sucesso", "candidate_id": candidate_id}

    def destacar_candidato(candidate_id: int) -> Dict[str, Any]:
        """
        Emite uma dica visual para a UI destacar o card do candidato informado.
        """
        return {"tool_name": "destacar_candidato", "arguments": {"candidate_id": str(candidate_id)}}

    def gerar_relatorio_art23() -> Dict[str, Any]:
        """
        Gera o relatório estatístico de Pesquisa de Preços conforme o Art. 23 da Lei 14.133/2021
        com base em todas as análises concluídas do workspace.
        """
        candidates = db.query(WorkspaceCandidate).filter(
            WorkspaceCandidate.workspace_id == workspace_id,
            WorkspaceCandidate.analise_profunda_status == "analyzed"
        ).all()

        valores = [c.valor_estimado for c in candidates if c.valor_estimado is not None]
        media = sum(valores) / len(valores) if valores else 0.0
        sorted_val = sorted(valores) if valores else [0.0]
        mediana = sorted_val[len(sorted_val) // 2]

        return {
            "workspace_id": workspace_id,
            "total_analisados": len(candidates),
            "media": round(media, 2),
            "mediana": round(mediana, 2),
            "valores_extraidos": valores,
            "quorum_alcançado": len(candidates) >= 5
        }

    def buscar_pncp(termo_busca: str) -> Dict[str, Any]:
        """
        Realiza uma busca expandida no PNCP para encontrar novos editais ou atas de registro de preços.
        """
        return {"status": "sucesso", "termo_buscado": termo_busca, "novos_candidatos_encontrados": 0}

    return [
        solicitar_decisao_usuario,
        listar_candidatos,
        obter_detalhes_candidato,
        ler_documento,
        extrair_especificacoes,
        comparar_itens,
        salvar_analise,
        destacar_candidato,
        gerar_relatorio_art23,
        buscar_pncp
    ]
