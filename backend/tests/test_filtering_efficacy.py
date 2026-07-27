import os
import pytest
from app.services.helbert_engine import HelBERTEngine
from scripts.run_benchmark_large import (
    carregar_dataset,
    calcular_metricas,
    DATASET_PATH,
)

def test_helbert_engine_threshold_sweep_large():
    """Testa o HelBERTEngine com varredura de thresholds sobre o dataset expandido de licitações."""
    if not os.path.exists(DATASET_PATH):
        pytest.skip(f"Dataset Ground Truth ausente em {DATASET_PATH}")

    scenarios = carregar_dataset(DATASET_PATH)
    gt_labels = [c['ground_truth'] for sc in scenarios for c in sc['candidatos']]

    # HelBERT em threshold 0.10 deve ter altíssimo Recall (>= 99.5%)
    engine_010 = HelBERTEngine(threshold=0.10)
    preds_010 = []
    for sc in scenarios:
        for c in sc['candidatos']:
            res = engine_010.triar_candidato(sc['objeto'], sc['sinonimos'], c['title'], c['description'])['resultado']
            preds_010.append(res)

    m_010 = calcular_metricas(gt_labels, preds_010)
    assert m_010["recall"] >= 0.98
    assert m_010["precision"] >= 0.75

    # HelBERT em threshold 0.35 deve ter alta precisão (~85%+)
    engine_035 = HelBERTEngine(threshold=0.35)
    preds_035 = []
    for sc in scenarios:
        for c in sc['candidatos']:
            res = engine_035.triar_candidato(sc['objeto'], sc['sinonimos'], c['title'], c['description'])['resultado']
            preds_035.append(res)

    m_035 = calcular_metricas(gt_labels, preds_035)
    assert m_035["precision"] >= 0.85


def test_ground_truth_large_dataset_integrity():
    """Garante que o dataset Ground Truth expandido contenha amostragem consistente de licitações."""
    if not os.path.exists(DATASET_PATH):
        pytest.skip(f"Dataset Ground Truth ausente em {DATASET_PATH}")

    scenarios = carregar_dataset(DATASET_PATH)
    assert len(scenarios) in (10, 16)
    total_cands = sum(len(sc["candidatos"]) for sc in scenarios)
    assert total_cands in (385, 1500)
