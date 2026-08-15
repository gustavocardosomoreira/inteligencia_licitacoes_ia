"""Tests for PNCP Quick Discard (#75)."""
import pytest
from app.services.pncp_quick_discard import (
    PNCPQuickDiscard,
    QuickDiscardResult,
    QuickDiscardReport,
    verificar_relevancia_rapida,
    verificar_preco_rapido,
    verificar_score_rapido,
)


# ── verificar_relevancia_rapida ───────────────────────────────────────────

class TestVerificarRelevanciaRapida:
    def test_clean_candidate_passes(self):
        """Test that a clean candidate passes relevance check."""
        razoes = verificar_relevancia_rapida(
            "Notebook Dell Inspiron 15",
            "Notebook para uso corporativo",
            {"tipo_objeto": "notebook"}
        )
        assert razoes == []

    def test_irrelevant_keyword_rejected(self):
        """Test that candidates with irrelevant keywords are rejected."""
        razoes = verificar_relevancia_rapida(
            "Medicamentos Hospitalares 123/2024",
            "Aquisição de materiais",
            {}
        )
        assert len(razoes) > 0
        assert any("medicamentos hospitalares" in r.lower() for r in razoes)

    def test_type_mismatch_rejected(self):
        """Test that type mismatch is flagged."""
        razoes = verificar_relevancia_rapida(
            "Compra de material de escritório",
            "Canetas, papéis, clips",
            {"tipo_objeto": "notebook"}
        )
        assert len(razoes) > 0
        assert any("tipo de objeto" in r.lower() for r in razoes)

    def test_uf_mismatch_rejected(self):
        """Test that UF mismatch is flagged."""
        razoes = verificar_relevancia_rapida(
            "Notebook Dell",
            "Entrega em São Paulo",
            {"tipo_objeto": "notebook", "ufs": ["RJ"]}
        )
        assert len(razoes) > 0
        assert any("uf" in r.lower() for r in razoes)


# ── verificar_preco_rapido ────────────────────────────────────────────────

class TestVerificarPrecoRapido:
    def test_normal_price_passes(self):
        """Test that normal price passes."""
        razoes = verificar_preco_rapido(100.0, 100.0)
        assert razoes == []

    def test_high_price_rejected(self):
        """Test that price 50%+ above reference is rejected."""
        razoes = verificar_preco_rapido(160.0, 100.0)
        assert len(razoes) > 0
        assert any("acima" in r.lower() for r in razoes)

    def test_suspiciously_low_price_rejected(self):
        """Test that price 30%+ below reference is flagged."""
        razoes = verificar_preco_rapido(60.0, 100.0)
        assert len(razoes) > 0
        assert any("baixo" in r.lower() for r in razoes)

    def test_no_reference_passes(self):
        """Test that missing reference price passes."""
        razoes = verificar_preco_rapido(100.0, None)
        assert razoes == []


# ── verificar_score_rapido ────────────────────────────────────────────────

class TestVerificarScoreRapido:
    def test_base_score(self):
        """Test base score without matches."""
        score = verificar_score_rapido(
            {"title": "Generic Item", "descricao": "Generic description"},
            {}
        )
        assert score == 50.0

    def test_keyword_bonus(self):
        """Test keyword match adds bonus."""
        score = verificar_score_rapido(
            {"title": "Notebook Dell Inspiron", "descricao": "Laptop corporativo"},
            {"palavras_chave": ["notebook", "dell"]}
        )
        assert score > 50.0

    def test_type_bonus(self):
        """Test object type match adds bonus."""
        score = verificar_score_rapido(
            {"title": "Notebook Dell", "descricao": ""},
            {"tipo_objeto": "notebook"}
        )
        assert score > 50.0

    def test_uf_bonus(self):
        """Test UF match adds bonus."""
        score = verificar_score_rapido(
            {"title": "Item SP", "descricao": ""},
            {"ufs": ["SP"]}
        )
        assert score > 50.0

    def test_price_bonus(self):
        """Test price near reference adds bonus."""
        score = verificar_score_rapido(
            {"title": "Item", "descricao": "", "preco": 105.0},
            {"preco_referencia": 100.0}
        )
        assert score > 50.0


# ── PNCPQuickDiscard ──────────────────────────────────────────────────────

class TestPNCPQuickDiscard:
    def test_empty_candidates(self):
        """Test with no candidates."""
        discard = PNCPQuickDiscard()
        report = discard.analisar_rapido([], {})
        assert report.total_analisados == 0
        assert report.descartados == 0
        assert report.mantidos == 0

    def test_mixed_candidates(self):
        """Test with mix of relevant and irrelevant candidates."""
        discard = PNCPQuickDiscard()
        candidates = [
            {"id": 1, "title": "Notebook Dell Inspiron", "descricao": "Laptop corporativo"},
            {"id": 2, "title": "Pregão Eletrônico 123", "descricao": "Material de escritório"},
            {"id": 3, "title": "Monitor LG 24\"", "descricao": "Monitor LED Full HD"},
        ]
        report = discard.analisar_rapido(candidates, {"tipo_objeto": "notebook"})
        assert report.total_analisados == 3
        assert report.descartados >= 1  # At least the pregão one

    def test_report_structure(self):
        """Test report has correct structure."""
        discard = PNCPQuickDiscard()
        candidates = [
            {"id": 1, "title": "Item A", "descricao": "Desc A"},
        ]
        report = discard.analisar_rapido(candidates, {})
        assert isinstance(report, QuickDiscardReport)
        assert len(report.resultados) == 1
        assert isinstance(report.resultados[0], QuickDiscardResult)

    def test_price_filter(self):
        """Test price-based rejection."""
        discard = PNCPQuickDiscard()
        candidates = [
            {"id": 1, "title": "Item Caro", "descricao": "", "preco": 200.0},
            {"id": 2, "title": "Item Barato", "descricao": "", "preco": 50.0},
            {"id": 3, "title": "Item Normal", "descricao": "", "preco": 100.0},
        ]
        report = discard.analisar_rapido(
            candidates, {}, preco_referencia=100.0
        )
        # Item Caro (200) should be rejected (100% above)
        # Item Barato (50) should be rejected (50% below)
        # Item Normal (100) should pass
        discarded_ids = [r.candidate_id for r in report.resultados if r.discarded]
        assert 1 in discarded_ids
        assert 2 in discarded_ids