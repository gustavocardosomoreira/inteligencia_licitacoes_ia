import json
import logging
from datetime import datetime
from typing import List, Dict, Any, Optional
from sqlalchemy.orm import Session

from app.db.workspace_models import Workspace, WorkspaceCandidate, WorkspaceChat
from app.domain.models import ContratacaoPNCP, CriteriosBusca
from app.services.ingestion import IngestionService
from app.services.triage import TriageService
from app.llm.router import RouterLLM
from app.services.embedding_service import (
    embed_texts,
    embed_single_text,
    cosine_similarity,
    compute_blended_score
)
from app.domain.ranking import CandidateRankingEngine, RankingCandidateInput

logger = logging.getLogger(__name__)

class WorkspaceService:
    def __init__(self, ingestion_service: Optional[IngestionService] = None, triage_service: Optional[TriageService] = None):
        self._ingestion_service = ingestion_service
        self._triage_service = triage_service

    def get_ingestion_service(self, db: Optional[Session] = None) -> IngestionService:
        if self._ingestion_service is not None:
            return self._ingestion_service
        return IngestionService(db_session=db)

    @property
    def triage_service(self) -> TriageService:
        if self._triage_service is None:
            llm = RouterLLM()
            self._triage_service = TriageService(llm=llm)
        return self._triage_service

    def create_workspace(
        self,
        db: Session,
        descricao_necessidade: str,
        criterios: Dict[str, Any],
        max_pncp_results: int = 200,
        tipo_busca: str = "editais",
        estimated_value_min: Optional[float] = None,
        estimated_value_max: Optional[float] = None
    ) -> Workspace:
        """
        Creates a new Workspace, calls LLM to generate structured criteria,
        fetches candidates from PNCP across primary query and synonyms, deduplicates them,
        computes embeddings, calculates initial blended ranks, and persists candidates.
        """
        # Call LLM to generate criteria if not provided or incomplete
        if not criterios or list(criterios.keys()) == ["objeto"] or "criterio_completo" not in criterios:
            try:
                criterios_obj = self.triage_service.gerar_criterios_de_busca(descricao_necessidade)
                if criterios_obj:
                    criterios = criterios_obj.model_dump()
            except Exception as e:
                logger.warning(f"Could not generate criteria via LLM, using fallback: {e}")

        criterios_str = json.dumps(criterios, ensure_ascii=False) if isinstance(criterios, dict) else str(criterios)
        
        workspace = Workspace(
            descricao_necessidade=descricao_necessidade,
            criterios_json=criterios_str,
            estimated_value_min=estimated_value_min,
            estimated_value_max=estimated_value_max,
            status="fetching",
            tipo_busca=tipo_busca,
            auto_triage_enabled=False
        )
        db.add(workspace)
        db.commit()
        db.refresh(workspace)

        # Extract search terms: primary object + up to 3 synonyms
        termo_busca = criterios.get("objeto") if isinstance(criterios, dict) and criterios.get("objeto") else descricao_necessidade
        sinonimos = criterios.get("sinonimos_tecnicos", []) if isinstance(criterios, dict) else []
        search_terms = [termo_busca] + [s for s in sinonimos if s and s != termo_busca][:3]

        ingestion_svc = self.get_ingestion_service(db)
        candidatos_brutos_map: Dict[str, Dict[str, Any]] = {}
        limit_per_term = min(100, max_pncp_results)

        def parse_ata_to_dict(ata):
            return {
                "numero_controle_pncp": ata.numero_controle_pncp_ata,
                "title": f"Ata {ata.numero_ata or ''}",
                "description": ata.objeto,
                "valor_estimado": ata.valor_estimado,
                "orgao_nome": ata.orgao_nome,
                "uf": ata.uf,
                "data_publicacao": ata.data_publicacao_pncp if hasattr(ata, 'data_publicacao_pncp') else None,
                "tipo_documento": "ata",
                "permite_adesao": ata.permite_adesao,
                "data_encerramento_proposta": None,
                "tem_resultado": True
            }

        def parse_edital_to_dict(ed):
            return {
                "numero_controle_pncp": ed.numero_controle_pncp,
                "title": ed.title,
                "description": ed.description,
                "valor_estimado": ed.valorTotalEstimado,
                "orgao_nome": ed.orgao_nome,
                "uf": ed.uf,
                "data_publicacao": ed.data_publicacao_pncp,
                "tipo_documento": "edital",
                "permite_adesao": None,
                "data_encerramento_proposta": getattr(ed, "data_encerramento_proposta", None),
                "tem_resultado": getattr(ed, "existe_resultado", False)
            }

        # Multi-term fetch & deduplication across search terms
        for term in search_terms:
            if len(candidatos_brutos_map) >= max_pncp_results:
                break
            try:
                if tipo_busca in ("editais", "ambos"):
                    eds = ingestion_svc.buscar_lista_contratacoes(termo_busca=term, max_resultados=limit_per_term)
                    for ed in eds:
                        if ed.numero_controle_pncp not in candidatos_brutos_map:
                            candidatos_brutos_map[ed.numero_controle_pncp] = parse_edital_to_dict(ed)

                if tipo_busca in ("atas", "ambos"):
                    atas = ingestion_svc.buscar_atas_rp(palavra_chave=term, tamanho_pagina=limit_per_term)
                    for ata in atas:
                        if ata.numero_controle_pncp not in candidatos_brutos_map:
                            candidatos_brutos_map[ata.numero_controle_pncp] = parse_ata_to_dict(ata)
            except Exception as e:
                logger.error(f"Error searching for term '{term}': {e}")

        # Fallback if 0 candidates found: extract key words
        if not candidatos_brutos_map:
            import re
            STOP_WORDS = {"compra", "contratacao", "empresa", "especializada", "prestacao", "servicos", "para", "festa", "cidade", "estado", "orgao", "municipio", "aquisicao", "projeto", "fornecimento"}
            words = [w.lower() for w in re.findall(r'\b[a-zA-ZáéíóúãõâêîôûçÁÉÍÓÚÃÕÂÊÎÔÛÇ]{4,}\b', termo_busca) if w.lower() not in STOP_WORDS]
            for kw in words:
                try:
                    eds = ingestion_svc.buscar_lista_contratacoes(termo_busca=kw, max_resultados=limit_per_term)
                    for ed in eds:
                        if ed.numero_controle_pncp not in candidatos_brutos_map:
                            candidatos_brutos_map[ed.numero_controle_pncp] = parse_edital_to_dict(ed)
                            if len(candidatos_brutos_map) >= max_pncp_results:
                                break
                except Exception as e:
                    logger.error(f"Error in keyword fallback '{kw}': {e}")

        candidatos_list = list(candidatos_brutos_map.values())[:max_pncp_results]

        # Compute query embedding against full necessity description
        query_text = f"{termo_busca}. {descricao_necessidade}"
        query_vec = embed_single_text(query_text)

        # Batch compute description embeddings for all deduplicated candidates
        descriptions = [
            f"{c['title'] or ''}. {c['description'] or ''}"
            for c in candidatos_list
        ]
        candidate_vecs = embed_texts(descriptions) if descriptions else []

        # Create WorkspaceCandidate DB objects
        total_candidates = len(candidatos_list)
        for idx, cand_dict in enumerate(candidatos_list):
            es_rank = idx + 1
            cand_vec = candidate_vecs[idx] if idx < len(candidate_vecs) else None
            
            sim_score = cosine_similarity(query_vec, cand_vec) if query_vec and cand_vec else None
            blended_score = compute_blended_score(
                es_rank=es_rank,
                total_count=max(total_candidates, 1),
                semantic_similarity=sim_score
            )
            # blended_rank: lower float = higher priority in queue
            blended_rank = 1000.0 - blended_score * 100.0 + (es_rank * 0.1)

            db_cand = WorkspaceCandidate(
                workspace_id=workspace.id,
                numero_controle_pncp=cand_dict["numero_controle_pncp"],
                title=cand_dict["title"],
                description=cand_dict["description"],
                valor_estimado=cand_dict["valor_estimado"],
                orgao_nome=cand_dict["orgao_nome"],
                uf=cand_dict["uf"],
                data_publicacao=cand_dict["data_publicacao"],
                tipo_documento=cand_dict["tipo_documento"],
                permite_adesao=cand_dict["permite_adesao"],
                data_encerramento_proposta=cand_dict.get("data_encerramento_proposta"),
                tem_resultado=cand_dict.get("tem_resultado", False),
                es_rank=es_rank,
                semantic_similarity=sim_score,
                blended_rank=blended_rank,
                embedding_json=json.dumps(cand_vec) if cand_vec else None
            )
            db.add(db_cand)

        workspace.total_candidates = total_candidates
        workspace.status = "ready"
        db.commit()
        db.refresh(workspace)

        # Trigger polite sequential background prefetch for candidate metadata (5 fast @ 300ms, up to 30 @ 5s, rest @ 10s)
        import threading
        thread = threading.Thread(
            target=self.prefetch_candidate_values_sequential,
            kwargs={"workspace_id": workspace.id, "fast_n": 5, "slow_n": 30},
            daemon=True
        )
        thread.start()

        return workspace

    def prefetch_candidate_values_sequential(
        self,
        workspace_id: str,
        fast_n: int = 5,
        slow_n: int = 30,
        db_session: Optional[Session] = None,
        top_n: Optional[int] = None
    ):
        """
        Three-stage polite background worker:
        - Stage 1 (first fast_n items, default 5): 300ms pause per candidate for fast initial loading.
        - Stage 2 (items fast_n to slow_n, default #6-30): 5.0s pause per candidate for moderate background loading.
        - Stage 3 (remaining items #31+): 10.0s pause per candidate for ultra-polite continuous background fetching.
        """
        if top_n is not None:
            fast_n = top_n

        import time
        from app.db.session import SessionLocal
        
        db = db_session if db_session is not None else SessionLocal()
        should_close = db_session is None
        try:
            candidates = db.query(WorkspaceCandidate).filter_by(workspace_id=workspace_id).order_by(WorkspaceCandidate.blended_rank.asc()).all()
            
            for idx, cand in enumerate(candidates):
                if cand.metadata_json is not None and cand.valor_estimado is not None:
                    continue
                
                try:
                    ingestion_svc = self.get_ingestion_service(db)
                    meta_obj = ingestion_svc.buscar_metadados_com_cache(cand.numero_controle_pncp)
                    if meta_obj:
                        cand.metadata_json = json.dumps(meta_obj.model_dump(), ensure_ascii=False)
                        cand.metadata_fetched_at = datetime.utcnow()
                        
                        val = meta_obj.valorTotalEstimado
                        if not val and meta_obj.itens:
                            val = sum((it.valorUnitarioEstimado or 0.0) * (it.quantidade or 1.0) for it in meta_obj.itens if it.valorUnitarioEstimado)
                        if val and (cand.valor_estimado is None or cand.valor_estimado == 0.0):
                            cand.valor_estimado = val
                        
                        db.commit()
                except Exception as e:
                    logger.error(f"Error in sequential prefetch for {cand.numero_controle_pncp}: {e}")
                
                # Apply Stage 1 delay (300ms for #1-5), Stage 2 delay (5s for #6-30), vs Stage 3 delay (10s for #31+)
                if idx < fast_n:
                    time.sleep(0.3)
                elif idx < slow_n:
                    time.sleep(5.0)
                else:
                    time.sleep(10.0)
        finally:
            if should_close:
                db.close()



    def get_workspace(self, db: Session, workspace_id: str) -> Optional[Workspace]:
        """
        Retrieves a workspace by ID.
        """
        return db.query(Workspace).filter_by(id=workspace_id).first()

    def get_workspace_stats(self, db: Session, workspace_id: str) -> Dict[str, Any]:
        """
        Computes aggregate statistics and summary metrics for a workspace.
        """
        ws = self.get_workspace(db, workspace_id)
        if not ws:
            return {}

        candidates = db.query(WorkspaceCandidate).filter_by(workspace_id=workspace_id).all()
        total_candidates = len(candidates)

        triagem_counts = {"MATCH": 0, "COMPLETO": 0, "PARCIAL": 0, "DISCARD": 0, "PENDENTE": 0}
        user_flag_counts = {"applicable": 0, "unapplicable": 0, "sem_flag": 0}
        
        valor_total_matches = 0.0
        match_candidates_summary = []

        for cand in candidates:
            res = cand.triagem_resultado
            if res in triagem_counts:
                triagem_counts[res] += 1
            else:
                triagem_counts["PENDENTE"] += 1

            flag = cand.user_flag
            if flag in user_flag_counts:
                user_flag_counts[flag] += 1
            else:
                user_flag_counts["sem_flag"] += 1

            if res in ("MATCH", "COMPLETO", "PARCIAL"):
                if cand.valor_estimado:
                    valor_total_matches += cand.valor_estimado
                match_candidates_summary.append({
                    "id": cand.id,
                    "numero_pncp": cand.numero_controle_pncp,
                    "title": cand.title,
                    "valor_estimado": cand.valor_estimado,
                    "triagem_resultado": cand.triagem_resultado,
                    "user_flag": cand.user_flag,
                    "orgao_nome": cand.orgao_nome
                })

        total_matches = triagem_counts["MATCH"] + triagem_counts["COMPLETO"] + triagem_counts["PARCIAL"]
        total_avaliados = total_candidates - triagem_counts["PENDENTE"]

        return {
            "workspace_id": workspace_id,
            "total_candidates": total_candidates,
            "total_avaliados": total_avaliados,
            "total_pendentes": triagem_counts["PENDENTE"],
            "total_matches": total_matches,
            "triagem_counts": triagem_counts,
            "user_flag_counts": user_flag_counts,
            "valor_total_matches": valor_total_matches,
            "match_candidates": match_candidates_summary
        }


    def get_candidates(
        self,
        db: Session,
        workspace_id: str,
        limit: int = 50,
        offset: int = 0,
        triagem_resultado: Optional[str] = None,
        slm_tier: Optional[str] = None,
        user_flag: Optional[str] = None
    ) -> List[WorkspaceCandidate]:
        """
        Retrieves workspace candidates ordered by blended_rank ASC.
        """
        query = db.query(WorkspaceCandidate).filter_by(workspace_id=workspace_id)
        effective_filter = triagem_resultado or slm_tier
        if effective_filter:
            query = query.filter_by(triagem_resultado=effective_filter)
        if user_flag:
            query = query.filter_by(user_flag=user_flag)
            
        return query.order_by(WorkspaceCandidate.blended_rank.asc()).offset(offset).limit(limit).all()

    def update_criteria(
        self,
        db: Session,
        workspace_id: str,
        new_criterios: Dict[str, Any]
    ) -> Optional[Workspace]:
        """
        Updates criteria for an existing workspace and re-computes similarity scores.
        """
        ws = self.get_workspace(db, workspace_id)
        if not ws:
            return None

        ws.criterios_json = json.dumps(new_criterios, ensure_ascii=False)
        ws.updated_at = datetime.utcnow()

        # Re-compute query vector and blended ranks
        termo_busca = new_criterios.get("objeto", ws.descricao_necessidade)
        query_text = f"{termo_busca}. {ws.descricao_necessidade}"
        query_vec = embed_single_text(query_text)

        candidates = db.query(WorkspaceCandidate).filter_by(workspace_id=workspace_id).all()
        total_candidates = len(candidates)

        for cand in candidates:
            cand_vec = json.loads(cand.embedding_json) if cand.embedding_json else None
            sim_score = cosine_similarity(query_vec, cand_vec) if query_vec and cand_vec else cand.semantic_similarity
            cand.semantic_similarity = sim_score
            
            blended_score = compute_blended_score(
                es_rank=cand.es_rank or 999,
                total_count=max(total_candidates, 1),
                semantic_similarity=sim_score,
                user_flag=cand.user_flag
            )
            cand.blended_rank = 1000.0 - blended_score * 100.0 + ((cand.es_rank or 999) * 0.1)

        db.commit()
        db.refresh(ws)
        return ws

    def flag_candidate(
        self,
        db: Session,
        workspace_id: str,
        candidate_id: int,
        user_flag: Optional[str]
    ) -> Optional[WorkspaceCandidate]:
        """
        Sets user_flag ("applicable" | "unapplicable" | None) and triggers Active Learning queue re-sort.
        """
        cand = db.query(WorkspaceCandidate).filter_by(id=candidate_id, workspace_id=workspace_id).first()
        if not cand:
            return None

        cand.user_flag = user_flag
        cand.user_flag_at = datetime.utcnow() if user_flag else None

        db.commit()

        # Active Learning: Re-calculate blended ranks incorporating user flag boosts
        self.rerank_workspace(db, workspace_id)
        db.refresh(cand)
        return cand

    def rerank_workspace(self, db: Session, workspace_id: str) -> List[WorkspaceCandidate]:
        """
        Recalculates blended_rank for all candidates in the workspace by extracting
        WorkspaceCandidate ORM entity data, delegating re-ranking to CandidateRankingEngine,
        and batch updating blended_rank in SQLite.
        """
        candidates = db.query(WorkspaceCandidate).filter_by(workspace_id=workspace_id).all()
        if not candidates:
            return []

        ranking_inputs = [
            RankingCandidateInput(
                id=cand.id,
                es_rank=cand.es_rank or 999,
                embedding=json.loads(cand.embedding_json) if cand.embedding_json else None,
                semantic_similarity=cand.semantic_similarity,
                user_flag=cand.user_flag,
                triagem_resultado=cand.triagem_resultado,
                blended_rank=cand.blended_rank,
                raw_candidate=cand
            )
            for cand in candidates
        ]

        engine = CandidateRankingEngine()
        engine.rank(ranking_inputs, total_candidates=len(candidates))

        for item in ranking_inputs:
            cand = item.raw_candidate
            if cand:
                cand.blended_rank = item.blended_rank
                if item.semantic_similarity is not None:
                    cand.semantic_similarity = item.semantic_similarity

        db.commit()
        return db.query(WorkspaceCandidate).filter_by(workspace_id=workspace_id).order_by(WorkspaceCandidate.blended_rank.asc()).all()

    def get_candidate_detail(
        self,
        db: Session,
        workspace_id: str,
        candidate_id: int
    ) -> Optional[Dict[str, Any]]:
        """
        Lazy fetches PNCP metadata and files for a candidate if not already cached.
        """
        cand = db.query(WorkspaceCandidate).filter_by(id=candidate_id, workspace_id=workspace_id).first()
        if not cand:
            return None

        # Fetch metadata if missing
        if not cand.metadata_json:
            try:
                meta_obj = self.get_ingestion_service(db).buscar_metadados_com_cache(cand.numero_controle_pncp)
                if meta_obj:
                    cand.metadata_json = json.dumps(meta_obj.model_dump(), ensure_ascii=False)
                    cand.metadata_fetched_at = datetime.utcnow()
                    
                    # Update valor_estimado if missing on candidate
                    val = meta_obj.valorTotalEstimado
                    if not val and meta_obj.itens:
                        val = sum((it.valorUnitarioEstimado or 0.0) * (it.quantidade or 1.0) for it in meta_obj.itens if it.valorUnitarioEstimado)
                    if val and (cand.valor_estimado is None or cand.valor_estimado == 0.0):
                        cand.valor_estimado = val
            except Exception as e:
                logger.error(f"Error fetching metadata for {cand.numero_controle_pncp}: {e}")


        # Fetch files if missing
        if not cand.arquivos_json:
            try:
                arquivos = self.get_ingestion_service(db).listar_arquivos(cand.numero_controle_pncp)
                if arquivos:
                    cand.arquivos_json = json.dumps([a.model_dump() for a in arquivos], ensure_ascii=False)
            except Exception as e:
                logger.error(f"Error fetching files for {cand.numero_controle_pncp}: {e}")


        db.commit()

        metadata_dict = json.loads(cand.metadata_json) if cand.metadata_json else None
        arquivos_list = json.loads(cand.arquivos_json) if cand.arquivos_json else []

        return {
            "candidate": {
                "id": cand.id,
                "numero_controle_pncp": cand.numero_controle_pncp,
                "title": cand.title,
                "description": cand.description,
                "valor_estimado": cand.valor_estimado,
                "orgao_nome": cand.orgao_nome,
                "uf": cand.uf,
                "data_publicacao": cand.data_publicacao,
                "triagem_resultado": cand.triagem_resultado,
                "triagem_justificativa": cand.triagem_justificativa,
                "slm_tier": cand.triagem_resultado,
                "slm_reasoning": cand.triagem_justificativa,
                "user_flag": cand.user_flag,
                "blended_rank": cand.blended_rank
            },
            "metadata": metadata_dict,
            "arquivos": arquivos_list
        }

    def download_all_files_zip(self, db: Session, workspace_id: str, max_candidates: int = 50) -> Optional[tuple[bytes, str]]:
        """
        Sequentially downloads all attached files for candidates in the workspace
        with a polite rate-limiting delay between downloads (400ms), packages them into a ZIP archive,
        and returns (zip_bytes, filename).
        """
        import io
        import os
        import re
        import time
        import zipfile

        ws = self.get_workspace(db, workspace_id)
        if not ws:
            return None

        candidates = self.get_candidates(db, workspace_id, limit=max_candidates)
        if not candidates:
            return None

        ingestion_svc = self.get_ingestion_service(db)
        zip_buffer = io.BytesIO()

        downloaded_count = 0
        with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as zf:
            for cand_idx, cand in enumerate(candidates):
                detail = self.get_candidate_detail(db, workspace_id, cand.id)
                arquivos = detail.get("arquivos", []) if detail else []
                if not arquivos:
                    continue

                safe_pncp = re.sub(r'[^a-zA-Z0-9_-]', '_', cand.numero_controle_pncp)
                cand_folder = f"cand_{cand_idx + 1}_{safe_pncp}"

                for arq in arquivos:
                    doc_id = arq.get("id") or arq.get("id_documento")
                    if not doc_id:
                        continue
                    nome_raw = arq.get("titulo") or arq.get("tipo_documento_nome") or f"doc_{doc_id}.pdf"
                    safe_filename = re.sub(r'[^a-zA-Z0-9_.-]', '_', str(nome_raw))
                    url_direta = arq.get("url")

                    start_dl = time.time()
                    file_path = ingestion_svc.download_e_armazenar_arquivo(
                        numero_controle_pncp=cand.numero_controle_pncp,
                        id_documento=doc_id,
                        nome_arquivo=safe_filename,
                        url_direta=url_direta
                    )
                    dl_elapsed = time.time() - start_dl

                    if file_path and os.path.exists(file_path):
                        zip_path = f"{cand_folder}/{doc_id}_{safe_filename}"
                        zf.write(file_path, arcname=zip_path)
                        downloaded_count += 1

                    # Apply polite download delay (400ms) if network request was executed
                    if dl_elapsed > 0.05:
                        time.sleep(0.4)

        if downloaded_count == 0:
            return None

        zip_buffer.seek(0)
        filename = f"workspace_{workspace_id[:8]}_arquivos.zip"
        return zip_buffer.getvalue(), filename

    def download_candidate_files_zip(self, db: Session, workspace_id: str, candidate_id: int) -> Optional[tuple[bytes, str]]:
        """
        Sequentially downloads all attached files for a single candidate/contratação
        with a polite rate-limiting delay between downloads (400ms), packages them into a ZIP archive,
        and returns (zip_bytes, filename).
        """
        import io
        import os
        import re
        import time
        import zipfile

        detail = self.get_candidate_detail(db, workspace_id, candidate_id)
        if not detail or not detail.get("candidate"):
            return None

        cand = detail["candidate"]
        arquivos = detail.get("arquivos", [])
        if not arquivos:
            return None

        ingestion_svc = self.get_ingestion_service(db)
        zip_buffer = io.BytesIO()

        safe_pncp = re.sub(r'[^a-zA-Z0-9_-]', '_', cand["numero_controle_pncp"])
        downloaded_count = 0

        with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as zf:
            for arq in arquivos:
                doc_id = arq.get("id") or arq.get("id_documento")
                if not doc_id:
                    continue
                nome_raw = arq.get("titulo") or arq.get("tipo_documento_nome") or f"doc_{doc_id}.pdf"
                safe_filename = re.sub(r'[^a-zA-Z0-9_.-]', '_', str(nome_raw))
                url_direta = arq.get("url")

                start_dl = time.time()
                file_path = ingestion_svc.download_e_armazenar_arquivo(
                    numero_controle_pncp=cand["numero_controle_pncp"],
                    id_documento=doc_id,
                    nome_arquivo=safe_filename,
                    url_direta=url_direta
                )
                dl_elapsed = time.time() - start_dl

                if file_path and os.path.exists(file_path):
                    zip_path = f"{doc_id}_{safe_filename}"
                    zf.write(file_path, arcname=zip_path)
                    downloaded_count += 1

                # Apply polite download delay (400ms) if network request was executed
                if dl_elapsed > 0.05:
                    time.sleep(0.4)

        if downloaded_count == 0:
            return None

        zip_buffer.seek(0)
        filename = f"contratacao_{safe_pncp}_arquivos.zip"
        return zip_buffer.getvalue(), filename

    def evaluate_batch(
        self,
        db: Session,
        workspace_id: str,
        candidate_ids: Optional[List[int]] = None,
        limit: int = 50
    ) -> List[WorkspaceCandidate]:
        """
        Runs SLM batch evaluation on candidates in the workspace.
        If candidate_ids is provided, evaluates those specific candidates.
        Otherwise, evaluates top `limit` un-evaluated candidates ordered by blended_rank.
        """
        ws = self.get_workspace(db, workspace_id)
        if not ws:
            return []

        # Parse criteria
        if isinstance(ws.criterios_json, dict):
            criterios_dict = ws.criterios_json
        else:
            try:
                criterios_dict = json.loads(ws.criterios_json) if ws.criterios_json else {}
            except Exception:
                criterios_dict = {}
        criterios_obj = CriteriosBusca(**criterios_dict) if isinstance(criterios_dict, dict) and criterios_dict else CriteriosBusca(objeto=ws.descricao_necessidade)

        query = db.query(WorkspaceCandidate).filter_by(workspace_id=workspace_id)
        if candidate_ids:
            candidates = query.filter(WorkspaceCandidate.id.in_(candidate_ids)).all()
        else:
            candidates = query.filter(WorkspaceCandidate.triagem_resultado.is_(None)).order_by(WorkspaceCandidate.blended_rank.asc()).limit(limit).all()

        evaluated_candidates = []
        
        # Verifica se o agrupamento por lote LLM está ativado na workspace ou passado explicitamente
        use_llm_batch = getattr(ws, "llm_batch_enabled", False)
        batch_size = getattr(ws, "llm_batch_size", 10) or 10

        if use_llm_batch:
            logger.info(f"[workspace_service] Triando {len(candidates)} candidatos via Lote LLM (batch_size={batch_size})")
            candidates_data = []
            for cand in candidates:
                detail = self.get_candidate_detail(db, workspace_id, cand.id)
                meta_dict = detail.get("metadata") if detail else None
                candidates_data.append({
                    "id": cand.id,
                    "title": cand.title,
                    "description": cand.description,
                    "valor": cand.valor_estimado,
                    "metadata_dict": meta_dict
                })

            resultados_map = self.triage_service.avaliar_candidatos_batch_llm(
                criterios=criterios_obj,
                candidates_data=candidates_data,
                llm_batch_size=batch_size
            )

            for cand in candidates:
                cand_id_str = str(cand.id)
                if cand_id_str in resultados_map:
                    triagem = resultados_map[cand_id_str]
                    cand.triagem_resultado = triagem.resultado.value
                    cand.triagem_justificativa = triagem.analysis
                    cand.triagem_avaliado_em = datetime.utcnow()

                    score = compute_blended_score(
                        es_rank=cand.es_rank or 999,
                        total_count=max(ws.total_candidates or 100, 1),
                        semantic_similarity=cand.semantic_similarity,
                        user_flag=cand.user_flag,
                        triagem_resultado=cand.triagem_resultado
                    )
                    cand.blended_rank = 1000.0 - score * 100.0 + ((cand.es_rank or 999) * 0.1)
                    evaluated_candidates.append(cand)
        else:
            for cand in candidates:
                # Lazy fetch metadata detail first to enrich prompt
                detail = self.get_candidate_detail(db, workspace_id, cand.id)
                meta_dict = detail.get("metadata") if detail else None

                try:
                    triagem = self.triage_service.avaliar_candidato_single(
                        criterios=criterios_obj,
                        candidate_title=cand.title,
                        candidate_description=cand.description,
                        candidate_valor=cand.valor_estimado,
                        metadata_dict=meta_dict
                    )
                    
                    cand.triagem_resultado = triagem.resultado.value
                    cand.triagem_justificativa = triagem.analysis
                    cand.triagem_avaliado_em = datetime.utcnow()

                    # Re-calculate blended rank score with triagem_resultado modifier (DISCARD candidates pushed to bottom)
                    score = compute_blended_score(
                        es_rank=cand.es_rank or 999,
                        total_count=max(ws.total_candidates or 100, 1),
                        semantic_similarity=cand.semantic_similarity,
                        user_flag=cand.user_flag,
                        triagem_resultado=cand.triagem_resultado
                    )
                    cand.blended_rank = 1000.0 - score * 100.0 + ((cand.es_rank or 999) * 0.1)

                    evaluated_candidates.append(cand)
                except Exception as e:
                    logger.error(f"Error evaluating candidate {cand.id} with triage service: {e}")

        db.commit()
        return evaluated_candidates

    def get_workspace_chat_history(self, db: Session, workspace_id: str) -> List[WorkspaceChat]:
        """
        Retrieves workspace chat messages ordered chronologically.
        """
        return db.query(WorkspaceChat).filter_by(workspace_id=workspace_id).order_by(WorkspaceChat.id.asc()).all()

    def save_workspace_chat_history(
        self,
        db: Session,
        workspace_id: str,
        messages: List[Any],
        sdk_conversation_id: Optional[str] = None
    ) -> Optional[List[WorkspaceChat]]:
        """
        Replaces workspace chat message history and updates sdk_conversation_id.
        """
        ws = self.get_workspace(db, workspace_id)
        if not ws:
            return None

        if sdk_conversation_id is not None:
            ws.sdk_conversation_id = sdk_conversation_id

        # Replace existing messages
        db.query(WorkspaceChat).filter_by(workspace_id=workspace_id).delete()

        new_chats = []
        for msg in messages:
            role = getattr(msg, "role", None) if hasattr(msg, "role") else (msg.get("role") if isinstance(msg, dict) else None)
            content = getattr(msg, "content", None) if hasattr(msg, "content") else (msg.get("content") if isinstance(msg, dict) else None)
            candidate_id = getattr(msg, "candidate_id", None) if hasattr(msg, "candidate_id") else (msg.get("candidate_id") if isinstance(msg, dict) else None)

            chat_item = WorkspaceChat(
                workspace_id=workspace_id,
                candidate_id=candidate_id,
                role=role,
                content=content
            )
            db.add(chat_item)
            new_chats.append(chat_item)

        db.commit()
        for chat_item in new_chats:
            db.refresh(chat_item)

        db.refresh(ws)
        return new_chats

