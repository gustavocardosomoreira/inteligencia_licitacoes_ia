import os
import json
import logging
import re
from datetime import date, datetime, timezone
from typing import List, Dict, Any, Optional, Union
from sqlalchemy.orm import Session

logger = logging.getLogger(__name__)


def _normalize_brazilian_number(value: Any) -> Any:
    """Convert Brazilian decimal strings emitted by LLM JSON to numbers."""
    if not isinstance(value, str):
        return value
    text = value.strip()
    if re.fullmatch(r"[+-]?\d{1,3}(?:\.\d{3})*,\d+", text) or re.fullmatch(
        r"[+-]?\d+,\d+", text
    ):
        return float(text.replace(".", "").replace(",", "."))
    return value


def _document_pages(extraction: Dict[str, Any], pdf_path: str) -> List[Dict[str, Any]]:
    # Legacy/OCR/archive extractors may have text without a page map. Keep it;
    # an unknown page is a provenance limitation, not a reason to omit a source.
    pages = extraction.get("paginas") or [{"texto": extraction.get("texto", "")}]
    return [
        {**page, "pagina": page.get("pagina"), "pdf_path": pdf_path}
        for page in pages
    ]


def _select_document_passages(
    pages: List[Dict[str, Any]], max_chars: int, *, prefer_prices: bool = False,
) -> tuple[List[Dict[str, Any]], List[Dict[str, Any]], str]:
    """Bound source plus citation labels; never split lines or infer absence.

    Normal pages stay intact. Oversized pages/legacy flat text are split on
    line boundaries with their opening header repeated as separate context.
    Currency signals only prioritize inclusion; all other passages remain
    eligible and any unselected passage is returned as pending work.
    """
    passages = []
    for page in pages:
        lines = page["texto"].splitlines(keepends=True)
        start = offset = 0
        while start < len(lines):
            end, length = start, 0
            while end < len(lines):
                if end > start and length + len(lines[end]) > 6_000:
                    break
                length += len(lines[end])
                end += 1
            text = "".join(lines[start:end])
            passages.append({
                **page, "texto": text, "char_offset": offset,
                "char_end": offset + length, "linha_inicio": start + 1, "linha_fim": end,
                "cabecalho": "".join(lines[:min(start, 8)]) if start else "",
            })
            start, offset = end, offset + length

    order = list(range(len(passages)))
    if prefer_prices:
        order.sort(key=lambda i: not bool(re.search(r"R\$|\d[\d.]*,\d{2}\b", passages[i]["texto"])))
    selected, remaining = {}, max_chars
    for i in order:
        passage = passages[i]
        header = passage["cabecalho"]
        rendered = (
            f"Arquivo: {passage['pdf_path']} | Página: {passage['pagina'] or 'desconhecida'} "
            f"| Linhas: {passage['linha_inicio']}-{passage['linha_fim']}\n"
            + (f"Cabeçalho da fonte:\n{header}\nTrecho:\n" if header else "")
            + passage["texto"]
        )
        cost = len(rendered) + (2 if selected else 0)
        if cost <= remaining:
            selected[i] = rendered
            remaining -= cost
    indices = sorted(selected)
    return (
        [passages[i] for i in indices],
        [passage for i, passage in enumerate(passages) if i not in selected],
        "\n\n".join(selected[i] for i in indices),
    )


def _passage_reference(passage: Dict[str, Any]) -> Dict[str, Any]:
    return {key: passage[key] for key in (
        "pdf_path", "pagina", "char_offset", "char_end", "linha_inicio", "linha_fim",
    )}


def _document_coverage(extraction, pages, selected, pending, context, budget):
    total = extraction.get("paginas_total")
    processed = extraction.get("paginas_processadas", 0)
    page_metadata = bool(pages) and all(page["pagina"] is not None for page in pages)
    empty_pages = [page["pagina"] for page in pages if not page["texto"].strip()]
    unextracted = ([processed + 1, total] if processed < total else []) if total is not None else None
    return {
        "paginas_total": total,
        "paginas_processadas": processed,
        "limite_paginas": extraction.get("limite_paginas"),
        "paginas_incluidas": sorted({p["pagina"] for p in selected if p["pagina"] is not None}),
        "paginas_nao_extraidas": unextracted,
        "paginas_sem_texto": empty_pages,
        "metadados_pagina_completos": page_metadata,
        "limite_caracteres": budget,
        "caracteres_contexto": len(context),  # Includes citation labels and repeated headers.
        "caracteres_disponiveis": sum(len(page["texto"]) for page in pages),
        "corte_contexto": bool(pending),
        "trechos_pendentes": [_passage_reference(p) for p in pending],
        "completa": bool(
            total is not None and processed == total and page_metadata
            and not pending and not empty_pages
            and extraction.get("metodo") != "pdfplumber_parcial"
        ),
    }


def _coverage_summary(coverage: Dict[str, Any]) -> str:
    if coverage["completa"]:
        return "Cobertura textual completa da fonte extraída; conclusões limitadas a essa fonte."
    return (
        "Cobertura parcial: "
        f"{coverage['paginas_processadas']}/{coverage['paginas_total'] or 'total desconhecido'} páginas extraídas; "
        f"{len(coverage['trechos_pendentes'])} trechos pendentes por orçamento de contexto. "
        "Consultar cobertura para páginas não extraídas, sem texto ou sem metadados. "
        "O resultado não permite concluir ausência documental ou de preços."
    )


def _json_safe(value: Any) -> Any:
    """Project domain values into the JSON-safe public tool boundary."""
    if isinstance(value, dict):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(item) for item in value]
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    return value


from app.db.candidate_decision_models import CandidateDecisionState
from app.db.workspace_models import Workspace, WorkspaceCandidate
from app.domain.models import DocumentoLicitatorio
from app.services.ingestion import IngestionService
from app.services.pdf_extraction import extrair_texto_pdf
from app.domain.pncp_enums import get_tipo_documento_nome
from app.integrations.pncp import PNCPClient
from app.integrations.pncp_enums import CompositeFileId
from app.services.file_enrichment import FileEnrichmentService
from app.services.price_evidence_service import PriceEvidenceService
from app.services.candidate_decision_service import CandidateDecisionService



def create_domain_tools(
    db: Session,
    workspace_id: str,
    notebooklm_service: Optional[Any] = None,
    router_llm: Optional[Any] = None,
    referential_revision: Optional[str] = None,
) -> List[Any]:
    """
    Factory that returns domain tools bound to a specific database session and workspace_id.
    Fulfills the canonical D2 specification.
    """
    # The model is owned by the AGY turn runtime and injected here.  Domain
    # tools must never construct a provider router (which would create a
    # second, non-durable orchestration path).  Direct callers that need
    # model-backed extraction/comparison receive a clear result when no model
    # is provided.
    llm = router_llm
    pncp_client = PNCPClient()
    ingestion_svc = IngestionService(db_session=db, pncp_client=pncp_client)
    file_enrichment_svc = FileEnrichmentService(pncp_client=pncp_client, db=db)
    price_evidence_svc = PriceEvidenceService()
    decision_svc = CandidateDecisionService()
    document_extraction_cache: Dict[tuple[int, str, int, str], Dict[str, Any]] = {}

    memory_categories = {
        "especificacao",
        "modelagem",
        "modalidade",
        "geral",
    }

    def _resolve_referential_revision(
        candidate_id: Optional[int] = None,
        requested: Optional[str] = None,
    ) -> Optional[str]:
        """Use only an explicit or already-persisted referential revision."""
        explicit = str(requested or referential_revision or "").strip()
        if explicit:
            return explicit
        if candidate_id is not None:
            state = (
                db.query(CandidateDecisionState)
                .filter_by(workspace_id=workspace_id, candidate_id=candidate_id)
                .order_by(CandidateDecisionState.updated_at.desc())
                .first()
            )
            state_revision = getattr(state, "current_referential_revision", None)
            if isinstance(state_revision, str) and state_revision.strip():
                return state_revision.strip()
        observations = price_evidence_svc.list_observations(
            db, workspace_id, candidate_id=candidate_id
        )
        revisions = {
            str(observation.discovery_referential_revision).strip()
            for observation in observations
            if isinstance(observation.discovery_referential_revision, str)
            and observation.discovery_referential_revision.strip()
        }
        return next(iter(revisions)) if len(revisions) == 1 else None

    def salvar_aprendizado(insight: str, categoria: str) -> Dict[str, Any]:
        """Persist a bounded, reusable workspace-memory entry.

        This projection is intentionally separate from Maestro instructions,
        candidate decisions, and pending case questions.  The envelope is
        versioned so future memory migrations can remain additive.
        """
        text = str(insight or "").strip()
        category = str(categoria or "").strip().lower()
        if not text:
            return {"status": "erro", "erro": "insight é obrigatório"}
        if category not in memory_categories:
            return {
                "status": "erro",
                "erro": "categoria inválida",
                "categorias": sorted(memory_categories),
            }
        workspace = db.query(Workspace).filter_by(id=workspace_id).first()
        if workspace is None:
            return {"status": "erro", "erro": "Workspace não encontrado"}
        payload = workspace.experiential_memory_json
        if isinstance(payload, str):
            try:
                payload = json.loads(payload)
            except (TypeError, json.JSONDecodeError):
                payload = None
        entries = payload.get("entries", []) if isinstance(payload, dict) else []
        if not isinstance(entries, list):
            entries = []
        entries = [entry for entry in entries if isinstance(entry, dict)][-31:]
        entries.append(
            {
                "category": category,
                "insight": text[:2000],
                "created_at": datetime.now(timezone.utc).isoformat(),
            }
        )
        workspace.experiential_memory_json = json.dumps(
            {"schema_version": 1, "entries": entries},
            ensure_ascii=False,
        )
        db.commit()
        return {
            "status": "sucesso",
            "workspace_id": workspace_id,
            "categoria": category,
            "entries": len(entries),
        }

    def listar_candidatos(
        potencial: Optional[str] = None,
        status: Optional[str] = None,
        situacao: Optional[str] = None,
        exclude_descartados: bool = False
    ) -> List[Dict[str, Any]]:
        """
        Lista candidatos com as cinco dimensões de decisão independentes.

        ``triagem_resultado`` is retained as a legacy field for compatibility,
        but it never hides a candidate. If callers explicitly request an
        exclusion, only the reversible user disposition is filtered.
        """
        query = db.query(WorkspaceCandidate).filter_by(workspace_id=workspace_id)
        if potencial:
            query = query.filter_by(potencial_aprofundamento=potencial)
        if status:
            query = query.filter_by(analise_profunda_status=status)
        if situacao:
            query = query.filter_by(situacao=situacao)
        candidates = query.all()
        states = {
            state.candidate_id: _json_safe(decision_svc.state_payload(state))
            for state in decision_svc.list_states(db, workspace_id)
        }
        result = []
        for candidate in candidates:
            state = states.get(candidate.id, {})
            legacy_disposition = {
                "applicable": "prioritized",
                "prioritized": "prioritized",
                "unapplicable": "excluded",
                "excluded": "excluded",
            }.get((candidate.user_flag or "").strip().lower(), "neutral")
            explicit_disposition = any(
                state.get(field) is not None
                for field in (
                    "disposition_reason",
                    "disposition_actor",
                    "disposition_at",
                    "disposition_referential_revision",
                )
            )
            effective_disposition = state.get("user_disposition")
            if effective_disposition in (None, "neutral") and not explicit_disposition:
                effective_disposition = legacy_disposition
            if exclude_descartados and effective_disposition == "excluded":
                continue
            result.append(
                {
                    "id": candidate.id,
                    "numero_controle_pncp": candidate.numero_controle_pncp,
                    "orgao_nome": candidate.orgao_nome,
                    "uf": candidate.uf,
                    "valor_estimado": candidate.valor_estimado,
                    "potencial_aprofundamento": candidate.potencial_aprofundamento,
                    # Legacy value remains visible for callers migrating to
                    # the independent dimensions below.
                    "triagem_resultado": candidate.triagem_resultado,
                    "analise_profunda_status": candidate.analise_profunda_status,
                    "situacao": candidate.situacao,
                    "quick_viability": state.get("quick_viability", "unknown"),
                    "quick_viability_reason": state.get("quick_viability_reason"),
                    "quick_viability_at": state.get("quick_viability_at"),
                    "semantic_triage": state.get("semantic_triage", "unknown"),
                    "semantic_triage_rationale": state.get("semantic_triage_rationale"),
                    "semantic_triage_at": state.get("semantic_triage_at"),
                    "semantic_triage_referential_revision": state.get(
                        "semantic_triage_referential_revision"
                    ),
                    "user_disposition": effective_disposition,
                    "disposition_reason": state.get("disposition_reason"),
                    "disposition_actor": state.get("disposition_actor"),
                    "disposition_at": state.get("disposition_at") or (
                        candidate.user_flag_at.isoformat()
                        if candidate.user_flag_at is not None and not state
                        else None
                    ),
                    "disposition_referential_revision": state.get(
                        "disposition_referential_revision"
                    ),
                    "analysis_lifecycle": state.get(
                        "analysis_lifecycle", "not_started"
                    ),
                    "analysis_lifecycle_reason": state.get("analysis_lifecycle_reason"),
                    "analysis_lifecycle_at": state.get("analysis_lifecycle_at"),
                    "analysis_lifecycle_referential_revision": state.get(
                        "analysis_lifecycle_referential_revision"
                    ),
                    "evidence_eligibility": state.get(
                        "evidence_eligibility", "unknown"
                    ),
                    "evidence_eligibility_reason": state.get(
                        "evidence_eligibility_reason"
                    ),
                    "evidence_eligibility_at": state.get("evidence_eligibility_at"),
                    "evidence_eligibility_referential_revision": state.get(
                        "evidence_eligibility_referential_revision"
                    ),
                    "current_referential_revision": state.get(
                        "current_referential_revision"
                    ),
                }
            )
        return result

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
            pdf_path: str
            extraction: Dict[str, Any]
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

        # Extract text using universal extraction (handles PDFs and ZIPs). The
        # same bound tool set is shared by the parent and deep-analysis child
        # for one turn, so repeated reads of the exact local document can reuse
        # the extraction work without introducing persistent cross-turn state.
        from app.services.pdf_extraction import extrair_de_arquivo
        extraction_key = (cand_id, source_type, file_id, file_path)
        extraction = document_extraction_cache.get(extraction_key)
        if extraction is None:
            extraction = extrair_de_arquivo(file_path)
            document_extraction_cache[extraction_key] = extraction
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
            pdf_path=file_path,
            extraction=extraction,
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
            # Automatic reads must use an implemented retrieval strategy.
            # full_context already bounds the source returned to the AGY turn.
            estrategia = "full_context"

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

        # full_context is a grounded retrieval operation.  The outer AGY
        # Maestro owns question answering after this tool returns the source.
        return _strategy_full_context(bundle, pergunta)

    def _strategy_full_context(bundle, pergunta: str) -> Dict[str, Any]:
        """Return grounded document text; AGY performs the Q&A turn.

        This boundary deliberately contains no model call.  Keeping the
        extracted text in a separate field lets price extraction consume the
        source while the safe activity projection omits the raw tool result.
        ``resposta`` remains a short compatibility marker for older direct
        callers; it is not an answer generated by a legacy model path.
        """
        # Keep the tool result bounded even when a very large PDF is supplied.
        max_chars = 100_000
        pages = _document_pages(bundle.extraction, bundle.pdf_path)
        selected, pending, context = _select_document_passages(pages, max_chars)
        coverage = _document_coverage(bundle.extraction, pages, selected, pending, context, max_chars)
        texto = "\n".join(p["texto"] for p in selected)
        return {
            "candidate_id": bundle.candidate_id,
            "estrategia_utilizada": "full_context",
            "status": "sucesso",
            "texto": texto,
            "resposta": "Documento extraído. " + _coverage_summary(coverage),
            "cobertura": coverage,
            "trechos_selecionados": [_passage_reference(p) for p in selected],
            "paginas_processadas": bundle.paginas_processadas,
            "ocr_aplicado": bundle.ocr_aplicado,
            "metodo_extracao": bundle.metodo_extracao,
            "arquivo_id": bundle.file_id,
            "source_type": bundle.source_type,
            "file_path": bundle.raw_text_path,
            "raw_text_path": bundle.raw_text_path,
            "pdf_path": bundle.pdf_path,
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

    def gerar_relatorio_art23(
        referential_revision: Optional[str] = None,
        homologated_search_exhausted: bool = False,
        objective: str = "neutral",
    ) -> Dict[str, Any]:
        """
        Project the Art. 23 report from revisioned PriceObservations only.

        This compatibility wrapper is retained for callers that still import
        the historical tool name, but it no longer treats candidate cards or
        legacy estimated fields as report evidence.  The canonical HTTP
        report endpoints use the same PriceEvidenceService projection.
        """
        candidates = db.query(WorkspaceCandidate).filter_by(
            workspace_id=workspace_id
        ).all()
        revision = referential_revision or price_evidence_svc.latest_referential_revision(
            db, workspace_id
        )
        projection = None
        if revision:
            projection = price_evidence_svc.report_projection(
                db,
                workspace_id,
                referential_revision=revision,
                homologated_search_exhausted=homologated_search_exhausted,
                objective=objective,
            )

        statistics_payload = (projection or {}).get("primary_statistics") or {
            "quantidade_amostras": 0,
            "media": 0.0,
            "mediana": 0.0,
            "p25": 0.0,
            "p75": 0.0,
        }
        collection = (projection or {}).get("collection") or {
            "referential_revision": revision,
            "direct_observations": 0,
            "distinct_sources": 0,
            "target_direct_observations": price_evidence_svc.policy.target_direct_observations,
            "minimum_direct_observations": price_evidence_svc.policy.minimum_direct_observations,
            "minimum_met": False,
            "target_met": False,
            "limitation_required": False,
            "below_minimum": True,
            "legacy_candidate_values_excluded": True,
        }
        return {
            "workspace_id": workspace_id,
            "referential_revision": revision,
            "total_candidatos": len(candidates),
            "total_analisados": collection.get("direct_observations", 0),
            "media": statistics_payload.get("media", 0.0),
            "mediana": statistics_payload.get("mediana", 0.0),
            "p25": statistics_payload.get("p25", 0.0),
            "p75": statistics_payload.get("p75", 0.0),
            "quorum_alcançado": bool(collection.get("minimum_met", False)),
            "meta_alcancada": bool(collection.get("target_met", False)),
            "collection": collection,
            "price_evidence": projection,
            "legacy_candidate_values_excluded": True,
        }

    def _search_value(result: Any, *names: str) -> Optional[float]:
        """Read a source value without treating it as report evidence."""
        for name in names:
            value = getattr(result, name, None)
            if value is None and isinstance(result, dict):
                value = result.get(name)
            if value in (None, ""):
                continue
            try:
                number = float(value)
            except (TypeError, ValueError):
                continue
            if number > 0:
                return number
        return None

    def _search_identity(result: Any) -> Optional[str]:
        identity = getattr(result, "numero_controle_pncp", None)
        if identity is None and isinstance(result, dict):
            identity = result.get("numero_controle_pncp") or result.get("numeroControlePNCP")
        identity = str(identity or "").strip()
        return identity or None

    def _search_result_basis(result: Any) -> Optional[str]:
        """Classify only explicit source values; never classify model output."""
        if _search_value(result, "valorTotalHomologado", "valor_homologado") is not None:
            return "homologated"
        if _search_value(result, "valorTotalEstimado", "valor_estimado") is not None:
            return "estimated"
        return None

    def _persist_search_results(
        results: List[Any],
        *,
        basis: Optional[str] = None,
        include_unpriced: bool = False,
    ) -> tuple[List[Dict[str, Any]], bool]:
        """Ingest source candidates and annotate their evidence-search basis.

        Search discovery is deliberately not observation creation.  A returned
        candidate still needs document/PNCP grounding and a revisioned
        comparability assessment before it can enter a report sample.
        """
        existing = {
            row.numero_controle_pncp: row
            for row in db.query(WorkspaceCandidate)
            .filter_by(workspace_id=workspace_id)
            .all()
        }
        payloads: List[Dict[str, Any]] = []
        new_rows: List[WorkspaceCandidate] = []
        for result in results or []:
            identity = _search_identity(result)
            result_basis = basis or _search_result_basis(result)
            if not identity or (
                result_basis not in {"homologated", "estimated"}
                and not (include_unpriced and result_basis is None)
            ):
                continue

            def _value(*names: str) -> Any:
                value = getattr(result, names[0], None)
                if value is None and isinstance(result, dict):
                    value = result.get(names[0])
                return value

            title = _value("title") or _value("numero_ata") or identity
            description = _value("description") or _value("objeto")
            estimated = _search_value(result, "valorTotalEstimado", "valor_estimado")
            homologated = _search_value(result, "valorTotalHomologado", "valor_homologado")
            row = existing.get(identity)
            is_new = row is None
            if row is None:
                row = WorkspaceCandidate(
                    workspace_id=workspace_id,
                    numero_controle_pncp=identity,
                    title=title,
                    description=description,
                    valor_estimado=estimated,
                    valor_homologado=homologated,
                    sigiloso=bool(_value("sigiloso") or False),
                    orgao_nome=_value("orgao_nome"),
                    uf=_value("uf"),
                    data_publicacao=_value("data_publicacao_pncp"),
                    tipo_documento=_value("tipo_documento") or "edital",
                    permite_adesao=_value("permite_adesao"),
                    data_encerramento_proposta=_value("data_encerramento_proposta"),
                    tem_resultado=bool(_value("tem_resultado") or _value("existe_resultado") or False),
                )
                db.add(row)
                existing[identity] = row
                new_rows.append(row)

            source_value = (
                homologated
                if result_basis == "homologated"
                else estimated
                if result_basis == "estimated"
                else None
            )
            payloads.append({
                "candidate_id": row.id,
                "numero_controle_pncp": identity,
                "title": row.title,
                "orgao": row.orgao_nome,
                "uf": row.uf,
                "valor_estimado": row.valor_estimado,
                "valor_homologado": row.valor_homologado,
                "price_basis": result_basis,
                "price_value": source_value,
                "price_origin": "source_document" if result_basis else None,
                "source_identity": f"pncp:{identity}",
                "evidence_status": "candidate_only",
                "requires_document_verification": True,
                "new_candidate": is_new,
            })

        if new_rows:
            db.commit()
            for row in new_rows:
                db.refresh(row)
            # Rows were transient while payloads were assembled; expose their
            # durable IDs after the commit without changing any source fact.
            by_identity = {row.numero_controle_pncp: row for row in new_rows}
            for payload in payloads:
                row = by_identity.get(payload["numero_controle_pncp"])
                if row is not None:
                    payload["candidate_id"] = row.id
        return payloads, bool(new_rows)

    def buscar_pncp(query: str) -> Dict[str, Any]:
        """
        Realiza uma busca expandida no PNCP para encontrar novos editais ou atas de registro de preços.
        Deduplica contra candidatos existentes no workspace por numero_controle_pncp.
        Ingere novos candidatos no workspace.
        """
        try:
            contratacoes = ingestion_svc.buscar_lista_contratacoes(
                termo_busca=query,
                max_resultados=None,
            )
        except Exception as e:
            return {"erro": f"Erro ao buscar no PNCP: {e}", "total_novos": 0, "novos_candidatos": []}
        candidates, _ = _persist_search_results(contratacoes, include_unpriced=True)
        novos = [candidate for candidate in candidates if candidate["new_candidate"]]
        return {
            "total_novos": len(novos),
            "novos_candidatos": [
                {
                    "id": candidate["candidate_id"],
                    "title": candidate["title"],
                    "orgao": candidate["orgao"],
                    "uf": candidate["uf"],
                    "valor_estimado": candidate["valor_estimado"],
                }
                for candidate in novos
            ]
        }

    def buscar_evidencias_preco(
        query: str,
        referential_revision: Optional[str] = None,
        objective: str = "neutral",
        search_limit: int = 20,
    ) -> Dict[str, Any]:
        """Expand price research in an auditable homologated-first order.

        The tool computes fallback eligibility from the bounded homologated
        search itself.  Callers cannot skip that phase by passing an
        ``homologated_search_exhausted`` flag.  Search results are candidates
        for document extraction only; they are never PriceObservations.
        """
        query_text = str(query or "").strip()
        if not query_text:
            return {"status": "erro", "erro": "query é obrigatória"}
        try:
            limit = max(1, min(int(search_limit), 50))
        except (TypeError, ValueError):
            return {"status": "erro", "erro": "search_limit deve ser inteiro"}

        collection: Dict[str, Any]
        if referential_revision:
            collection = price_evidence_svc.collection_status(
                db,
                workspace_id,
                referential_revision,
                objective=objective,
            )
        else:
            collection = {
                "referential_revision": None,
                "objective": objective,
                "direct_observations": 0,
                "target_direct_observations": price_evidence_svc.policy.target_direct_observations,
                "minimum_direct_observations": price_evidence_svc.policy.minimum_direct_observations,
            }

        direct_count = int(collection.get("direct_observations", 0) or 0)
        target = int(collection.get("target_direct_observations", price_evidence_svc.policy.target_direct_observations))
        if direct_count >= target:
            return {
                "status": "target_met",
                "phase": "complete",
                "workspace_id": workspace_id,
                "query": query_text,
                "collection": collection,
                "searches": [],
                "candidates": [],
                "homologated_search_exhausted": False,
                "estimated_fallback_allowed": False,
                "estimated_fallback_used": False,
            }

        errors: List[str] = []
        try:
            homologated_contracts = ingestion_svc.buscar_lista_contratacoes(
                termo_busca=query_text,
                max_resultados=limit,
                status="encerradas",
            ) or []
        except Exception as exc:
            homologated_contracts = []
            errors.append(f"contratacoes homologadas: {exc}")
        try:
            homologated_atas = ingestion_svc.buscar_atas_rp(
                palavra_chave=query_text,
                somente_vigentes=False,
                tamanho_pagina=limit,
            ) or []
        except Exception as exc:
            homologated_atas = []
            errors.append(f"atas homologadas: {exc}")

        homologated_results = [
            result
            for result in [*homologated_contracts, *homologated_atas]
            if _search_result_basis(result) == "homologated"
        ]
        homologated_contracts_filtered = [
            result for result in homologated_contracts
            if _search_result_basis(result) == "homologated"
        ]
        homologated_atas_filtered = [
            result for result in homologated_atas
            if _search_result_basis(result) == "homologated"
        ]
        homologated_candidates, _ = _persist_search_results(
            homologated_results,
            basis="homologated",
        )
        observed_candidate_ids = {
            observation.candidate_id
            for observation in price_evidence_svc.list_observations(db, workspace_id)
        }
        homologated_candidates = [
            candidate
            for candidate in homologated_candidates
            if candidate["new_candidate"]
            or candidate["candidate_id"] not in observed_candidate_ids
        ]
        homologated_route_exhausted = (
            not errors
            and len(homologated_contracts_filtered) < limit
            and len(homologated_atas_filtered) < limit
        )
        # A discovered homologated candidate still needs extraction and
        # assessment.  Do not supplement it with estimates in the same turn;
        # repeat the bounded route after the candidate has been reviewed.
        homologated_search_exhausted = homologated_route_exhausted and not homologated_candidates
        searches = [{
            "basis": "homologated",
            "sources": ["contratacoes_encerradas", "atas_registro_preco"],
            "results": len(homologated_results),
            "new_candidates": sum(item["new_candidate"] for item in homologated_candidates),
            "route_exhausted": homologated_route_exhausted,
        }]

        if not homologated_search_exhausted:
            return {
                "status": "homologated_search",
                "phase": "homologated",
                "workspace_id": workspace_id,
                "query": query_text,
                "collection": collection,
                "searches": searches,
                "candidates": homologated_candidates,
                "homologated_search_exhausted": False,
                "estimated_fallback_allowed": False,
                "estimated_fallback_used": False,
                "next_action": "review_homologated_candidates_before_estimated_fallback",
                "errors": errors,
            }

        try:
            estimated_contracts = ingestion_svc.buscar_lista_contratacoes(
                termo_busca=query_text,
                max_resultados=limit,
                status="todos",
            ) or []
        except Exception as exc:
            estimated_contracts = []
            errors.append(f"contratacoes estimadas publicadas: {exc}")
        try:
            estimated_atas = ingestion_svc.buscar_atas_rp(
                palavra_chave=query_text,
                somente_vigentes=False,
                tamanho_pagina=limit,
            ) or []
        except Exception as exc:
            estimated_atas = []
            errors.append(f"atas estimadas publicadas: {exc}")
        estimated_results = [
            result
            for result in [*estimated_contracts, *estimated_atas]
            if _search_result_basis(result) == "estimated"
        ]
        estimated_contracts_filtered = [
            result for result in estimated_contracts
            if _search_result_basis(result) == "estimated"
        ]
        estimated_atas_filtered = [
            result for result in estimated_atas
            if _search_result_basis(result) == "estimated"
        ]
        estimated_candidates, _ = _persist_search_results(
            estimated_results,
            basis="estimated",
        )
        searches.append({
            "basis": "estimated",
            "sources": ["contratacoes_publicadas", "atas_registro_preco"],
            "results": len(estimated_results),
            "new_candidates": sum(item["new_candidate"] for item in estimated_candidates),
            "route_exhausted": (
                len(estimated_contracts_filtered) < limit
                and len(estimated_atas_filtered) < limit
            ),
        })
        return {
            "status": "estimated_fallback" if estimated_candidates else "homologated_exhausted",
            "phase": "estimated",
            "workspace_id": workspace_id,
            "query": query_text,
            "collection": collection,
            "searches": searches,
            "candidates": estimated_candidates,
            "homologated_search_exhausted": True,
            "estimated_fallback_allowed": True,
            "estimated_fallback_used": bool(estimated_candidates),
            "next_action": "extract_and_assess_source_documents",
            "errors": errors,
        }
    def _source_document_metadata(
        candidate: WorkspaceCandidate,
        source_type: Optional[str],
        file_id: Optional[Any],
    ) -> tuple[str, Optional[str]]:
        """Return a stable evidence identity and cached document name."""
        normalized_source = str(source_type or "contratacao").strip().lower()
        normalized_file_id = str(file_id).strip() if file_id is not None else "candidate"
        source_identity = (
            f"pncp:{candidate.numero_controle_pncp}:"
            f"{normalized_source}:{normalized_file_id}"
        )
        cache_attr = {
            "contratacao": "arquivos_json",
            "ata": "atas_json",
            "contrato": "contratos_json",
        }.get(normalized_source, "arquivos_json")
        raw_cache = getattr(candidate, cache_attr, None)
        if not raw_cache:
            return source_identity, None
        try:
            documents = json.loads(raw_cache) if isinstance(raw_cache, str) else raw_cache
        except (TypeError, json.JSONDecodeError):
            return source_identity, None
        if not isinstance(documents, list):
            return source_identity, None
        for document in documents:
            if not isinstance(document, dict):
                continue
            document_id = document.get("id", document.get("id_documento"))
            if str(document_id) == normalized_file_id:
                name = document.get("titulo") or document.get("nome") or document.get("title")
                return source_identity, str(name) if name else None
        return source_identity, None

    def _persist_extracted_observations(
        candidate: WorkspaceCandidate,
        leitura: Dict[str, Any],
        itens: List[Dict[str, Any]],
        *,
        price_basis: Optional[str],
        referential_revision: Optional[str],
    ) -> tuple[List[Dict[str, Any]], List[str]]:
        """Persist only verified, explicitly sourced item/lot prices."""
        warnings: List[str] = []
        if not price_basis:
            return [], ["price_basis explícito é obrigatório para persistir observações."]
        if not referential_revision:
            return [], ["referential_revision confirmado é obrigatório para persistir observações."]
        source_identity, source_name = _source_document_metadata(
            candidate, leitura.get("source_type"), leitura.get("arquivo_id")
        )
        observations: List[Dict[str, Any]] = []
        for index, item in enumerate(itens):
            if not item.get("verificado"):
                continue
            unit_price = item.get("valor_unitario")
            total_price = item.get("valor_total")
            if not (
                (isinstance(unit_price, (int, float)) and unit_price > 0)
                or (isinstance(total_price, (int, float)) and total_price > 0)
            ):
                continue
            mode = str(item.get("modo_adjudicacao") or "").lower()
            observation_level = "lot" if "lote" in mode else "item"
            item_key = str(item.get("item_key") or item.get("item_num") or f"{observation_level}-{index + 1}")
            try:
                observation = price_evidence_svc.create_observation(
                    db,
                    workspace_id,
                    candidate.id,
                    source_identity=source_identity,
                    source_kind=leitura.get("source_type"),
                    source_reference=candidate.numero_controle_pncp,
                    source_document_id=(str(leitura["arquivo_id"]) if leitura.get("arquivo_id") is not None else None),
                    source_document_name=source_name,
                    observation_level=observation_level,
                    item_key=item_key,
                    description=str(item.get("descricao") or "").strip(),
                    quantity=item.get("quantidade"),
                    unit=str(item.get("unidade") or "").strip(),
                    unit_price=unit_price,
                    total_price=total_price,
                    observed_at=candidate.data_publicacao,
                    price_basis=price_basis,
                    price_origin="source_document",
                    evidence_quote=str(item.get("evidence_quote") or "").strip(),
                    evidence_page=item.get("pagina"),
                    evidence_pdf_path=item.get("pdf_path") or leitura.get("pdf_path") or leitura.get("file_path"),
                    verification_state="verified",
                    discovery_referential_revision=referential_revision,
                )
            except (TypeError, ValueError) as exc:
                warnings.append(f"item {item_key}: observação não persistida ({exc})")
                continue
            observations.append(price_evidence_svc.observation_payload(observation))
        return observations, warnings

    def extrair_tabela_de_precos(
        candidate_id: int,
        arquivo: Optional[Union[str, int]] = None,
        criterios_atuais: Optional[Dict[str, Any]] = None,
        contexto_maestro: Optional[str] = None,
        price_basis: Optional[str] = None,
        referential_revision: Optional[str] = None,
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
        
        if resultado_leitura.get("status") != "sucesso":
            return resultado_leitura
            
        extraction_key = (
            candidate_id, resultado_leitura.get("source_type"),
            resultado_leitura.get("arquivo_id"), resultado_leitura.get("pdf_path"),
        )
        extraction = document_extraction_cache.get(extraction_key, resultado_leitura)
        texto_pdf = extraction.get("texto", "")
        if not texto_pdf:
            return {"status": "erro", "erro": "Documento não possui texto extraível."}
        if llm is None:
            return {
                "status": "erro",
                "erro": "A extração estruturada deve ser executada dentro do runtime AGY.",
            }
            
        pages = _document_pages(extraction, resultado_leitura.get("pdf_path", ""))
        selected, pending, source_context = _select_document_passages(pages, 15_000, prefer_prices=True)
        coverage = _document_coverage(extraction, pages, selected, pending, source_context, 15_000)
        coverage_summary = _coverage_summary(coverage)

        # 2. Extração via LLM com schema enforcing
        prompt = (
            "Extraia a tabela de preços do documento abaixo. Para cada item, forneça a descrição exata, "
            "quantidade, unidade, valor_unitario, valor_total, modo_adjudicacao (Por Item ou Por Lote) e "
            "uma evidence_quote com a citação exata do documento que comprova os valores.\n"
            "evidence_quote deve conter somente texto literal da fonte, sem Markdown, rótulos de página ou caminho. "
            "A página e o arquivo serão associados programaticamente à citação.\n"
            "Se não encontrar preços nos trechos fornecidos, retorne itens: []; não conclua ausência no documento.\n"
            "ATENÇÃO: If a price is ambiguous or partially stated, mark as 'uncertain' and cite exact text.\n\n"
            + coverage_summary + "\nOrçamento de fonte: 15000 caracteres, incluindo rótulos.\n\n"
            + "Documento:\n" + source_context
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
                resposta = llm.invoke([
                    {"role": "system", "content": "Você é um assistente especializado em extração de preços de editais. Retorne um JSON estrito com uma lista 'itens' contendo: descricao, quantidade, unidade, valor_unitario, valor_total, modo_adjudicacao, e evidence_quote."},
                    {"role": "user", "content": prompt}
                ])
                
                texto_resp = resposta.content
                
                try:
                    if "```json" in texto_resp:
                        texto_resp = texto_resp.split("```json")[1].split("```")[0].strip()
                    elif "```" in texto_resp:
                        texto_resp = texto_resp.split("```")[1].split("```")[0].strip()
                    
                    parsed_json = json.loads(texto_resp)
                    itens_extraidos = parsed_json.get("itens", [])

                    for item in itens_extraidos:
                        if not isinstance(item, dict):
                            continue
                        for field in ("quantidade", "valor_unitario", "valor_total"):
                            item[field] = _normalize_brazilian_number(item.get(field))
                    
                    # Enforce schema on fallback
                    itens_validados = ItensList(
                        resumo_contextual=parsed_json.get("resumo_contextual", ""),
                        itens=itens_extraidos,
                    )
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
                literal_quote = " ".join(item_raw.get("evidence_quote", "").split())
                source_page = next((
                    page for page in pages
                    if literal_quote and literal_quote in " ".join(page["texto"].split())
                ), None)
                # Preserve the existing verifier and additionally require literal
                # source text (whitespace alone may differ). Never trust model page labels.
                is_verified = bool(verificacao and verificacao.verified and source_page is not None)
                pagina = source_page["pagina"] if is_verified else None
                
                if is_verified:
                    algum_passou = True
                    
                item_obj = ItemExtraido(
                    descricao=item_raw.get("descricao", ""),
                    quantidade=float(item_raw.get("quantidade", 1.0) or 1.0),
                    unidade=item_raw.get("unidade", "UN"),
                    valor_unitario=float(item_raw.get("valor_unitario", 0.0) or 0.0),
                    valor_total=float(item_raw.get("valor_total", 0.0) or 0.0),
                    modo_adjudicacao=item_raw.get("modo_adjudicacao", "Por Item"),
                    item_key=item_raw.get("item_key"),
                    evidence_quote=item_raw.get("evidence_quote", ""),
                    verificado=is_verified,
                    pagina=pagina,
                    pdf_path=resultado_leitura.get("file_path")
                )
                itens_finais.append({
                    **item_obj.model_dump(),
                    "pdf_path": source_page["pdf_path"] if is_verified else None,
                })
            
            # Se a verificação falhar, tenta novamente com prompt mais estrito
            if not algum_passou and itens_finais and attempt < max_attempts - 1:
                logger.info("Evidências falharam. Tentando extração com prompt estrito.")
                prompt += "\n\nATENÇÃO: A extração anterior falhou pois as evidence_quotes inventaram texto. Copie as aspas exatas (ipsis litteris) do documento."
                continue
            else:
                todos_falharam = not algum_passou
                break
            
        summary = f"Encontrados {len(itens_finais)} itens nos trechos fornecidos. {coverage_summary}"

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
                "resumo_contextual": summary,
                "cobertura": coverage,
                "itens": itens_finais,
                "todos_verificados": not todos_falharam
            }
            existentes.append(nova_extracao)
            candidate.extracoes_json = json.dumps(existentes, ensure_ascii=False)
            db.commit()

        observation_revision = _resolve_referential_revision(
            candidate_id, referential_revision
        )
        observations, observation_warnings = _persist_extracted_observations(
            cand or candidate,
            resultado_leitura,
            itens_finais,
            price_basis=price_basis,
            referential_revision=observation_revision,
        )
            
        return {
            "status": "sucesso",
            "candidate_id": candidate_id,
            "itens": itens_finais,
            "resumo_contextual": summary,
            "cobertura": coverage,
            "trechos_selecionados": [_passage_reference(p) for p in selected],
            "todos_verificados": not todos_falharam,
            "observations": observations,
            "observation_ids": [item["id"] for item in observations],
            "observations_created": len(observations),
            "observation_warnings": observation_warnings,
            "referential_revision": observation_revision,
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

        if llm is None:
            return {
                "status": "erro",
                "erro": "A comparação deve ser executada dentro do runtime AGY.",
                "candidate_id": candidate_id,
            }

        parsed = None
        for attempt in range(2):
            try:
                resposta = llm.invoke([{"role": "user", "content": prompt}])
                texto = resposta.content
                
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

    return [
        salvar_aprendizado,
        listar_candidatos,
        obter_detalhes_candidato,
        ler_documento,
        salvar_analise,
        destacar_candidato,
        gerar_relatorio_art23,
        buscar_pncp,
        buscar_evidencias_preco,
        extrair_tabela_de_precos,
        comparar_candidato,
    ]
