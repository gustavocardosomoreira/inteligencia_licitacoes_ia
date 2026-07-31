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
        """Returns normalized score based strictly on natural PNCP search position."""
        safe_total = max(total_count, 1)
        safe_es_rank = max(es_rank, 1)
        return 1.0 - ((safe_es_rank - 1) / safe_total)

    def rank(
        self,
        candidates: List[RankingCandidateInput],
        query_text: Optional[str] = None,
        criteria: Optional[Dict[str, Any]] = None,
        total_candidates: Optional[int] = None
    ) -> List[RankingCandidateInput]:
        """
        Preserves natural PNCP search relevance order without re-ranking.
        Candidates from the primary query term appear first in PNCP relevance order,
        followed by technical synonym candidates in search relevance order,
        with deduplication preserving the first occurrence.
        """
        if not candidates:
            return []

        for idx, cand in enumerate(candidates):
            seq_rank = idx + 1
            cand.es_rank = cand.es_rank if cand.es_rank is not None else seq_rank
            cand.blended_rank = float(seq_rank)

        return candidates
