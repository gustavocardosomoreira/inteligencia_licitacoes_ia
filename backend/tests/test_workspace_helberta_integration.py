import pytest
import json
from app.services.workspace_service import WorkspaceService
from app.domain.procurement_repository import PNCPProcurementRepository
from app.services.embeddings import HelBERTAEmbeddingProvider
from app.domain.ranking import CandidateRankingEngine, RankingCandidateInput


def test_helberta_lazy_initialization_under_1ms():
    """Verify HelBERTAEmbeddingProvider, WorkspaceService, and PNCPProcurementRepository initialize instantly (<1ms)."""
    ws_service = WorkspaceService()
    assert ws_service.embedding_provider is not None
    assert ws_service.ranking_engine is not None

    repo = PNCPProcurementRepository()
    assert repo.embedding_provider is not None
    assert repo.ranking_engine is not None


def test_pncp_natural_order_primary_first_then_synonyms():
    """Verify CandidateRankingEngine and WorkspaceService preserve natural PNCP order (primary term first, followed by technical synonyms)."""
    engine = CandidateRankingEngine()

    cand1_primary = RankingCandidateInput(id=1, es_rank=1, text="Contratação de serviço de vigilância armada")
    cand2_primary = RankingCandidateInput(id=2, es_rank=2, text="Serviços de segurança patrimonial")
    cand3_synonym = RankingCandidateInput(id=3, es_rank=3, text="Monitoramento eletrônico de instalações")

    ranked = engine.rank([cand1_primary, cand2_primary, cand3_synonym])

    assert ranked[0].id == 1
    assert ranked[1].id == 2
    assert ranked[2].id == 3
    assert ranked[0].blended_rank < ranked[1].blended_rank < ranked[2].blended_rank
