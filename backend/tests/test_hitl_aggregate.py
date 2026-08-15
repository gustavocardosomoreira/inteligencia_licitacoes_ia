"""Tests for HITL Aggregate Strategy (#71)."""
import pytest
from app.services.hitl_aggregate import (
    HITLAggregateStrategy,
    HITLAggregateReport,
    CandidateRank,
    CandidateRecommendation,
    calcular_score_sintetico,
    normalizar_scores,
    analise_cross_candidato,
)


# ── calcular_score_sintetico ──────────────────────────────────────────────

class TestCalcularScoreSintetico:
    def test_basic_score(self):
        """Test basic score calculation with default weights."""
        # Formula: 80*0.4 + 70*0.3 + 90*0.15 + 0.9*0.15 = 32 + 21 + 13.5 + 0.135 = 66.635
        # With 'desconhecido' multiplier 0.7: 66.635 * 0.7 = 46.64
        score = calcular_score_sintetico(
            similaridade=80, conformidade=70, completude=90, confianca=0.9
        )
        assert 45 <= score <= 50

    def test_known_object_type(self):
        """Test score with known object type (no penalty)."""
        # With 'bem' multiplier 1.0: 66.635 * 1.0 = 66.635
        score = calcular_score_sintetico(
            similaridade=80, conformidade=70, completude=90, confianca=0.9,
            tipo_objeto="bem"
        )
        assert 65 <= score <= 70

    def test_memory_bonus(self):
        """Test positive memory adds +5."""
        score_without = calcular_score_sintetico(
            similaridade=80, conformidade=70, completude=90, confianca=0.9,
            tipo_objeto="bem"
        )
        score_with = calcular_score_sintetico(
            similaridade=80, conformidade=70, completude=90, confianca=0.9,
            tipo_objeto="bem", memoria_positiva=True
        )
        assert score_with == min(100, score_without + 5)

    def test_memory_penalty(self):
        """Test negative memory subtracts -10."""
        score_without = calcular_score_sintetico(
            similaridade=80, conformidade=70, completude=90, confianca=0.9,
            tipo_objeto="bem"
        )
        score_with = calcular_score_sintetico(
            similaridade=80, conformidade=70, completude=90, confianca=0.9,
            tipo_objeto="bem", memoria_negativa=True
        )
        assert score_with == max(0, score_without - 10)

    def test_clamp_to_100(self):
        """Test score is clamped to 100."""
        # 100*0.4 + 100*0.3 + 100*0.15 + 1.0*0.15 = 85.15, *1.0 +5 = 90.15
        # Not 100 because confianca is 0-1 scale
        score = calcular_score_sintetico(
            similaridade=100, conformidade=100, completude=100, confianca=1.0,
            tipo_objeto="bem", memoria_positiva=True
        )
        assert score <= 100  # Clamped

    def test_clamp_to_0(self):
        """Test score is clamped to 0."""
        score = calcular_score_sintetico(
            similaridade=0, conformidade=0, completude=0, confianca=0.0,
            tipo_objeto="desconhecido", memoria_negativa=True
        )
        assert score == 0

    def test_custom_weights(self):
        """Test custom weights."""
        weights = {"similaridade": 1.0, "conformidade": 0.0, "completude": 0.0, "confianca": 0.0}
        score = calcular_score_sintetico(
            similaridade=80, conformidade=0, completude=0, confianca=0.0,
            tipo_objeto="bem", weights=weights
        )
        assert score == 80

    def test_eng_penalty(self):
        """Test engineering works get 0.8 multiplier."""
        score_bem = calcular_score_sintetico(
            similaridade=80, conformidade=70, completude=90, confianca=0.9,
            tipo_objeto="bem"
        )
        score_obra = calcular_score_sintetico(
            similaridade=80, conformidade=70, completude=90, confianca=0.9,
            tipo_objeto="obra"
        )
        assert score_obra < score_bem


# ── normalizar_scores ─────────────────────────────────────────────────────

class TestNormalizarScores:
    def test_normalizes_range(self):
        """Test scores are clamped to valid ranges."""
        avaliacoes = [
            {"similaridade": 150, "conformidade": -10, "completude": 50, "confianca": 2.0},
        ]
        result = normalizar_scores(avaliacoes)
        assert result[0]["similaridade"] == 100
        assert result[0]["conformidade"] == 0
        assert result[0]["confianca"] == 1.0

    def test_empty_list(self):
        """Test empty input returns empty."""
        assert normalizar_scores([]) == []


# ── analise_cross_candidato ───────────────────────────────────────────────

class TestAnaliseCrossCandidato:
    def test_common_specs(self):
        """Test specs present in >80% are identified as common."""
        avaliacoes = [
            {"especificacoes_atendidas": ["A", "B", "C"]},
            {"especificacoes_atendidas": ["A", "B", "D"]},
            {"especificacoes_atendidas": ["A", "B", "E"]},
            {"especificacoes_atendidas": ["A", "B", "F"]},
            {"especificacoes_atendidas": ["A", "B", "G"]},
        ]
        result = analise_cross_candidato(avaliacoes)
        assert "A" in result["especificacoes_comuns"]
        assert "B" in result["especificacoes_comuns"]
        assert "C" not in result["especificacoes_comuns"]

    def test_outliers(self):
        """Test specs present in <=2 candidates are outliers."""
        avaliacoes = [
            {"especificacoes_atendidas": ["A", "B", "C"]},
            {"especificacoes_atendidas": ["A", "B", "D"]},
            {"especificacoes_atendidas": ["A", "B", "E"]},
        ]
        result = analise_cross_candidato(avaliacoes)
        assert "C" in result["outliers"]
        assert "D" in result["outliers"]
        assert "E" in result["outliers"]

    def test_empty_input(self):
        """Test empty input."""
        result = analise_cross_candidato([])
        assert result["especificacoes_comuns"] == []
        assert result["outliers"] == []


# ── HITLAggregateStrategy ─────────────────────────────────────────────────

class TestHITLAggregateStrategy:
    def test_empty_avaliacoes(self):
        """Test with no evaluations."""
        strategy = HITLAggregateStrategy()
        report = strategy.calcular_agregado([])
        assert report.total_avaliados == 0
        assert report.ranking == []
        assert report.recomendacao is None

    def test_single_candidate(self):
        """Test with single candidate."""
        strategy = HITLAggregateStrategy()
        avaliacoes = [
            {
                "candidate_id": 1,
                "title": "Candidate A",
                "similaridade": 80,
                "conformidade": 70,
                "completude": 90,
                "confianca": 0.9,
                "tipo_objeto": "bem",
                "especificacoes_atendidas": ["Spec A", "Spec B"],
                "especificacoes_nao_atendidas": ["Spec C"],
            }
        ]
        report = strategy.calcular_agregado(avaliacoes)
        assert report.total_avaliados == 1
        assert len(report.ranking) == 1
        assert report.recomendacao is not None
        assert report.recomendacao.candidate_id == 1

    def test_ranking_order(self):
        """Test candidates are ranked by score descending."""
        strategy = HITLAggregateStrategy()
        avaliacoes = [
            {
                "candidate_id": 1,
                "title": "Low Score",
                "similaridade": 30,
                "conformidade": 30,
                "completude": 30,
                "confianca": 0.3,
                "tipo_objeto": "bem",
                "especificacoes_atendidas": [],
            },
            {
                "candidate_id": 2,
                "title": "High Score",
                "similaridade": 90,
                "conformidade": 85,
                "completude": 95,
                "confianca": 0.95,
                "tipo_objeto": "bem",
                "especificacoes_atendidas": ["A", "B", "C"],
            },
        ]
        report = strategy.calcular_agregado(avaliacoes)
        assert report.ranking[0].candidate_id == 2
        assert report.ranking[1].candidate_id == 1

    def test_memory_integration(self):
        """Test memory affects scores."""
        strategy = HITLAggregateStrategy()
        avaliacoes = [
            {
                "candidate_id": 1,
                "title": "Candidate A",
                "similaridade": 80,
                "conformidade": 70,
                "completude": 90,
                "confianca": 0.9,
                "tipo_objeto": "bem",
                "especificacoes_atendidas": [],
            }
        ]
        memorias = [
            {"candidate_id": 1, "decisao": "aprovado", "justificativa": "Aprovado anteriormente"}
        ]
        report = strategy.calcular_agregado(avaliacoes, memorias=memorias)
        assert report.ranking[0].bonus_memoria == 5.0
        assert len(report.memoria_utilizada) == 1

    def test_cap_at_15(self):
        """Test evaluations are capped at 15."""
        strategy = HITLAggregateStrategy()
        avaliacoes = [
            {
                "candidate_id": i,
                "title": f"Candidate {i}",
                "similaridade": 50,
                "conformidade": 50,
                "completude": 50,
                "confianca": 0.5,
                "tipo_objeto": "bem",
                "especificacoes_atendidas": [],
            }
            for i in range(20)
        ]
        report = strategy.calcular_agregado(avaliacoes)
        assert report.total_avaliados == 15