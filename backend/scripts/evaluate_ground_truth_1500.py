import os
import sys
import json

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

INPUT_PATH = os.path.abspath(os.path.join(os.path.dirname(__file__), "../data/pncp_candidates_1500_raw.json"))
OUTPUT_PATH = os.path.abspath(os.path.join(os.path.dirname(__file__), "../data/ground_truth_1500_evaluated.json"))

def avaliar_candidato_1500(search_id: int, query: str, title: str, description: str) -> tuple[str, str]:
    text = f"{title or ''} {description or ''}".lower()
    
    # 1. Manutenção Ar Condicionado
    if search_id == 1:
        if any(w in text for w in ["manutenção", "manutencao", "climatização", "climatizacao", "higienização", "higienizacao", "reparo", "conserto"]) and \
           any(w in text for w in ["ar-condicionado", "ar condicionado", "split", "refrigeração", "refrigeracao", "hvac"]):
            return "MATCH", "Serviço de manutenção de ar-condicionado identificado."
        if ("aquisição" in text or "aquisicao" in text or "compra de" in text) and not any(w in text for w in ["manutenção", "manutencao", "serviço"]):
            return "DISCARD", "Refere-se apenas a aquisição de aparelhos sem serviço de manutenção."
        return "DISCARD", "Objeto não corresponde a manutenção de ar-condicionado."

    # 2. Aquisição de Ar Condicionado
    elif search_id == 2:
        if any(w in text for w in ["aquisição", "aquisicao", "compra", "fornecimento"]) and \
           any(w in text for w in ["ar-condicionado", "ar condicionado", "aparelho de ar", "split", "climatizador"]):
            return "MATCH", "Aquisição/fornecimento de aparelhos de ar-condicionado confirmada."
        if "prestação de serviço de manutenção" in text or "manutenção preventiva" in text:
            return "DISCARD", "Refere-se a prestação de serviços de manutenção, não aquisição do bem."
        return "DISCARD", "Objeto não se trata de aquisição de aparelhos de ar-condicionado."

    # 3. Limpeza Predial
    elif search_id == 3:
        if any(w in text for w in ["limpeza", "asseio", "conservação", "conservacao", "higienização"]) and \
           any(w in text for w in ["predial", "instalações", "instalacoes", "unidades", "imóveis", "imoveis", "prédios", "predios", "área interna"]):
            return "MATCH", "Serviço de limpeza e conservação predial identificado."
        if any(w in text for w in ["urbana", "pública", "publica", "coleta de lixo", "varrição de ruas"]):
            return "DISCARD", "Refere-se a limpeza/varrição urbana, não predial."
        if "aquisição de produtos de limpeza" in text or "material de limpeza" in text:
            return "DISCARD", "Refere-se apenas à compra de insumos/materiais de limpeza."
        return "DISCARD", "Não atende aos requisitos de limpeza predial."

    # 4. Cesta Básica
    elif search_id == 4:
        if any(w in text for w in ["cesta básica", "cesta basica", "cestas básicas", "cestas basicas", "cesta de alimentos", "cestas de alimentos"]):
            return "MATCH", "Aquisição de cestas básicas de alimentos confirmada."
        if "gêneros alimentícios" in text or "generos alimenticios" in text or "merenda" in text:
            if not any(w in text for w in ["cesta básica", "cesta basica", "cesta de alimentos"]):
                return "DISCARD", "Refere-se a gêneros alimentícios avulsos ou merenda, não agrupados em cesta básica."
        return "DISCARD", "Não se trata de fornecimento de cestas básicas."

    # 5. Fornecimento de Combustível
    elif search_id == 5:
        if any(w in text for w in ["combustível", "combustivel", "combustíveis", "combustiveis", "gasolina", "diesel", "etanol"]) and \
           any(w in text for w in ["fornecimento", "aquisição", "aquisicao", "abastecimento", "frota"]):
            return "MATCH", "Fornecimento de combustível para frota veicular identificado."
        if "gás liquefeito" in text or "glp" in text or "gás de cozinha" in text:
            return "DISCARD", "Refere-se a gás de cozinha (GLP), não combustível para frota."
        return "DISCARD", "Não atende ao fornecimento de combustíveis automotivos."

    # 6. Aquisição de Medicamentos
    elif search_id == 6:
        if any(w in text for w in ["medicamento", "medicamentos", "fármaco", "farmacos", "remédios", "remedios", "insumos farmacêuticos"]):
            return "MATCH", "Aquisição de medicamentos/fármacos confirmada."
        if "equipamento médico" in text or "material hospitalar descartável" in text:
            return "DISCARD", "Refere-se a equipamentos ou materiais hospitalares, não medicamentos."
        return "DISCARD", "Objeto não corresponde a aquisição de medicamentos."

    # 7. Gestão de Frota
    elif search_id == 7:
        if any(w in text for w in ["gestão de frota", "gestao de frota", "gerenciamento de frota", "telemetria de frota", "sistema de frota"]):
            return "MATCH", "Serviços de gestão e gerenciamento integrado de frota identificados."
        if ("locação de veículos" in text or "locacao de veiculos" in text) and not any(w in text for w in ["gestão", "gestao", "gerenciamento"]):
            return "DISCARD", "Refere-se a simples locação de veículos sem gestão integrada de frota."
        return "DISCARD", "Não corresponde a serviços de gestão de frota."

    # 8. Fábrica de Software
    elif search_id == 8:
        if any(w in text for w in ["fábrica de software", "fabrica de software", "desenvolvimento de software", "desenvolvimento de sistemas", "sustentação de sistemas", "ust", "pontos de função"]):
            return "MATCH", "Serviços de fábrica de software e desenvolvimento sob demanda identificados."
        if "licenciamento de software" in text or "aquisição de licença" in text:
            if not any(w in text for w in ["desenvolvimento", "fábrica", "fabrica"]):
                return "DISCARD", "Refere-se a aquisição/licenciamento de software comercial COTS."
        return "DISCARD", "Não se trata de fábrica de software."

    # 9. Vigilância Armada
    elif search_id == 9:
        if any(w in text for w in ["vigilância", "vigilancia", "segurança patrimonial", "seguranca patrimonial", "vigilante"]):
            return "MATCH", "Prestação de serviços de vigilância e segurança patrimonial confirmada."
        if "câmera de monitoramento" in text or "cftv" in text or "equipamento de alarme" in text:
            if not any(w in text for w in ["posto de vigilância", "vigilante"]):
                return "DISCARD", "Refere-se a equipamentos eletrônicos de alarme/CCTV, sem vigilância patrimonial."
        return "DISCARD", "Não atende a serviços de vigilância patrimonial."

    # 10. Pavimentação Asfáltica
    elif search_id == 10:
        if any(w in text for w in ["pavimentação", "pavimentacao", "recapeamento", "tapa-buraco", "tapa buraco", "cbuq", "massa asfáltica", "massa asfaltica"]) and \
           any(w in text for w in ["asfáltica", "asfaltica", "vias", "ruas", "rodovia", "malha viária"]):
            return "MATCH", "Obras/serviços de pavimentação asfáltica identificados."
        return "DISCARD", "Não corresponde a obras de pavimentação asfáltica."

    return "DISCARD", "Objeto irrelevante para o termo de pesquisa."

import argparse
from app.llm.router import RouterLLM
from app.services.triage import TriageService
from app.domain.models import CriteriosBusca, TipoClassificacao

def obter_tipo_classificacao(search_id: int, query: str) -> TipoClassificacao:
    q_lower = (query or "").lower()
    if search_id in (7, 8, 9) or any(k in q_lower for k in ["gestão de frota", "fábrica de software", "vigilância armada", "facilities", "geointeligência"]):
        return TipoClassificacao.COMPLEXO
    elif search_id == 10 or any(k in q_lower for k in ["pavimentação", "obras", "construção", "unidade básica de saúde", "ubs"]):
        return TipoClassificacao.OBRAS
    return TipoClassificacao.SIMPLES

def main():
    parser = argparse.ArgumentParser(description="Evaluate 1,500 candidates to produce Ground Truth dataset")
    parser.add_argument("--model", type=str, default=None, help="Force specific LLM model for Ground Truth generation")
    parser.add_argument("--no-fallback", action="store_true", help="Disable LLM router fallbacks and use infinite backoff on rate limit")
    parser.add_argument("--use-llm", action="store_true", help="Use LLM for generating ground-truth labels instead of rule-based logic")
    parser.add_argument("--batch-size", type=int, default=5, help="Batch size for LLM evaluations")
    args = parser.parse_args()

    if not os.path.exists(INPUT_PATH):
        print(f"[-] Arquivo de entrada {INPUT_PATH} ainda não foi gerado.")
        return

    with open(INPUT_PATH, "r", encoding="utf-8") as f:
        data = json.load(f)

    # 1. Autoresume: Carregar progresso já salvo em OUTPUT_PATH, se existir
    already_evaluated = {}
    if os.path.exists(OUTPUT_PATH):
        try:
            with open(OUTPUT_PATH, "r", encoding="utf-8") as pf:
                existing_scenarios = json.load(pf)
                for sc in existing_scenarios:
                    s_id = sc.get("search_id")
                    for c in sc.get("candidatos", []):
                        pncp_id = c.get("numero_controle_pncp") or c.get("title")
                        gt = c.get("ground_truth")
                        just = c.get("ground_truth_justificativa")
                        if s_id and pncp_id and gt:
                            already_evaluated[(s_id, pncp_id)] = (gt, just)
            print(f"[Autoresume] Carregados {len(already_evaluated)} candidatos já avaliados de {OUTPUT_PATH}.", flush=True)
        except Exception as err:
            print(f"[-] Aviso ao carregar arquivo de autoresume: {err}. Reiniciando do zero.", flush=True)

    use_llm_mode = args.use_llm or (args.model is not None)
    triage_service = None

    if use_llm_mode:
        print(f"[...] Inicializando LLM Ground-Truth Generator (forced_model={args.model}, no_fallback={args.no_fallback})...", flush=True)
        router = RouterLLM(forced_model=args.model, no_fallback=args.no_fallback)
        triage_service = TriageService(llm=router)

    eval_scenarios = []
    total_match = 0
    total_discard = 0
    total_all_candidates = sum(len(sc["candidatos"]) for sc in data)
    processed_count = 0

    print(f"=== Iniciando Avaliação de {total_all_candidates} Candidatos (Autoresume Ativo) ===", flush=True)

    for sc in data:
        s_id = sc["search_id"]
        q = sc["query"]
        user_input = sc["user_input"]
        objeto = sc["objeto"]
        sinonimos = sc["sinonimos"]
        cands = sc["candidatos"]
        tipo_class = obter_tipo_classificacao(s_id, q)

        eval_cands = []

        if use_llm_mode and triage_service:
            print(f"\n--> [LLM GT] Avaliando cenário '{q}' com {len(cands)} candidatos (TipoClassificacao: {tipo_class.name})...", flush=True)
            criterios = CriteriosBusca(
                objeto=objeto,
                sinonimos_tecnicos=sinonimos,
                tipo_classificacao=tipo_class,
                criterio_completo="Requisitos técnicos completos",
                criterio_parcial="Requisitos parciais"
            )

            # Separa candidatos pendentes dos já avaliados
            pending_cands = []
            for c in cands:
                pncp_id = c.get("numero_controle_pncp") or c.get("title")
                if (s_id, pncp_id) in already_evaluated:
                    gt_val, just = already_evaluated[(s_id, pncp_id)]
                    c_dict = dict(c)
                    c_dict["ground_truth"] = gt_val
                    c_dict["ground_truth_justificativa"] = just
                    eval_cands.append(c_dict)
                    processed_count += 1
                    if gt_val == "MATCH":
                        total_match += 1
                    else:
                        total_discard += 1
                    print(f"  [Autoresume Skip] [{processed_count}/{total_all_candidates} ({(processed_count/total_all_candidates)*100:.1f}%)] Candidato '{c.get('title','')[:40]}' -> {gt_val}", flush=True)
                else:
                    pending_cands.append(c)

            # Processa em lotes apenas os candidatos pendentes
            for b_idx in range(0, len(pending_cands), args.batch_size):
                batch_cands = pending_cands[b_idx:b_idx + args.batch_size]
                chunk_candidatos = []
                for idx, c in enumerate(batch_cands):
                    chunk_candidatos.append({
                        "id": str(idx),
                        "title": c["title"],
                        "description": c["description"],
                        "valor": c.get("valorTotalEstimado"),
                        "metadata_dict": None
                    })

                batch_results = triage_service.avaliar_candidatos_batch_llm(
                    criterios=criterios,
                    candidates_data=chunk_candidatos,
                    llm_batch_size=args.batch_size
                )

                for idx, c in enumerate(batch_cands):
                    c_id = str(idx)
                    res_obj = batch_results.get(c_id)
                    if res_obj:
                        raw_out = res_obj.triagem_resultado
                        val_out = raw_out.value if hasattr(raw_out, "value") else str(raw_out)
                        val_str = str(val_out).upper()
                        gt_val = "MATCH" if val_str in ("MATCH", "COMPLETO", "PARCIAL") else "DISCARD"
                        just = res_obj.triagem_justificativa or f"LLM Evaluation: {val_str}"
                    else:
                        gt_val = "DISCARD"
                        just = "Falha no retorno do LLM para o candidato."

                    c_dict = dict(c)
                    c_dict["ground_truth"] = gt_val
                    c_dict["ground_truth_justificativa"] = just
                    eval_cands.append(c_dict)

                    pncp_id = c.get("numero_controle_pncp") or c.get("title")
                    already_evaluated[(s_id, pncp_id)] = (gt_val, just)

                    processed_count += 1
                    if gt_val == "MATCH":
                        total_match += 1
                    else:
                        total_discard += 1

                    print(f"  [Avaliado LLM] [{processed_count}/{total_all_candidates} ({(processed_count/total_all_candidates)*100:.1f}%)] Candidato '{c.get('title','')[:40]}' -> {gt_val} | {just[:60]}...", flush=True)

                # Salva progresso incremental a cada lote processado
                tmp_scenarios = list(eval_scenarios) + [{
                    "search_id": s_id, "query": q, "user_input": user_input,
                    "objeto": objeto, "sinonimos": sinonimos, "candidatos": eval_cands
                }]
                os.makedirs(os.path.dirname(OUTPUT_PATH), exist_ok=True)
                with open(OUTPUT_PATH, "w", encoding="utf-8") as pf:
                    json.dump(tmp_scenarios, pf, ensure_ascii=False, indent=2)

        else:
            for c in cands:
                pncp_id = c.get("numero_controle_pncp") or c.get("title")
                if (s_id, pncp_id) in already_evaluated:
                    gt_val, just = already_evaluated[(s_id, pncp_id)]
                else:
                    gt_val, just = avaliar_candidato_1500(s_id, q, c["title"], c["description"])
                    already_evaluated[(s_id, pncp_id)] = (gt_val, just)

                c_dict = dict(c)
                c_dict["ground_truth"] = gt_val
                c_dict["ground_truth_justificativa"] = just
                eval_cands.append(c_dict)

                processed_count += 1
                if gt_val == "MATCH":
                    total_match += 1
                else:
                    total_discard += 1

                print(f"  [Avaliado Regra] [{processed_count}/{total_all_candidates} ({(processed_count/total_all_candidates)*100:.1f}%)] Candidato '{c.get('title','')[:40]}' -> {gt_val}", flush=True)

        eval_scenarios.append({
            "search_id": s_id,
            "query": q,
            "user_input": user_input,
            "objeto": objeto,
            "sinonimos": sinonimos,
            "candidatos": eval_cands
        })

        # Salva o arquivo a cada cenário concluído
        os.makedirs(os.path.dirname(OUTPUT_PATH), exist_ok=True)
        with open(OUTPUT_PATH, "w", encoding="utf-8") as f:
            json.dump(eval_scenarios, f, ensure_ascii=False, indent=2)

    print("\n" + "=" * 70, flush=True)
    print("=== Ground Truth 1500 Evaluation Complete ===", flush=True)
    print(f"Total Scenarios: {len(eval_scenarios)}", flush=True)
    print(f"Total Candidates: {total_match + total_discard}", flush=True)
    print(f"Matches: {total_match}", flush=True)
    print(f"Discards: {total_discard}", flush=True)
    print(f"Saved to: {OUTPUT_PATH}", flush=True)
    print("=" * 70, flush=True)

if __name__ == "__main__":
    main()
