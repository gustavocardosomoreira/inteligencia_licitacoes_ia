import os
import sys
import json
import time
import logging
import argparse
from typing import List, Dict, Any

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.services.helbert_engine import HelBERTEngine
from app.domain.models import CriteriosBusca, TipoClassificacao
from app.llm.router import RouterLLM
from app.services.triage import TriageService
from app.llm.circuit_breaker import circuit_breaker
from app.db.session import SessionLocal
from app.db.models import LLMProvider

DATASET_PATH = os.path.abspath(os.path.join(
    os.path.dirname(__file__),
    "../data/ground_truth_1500_evaluated.json"
))

def reset_llm_circuit_breakers():
    """Reseta todos os circuit breakers em memória e no banco de dados."""
    try:
        db = SessionLocal()
        providers = db.query(LLMProvider).all()
        for p in providers:
            p.circuit_state = "closed"
            p.circuit_failure_count = 0
            p.circuit_opened_at = None
            p.circuit_last_failure_at = None
            p.enabled = True
        db.commit()
        db.close()
        with circuit_breaker._lock:
            circuit_breaker._memory_state.clear()
        print("[+] Circuit breakers e cooldowns resetados no DB e em Memória.", flush=True)
    except Exception as e:
        print(f"[-] Aviso ao resetar circuit breakers: {e}", flush=True)

def carregar_dataset(path: str = DATASET_PATH) -> List[Dict[str, Any]]:
    if not os.path.exists(path):
        raise FileNotFoundError(f"Dataset Ground Truth 400 ausente em {path}")
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)

def calcular_metricas(ground_truths: List[str], predicoes: List[str]) -> Dict[str, Any]:
    tp = sum(1 for gt, p in zip(ground_truths, predicoes) if gt == "MATCH" and p == "MATCH")
    fp = sum(1 for gt, p in zip(ground_truths, predicoes) if gt == "DISCARD" and p == "MATCH")
    tn = sum(1 for gt, p in zip(ground_truths, predicoes) if gt == "DISCARD" and p == "DISCARD")
    fn = sum(1 for gt, p in zip(ground_truths, predicoes) if gt == "MATCH" and p == "DISCARD")

    precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
    recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
    f1 = (2 * precision * recall) / (precision + recall) if (precision + recall) > 0 else 0.0
    accuracy = (tp + tn) / (tp + fp + tn + fn) if (tp + fp + tn + fn) > 0 else 0.0

    return {
        "tp": tp, "fp": fp, "tn": tn, "fn": fn,
        "total": len(ground_truths),
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1_score": round(f1, 4),
        "accuracy": round(accuracy, 4),
    }

def obter_tipo_classificacao(search_id: int, query: str) -> TipoClassificacao:
    q_lower = (query or "").lower()
    if search_id in (7, 8, 9) or any(k in q_lower for k in ["gestão de frota", "fábrica de software", "vigilância armada", "facilities", "geointeligência"]):
        return TipoClassificacao.COMPLEXO
    elif search_id == 10 or any(k in q_lower for k in ["pavimentação", "obras", "construção", "unidade básica de saúde", "ubs"]):
        return TipoClassificacao.OBRAS
    return TipoClassificacao.SIMPLES

def executar_benchmark():
    parser = argparse.ArgumentParser(description="Run E2E Benchmark comparing PNCP Elasticsearch, HelBERT Local, and LLM Triage")
    parser.add_argument("--model", type=str, default=None, help="Force LLM model (e.g. xiaomi_mimo/mimo-v2.5, openrouter/free, gemini/gemini-3.5-flash-lite)")
    parser.add_argument("--no-fallback", action="store_true", help="Disable LLM router fallbacks and use infinite backoff on rate limit")
    parser.add_argument("--dataset", type=str, default=DATASET_PATH, help="Path to ground truth JSON")
    parser.add_argument("--batch-size", type=int, default=5, help="LLM triage batch size")
    args = parser.parse_args()

    reset_llm_circuit_breakers()

    scenarios = carregar_dataset(args.dataset)

    print(f"[...] Inicializando RouterLLM (forced_model={args.model}, no_fallback={args.no_fallback}) e TriageService para benchmark BATCH REAL...", flush=True)
    router = RouterLLM(forced_model=args.model, no_fallback=args.no_fallback)
    triage_service = TriageService(llm=router)
    helbert = HelBERTEngine(threshold=0.10)

    gt_labels = []
    pred_es = []
    pred_helbert_010 = []
    pred_llm = []

    total_scenarios = len(scenarios)

    print(f"=== Avaliando {total_scenarios} cenários com TriageService Batch LLM Real (Pausa de 6s para evitar Rate Limit) ===", flush=True)

    for sc_idx, sc in enumerate(scenarios):
        s_id = sc.get("search_id", 0)
        q = sc.get("query", "")
        objeto = sc["objeto"]
        sinonimos = sc["sinonimos"]
        tipo_class = obter_tipo_classificacao(s_id, q)

        criterios = CriteriosBusca(
            objeto=objeto,
            sinonimos_tecnicos=sinonimos,
            tipo_classificacao=tipo_class,
            criterio_completo="Requisitos técnicos completos",
            criterio_parcial="Requisitos parciais"
        )

        cands = sc["candidatos"]
        print(f"[{sc_idx+1}/{total_scenarios}] Cenário '{sc['query']}': Avaliando {len(cands)} candidatos...", flush=True)

        chunk_candidatos = []
        for idx, cand in enumerate(cands):
            c_id = str(idx)
            chunk_candidatos.append({
                "id": c_id,
                "title": cand["title"],
                "description": cand["description"],
                "valor": cand.get("valorTotalEstimado"),
                "metadata_dict": None
            })

        # Chamada Batch Real com Pausa e Retries
        batch_results = {}
        max_attempts = 1000 if args.no_fallback else 3
        for attempt in range(max_attempts):
            try:
                batch_results = triage_service.avaliar_candidatos_batch_llm(
                    criterios=criterios,
                    candidates_data=chunk_candidatos,
                    llm_batch_size=args.batch_size
                )
                if len(batch_results) == len(chunk_candidatos):
                    break
                else:
                    print(f"    [-] Resultados incompletos na tentativa {attempt+1}. Recebido {len(batch_results)} de {len(chunk_candidatos)}. Tentando novamente...", flush=True)
                    reset_llm_circuit_breakers()
                    time.sleep(5)
            except Exception as err:
                print(f"    [-] Erro na tentativa {attempt+1}: {err}. Resetando circuit breakers e aguardando 5s...", flush=True)
                reset_llm_circuit_breakers()
                time.sleep(5)

        time.sleep(6)  # Pausa de 6s para manter RPM de forma segura

        for idx, cand in enumerate(cands):
            c_id = str(idx)
            gt = cand["ground_truth"]
            title = cand["title"]
            desc = cand["description"]

            gt_labels.append(gt)
            pred_es.append("MATCH")

            # HelBERT
            res_h = helbert.triar_candidato(objeto, sinonimos, title, desc)["resultado"]
            pred_helbert_010.append(res_h)

            # LLM Batch Result
            res_obj = batch_results.get(c_id)
            if res_obj:
                raw_out = res_obj.triagem_resultado
                val_out = raw_out.value if hasattr(raw_out, "value") else str(raw_out)
                val_str = str(val_out).upper()
                if val_str in ("MATCH", "COMPLETO", "PARCIAL"):
                    pred_llm.append("MATCH")
                else:
                    pred_llm.append("DISCARD")
            else:
                raise RuntimeError(f"⚠️ Alucinação/Fallback Silencioso Detectado: O candidato {c_id} falhou ao ser processado pelo LLM. Interrompendo benchmark para evitar contaminação de métricas com falsos DISCARDS.")

    m_es = calcular_metricas(gt_labels, pred_es)
    m_h = calcular_metricas(gt_labels, pred_helbert_010)
    m_llm = calcular_metricas(gt_labels, pred_llm)

    llm_name_label = f"3. LLM ({args.model})" if args.model else "3. LLM TriageService (REAL)"

    print("\n" + "=" * 85, flush=True)
    print(" 📊 RESULTADOS REAIS E VERIFICADOS DO BENCHMARK (REAL BATCH LLM - SEM MOCKS)", flush=True)
    print("=" * 85, flush=True)
    print(f" Total de candidatos: {len(gt_labels)} (Matches Reais: {gt_labels.count('MATCH')}, Discards Reais: {gt_labels.count('DISCARD')})\n", flush=True)

    headers = ["Estratégia", "Precisão", "Recall", "F1-Score", "Acurácia", "TP", "FP", "TN", "FN"]
    row_fmt = "{:<30} {:<10} {:<10} {:<10} {:<10} {:<5} {:<5} {:<5} {:<5}"
    print(row_fmt.format(*headers), flush=True)
    print("-" * 85, flush=True)

    print(row_fmt.format("1. Elasticsearch Nativo", f"{m_es['precision']*100:.1f}%", f"{m_es['recall']*100:.1f}%", f"{m_es['f1_score']*100:.1f}%", f"{m_es['accuracy']*100:.1f}%", m_es['tp'], m_es['fp'], m_es['tn'], m_es['fn']), flush=True)
    print(row_fmt.format("2. HelBERT Local (Thres 0.10)", f"{m_h['precision']*100:.1f}%", f"{m_h['recall']*100:.1f}%", f"{m_h['f1_score']*100:.1f}%", f"{m_h['accuracy']*100:.1f}%", m_h['tp'], m_h['fp'], m_h['tn'], m_h['fn']), flush=True)
    print(row_fmt.format(llm_name_label[:30], f"{m_llm['precision']*100:.1f}%", f"{m_llm['recall']*100:.1f}%", f"{m_llm['f1_score']*100:.1f}%", f"{m_llm['accuracy']*100:.1f}%", m_llm['tp'], m_llm['fp'], m_llm['tn'], m_llm['fn']), flush=True)
    print("=" * 85, flush=True)

if __name__ == "__main__":
    executar_benchmark()
