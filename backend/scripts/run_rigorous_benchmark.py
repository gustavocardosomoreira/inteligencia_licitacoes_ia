#!/usr/bin/env python
# -*- coding: utf-8 -*-

import os
import sys
import json
import time
from typing import List, Dict, Any

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.integrations.pncp import PNCPClient
from app.services.helbert_engine import HelBERTEngine
from app.domain.models import CriteriosBusca, TipoClassificacao

# 8 Domínios de Compras Públicas variados para garantir diversidade
BENCHMARK_DOMAINS = [
    {
        "query": "Manutenção de ar condicionado",
        "objeto": "Prestação de serviços de manutenção preventiva e corretiva em sistemas de ar-condicionado",
        "sinonimos": ["climatização", "manutenção de a/c", "refrigeração", "split"]
    },
    {
        "query": "Licenciamento de software e nuvem",
        "objeto": "Contratação de licenças de software e serviços de computação em nuvem",
        "sinonimos": ["cloud computing", "saas", "software sob demanda", "subscrição de software"]
    },
    {
        "query": "Obras de pavimentação asfáltica",
        "objeto": "Execução de serviços de engenharia para pavimentação asfáltica e recapeamento urbano",
        "sinonimos": ["asfalto", "recapeamento", "massa asfáltica", "tapa-buraco"]
    },
    {
        "query": "Fornecimento de merenda escolar",
        "objeto": "Aquisição de gêneros alimentícios hortifrúti e perecíveis para alimentação escolar",
        "sinonimos": ["alimentos para merenda", "cesta básica escolar", "hortifruti"]
    },
    {
        "query": "Serviços de vigilância armada",
        "objeto": "Prestação de serviços contínuos de vigilância armada e segurança patrimonial",
        "sinonimos": ["segurança patrimonial", "vigilância desarmada", "vigilante"]
    },
    {
        "query": "Material de expediente e escritório",
        "objeto": "Aquisição de materiais de expediente, papelaria e suprimentos de escritório",
        "sinonimos": ["papel a4", "caneta", "suprimentos de escritório", "papelaria"]
    },
    {
        "query": "Aquisição de veículos automotores",
        "objeto": "Aquisição de veículos automotores utilitários e motocicletas para frota municipal",
        "sinonimos": ["automóveis", "veículos zero km", "frota de veículos", "motocicleta"]
    },
    {
        "query": "Locação de impressoras multifuncionais",
        "objeto": "Locação de impressoras e multifuncionais com outsourcing de impressão e bilhetagem",
        "sinonimos": ["outsourcing de impressão", "locação de equipamentos de impressão", "copiadoras"]
    }
]

RAW_FETCH_PATH = os.path.abspath(os.path.join(os.path.dirname(__file__), "../app/utils/data/benchmark_fetched_pncp.json"))
GROUND_TRUTH_PATH = os.path.abspath(os.path.join(os.path.dirname(__file__), "../app/utils/data/antigravity_ground_truth.json"))
RESULTS_PATH = os.path.abspath(os.path.join(os.path.dirname(__file__), "../app/utils/data/benchmark_final_results.json"))


def fetch_pncp_benchmark_data() -> List[Dict[str, Any]]:
    client = PNCPClient()
    dataset = []

    print("🔎 1. Buscando candidatos reais no PNCP via PNCPClient (Elasticsearch Nativo)...")
    for d in BENCHMARK_DOMAINS:
        q = d["query"]
        print(f"   -> Buscando '{q}' (ordenacao='relevancia')...")
        res = client.buscar_contratacoes_por_texto(query=q, pagina=1, tamanho_pagina=20, ordenacao="relevancia")
        items = res.get("items", [])

        candidatos = []
        for it in items:
            candidatos.append({
                "numero_controle_pncp": it.get("numeroControlPNCP") or it.get("numero_controle_pncp"),
                "orgao_nome": it.get("orgaoEntidade", {}).get("razaoSocial") if isinstance(it.get("orgaoEntidade"), dict) else it.get("orgao_nome", ""),
                "title": it.get("title") or it.get("unidadeOrgao", {}).get("nomeUnidade") or "Sem título",
                "description": it.get("objeto") or it.get("description") or "Sem descrição",
                "valorTotalEstimado": it.get("valorTotalEstimado"),
            })

        dataset.append({
            "query": q,
            "objeto": d["objeto"],
            "sinonimos": d["sinonimos"],
            "total_candidatos_retornados": len(candidatos),
            "candidatos": candidatos
        })
        time.sleep(0.5)

    os.makedirs(os.path.dirname(RAW_FETCH_PATH), exist_ok=True)
    with open(RAW_FETCH_PATH, "w", encoding="utf-8") as f:
        json.dump(dataset, f, ensure_ascii=False, indent=2)

    print(f"✅ Dados gravados em {RAW_FETCH_PATH}")
    return dataset


if __name__ == "__main__":
    fetch_pncp_benchmark_data()
