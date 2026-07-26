import json
import os
import sys
from typing import List, Dict, Any, Tuple

# Adiciona a raiz do backend ao PYTHONPATH para importação de módulos
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.services.helbert_engine import HelBERTEngine
from app.integrations.pncp import analisar_posicao_match

DATASET_PATH = os.path.abspath(os.path.join(
    os.path.dirname(__file__),
    "../app/utils/data/mercury_2_dataset_real.json"
))


def carregar_ground_truth(path: str) -> List[Dict[str, Any]]:
    if not os.path.exists(path):
        raise FileNotFoundError(f"Dataset de ground truth não encontrado em: {path}")
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def classificar_elasticsearch(objeto: str, title: str, description: str) -> str:
    """Simula a filtragem baseada em palavra-chave exata do Elasticsearch."""
    item = {"title": title, "description": description}
    pos = analisar_posicao_match(item, objeto)
    if pos in ("BOTH_TITLE_DESC", "TITLE", "DESCRIPTION"):
        return "MATCH"
    return "DISCARD"


def classificar_pre_filtragem_heuristica(objeto: str, sinonimos: List[str], title: str, description: str) -> str:
    """
    Simula a pré-filtragem do LLM/SLM analisando sobreposição de palavras-chave e sinônimos.
    """
    texto = f"{title or ''} {description or ''}".lower()
    termos = [objeto.lower()] + [s.lower() for s in (sinonimos or [])]
    for termo in termos:
        # Se algum termo/sinônimo relevante estiver contido no candidato
        tokens = [t for t in termo.split() if len(t) > 3]
        if any(tok in texto for tok in tokens):
            return "MATCH"
    return "DISCARD"


def calcular_metricas(ground_truths: List[str], predicoes: List[str]) -> Dict[str, Any]:
    """Calcula TP, FP, TN, FN, Precision, Recall e F1-Score."""
    tp = sum(1 for gt, pred in zip(ground_truths, predicoes) if gt in ("MATCH", "ACCEPT", "PARTIAL") and pred == "MATCH")
    fp = sum(1 for gt, pred in zip(ground_truths, predicoes) if gt == "DISCARD" and pred == "MATCH")
    tn = sum(1 for gt, pred in zip(ground_truths, predicoes) if gt == "DISCARD" and pred == "DISCARD")
    fn = sum(1 for gt, pred in zip(ground_truths, predicoes) if gt in ("MATCH", "ACCEPT", "PARTIAL") and pred == "DISCARD")

    precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
    recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
    f1 = (2 * precision * recall) / (precision + recall) if (precision + recall) > 0 else 0.0
    accuracy = (tp + tn) / (tp + fp + tn + fn) if (tp + fp + tn + fn) > 0 else 0.0

    return {
        "tp": tp, "fp": fp, "tn": tn, "fn": fn,
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1_score": round(f1, 4),
        "accuracy": round(accuracy, 4),
    }


def executar_benchmark(path: str = DATASET_PATH) -> Dict[str, Any]:
    cenarios = carregar_ground_truth(path)
    helbert = HelBERTEngine(threshold=0.20)

    gt_labels = []
    pred_es = []
    pred_pre_filtro = []
    pred_helbert = []

    for cenario in cenarios:
        criterios = cenario.get("criterios", {})
        objeto = criterios.get("objeto") or cenario.get("descricao_necessidade", "")
        sinonimos = criterios.get("sinonimos_tecnicos", [])

        candidatos = cenario.get("candidatos", [])
        for cand in candidatos:
            gt = cand.get("triagem_resultado", "DISCARD")
            title = cand.get("title", "")
            desc = cand.get("description", "")

            # Ground Truth
            gt_labels.append(gt)

            # 1. Elasticsearch
            res_es = classificar_elasticsearch(objeto, title, desc)
            pred_es.append(res_es)

            # 2. Pré-filtragem (LLM/Heurística)
            res_pre = classificar_pre_filtragem_heuristica(objeto, sinonimos, title, desc)
            pred_pre_filtro.append(res_pre)

            # 3. HelBERT
            res_helbert = helbert.triar_candidato(objeto, sinonimos, title, desc)["resultado"]
            pred_helbert.append(res_helbert)

    metricas_es = calcular_metricas(gt_labels, pred_es)
    metricas_pre = calcular_metricas(gt_labels, pred_pre_filtro)
    metricas_helbert = calcular_metricas(gt_labels, pred_helbert)

    return {
        "total_amostras": len(gt_labels),
        "elasticsearch": metricas_es,
        "pre_filtragem": metricas_pre,
        "helbert": metricas_helbert,
    }


def imprimir_relatorio(resultado: Dict[str, Any]):
    print("=" * 80)
    print(" 📊 RELATÓRIO COMPARATIVO DE EFICÁCIA DE FILTRAGEM DE LICITAÇÕES")
    print("=" * 80)
    print(f" Total de candidatos na amostragem (Ground Truth): {resultado['total_amostras']}\n")

    headers = ["Estratégia", "Precisão", "Recall", "F1-Score", "Acurácia", "TP", "FP", "TN", "FN"]
    row_fmt = "{:<25} {:<10} {:<10} {:<10} {:<10} {:<5} {:<5} {:<5} {:<5}"
    print(row_fmt.format(*headers))
    print("-" * 80)

    for nome, key in [
        ("Elasticsearch (PNCP)", "elasticsearch"),
        ("Pré-filtragem (LLM)", "pre_filtragem"),
        ("HelBERT (Filtro Semântico)", "helbert"),
    ]:
        m = resultado[key]
        print(row_fmt.format(
            nome,
            f"{m['precision']*100:.1f}%",
            f"{m['recall']*100:.1f}%",
            f"{m['f1_score']*100:.1f}%",
            f"{m['accuracy']*100:.1f}%",
            m['tp'], m['fp'], m['tn'], m['fn']
        ))
    print("=" * 80)


if __name__ == "__main__":
    res = executar_benchmark()
    imprimir_relatorio(res)
