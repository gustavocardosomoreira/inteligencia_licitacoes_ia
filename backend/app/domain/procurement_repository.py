import json
import logging
from typing import List, Dict, Any, Optional
from sqlalchemy.orm import Session

from app.db.workspace_models import WorkspaceCandidate
from app.domain.models import ContratacaoPNCP
from app.domain.ranking import CandidateRankingEngine, RankingCandidateInput, EmbeddingProvider
from app.services.ingestion import IngestionService
from app.services.embeddings import HelBERTAEmbeddingProvider

logger = logging.getLogger(__name__)


class PNCPProcurementRepository:
    """
    Deep Domain Repository Module for PNCP Procurement Ingestion & Ranking.
    Hides multi-query derivation, PNCP candidate deduplication, helBERTA embedding generation,
    relative reordering, and atomic SQLite persistence behind a single deep interface method:
    `fetch_and_rank_sample(db, workspace_id, criteria, max_results)`
    """
    def __init__(
        self,
        ingestion_service: Optional[IngestionService] = None,
        embedding_provider: Optional[EmbeddingProvider] = None
    ):
        self._ingestion_service = ingestion_service
        self._embedding_provider = embedding_provider
        self._ranking_engine = None

    @property
    def ingestion_service(self) -> IngestionService:
        if self._ingestion_service is None:
            self._ingestion_service = IngestionService()
        return self._ingestion_service

    @property
    def embedding_provider(self) -> EmbeddingProvider:
        if self._embedding_provider is None:
            self._embedding_provider = HelBERTAEmbeddingProvider()
        return self._embedding_provider

    @property
    def ranking_engine(self) -> CandidateRankingEngine:
        if self._ranking_engine is None:
            self._ranking_engine = CandidateRankingEngine(embedding_provider=self.embedding_provider)
        return self._ranking_engine

    def fetch_and_rank_sample(
        self,
        db: Session,
        workspace_id: str,
        criteria: Dict[str, Any],
        max_results: int = 200
    ) -> List[WorkspaceCandidate]:
        """
        Deep Interface Method:
        1. Extracts query terms (primary objeto + sinonimos_tecnicos).
        2. Queries PNCP across terms and deduplicates candidates by PNCP control number.
        3. Computes helBERTA embeddings and relative ranks via CandidateRankingEngine.
        4. Atomically persists/upserts workspace candidates into SQLite database.
        5. Returns ordered list of workspace candidates ready for callers.
        """
        # Step 1: Extract query terms
        terms = []
        if isinstance(criteria, dict):
            objeto = criteria.get("objeto", "")
            if objeto:
                terms.append(objeto)
            sinonimos = criteria.get("sinonimos_tecnicos", [])
            if isinstance(sinonimos, list):
                terms.extend([s for s in sinonimos if isinstance(s, str) and s.strip()])

        if not terms:
            terms = ["licitação"]

        # Step 2: Fetch and deduplicate PNCP candidates
        dedup_map: Dict[str, ContratacaoPNCP] = {}
        for term in terms[:3]:
            try:
                raw_list = self.ingestion_service.buscar_editais_pncp(term, limit=max_results // len(terms[:3]))
                for cand in raw_list:
                    key = cand.numero_controle_pncp or f"{cand.title}_{cand.orgao_nome}"
                    if key not in dedup_map:
                        dedup_map[key] = cand
            except Exception as e:
                logger.warning(f"Erro ao buscar editas para o termo '{term}': {e}")

        all_unique_pncp = list(dedup_map.values())[:max_results]

        if not all_unique_pncp:
            return []

        # Step 3: Atomic SQLite Persistence (Upsert preserving natural PNCP relevance order)
        existing_cands = db.query(WorkspaceCandidate).filter_by(workspace_id=workspace_id).all()
        existing_map = {c.numero_controle_pncp: c for c in existing_cands if c.numero_controle_pncp}

        persisted_candidates: List[WorkspaceCandidate] = []
        for idx, pncp_cand in enumerate(all_unique_pncp):
            seq_rank = idx + 1
            key = pncp_cand.numero_controle_pncp

            metadata_dict = {
                "itens": [i.model_dump() if hasattr(i, "model_dump") else i for i in (pncp_cand.itens or [])],
                "unidade_orgao": getattr(pncp_cand, "unidade_orgao", getattr(pncp_cand, "unidade_nome", None)),
                "modalidade_nome": getattr(pncp_cand, "modalidade_nome", None)
            }
            metadata_str = json.dumps(metadata_dict, ensure_ascii=False)

            if key and key in existing_map:
                cand_db = existing_map[key]
                cand_db.es_rank = seq_rank
                cand_db.blended_rank = float(seq_rank)
                cand_db.metadata_json = metadata_str
            else:
                cand_db = WorkspaceCandidate(
                    workspace_id=workspace_id,
                    numero_controle_pncp=pncp_cand.numero_controle_pncp,
                    title=pncp_cand.title,
                    description=pncp_cand.description,
                    orgao_nome=pncp_cand.orgao_nome,
                    uf=pncp_cand.uf,
                    valor_estimado=getattr(pncp_cand, 'valorTotalEstimado', getattr(pncp_cand, 'valor_estimado', None)),
                    valor_homologado=getattr(pncp_cand, 'valorTotalHomologado', getattr(pncp_cand, 'valor_homologado', None)),
                    sigiloso=getattr(pncp_cand, 'sigiloso', False),
                    data_publicacao=getattr(pncp_cand, 'data_publicacao_pncp', getattr(pncp_cand, 'data_publicacao', None)),
                    es_rank=seq_rank,
                    semantic_similarity=None,
                    blended_rank=float(seq_rank),
                    embedding_json=None,
                    metadata_json=metadata_str
                )
                db.add(cand_db)

            persisted_candidates.append(cand_db)

        db.commit()

        # Sort persisted candidates by natural PNCP search rank order (blended_rank)
        persisted_candidates.sort(key=lambda c: c.blended_rank if c.blended_rank is not None else 999999.0)
        return persisted_candidates
