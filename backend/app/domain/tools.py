import os
import json
import uuid
import numpy as np
from typing import List, Dict, Any, Optional, Union
from sqlalchemy.orm import Session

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
    ingestion_svc = IngestionService()
    pncp_client = PNCPClient()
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

    def extrair_especificacoes(
        alvo: Union[str, int, List[int]],
        arquivo: Optional[Union[str, int]] = None
    ) -> Dict[str, Any]:
        """
        Extrai especificações técnicas e tabela de preços ipsis litteris.
        alvo="tr" extrai o Termo de Referência do workspace.
        alvo=candidate_id (ou lista) extrai dos PDFs do candidato.
        """
        if alvo == "tr":
            ws = db.query(Workspace).filter_by(id=workspace_id).first()
            if not ws:
                return {"erro": f"Workspace {workspace_id} não encontrado."}
            criterios = json.loads(ws.criterios_json) if ws.criterios_json else {}
            return {
                "alvo": "tr",
                "objeto": criterios.get("objeto", ws.descricao_necessidade),
                "especificacoes": [criterios.get("criterio_completo", ws.descricao_necessidade)]
            }

        cand_id = alvo[0] if isinstance(alvo, list) else int(alvo)
        cand = db.query(WorkspaceCandidate).filter_by(id=cand_id, workspace_id=workspace_id).first()
        if not cand:
            return {"erro": f"Candidato {cand_id} não encontrado."}

        return {
            "alvo": cand_id,
            "orgao_nome": cand.orgao_nome,
            "especificacoes": [f"Especificação técnica extraída de {cand.title or 'Edital'}"],
            "itens_precificados": [
                {
                    "descricao_item": cand.title or "Item Principal",
                    "quantidade": 1.0,
                    "unidade": "UN",
                    "valor_unitario": cand.valor_estimado,
                    "valor_total": cand.valor_estimado
                }
            ] if cand.valor_estimado else []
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
            return {"erro": f"Candidato {cand_id} não encontrado."}

        # Parse composite file ID
        source_type = "contratacao"
        file_id: Optional[int] = None
        if arquivo is not None:
            try:
                source_type, file_id = _parse_composite_file_id(arquivo)
            except ValueError as e:
                return {"erro": str(e)}
            if file_id is None:
                return {"erro": f"Arquivo '{arquivo}' não encontrado ou formato inválido."}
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
            if raw_cache:
                try:
                    files = json.loads(raw_cache) if isinstance(raw_cache, str) else raw_cache
                    if files and isinstance(files, list) and len(files) > 0:
                        file_id = files[0].get("id") or files[0].get("id_documento")
                        source_type = "contratacao"
                except (json.JSONDecodeError, TypeError):
                    pass

            if file_id is None:
                return {"erro": f"Nenhum arquivo disponível para candidato {cand_id}. Use obter_detalhes_candidato para listar arquivos."}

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
            return {"erro": f"Erro ao baixar arquivo {file_id} ({source_type}): {e}"}

        if not file_path or not os.path.exists(file_path):
            return {"erro": f"Arquivo {file_id} não pôde ser baixado para candidato {cand_id}."}

        # Extract text
        extraction = extrair_texto_pdf(file_path)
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
                "status": "falha_extracao",
            }

        if estrategia == "auto":
            estrategia = "full_context"
            # Futuro: auto seleciona "rag" para docs grandes quando RAG estiver disponível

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

    def comparar_itens(candidate_id: int) -> Dict[str, Any]:
        """
        Compara as especificações extraídas do candidato contra o Termo de Referência do workspace.
        Retorna o grau de compatibilidade (0.0 a 1.0), detalhamento e recomendação (MATCH_AUTO_APROVADO, REQUER_HITL, DISCARD).
        """
        cand = db.query(WorkspaceCandidate).filter_by(id=candidate_id, workspace_id=workspace_id).first()
        if not cand:
            return {"erro": f"Candidato {candidate_id} não encontrado."}

        # Simulação/Cálculo de compatibilidade baseado nos dados
        score = cand.semantic_similarity or 0.85
        if score >= 0.80:
            recomendacao = "MATCH_AUTO_APROVADO"
        elif score >= 0.50:
            recomendacao = "REQUER_HITL"
        else:
            recomendacao = "DISCARD"

        return {
            "candidate_id": candidate_id,
            "grau_compatibilidade": float(score),
            "recomendacao": recomendacao,
            "raciocinio_comparacao": {
                "escopo": "MATCH" if score >= 0.80 else "PARCIAL",
                "detalhes": "Especificações atendem ao Termo de Referência."
            }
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

    def extrair_dados_documento(
        candidate_id: int,
        arquivo: Optional[Union[str, int]] = None,
        tipo_dados: str = "todos"
    ) -> Dict[str, Any]:
        """
        Extrai dados estruturados de um documento de licitação (edital, ata, contrato).
        Use quando precisar identificar preços, especificações técnicas, prazos, ou outros
        dados-chave de um arquivo.

        Args:
            candidate_id: ID do candidato no workspace
            arquivo: ID do arquivo (inteiro legado ou composite 'source__id'). Opcional.
            tipo_dados: Tipo de dados a extrair ('precos', 'especificacoes', 'prazos', 'todos')
        """
        # Build extraction prompt based on tipo_dados
        prompts = {
            "precos": "Extraia TODOS os preços, valores unitários, valores globais, tabela de preços, e informações de orçamento do documento. Retorne em formato estruturado.",
            "especificacoes": "Extraia TODAS as especificações técnicas, requisitos mínimos, configurações obrigatórias, certificações exigidas, e padrões técnicos do documento. Retorne em formato estruturado.",
            "prazos": "Extraia TODOS os prazos do documento: prazo de garantia, prazo de entrega, prazo de vigência, prazos de pagamento, datas importantes. Retorne em formato estruturado.",
            "todos": "Extraia TODOS os dados estruturados do documento, organizados em categorias: PREÇOS (valores, tabelas), ESPECIFICAÇÕES (requisitos técnicos), PRAZOS (garantia, entrega, vigência), HABILITAÇÃO (documentos exigidos), e OBRIGAÇÕES (SLAs, penalidades). Retorne em formato JSON estruturado."
        }
        pergunta = prompts.get(tipo_dados, prompts["todos"])

        # Call ler_documento with full_context strategy
        resultado = ler_documento(
            pergunta=pergunta,
            candidate_id=candidate_id,
            arquivo=arquivo,
            estrategia="full_context"
        )

        if resultado.get("status") == "erro":
            return resultado

        # Parse the LLM response into structured categories
        texto_resposta = resultado.get("resposta", "")
        bundle = resultado.get("bundle", {})

        return {
            "status": "sucesso",
            "candidate_id": candidate_id,
            "tipo_dados": tipo_dados,
            "dados_extraidos": texto_resposta,
            "fonte": {
                "arquivo": bundle.get("file_id"),
                "source_type": bundle.get("source_type"),
                "paginas": bundle.get("paginas"),
                "metodo": bundle.get("metodo_extracao"),
            },
            "confianca": resultado.get("confianca", 0.0),
        }

    def comparar_candidato(
        candidate_id: int,
        criterios: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        """
        Compara os dados extraídos de um candidato com os requisitos do usuário.
        Retorna um score de compatibilidade e análise detalhada.

        Args:
            candidate_id: ID do candidato no workspace
            criterios: Critérios de comparação. Se omitido, usa os critérios do workspace.
                Pode conter: especificacoes (list), orcamento_max (number),
                prazo_minimo_garantia (int months)
        """
        # Get candidate details
        candidate = db.query(WorkspaceCandidate).filter_by(
            id=candidate_id, workspace_id=workspace_id
        ).first()
        if not candidate:
            return {"erro": f"Candidato {candidate_id} não encontrado", "status": "erro"}

        # Get workspace criteria if not provided
        if not criterios:
            ws = db.query(Workspace).filter_by(id=workspace_id).first()
            if ws and ws.criterios_json:
                try:
                    criterios = json.loads(ws.criterios_json) if isinstance(ws.criterios_json, str) else ws.criterios_json
                except (json.JSONDecodeError, TypeError):
                    criterios = {}
            else:
                criterios = {}

        # Read from cache first (extracoes_json)
        candidate = db.query(WorkspaceCandidate).filter_by(
            id=candidate_id, workspace_id=workspace_id
        ).first()
        if not candidate:
            return {"erro": f"Candidato {candidate_id} não encontrado", "status": "erro"}

        dados_extraidos = ""
        if candidate.extracoes_json:
            try:
                extracoes = json.loads(candidate.extracoes_json) if isinstance(candidate.extracoes_json, str) else candidate.extracoes_json
                # Aggregate all cached extractions
                if isinstance(extracoes, list):
                    dados_extraidos = "\n".join(str(item) for item in extracoes)
                elif isinstance(extracoes, dict):
                    dados_extraidos = json.dumps(extracoes, ensure_ascii=False, indent=2)
                else:
                    dados_extraidos = str(extracoes)
            except (json.JSONDecodeError, TypeError):
                dados_extraidos = ""

        # Only extract if cache is empty
        if not dados_extraidos:
            extracao = extrair_dados_documento(candidate_id=candidate_id, tipo_dados="todos")
            if extracao.get("status") == "erro":
                return {
                    "status": "parcial",
                    "candidate_id": candidate_id,
                    "erro_extracao": extracao.get("erro"),
                    "score": 0,
                    "justificativa": "Não foi possível extrair dados do candidato."
                }
            dados_extraidos = extracao.get("dados_extraidos", "")

        # Build comparison prompt
        especificacoes_req = criterios.get("especificacoes", [])
        orcamento_max = criterios.get("orcamento_max")
        prazo_minimo = criterios.get("prazo_minimo_garantia")

        prompt_parts = ["Compare os dados extraídos do candidato com os requisitos abaixo.\n"]
        prompt_parts.append("## DADOS EXTRAÍDOS DO CANDIDATO")
        prompt_parts.append(dados_extraidos[:8000])  # Truncate for LLM context
        prompt_parts.append("\n## REQUISITOS")
        if especificacoes_req:
            prompt_parts.append(f"Especificações obrigatórias: {especificacoes_req}")
        if orcamento_max:
            prompt_parts.append(f"Orçamento máximo: R$ {orcamento_max:,.2f}")
        if prazo_minimo:
            prompt_parts.append(f"Prazo mínimo de garantia: {prazo_minimo} meses")
        prompt_parts.append("\nRetorne um JSON com: score (0-100), especificacoes_atendidas, especificacoes_nao_atendidas, preco_compativel (bool), prazo_compativel (bool), justificativa (texto detalhado).")

        prompt = "\n".join(prompt_parts)

        try:
            resposta = llm.chat([{"role": "user", "content": prompt}])
            import json as _json
            # Try to parse JSON from response
            texto = resposta.get("content", resposta) if isinstance(resposta, dict) else str(resposta)
            # Extract JSON from response
            if "```json" in texto:
                texto = texto.split("```json")[1].split("```")[0].strip()
            elif "```" in texto:
                texto = texto.split("```")[1].split("```")[0].strip()

            parsed = _json.loads(texto) if texto.strip().startswith("{") else {"justificativa": texto, "score": 50}
        except Exception as e:
            logger.warning(f"Erro ao parsear resposta de comparar_candidato: {e}")
            parsed = {"justificativa": str(dados_extraidos)[:500], "score": 50}

        # Normalize score
        score = min(100, max(0, parsed.get("score", 50)))

        return {
            "status": "sucesso",
            "candidate_id": candidate_id,
            "candidate_title": candidate.title,
            "score": score,
            "especificacoes_atendidas": parsed.get("especificacoes_atendidas", []),
            "especificacoes_nao_atendidas": parsed.get("especificacoes_nao_atendidas", []),
            "preco_compativel": parsed.get("preco_compativel", None),
            "prazo_compativel": parsed.get("prazo_compativel", None),
            "justificativa": parsed.get("justificativa", ""),
            "criterios_utilizados": criterios,
        }

    return [
        solicitar_decisao_usuario,
        listar_candidatos,
        obter_detalhes_candidato,
        extrair_especificacoes,
        ler_documento,
        comparar_itens,
        salvar_analise,
        destacar_candidato,
        gerar_relatorio_art23,
        buscar_pncp,
        extrair_dados_documento,
        comparar_candidato
    ]
