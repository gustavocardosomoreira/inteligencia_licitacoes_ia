import os
import pytest
from app.services.helbert_engine import HelBERTEngine
from scripts.benchmark_efficacy import (
    carregar_ground_truth,
    calcular_metricas,
    executar_benchmark,
    DATASET_PATH,
)


def test_helbert_engine_similarity_scoring():
    """Valida o cálculo de similaridade semântica do HelBERT."""
    engine = HelBERTEngine(threshold=0.35)

    objeto = "Manutenção preventiva de ar condicionado"
    sinonimos = ["climatização", "limpeza de a/c"]

    # Match de alta similaridade
    cand_match = engine.triar_candidato(
        objeto_referencia=objeto,
        sinonimos=sinonimos,
        title="Prestação de serviço de manutenção em aparelhos de ar condicionado",
        description="Atendimento aos sistemas de climatização da prefeitura"
    )
    assert cand_match["resultado"] == "MATCH"
    assert cand_match["score"] > 0.35

    # Discard sem similaridade
    cand_discard = engine.triar_candidato(
        objeto_referencia=objeto,
        sinonimos=sinonimos,
        title="Fornecimento de materiais de pavimentação asfáltica",
        description="Obras e pavimentos urbanos"
    )
    assert cand_discard["resultado"] == "DISCARD"
    assert cand_discard["score"] < 0.35


def test_calcular_metricas_precision_recall():
    """Valida a precisão da matemática de matriz de confusão e métricas."""
    gt = ["MATCH", "MATCH", "DISCARD", "DISCARD"]
    pred = ["MATCH", "DISCARD", "MATCH", "DISCARD"]

    metricas = calcular_metricas(gt, pred)

    assert metricas["tp"] == 1
    assert metricas["fn"] == 1
    assert metricas["fp"] == 1
    assert metricas["tn"] == 1
    assert metricas["precision"] == 0.5
    assert metricas["recall"] == 0.5
    assert metricas["f1_score"] == 0.5


def test_executar_benchmark_com_dataset_real():
    """Executa a suíte de benchmark sobre a base real mercury_2_dataset_real.json."""
    if not os.path.exists(DATASET_PATH):
        pytest.skip(f"Dataset de benchmark ausente em {DATASET_PATH}")

    resultado = executar_benchmark(DATASET_PATH)

    assert resultado["total_amostras"] > 0
    assert "elasticsearch" in resultado
    assert "pre_filtragem" in resultado
    assert "helbert" in resultado

    # HelBERT atinge o maior F1-Score na amostragem
    assert resultado["helbert"]["f1_score"] > resultado["elasticsearch"]["f1_score"]
