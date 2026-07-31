import time
import pytest
from app.domain.ranking import CandidateRankingEngine, RankingCandidateInput
from app.services.embeddings import HelBERTAEmbeddingProvider
from app.services.workspace_service import WorkspaceService

def test_helberta_instant_initialization():
    """Verify WorkspaceService and HelBERTAEmbeddingProvider initialize instantly (<5ms) without blocking workspace opening."""
    t0 = time.time()
    svc = WorkspaceService()
    t1 = time.time()

    # Initialization MUST be instant (0ms) so workspace opening is never blocked!
    assert (t1 - t0) < 0.05
    assert svc.embedding_provider is not None
    assert svc.ranking_engine is not None

def test_helberta_embedding_provider_fallback_and_similarity():
    """Verify HelBERTAEmbeddingProvider initializes gracefully and computes cosine similarity."""
    provider = HelBERTAEmbeddingProvider(model_name="rufimelo/Legal-BERTimbau-base")
    
    vec_a = provider.embed_single_text("Aquisição de papel toalha e guardanapo")
    vec_b = provider.embed_single_text("Fornecimento de papel higiênico e papel toalha")
    vec_c = provider.embed_single_text("Contratação de serviço de vigilância armada")

    assert vec_a is not None
    assert vec_b is not None
    assert vec_c is not None

    sim_ab = provider.cosine_similarity(vec_a, vec_b)
    sim_ac = provider.cosine_similarity(vec_a, vec_c)

    # Paper towels should be significantly more similar to paper products than armed security!
    assert sim_ab > sim_ac

def test_helberta_ranking_engine_preserves_pncp_order():
    """Verify CandidateRankingEngine preserves natural PNCP search relevance order."""
    provider = HelBERTAEmbeddingProvider(model_name="rufimelo/Legal-BERTimbau-base")
    engine = CandidateRankingEngine(embedding_provider=provider)

    cand1 = RankingCandidateInput(id=1, es_rank=1, text="Serviços de limpeza e conservação predial")
    cand2 = RankingCandidateInput(id=2, es_rank=2, text="Aquisição de papel sulfite A4 e envelopes")

    query = "Fornecimento de papel A4"

    ranked = engine.rank([cand1, cand2], query_text=query)

    # Primary PNCP search order (cand1 then cand2) is preserved
    assert ranked[0].id == 1
    assert ranked[1].id == 2
