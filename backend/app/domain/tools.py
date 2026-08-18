import os
import json
import uuid
import numpy as np
import logging
from typing import List, Dict, Any, Optional, Union
from sqlalchemy.orm import Session

logger = logging.getLogger(__name__)


from app.db.workspace_models import Workspace, WorkspaceCandidate
from app.domain.hitl import HitlCheckpointInterrupt
from app.domain.models import DocumentoLicitatorio
from app.services.ingestion import IngestionService
from app.services.pdf_extraction import extrair_texto_pdf
from app.llm.router import RouterLLM
from app.domain.pncp_enums import get_tipo_documento_nome
from app.integrations.pncp import PNCPClient
from app.integrations.pncp_enums import CompositeFileId
from app.services.file_enrichment import FileEnrichmentService



def create_domain_tools(
    db: Session,
    workspace_id: str,
    notebooklm_service: Optional[Any] = None,
    router_llm: Optional[RouterLLM] = None
) -> List[Any]:
    """
    Factory that returns domain tools bound to a specific database session and workspace_id.
    Fulfills the canonical D2 specification.
    """
    llm = router_llm or RouterLLM()
    pncp_client = PNCPClient()
    ingestion_svc = IngestionService(db_session=db, pncp_client=pncp_client)
    file_enrichment_svc = FileEnrichmentService(pncp_client=pncp_client, db=db)

    def solicitar_decisao_usuario(
        pergunta: str,
        opcoes: List[str]
    ) -> Dict[str, Any]:
        """
        Pausa a execução do agente para solicitar uma decisão ao usuário (HITL Checkpoint).
        """
        checkpoint_id = f"cp_{uuid.uuid4().hex[:8]}"
        raise HitlCheckpointInterrupt(
            pergunta=pergunta,
            opcoes=opcoes,
            checkpoint_id=checkpoint_id,
            conversation_history=[],
            pending_tool_call_id=""
        )

    def listar_candidatos(
        potencial: Optional[str] = None,
        status: Optional[str] = None,
        situacao: Optional[str] = None,
        exclude_descartados: bool = True
    ) -> List[Dict[str, Any]]:
        """
        Lista todos os candidatos cadastrados no workspace com seus metadados e status de análise.
        Por padrão, exclui candidatos descartados pelo Quick Discard (triagem_resultado=DISCARD).
        """
        query = db.query(WorkspaceCandidate).filter_by(workspace_id=workspace_id)
        if potencial:
            query = query.filter_by(potencial_aprofundamento=potencial)
        if status:
            query = query.filter_by(analise_profunda_status=status)
        if situacao:
            query = query.filter_by(situacao=situacao)
        if exclude_descartados:
            query = query.filter(
                (WorkspaceCandidate.triagem_resultado != "DISCARD") |
                (WorkspaceCandidate.triagem_resultado.is_(None))
            )
            
        candidates = query.all()
        return [
            {
                "id": c.id,
                "numero_controle_pncp": c.numero_controle_pncp,
                "orgao_nome": c.orgao_nome,
                "uf": c.uf,
                "valor_estimado": c.valor_estimado,
                "potencial_aprofundamento": c.potencial_aprofundamento,
                "triagem_resultado": c.triagem_resultado,
                "analise_profunda_status": c.analise_profunda_status,
                "situacao": c.situacao,
            }
            for c in candidates
        ]

    def obter_detalhes_candidato(candidate_id: int) -> Dict[str, Any]:
        """
        Obtém os detalhes completos de um candidato, incluindo a lista de arquivos anexos
        com seus tipos documentais mapeados conforme enums PNCP.

        File IDs in the returned ``arquivos`` list are namespaced composite strings
        (e.g., ``"compra__1"``, ``"ata__10"``, ``"contrato__20"``) to prevent
        collisions across PNCP source types. Pass these composite IDs to
        ``ler_documento(arquivo=...)`` for deterministic routing.
        """
        cand = db.query(WorkspaceCandidate).filter_by(id=candidate_id, workspace_id=workspace_id).first()
        if not cand:
            return {"erro": f"Candidato {candidate_id} não encontrado neste workspace."}

        # Delegate enrichment to FileEnrichmentService
        arquivos_decorados = file_enrichment_svc.enrich_candidate_files(cand)

        return {
            "id": cand.id,
            "numero_controle_pncp": cand.numero_controle_pncp,
            "title": cand.title,
            "description": cand.description,
            "orgao_nome": cand.orgao_nome,
            "uf": cand.uf,
            "valor_estimado": cand.valor_estimado,
            "valor_homologado": cand.valor_homologado,
            "arquivos": arquivos_decorados,
            "analise_profunda_json": cand.analise_profunda_json
        }


    # CompositeFileId from pncp_enums handles prefix→source_type mapping

    def _parse_composite_file_id(arquivo: Union[str, int]) -> tuple[Optional[str], Optional[int]]:
        """Parse a composite file ID string like 'ata__101' into (source_type, pncp_id).

        Uses CompositeFileId.from_str for deterministic parsing.

        Returns (None, arquivo_int) for plain integer IDs (legacy compat).
        Raises ValueError for malformed composite IDs.
        """
        if isinstance(arquivo, int):
            return None, arquivo

        try:
            cfid = CompositeFileId.from_str(arquivo)
            return cfid.source.value, cfid.pncp_id
        except ValueError:
            # Not a composite string — try legacy plain integer string
            try:
                return None, int(str(arquivo))
            except (ValueError, TypeError):
                raise ValueError(
                    f"Invalid arquivo format: '{arquivo}'. "
                    "Expected 'source__id' (e.g., 'ata__101') or integer."
                )

    def ler_documento(
        candidate_id: Union[int, List[int]],
        pergunta: str,
        arquivo: Optional[Union[str, int]] = None,
        estrategia: str = "auto"
    ) -> Dict[str, Any]:
        """
        Realiza Q&A qualitativa sobre os documentos do candidato.

        Pipeline de duas fases:
        - Fase 1 (Get): parse file ID → resolver candidato → download PDF →
          extrair texto → verificar estrutura → persistir → construir DocumentBundle
        - Fase 2 (Query): dispatch de estratégia → retornar payload padronizado

        Estratégias: "auto", "full_context", "rag" (futuro), "notebooklm" (futuro).
        """
        import os
        from dataclasses import dataclass, asdict
        from app.services.pdf_extraction import extrair_texto_pdf

        # ── DocumentBundle dataclass ─────────────────────────────────────
        @dataclass
        class DocumentBundle:
            candidate_id: int
            numero_controle_pncp: str
            source_type: str
            file_id: int
            texto: str
            paginas_processadas: int
            ocr_aplicado: bool
            metodo_extracao: str
            verificacao_ok: bool
            verificacao_reason: Optional[str]
            raw_text_path: Optional[str]
            pergunta: str

        # ── Phase 1: Get (shared) ────────────────────────────────────────
        cand_id = candidate_id[0] if isinstance(candidate_id, list) else int(candidate_id)
        cand = db.query(WorkspaceCandidate).filter_by(id=cand_id, workspace_id=workspace_id).first()
        if not cand:
            return {"status": "erro", "erro": f"Candidato {cand_id} não encontrado."}

        # Parse composite file ID
        source_type = "contratacao"
        file_id: Optional[int] = None
        if arquivo is not None:
            try:
                source_type, file_id = _parse_composite_file_id(arquivo)
            except ValueError as e:
                return {"status": "erro", "erro": str(e)}
            if file_id is None:
                return {"status": "erro", "erro": f"Arquivo '{arquivo}' não encontrado ou formato inválido."}
            if source_type is None:
                source_type = "contratacao"
        else:
            # Default: first available file from enrichment cache
            cache_col = {
                "contratacao": "arquivos_json",
                "ata": "atas_json",
                "contrato": "contratos_json",
            }
            # Try contratacao first
            raw_cache = getattr(cand, "arquivos_json", None)
            if not raw_cache:
                try:
                    arquivos = pncp_client.listar_arquivos(cand.numero_controle_pncp, source_type="contratacao")
                    if arquivos:
                        cand.arquivos_json = json.dumps(arquivos, ensure_ascii=False)
                        db.commit()
                        raw_cache = cand.arquivos_json
                except Exception as e:
                    logger.warning(f"Lazy enrichment falhou para fallback contratacao: {e}")
            if raw_cache:
                try:
                    files = json.loads(raw_cache) if isinstance(raw_cache, str) else raw_cache
                    if files and isinstance(files, list) and len(files) > 0:
                        file_id = files[0].get("id") or files[0].get("id_documento")
                        source_type = "contratacao"
                except (json.JSONDecodeError, TypeError):
                    pass

            if file_id is None:
                return {"status": "erro", "erro": f"Nenhum arquivo disponível para candidato {cand_id}. Use obter_detalhes_candidato para listar arquivos."}

        # Lazy enrichment: fetch cache if empty
        cache_attr = {
            "contratacao": "arquivos_json",
            "ata": "atas_json",
            "contrato": "contratos_json",
        }.get(source_type, "arquivos_json")

        raw_cache = getattr(cand, cache_attr, None)
        if not raw_cache:
            try:
                if source_type == "contratacao":
                    arquivos = pncp_client.listar_arquivos(cand.numero_controle_pncp, source_type="contratacao")
                elif source_type == "ata":
                    arquivos = pncp_client.listar_arquivos(cand.numero_controle_pncp, source_type="ata")
                elif source_type == "contrato":
                    arquivos = pncp_client.listar_arquivos(cand.numero_controle_pncp, source_type="contrato")
                else:
                    arquivos = []

                if arquivos:
                    setattr(cand, cache_attr, json.dumps(arquivos, ensure_ascii=False))
                    db.commit()
            except Exception as e:
                logger.warning(f"Lazy enrichment falhou para {source_type}: {e}")

        # Download PDF via ingestion service
        try:
            file_path = ingestion_svc.download_e_armazenar_arquivo(
                cand.numero_controle_pncp, file_id,
                source_type=source_type
            )
        except Exception as e:
            return {"status": "erro", "erro": f"Erro ao baixar arquivo {file_id} ({source_type}): {e}"}

        if not file_path or not os.path.exists(file_path):
            return {"status": "erro", "erro": f"Arquivo {file_id} não pôde ser baixado para candidato {cand_id}."}

        # Extract text using universal extraction (handles PDFs and ZIPs)
        from app.services.pdf_extraction import extrair_de_arquivo
        extraction = extrair_de_arquivo(file_path)
        texto = extraction.get("texto", "")
        paginas = extraction.get("paginas_processadas", 0)
        ocr = extraction.get("ocr_aplicado", False)
        metodo = extraction.get("metodo", "desconhecido")

        # Structural verification
        verificacao = _verificar_estrutura_pdf(texto, paginas, file_path)

        # Persist raw text
        raw_path = None
        if verificacao["ok"]:
            raw_path = _persist_raw_text(cand.numero_controle_pncp, file_id, texto)

        # Build DocumentBundle
        bundle = DocumentBundle(
            candidate_id=cand_id,
            numero_controle_pncp=cand.numero_controle_pncp,
            source_type=source_type,
            file_id=file_id,
            texto=texto,
            paginas_processadas=paginas,
            ocr_aplicado=ocr,
            metodo_extracao=metodo,
            verificacao_ok=verificacao["ok"],
            verificacao_reason=verificacao.get("reason"),
            raw_text_path=raw_path,
            pergunta=pergunta,
        )

        # ── Phase 2: Query (strategy dispatch) ───────────────────────────
        return _dispatch_strategy(bundle, pergunta, estrategia)

    def _verificar_estrutura_pdf(texto: str, paginas: int, file_path: str) -> Dict[str, Any]:
        """Verificação estrutural do PDF: texto vazio, corrompido, etc."""
        if paginas == 0:
            return {"ok": False, "reason": "PDF sem páginas ou corrompido"}
        if not texto or len(texto.strip()) < 50:
            return {"ok": False, "reason": "Texto extraído muito curto (< 50 chars). PDF pode estar vazio ou escaneado sem OCR."}
        # Check file size
        try:
            size = os.path.getsize(file_path)
            if size < 100:
                return {"ok": False, "reason": f"Arquivo muito pequeno ({size} bytes). Possivelmente corrompido."}
        except OSError:
            pass
        return {"ok": True, "reason": None}

    def _persist_raw_text(numero_controle_pncp: str, file_id: int, texto: str) -> Optional[str]:
        """Persiste texto extraído em storage/downloads/{ncp}/extracted/{file_id}.txt"""
        safe_pncp = __import__('re').sub(r'[^a-zA-Z0-9_-]', '_', numero_controle_pncp)
        extracted_dir = os.path.join(
            os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
            "storage", "downloads", safe_pncp, "extracted"
        )
        os.makedirs(extracted_dir, exist_ok=True)
        txt_path = os.path.join(extracted_dir, f"{file_id}.txt")
        try:
            with open(txt_path, "w", encoding="utf-8") as f:
                f.write(texto)
            return txt_path
        except Exception as e:
            logger.warning(f"Erro ao persistir texto extraído: {e}")
            return None

    def _dispatch_strategy(bundle, pergunta: str, estrategia: str) -> Dict[str, Any]:
        """Dispatch de estratégia de query. Todas retornam o mesmo payload shape."""
        if not bundle.verificacao_ok:
            return {
                "candidate_id": bundle.candidate_id,
                "estrategia_utilizada": "none",
                "erro": bundle.verificacao_reason,
                "status": "unreadable_document",
            }

        if estrategia == "auto":
            if bundle.paginas_processadas <= 20:
                estrategia = "full_context"
            else:
                estrategia = "rag"

        if estrategia == "rag":
            return {
                "candidate_id": bundle.candidate_id,
                "estrategia_utilizada": "rag",
                "erro": "Estratégia 'rag' ainda não implementada. Use 'full_context'.",
                "status": "nao_implementado",
            }

        if estrategia == "notebooklm":
            return {
                "candidate_id": bundle.candidate_id,
                "estrategia_utilizada": "notebooklm",
                "erro": "Estratégia 'notebooklm' ainda não implementada. Use 'full_context'.",
                "status": "nao_implementado",
            }

        # full_context strategy: pass full text to LLM
        return _strategy_full_context(bundle, pergunta)

    def _strategy_full_context(bundle, pergunta: str) -> Dict[str, Any]:
        """Estratégia full_context: envia texto completo ao LLM para Q&A."""
        try:
            llm = RouterLLM()
            from langchain_core.messages import HumanMessage

            # Truncate text if too long (keep within token limits)
            max_chars = 100_000
            texto = bundle.texto[:max_chars] if len(bundle.texto) > max_chars else bundle.texto

            prompt = (
                f"Você é um analista de licitações. Responda à pergunta com base no documento abaixo.\n\n"
                f"Documento (PDF extraído, {bundle.paginas_processadas} páginas):\n"
                f"---\n{texto}\n---\n\n"
                f"Pergunta: {pergunta}"
            )

            res = llm.invoke([HumanMessage(content=prompt)])
            resposta = res.content

            return {
                "candidate_id": bundle.candidate_id,
                "estrategia_utilizada": "full_context",
                "resposta": resposta,
                "paginas_processadas": bundle.paginas_processadas,
                "ocr_aplicado": bundle.ocr_aplicado,
                "metodo_extracao": bundle.metodo_extracao,
                "arquivo_id": bundle.file_id,
                "source_type": bundle.source_type,
                "raw_text_path": bundle.raw_text_path,
            }
        except Exception as e:
            logger.exception(f"Erro na estratégia full_context: {e}")
            return {
                "candidate_id": bundle.candidate_id,
                "estrategia_utilizada": "full_context",
                "erro": f"Erro ao processar documento: {e}",
                "status": "falha_llm",
            }


    def salvar_analise(
        candidate_id: int,
        analise_dict: Optional[Dict[str, Any]] = None,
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

        payload = analise_dict or {"compatibilidade": "ALTA"}
        cand.analise_profunda_json = json.dumps(payload, ensure_ascii=False)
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

        valores = []
        for c in candidates:
            if c.valor_estimado:
                valores.append(c.valor_estimado)
            elif c.analise_profunda_json:
                try:
                    data = json.loads(c.analise_profunda_json)
                    if data.get("valores_encontrados") and data.get("valor_global_estimado"):
                        valores.append(float(data["valor_global_estimado"]))
                except Exception:
                    pass

        if not valores:
            return {
                "workspace_id": workspace_id,
                "total_analisados": len(candidates),
                "media": 0.0,
                "mediana": 0.0,
                "p25": 0.0,
                "p75": 0.0,
                "quorum_alcançado": False
            }

        arr = np.array(valores)
        media = float(np.mean(arr))
        mediana = float(np.median(arr))
        p25 = float(np.percentile(arr, 25))
        p75 = float(np.percentile(arr, 75))

        return {
            "workspace_id": workspace_id,
            "total_analisados": len(candidates),
            "media": media,
            "mediana": mediana,
            "p25": p25,
            "p75": p75,
            "quorum_alcançado": len(candidates) >= 5
        }

    def buscar_pncp(query: str) -> Dict[str, Any]:
        """
        Realiza uma busca expandida no PNCP para encontrar novos editais ou atas de registro de preços.
        Deduplica contra candidatos existentes no workspace por numero_controle_pncp.
        Ingere novos candidatos no workspace.
        """
        try:
            contratacoes = ingestion_svc.buscar_lista_contratacoes(
                termo_busca=query,
                max_resultados=None
            )
        except Exception as e:
            return {"erro": f"Erro ao buscar no PNCP: {e}", "total_novos": 0, "novos_candidatos": []}

        existing_ncps = {
            c.numero_controle_pncp
            for c in db.query(WorkspaceCandidate.numero_controle_pncp)
            .filter_by(workspace_id=workspace_id)
            .all()
        }

        novos = []
        novos_db = []
        for c in contratacoes:
            if c.numero_controle_pncp in existing_ncps:
                continue
            existing_ncps.add(c.numero_controle_pncp)
            db_cand = WorkspaceCandidate(
                workspace_id=workspace_id,
                numero_controle_pncp=c.numero_controle_pncp,
                title=c.title,
                description=c.description,
                valor_estimado=c.valor_estimado,
                valor_homologado=c.valor_homologado,
                sigiloso=c.sigiloso or False,
                orgao_nome=c.orgao_nome,
                uf=c.uf,
                data_publicacao=c.data_publicacao,
                tipo_documento=c.tipo_documento or "edital",
                permite_adesao=c.permite_adesao,
                data_encerramento_proposta=c.data_encerramento_proposta,
                tem_resultado=c.tem_resultado or False,
            )
            db.add(db_cand)
            novos.append(c)
            novos_db.append(db_cand)

        if novos:
            db.commit()
            for db_cand in novos_db:
                db.refresh(db_cand)

        return {
            "total_novos": len(novos_db),
            "novos_candidatos": [
                {
                    "id": db_cand.id,
                    "title": db_cand.title,
                    "orgao": db_cand.orgao_nome,
                    "uf": db_cand.uf,
                    "valor_estimado": db_cand.valor_estimado,
                }
                for db_cand in novos_db
            ]
        }
    def extrair_tabela_de_precos(
        candidate_id: int,
        arquivo: Optional[Union[str, int]] = None,
        criterios_atuais: Optional[Dict[str, Any]] = None,
        contexto_maestro: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Extrai itens e preços de um documento de licitação usando estruturação avançada
        e verificação rigorosa contra alucinação.
        """
        from app.domain.verification import _verificar_evidencia, ItemExtraido
        
        # Handle sigiloso candidates gracefully by attempting ler_documento first
        cand = db.query(WorkspaceCandidate).filter_by(id=candidate_id, workspace_id=workspace_id).first()

        # 1. Obter texto via ler_documento
        resultado_leitura = ler_documento(
            candidate_id=candidate_id,
            pergunta="Ler documento para extração de preços",
            arquivo=arquivo,
            estrategia="full_context"
        )
        
        if resultado_leitura.get("status") == "erro":
            return resultado_leitura
            
        texto_pdf = resultado_leitura.get("texto", "")
        if not texto_pdf:
            return {"status": "erro", "erro": "Documento não possui texto extraível."}
            
        # 2. Extração via LLM com schema enforcing
        prompt = (
            "Extraia a tabela de preços do documento abaixo. Para cada item, forneça a descrição exata, "
            "quantidade, unidade, valor_unitario, valor_total, modo_adjudicacao (Por Item ou Por Lote) e "
            "uma evidence_quote com a citação exata do documento que comprova os valores.\n"
            "As citações DEVEM ser mapeadas em formato Markdown referenciando a página ou caminho, ex: `[Page X]` ou `[pdf_path]`.\n"
            "ATENÇÃO: If no price found, state 'no price found' — do not guess.\n"
            "ATENÇÃO: If a price is ambiguous or partially stated, mark as 'uncertain' and cite exact text.\n\n"
            "Documento:\n" + texto_pdf[:15000] # Limite prudencial
        )
        
        from pydantic import BaseModel
        class ItensList(BaseModel):
            resumo_contextual: str
            itens: List[ItemExtraido]
            
        max_attempts = 2
        itens_finais = []
        todos_falharam = True
        
        for attempt in range(max_attempts):
            itens_extraidos = []
            try:
                # Enforce schema using with_structured_output
                llm_with_tools = llm.with_structured_output(ItensList)
                resultado = llm_with_tools.invoke([
                    {"role": "system", "content": "Você é um assistente especializado em extração de preços de editais. Siga estritamente o schema solicitado."},
                    {"role": "user", "content": prompt}
                ])
                itens_extraidos = [i.model_dump() for i in resultado.itens]
            except Exception as e:
                logger.warning(f"Falha no with_structured_output: {e}. Fazendo fallback para raw JSON.")
                # Tentativa via LLM com parse fallback
                resposta = llm.chat([
                    {"role": "system", "content": "Você é um assistente especializado em extração de preços de editais. Retorne um JSON estrito com uma lista 'itens' contendo: descricao, quantidade, unidade, valor_unitario, valor_total, modo_adjudicacao, e evidence_quote."},
                    {"role": "user", "content": prompt}
                ])
                
                texto_resp = resposta.get("content", resposta) if isinstance(resposta, dict) else str(resposta)
                
                try:
                    if "```json" in texto_resp:
                        texto_resp = texto_resp.split("```json")[1].split("```")[0].strip()
                    elif "```" in texto_resp:
                        texto_resp = texto_resp.split("```")[1].split("```")[0].strip()
                    
                    parsed_json = json.loads(texto_resp)
                    itens_extraidos = parsed_json.get("itens", [])
                    
                    # Enforce schema on fallback
                    itens_validados = ItensList(itens=itens_extraidos)
                    itens_extraidos = [i.model_dump() for i in itens_validados.itens]
                except Exception as ex:
                    logger.warning(f"Falha ao parsear JSON fallback da extração: {ex}")
                    if attempt == max_attempts - 1:
                        return {"status": "erro", "erro": "Falha na extração estruturada pelo LLM"}
                    continue
                
            # 3. Verificação de Evidências
            quotes = [i.get("evidence_quote", "") for i in itens_extraidos]
            verificacoes = _verificar_evidencia(quotes, texto_pdf)
            
            itens_finais = []
            algum_passou = False
            
            for i, item_raw in enumerate(itens_extraidos):
                verificacao = verificacoes[i] if i < len(verificacoes) else None
                is_verified = verificacao.verified if verificacao else False
                pagina = verificacao.pagina if verificacao else None
                
                if is_verified:
                    algum_passou = True
                    
                item_obj = ItemExtraido(
                    descricao=item_raw.get("descricao", ""),
                    quantidade=float(item_raw.get("quantidade", 1.0) or 1.0),
                    unidade=item_raw.get("unidade", "UN"),
                    valor_unitario=float(item_raw.get("valor_unitario", 0.0) or 0.0),
                    valor_total=float(item_raw.get("valor_total", 0.0) or 0.0),
                    modo_adjudicacao=item_raw.get("modo_adjudicacao", "Por Item"),
                    evidence_quote=item_raw.get("evidence_quote", ""),
                    verificado=is_verified,
                    pagina=pagina,
                    pdf_path=resultado_leitura.get("file_path")
                )
                itens_finais.append(item_obj.model_dump())
            
            # Se a verificação falhar, tenta novamente com prompt mais estrito
            if not algum_passou and itens_finais and attempt < max_attempts - 1:
                logger.info("Evidências falharam. Tentando extração com prompt estrito.")
                prompt += "\n\nATENÇÃO: A extração anterior falhou pois as evidence_quotes inventaram texto. Copie as aspas exatas (ipsis litteris) do documento."
                continue
            else:
                todos_falharam = not algum_passou
                break
            
        # 4. Salvar resultados no banco (extracoes_json)
        candidate = db.query(WorkspaceCandidate).filter_by(id=candidate_id).first()
        if candidate:
            try:
                existentes = json.loads(candidate.extracoes_json) if candidate.extracoes_json else []
                if not isinstance(existentes, list):
                    existentes = [existentes]
            except Exception:
                existentes = []
                
            nova_extracao = {
                "arquivo": arquivo,
                "resumo_contextual": resultado.resumo_contextual if "resultado" in locals() and hasattr(resultado, "resumo_contextual") else f"Encontrados {len(itens_finais)} itens no documento.",
                "itens": itens_finais,
                "todos_verificados": not todos_falharam
            }
            existentes.append(nova_extracao)
            candidate.extracoes_json = json.dumps(existentes, ensure_ascii=False)
            db.commit()
            
        return {
            "status": "sucesso",
            "candidate_id": candidate_id,
            "itens": itens_finais,
            "resumo_contextual": f"Extração concluída. {len(itens_finais)} itens encontrados.",
            "todos_verificados": not todos_falharam
        }

    def comparar_candidato(
        candidate_id: int,
        criterios_atuais: Optional[Union[Dict[str, Any], List[Dict[str, Any]], str]] = None,
        contexto_maestro: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Compara os dados extraídos de um candidato com os requisitos do usuário.
        Retorna um score de compatibilidade e a lista usable_item_filter.
        """
        import json
        
        # 1. Read from cache first (extracoes_json)
        candidate = db.query(WorkspaceCandidate).filter_by(
            id=candidate_id, workspace_id=workspace_id
        ).first()
        if not candidate:
            return {"erro": f"Candidato {candidate_id} não encontrado", "status": "erro"}

        dados_extraidos = ""
        if candidate.extracoes_json:
            try:
                extracoes = json.loads(candidate.extracoes_json) if isinstance(candidate.extracoes_json, str) else candidate.extracoes_json
                if isinstance(extracoes, list):
                    dados_extraidos = "\n".join(str(item) for item in extracoes)
                elif isinstance(extracoes, dict):
                    dados_extraidos = json.dumps(extracoes, ensure_ascii=False, indent=2)
                else:
                    dados_extraidos = str(extracoes)
            except (json.JSONDecodeError, TypeError):
                dados_extraidos = ""

        # 2. Strict cache check
        if not dados_extraidos or len(dados_extraidos.strip()) < 10:
            return {
                "status": "erro",
                "erro": "Nenhuma extração encontrada. O orquestrador deve chamar extrair_tabela_de_precos primeiro."
            }

        # 3. Get workspace criteria if not provided
        criterios = criterios_atuais
        if not criterios:
            ws = db.query(Workspace).filter_by(id=workspace_id).first()
            if ws and ws.criterios_json:
                try:
                    criterios = json.loads(ws.criterios_json) if isinstance(ws.criterios_json, str) else ws.criterios_json
                except (json.JSONDecodeError, TypeError):
                    criterios = {}
            else:
                criterios = {}

        # 4. Build comparison prompt
        is_transient = criterios_atuais is not None
        dirigido_flag = criterios.get("dirigido", False) if isinstance(criterios, dict) else False
        
        tipo_objeto = criterios.get("tipo_objeto", "Bem") if isinstance(criterios, dict) else "Bem"
        
        prompt_parts = [
            "Você é um avaliador de licitações avaliando a similaridade de um candidato com a especificação original.",
        ]
        if tipo_objeto == "Serviço":
            prompt_parts.append("AVALIE ITEM A ITEM rigorosamente (Chain of Thought) focando em escopo e SLAs.")
        elif tipo_objeto == "Contratação Integrada":
            prompt_parts.append("AVALIE O CONJUNTO COMO UM TODO (Chain of Thought) para Contratação Integrada, focando no resultado global.")
        else:
            prompt_parts.append("AVALIE ITEM A ITEM (Chain of Thought) antes de dar o score final.")

        prompt_parts.append("ATENÇÃO: NÃO homogeneize estruturas de preço automaticamente. Se as unidades ou embalagens diferirem (Ex: Locação Mensal vs Aquisição Definitiva), atribua um score de similaridade menor e documente a discrepância.")
        
        
        if dirigido_flag:
            prompt_parts.append("AVISO: Esta é uma licitação 'dirigida'. Não penalize o candidato por baixa disponibilidade ou exclusividade de fornecimento.")
            
        if contexto_maestro:
            prompt_parts.append(f"Contexto do Maestro: {contexto_maestro}\n")
            
        prompt_parts.append("## EXTRAÇÕES DO CANDIDATO")
        prompt_parts.append(dados_extraidos[:15000])  # Truncate for LLM context
        
        prompt_parts.append("\n## ESPECIFICAÇÃO / CRITÉRIOS ALVO")
        if isinstance(criterios, dict):
            prompt_parts.append(json.dumps(criterios, indent=2, ensure_ascii=False))
        else:
            prompt_parts.append(str(criterios))
            
        prompt_parts.append("\nRetorne um JSON OBRIGATÓRIO com o seguinte formato:")
        prompt_parts.append('{"analise_item_a_item": "...", "score": 0 a 100, "usable_item_filter": ["Item 1 -> VALID", "Item 2 -> INVALID"], "justificativa": "..."}')

        prompt = "\n".join(prompt_parts)

        parsed = None
        for attempt in range(2):
            try:
                resposta = llm.chat([{"role": "user", "content": prompt}])
                texto = resposta.get("content", resposta) if isinstance(resposta, dict) else str(resposta)
                
                if "```json" in texto:
                    texto = texto.split("```json")[1].split("```")[0].strip()
                elif "```" in texto:
                    texto = texto.split("```")[1].split("```")[0].strip()

                parsed = json.loads(texto)
                break
            except Exception as e:
                logger.warning(f"Erro ao parsear resposta de comparar_candidato (tentativa {attempt+1}): {e}")
                if attempt == 1:
                    return {
                        "status": "erro",
                        "erro": "Erro no parser do LLM.",
                        "candidate_id": candidate_id
                    }

        score = min(100, max(0, parsed.get("score", 50)))
        
        # 5. Save to analisar_profunda_json (ONLY if not a transient cross-examination)
        if not is_transient:
            try:
                candidate.analise_profunda_json = json.dumps(parsed, ensure_ascii=False)
                candidate.analise_profunda_status = "analyzed"
                db.commit()
            except Exception:
                pass

        return {
            "status": "sucesso",
            "candidate_id": candidate_id,
            "candidate_title": candidate.title,
            "score": score,
            "auto_approval_candidate": score >= 80,
            "usable_item_filter": parsed.get("usable_item_filter", []),
            "justificativa": parsed.get("justificativa", ""),
            "analise_cot": parsed.get("analise_item_a_item", "")
        }

    def comparar_multiplos_candidatos(
        candidate_ids: List[int],
        criterios_atuais: Optional[Union[Dict[str, Any], List[Dict[str, Any]], str]] = None
    ) -> Dict[str, Any]:
        from app.services.cross_examiner import CrossExaminerSubagent
        if len(candidate_ids) != 2:
            return {"status": "erro", "erro": "comparar_multiplos_candidatos suporta apenas exatamente 2 candidatos no momento."}
        criterios = criterios_atuais or {}
        if not criterios_atuais:
            ws = db.query(Workspace).filter_by(id=workspace_id).first()
            if ws and ws.criterios_json:
                try:
                    criterios = json.loads(ws.criterios_json) if isinstance(ws.criterios_json, str) else ws.criterios_json
                except Exception:
                    pass
        try:
            subagent = CrossExaminerSubagent(workspace_id=workspace_id, db_session=db)
            return subagent.comparar_pares(candidate_ids[0], candidate_ids[1], criterios)
        except Exception as e:
            return {"status": "erro", "erro": f"Erro na comparação de candidatos: {e}"}

    return [
        solicitar_decisao_usuario,
        listar_candidatos,
        obter_detalhes_candidato,
        ler_documento,
        salvar_analise,
        destacar_candidato,
        gerar_relatorio_art23,
        buscar_pncp,
        extrair_tabela_de_precos,
        comparar_candidato,
        comparar_multiplos_candidatos
    ]
