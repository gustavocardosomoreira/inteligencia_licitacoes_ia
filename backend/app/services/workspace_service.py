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

logger = logging.getLogger(__name__)

class WorkspaceService:
    def __init__(self, ingestion_service: Optional[IngestionService] = None, triage_service: Optional[TriageService] = None):
        self.ingestion_service = ingestion_service or IngestionService()
        self._triage_service = triage_service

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
        estimated_value_min: Optional[float] = None,
        estimated_value_max: Optional[float] = None
    ) -> Workspace:
        """
        Creates a new Workspace, fetches candidates from PNCP up to max_pncp_results,
        computes embeddings, calculates initial blended ranks, and persists candidates.
        """
        criterios_str = json.dumps(criterios, ensure_ascii=False) if isinstance(criterios, dict) else str(criterios)
        
        workspace = Workspace(
            descricao_necessidade=descricao_necessidade,
            criterios_json=criterios_str,
            estimated_value_min=estimated_value_min,
            estimated_value_max=estimated_value_max,
            status="fetching"
        )
        db.add(workspace)
        db.commit()
        db.refresh(workspace)

        # Extract search term from criteria
        termo_busca = criterios.get("objeto") if isinstance(criterios, dict) else descricao_necessidade
        sinonimos = criterios.get("sinonimos_tecnicos", []) if isinstance(criterios, dict) else []

        # Fetch candidates from PNCP
        candidatos_brutos: List[ContratacaoPNCP] = []
        try:
            candidatos_brutos = self.ingestion_service.buscar_lista_contratacoes(
                termo_busca=termo_busca,
                max_resultados=max_pncp_results
            )
            if not candidatos_brutos and sinonimos:
                for sin in sinonimos:
                    novos = self.ingestion_service.buscar_lista_contratacoes(
                        termo_busca=sin,
                        max_resultados=max_pncp_results
                    )
                    candidatos_brutos.extend(novos)
                    if len(candidatos_brutos) >= max_pncp_results:
                        break
        except Exception as e:
            logger.error(f"Error fetching candidates for workspace {workspace.id}: {e}")

        # Limit candidates to max requested
        candidatos_brutos = candidatos_brutos[:max_pncp_results]

        # Compute query embedding
        query_text = f"{termo_busca}. {descricao_necessidade}"
        query_vec = embed_single_text(query_text)

        # Batch compute description embeddings for all candidates
        descriptions = [
            f"{c.title or ''}. {c.description or ''}"
            for c in candidatos_brutos
        ]
        candidate_vecs = embed_texts(descriptions) if descriptions else []

        # Create WorkspaceCandidate DB objects
        total_candidates = len(candidatos_brutos)
        for idx, cand in enumerate(candidatos_brutos):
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
                numero_controle_pncp=cand.numero_controle_pncp,
                title=cand.title,
                description=cand.description,
                valor_estimado=cand.valorTotalEstimado,
                orgao_nome=cand.orgao_nome,
                uf=cand.uf,
                data_publicacao=cand.data_publicacao_pncp,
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
        return workspace

    def get_workspace(self, db: Session, workspace_id: str) -> Optional[Workspace]:
        """
        Retrieves a workspace by ID.
        """
        return db.query(Workspace).filter_by(id=workspace_id).first()

    def get_candidates(
        self,
        db: Session,
        workspace_id: str,
        limit: int = 50,
        offset: int = 0,
        slm_tier: Optional[str] = None,
        user_flag: Optional[str] = None
    ) -> List[WorkspaceCandidate]:
        """
        Retrieves workspace candidates ordered by blended_rank ASC.
        """
        query = db.query(WorkspaceCandidate).filter_by(workspace_id=workspace_id)
        if slm_tier:
            query = query.filter_by(slm_tier=slm_tier)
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
        Recalculates blended_rank for all candidates in the workspace based on:
        1. Original ES rank
        2. Description semantic similarity
        3. User flag boosts (and active learning distance to applicable items)
        """
        candidates = db.query(WorkspaceCandidate).filter_by(workspace_id=workspace_id).all()
        if not candidates:
            return []

        total_candidates = len(candidates)

        # Collect embeddings of candidates flagged as "applicable"
        applicable_vecs = [
            json.loads(c.embedding_json)
            for c in candidates
            if c.user_flag == "applicable" and c.embedding_json
        ]

        for cand in candidates:
            cand_vec = json.loads(cand.embedding_json) if cand.embedding_json else None
            
            # Active learning boost: max similarity to any candidate the user liked
            active_learning_boost = 0.0
            if applicable_vecs and cand_vec and cand.user_flag != "applicable":
                max_sim_to_liked = max(cosine_similarity(cand_vec, app_vec) for app_vec in applicable_vecs)
                active_learning_boost = max_sim_to_liked * 0.30  # Up to +0.30 boost

            base_score = compute_blended_score(
                es_rank=cand.es_rank or 999,
                total_count=max(total_candidates, 1),
                semantic_similarity=cand.semantic_similarity,
                user_flag=cand.user_flag
            )
            
            final_score = base_score + active_learning_boost
            cand.blended_rank = 1000.0 - final_score * 100.0 + ((cand.es_rank or 999) * 0.1)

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
                meta_obj = self.ingestion_service.buscar_metadados_com_cache(cand.numero_controle_pncp)
                if meta_obj:
                    cand.metadata_json = json.dumps(meta_obj.model_dump(), ensure_ascii=False)
                    cand.metadata_fetched_at = datetime.utcnow()
            except Exception as e:
                logger.error(f"Error fetching metadata for {cand.numero_controle_pncp}: {e}")

        # Fetch files if missing
        if not cand.arquivos_json:
            try:
                arquivos = self.ingestion_service.listar_arquivos(cand.numero_controle_pncp)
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
                "slm_tier": cand.slm_tier,
                "slm_reasoning": cand.slm_reasoning,
                "user_flag": cand.user_flag,
                "blended_rank": cand.blended_rank
            },
            "metadata": metadata_dict,
            "arquivos": arquivos_list
        }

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
        criterios_dict = json.loads(ws.criterios_json) if isinstance(ws.criterios_json, str) else ws.criterios_json
        criterios_obj = CriteriosBusca(**criterios_dict) if isinstance(criterios_dict, dict) else CriteriosBusca(objeto=ws.descricao_necessidade)

        query = db.query(WorkspaceCandidate).filter_by(workspace_id=workspace_id)
        if candidate_ids:
            candidates = query.filter(WorkspaceCandidate.id.in_(candidate_ids)).all()
        else:
            candidates = query.filter(WorkspaceCandidate.slm_tier.is_(None)).order_by(WorkspaceCandidate.blended_rank.asc()).limit(limit).all()

        evaluated_candidates = []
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
                
                cand.slm_tier = triagem.resultado.value
                cand.slm_reasoning = triagem.analysis
                cand.slm_evaluated_at = datetime.utcnow()
                evaluated_candidates.append(cand)
            except Exception as e:
                logger.error(f"Error evaluating candidate {cand.id} with SLM: {e}")

        db.commit()
        return evaluated_candidates

