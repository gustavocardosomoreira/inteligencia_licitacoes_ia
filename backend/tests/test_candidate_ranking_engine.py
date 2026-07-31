import pytest
from typing import List, Optional
from app.domain.ranking import (
    CandidateRankingEngine,
    RankingCandidateInput,
    RankingResult,
    EmbeddingProvider
)


class FakeHelbertaEmbeddingAdapter:
    """Mock/Fake implementation of EmbeddingProvider simulating a helBERTA model adapter."""
    def embed_single_text(self, text: str) -> Optional[List[float]]:
        if "computador" in text.lower() or "notebook" in text.lower():
            return [1.0, 0.0, 0.0]
        elif "servidor" in text.lower():
            return [0.8, 0.2, 0.0]
        elif "limpeza" in text.lower():
            return [0.0, 0.0, 1.0]
        return [0.5, 0.5, 0.0]

    def embed_texts(self, texts: List[str]) -> List[Optional[List[float]]]:
        return [self.embed_single_text(t) for t in texts]

    def cosine_similarity(self, vec_a: Optional[List[float]], vec_b: Optional[List[float]]) -> float:
        if not vec_a or not vec_b or len(vec_a) != len(vec_b):
            return 0.0
        import math
        dot = sum(a * b for a, b in zip(vec_a, vec_b))
        norm_a = math.sqrt(sum(a * a for a in vec_a))
        norm_b = math.sqrt(sum(b * b for b in vec_b))
        if norm_a == 0.0 or norm_b == 0.0:
            return 0.0
        sim = dot / (norm_a * norm_b)
        return max(0.0, min(1.0, (sim + 1.0) / 2.0))


def test_natural_pncp_search_order_preservation():
    engine = CandidateRankingEngine()
    
    cand_primary_1 = RankingCandidateInput(id=101, text="Primary query edital 1")
    cand_primary_2 = RankingCandidateInput(id=102, text="Primary query edital 2")
    cand_synonym_1 = RankingCandidateInput(id=201, text="Synonym edital 1")

    ranked = engine.rank([cand_primary_1, cand_primary_2, cand_synonym_1])

    assert len(ranked) == 3
    assert ranked[0].id == 101
    assert ranked[1].id == 102
    assert ranked[2].id == 201
    assert ranked[0].blended_rank < ranked[1].blended_rank < ranked[2].blended_rank
