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


def test_pure_blended_rank_calculation():
    engine = CandidateRankingEngine()
    
    cand1 = RankingCandidateInput(
        id=1,
        es_rank=1,
        semantic_similarity=0.9,
        user_flag=None,
        triagem_resultado=None
    )
    cand2 = RankingCandidateInput(
        id=2,
        es_rank=2,
        semantic_similarity=0.5,
        user_flag=None,
        triagem_resultado=None
    )

    ranked = engine.rank([cand1, cand2], total_candidates=10)

    assert len(ranked) == 2
    assert ranked[0].id == 1
    assert ranked[0].blended_rank < ranked[1].blended_rank


def test_triagem_penalties_and_boosts():
    engine = CandidateRankingEngine()

    cand_discard = RankingCandidateInput(
        id=1,
        es_rank=1,
        semantic_similarity=0.9,
        triagem_resultado="DISCARD"
    )
    cand_match = RankingCandidateInput(
        id=2,
        es_rank=5,
        semantic_similarity=0.5,
        triagem_resultado="MATCH"
    )

    ranked = engine.rank([cand_discard, cand_match], total_candidates=10)

    assert ranked[0].id == 2
    assert ranked[1].id == 1


def test_active_learning_boost():
    engine = CandidateRankingEngine()

    cand_liked = RankingCandidateInput(
        id=10,
        es_rank=1,
        embedding=[1.0, 0.0, 0.0],
        user_flag="applicable"
    )
    cand_similar = RankingCandidateInput(
        id=11,
        es_rank=5,
        embedding=[0.9, 0.1, 0.0],
        user_flag=None
    )
    cand_dissimilar = RankingCandidateInput(
        id=12,
        es_rank=5,
        embedding=[0.0, 0.0, 1.0],
        user_flag=None
    )

    ranked = engine.rank([cand_liked, cand_similar, cand_dissimilar], total_candidates=20)

    ranked_map = {c.id: c for c in ranked}
    assert ranked_map[11].blended_rank < ranked_map[12].blended_rank


def test_embedding_provider_seam_with_helberta():
    adapter = FakeHelbertaEmbeddingAdapter()
    engine = CandidateRankingEngine(embedding_provider=adapter)

    query_text = "Aquisição de computadores e notebooks para escritório"

    cand_notebook = RankingCandidateInput(
        id=101,
        es_rank=3,
        text="Fornecimento de notebooks corporativos de alta performance"
    )
    cand_limpeza = RankingCandidateInput(
        id=102,
        es_rank=1,
        text="Contratação de serviço de limpeza predial"
    )

    ranked = engine.rank([cand_notebook, cand_limpeza], query_text=query_text, total_candidates=100)

    assert ranked[0].id == 101
    assert ranked[1].id == 102
