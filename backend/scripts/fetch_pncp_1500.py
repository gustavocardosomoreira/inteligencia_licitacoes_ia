import os
import sys
import json
import time

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.integrations.pncp import PNCPClient

QUERIES = [
    {"search_id": 1, "query": "manutenção ar condicionado", "user_input": "Prestação de serviços de manutenção de ar condicionado", "objeto": "Manutenção de ar condicionado", "sinonimos": ["higienização de ar condicionado", "manutenção de climatizadores"]},
    {"search_id": 2, "query": "aquisição de ar condicionado", "user_input": "Aquisição de aparelhos de ar condicionado split", "objeto": "Aquisição de aparelhos de ar condicionado", "sinonimos": ["compra de ar condicionado", "fornecimento de split"]},
    {"search_id": 3, "query": "limpeza predial", "user_input": "Prestação de serviços de limpeza e conservação predial", "objeto": "Serviços de limpeza e conservação predial", "sinonimos": ["asseio predial", "higienização de prédios"]},
    {"search_id": 4, "query": "cesta básica", "user_input": "Aquisição de cestas básicas de alimentos", "objeto": "Aquisição de cestas básicas de alimentos", "sinonimos": ["cestas de alimentos", "cesta de mantimentos"]},
    {"search_id": 5, "query": "fornecimento de combustível", "user_input": "Aquisição de combustível para frota municipal", "objeto": "Fornecimento de combustível para frota", "sinonimos": ["abastecimento de veículos", "gasolina e diesel"]},
    {"search_id": 6, "query": "aquisição de medicamentos", "user_input": "Aquisição de medicamentos para rede municipal de saúde", "objeto": "Aquisição de medicamentos", "sinonimos": ["remédios", "fármacos"]},
    {"search_id": 7, "query": "gestão de frota", "user_input": "Contratação de serviços de gestão integrada de frota", "objeto": "Serviços de gestão e gerenciamento de frota", "sinonimos": ["gerenciamento de frota", "telemetria de frota"]},
    {"search_id": 8, "query": "fábrica de software", "user_input": "Contratação de fábrica de software em UST ou pontos de função", "objeto": "Serviços de fábrica de software e desenvolvimento", "sinonimos": ["desenvolvimento de sistemas", "métrica por UST"]},
    {"search_id": 9, "query": "serviços de vigilância armada", "user_input": "Prestação de serviços de vigilância armada patrimonial", "objeto": "Serviços de vigilância e segurança patrimonial", "sinonimos": ["segurança armada", "posto de vigilante"]},
    {"search_id": 10, "query": "pavimentação asfáltica", "user_input": "Execução de obras de pavimentação asfáltica e recapeamento", "objeto": "Obras e serviços de pavimentação asfáltica", "sinonimos": ["recapeamento CBUQ", "pavimentação de vias"]}
]

def main():
    client = PNCPClient()
    output_data = []

    print("=== Buscando 1.000+ Candidatos no PNCP (Coleta Multipágina) ===")
    for item in QUERIES:
        q = item["query"]
        print(f"--> Consultando PNCP para query: '{q}' (Páginas 1, 2, 3)...")
        all_cands_query = []

        for pag in [1, 2, 3]:
            try:
                res = client.buscar_contratacoes_por_texto(query=q, pagina=pag, tamanho_pagina=50, ordenacao="relevancia")
                raw_cands = res.get("items") or res.get("data") or []
                print(f"    Página {pag}: {len(raw_cands)} candidatos.")
                for c in raw_cands:
                    all_cands_query.append({
                        "numero_controle_pncp": c.get("numero_controle_pncp") or c.get("numeroControlePNCP") or "",
                        "orgao_nome": c.get("orgao_nome") or (c.get("orgaoEntidade") or {}).get("razaoSocial", ""),
                        "unidade_nome": c.get("unidade_nome") or (c.get("unidadeOrgao") or {}).get("nomeUnidade", ""),
                        "title": c.get("title") or c.get("objetoCompra") or c.get("objetoContratacao") or "",
                        "description": c.get("description") or c.get("informacaoComplementar") or "",
                        "valorTotalEstimado": c.get("valorTotalEstimado") or c.get("valor_global"),
                        "linkSistemaOrigem": c.get("linkSistemaOrigem") or ""
                    })
                if len(raw_cands) < 50:
                    break
                time.sleep(0.3)
            except Exception as e:
                print(f"    [-] Erro na página {pag} para query '{q}': {e}")
                break

        output_data.append({
            "search_id": item["search_id"],
            "query": item["query"],
            "user_input": item["user_input"],
            "objeto": item["objeto"],
            "sinonimos": item["sinonimos"],
            "candidatos": all_cands_query
        })

    output_path = os.path.abspath(os.path.join(os.path.dirname(__file__), "../data/pncp_candidates_1500_raw.json"))
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(output_data, f, ensure_ascii=False, indent=2)

    total_fetched = sum(len(d["candidatos"]) for d in output_data)
    print(f"\n[+] Coleta concluída com sucesso! {total_fetched} candidatos salvos em: {output_path}")

if __name__ == "__main__":
    main()
