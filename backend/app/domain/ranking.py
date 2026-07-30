import math
from typing import Protocol, List, Optional, Dict, Any, runtime_checkable
from dataclasses import dataclass, field


@runtime_checkable
class EmbeddingProvider(Protocol):
    """Seam protocol for text embedding models and similarity calculations (e.g. helBERTA, Gemini, or in-memory test mocks)."""
    def embed_single_text(self, text: str) -> Optional[List[float]]:
        ...

    def embed_texts(self, texts: List[str]) -> List[Optional[List[float]]]:
        ...

    def cosine_similarity(self, vec_a: Optional[List[float]], vec_b: Optional[List[float]]) -> float:
        ...


@dataclass
class RankingCandidateInput:
    """Standardized domain input structure for candidate ranking."""
    id: Any
    es_rank: int = 999
    embedding: Optional[List[float]] = None
    semantic_similarity: Optional[float] = None
    user_flag: Optional[str] = None  # "applicable", "unapplicable", None
    triagem_resultado: Optional[str] = None  # "MATCH", "COMPLETO", "PARCIAL", "DISCARD", None
    text: Optional[str] = None
    blended_rank: Optional[float] = None
    raw_candidate: Optional[Any] = None


@dataclass
class RankingResult:
    """Detailed score summary for ranking diagnostics."""
    candidate_id: Any
    es_rank: int
    semantic_similarity: Optional[float]
    user_flag: Optional[str]
    triagem_resultado: Optional[str]
    active_learning_boost: float
    base_score: float
    final_score: float
    blended_rank: float
    candidate_input: Optional[RankingCandidateInput] = None


class CandidateRankingEngine:
    """
    Pure domain component responsible for re-ranking workspace candidates.
    Encapsulates cosine similarity, Active Learning boost (+0.30 for items similar to 'applicable'),
    triage penalties/boosts, and blended_rank calculation.
    """
    def __init__(self, embedding_provider: Optional[EmbeddingProvider] = None):
        self.embedding_provider = embedding_provider

    def _cosine_similarity(self, vec_a: Optional[List[float]], vec_b: Optional[List[float]]) -> float:
        if self.embedding_provider and hasattr(self.embedding_provider, "cosine_similarity"):
            return self.embedding_provider.cosine_similarity(vec_a, vec_b)
        
        if not vec_a or not vec_b or len(vec_a) != len(vec_b):
            return 0.0

        dot_product = sum(a * b for a, b in zip(vec_a, vec_b))
        norm_a = math.sqrt(sum(a * a for a in vec_a))
        norm_b = math.sqrt(sum(b * b for b in vec_b))

        if norm_a == 0.0 or norm_b == 0.0:
            return 0.0

        similarity = dot_product / (norm_a * norm_b)
        return max(0.0, min(1.0, (similarity + 1.0) / 2.0))

    def compute_blended_score(
        self,
        es_rank: int,
        total_count: int,
        semantic_similarity: Optional[float] = None,
        user_flag: Optional[str] = None,
        triagem_resultado: Optional[str] = None
    ) -> float:
        safe_total = max(total_count, 1)
        safe_es_rank = max(es_rank, 1)
        base_es_score = 1.0 - ((safe_es_rank - 1) / safe_total)

        semantic_modifier = 0.0
        if semantic_similarity is not None:
            semantic_modifier = (semantic_similarity - 0.5) * 0.4

        flag_modifier = 0.0
        if user_flag == "applicable":
            flag_modifier = 0.50
        elif user_flag == "unapplicable":
            flag_modifier = -0.50

        tier_modifier = 0.0
        if triagem_resultado in ("MATCH", "COMPLETO"):
            tier_modifier = 0.50
        elif triagem_resultado == "PARCIAL":
            tier_modifier = 0.20
        elif triagem_resultado == "DISCARD":
            tier_modifier = -1.0

        return base_es_score + semantic_modifier + flag_modifier + tier_modifier

    def rank(
        self,
        candidates: List[RankingCandidateInput],
        query_text: Optional[str] = None,
        criteria: Optional[Dict[str, Any]] = None,
        total_candidates: Optional[int] = None
    ) -> List[RankingCandidateInput]:
        """
        Pure re-ranking method.
        Updates semantic_similarity and blended_rank for each candidate and returns
        the list ordered by blended_rank ASC (lower float = higher priority).
        """
        if not candidates:
            return []

        total_count = total_candidates if total_candidates is not None else len(candidates)

        query_vec: Optional[List[float]] = None
        if query_text and self.embedding_provider:
            query_vec = self.embedding_provider.embed_single_text(query_text)

        for cand in candidates:
            if cand.embedding is None and cand.text and self.embedding_provider:
                cand.embedding = self.embedding_provider.embed_single_text(cand.text)

            if query_vec and cand.embedding:
                cand.semantic_similarity = self._cosine_similarity(query_vec, cand.embedding)

        # Active Learning: Collect embeddings of candidates flagged as "applicable"
        applicable_vecs = [
            c.embedding
            for c in candidates
            if c.user_flag == "applicable" and c.embedding is not None
        ]

        for cand in candidates:
            safe_es_rank = cand.es_rank if cand.es_rank is not None else 999
            active_learning_boost = 0.0

            if applicable_vecs and cand.embedding and cand.user_flag != "applicable":
                max_sim_to_liked = max(self._cosine_similarity(cand.embedding, app_vec) for app_vec in applicable_vecs)
                active_learning_boost = max_sim_to_liked * 0.30

            base_score = self.compute_blended_score(
                es_rank=safe_es_rank,
                total_count=total_count,
                semantic_similarity=cand.semantic_similarity,
                user_flag=cand.user_flag,
                triagem_resultado=cand.triagem_resultado
            )

            final_score = base_score + active_learning_boost
            cand.blended_rank = 1000.0 - final_score * 100.0 + (safe_es_rank * 0.1)

        candidates.sort(key=lambda c: c.blended_rank if c.blended_rank is not None else 999999.0)
        return candidates
