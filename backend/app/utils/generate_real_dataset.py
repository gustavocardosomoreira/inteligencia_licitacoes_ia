#!/usr/bin/env python
# -*- coding: utf-8 -*-

import os
import sys
import json
import time
import requests
import re
import argparse

# Add the 'backend' directory to sys.path to resolve imports correctly
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

# The 6 objects requested by the user
OBJECTS = [
    {
        "id": 1,
        "query": "manutenção ar condicionado",
        "user_input": "Prestação de serviços de manutenção de ar condicionado"
    },
    {
        "id": 2,
        "query": "limpeza predial",
        "user_input": "Prestação de serviços contínuos de limpeza, asseio e conservação predial"
    },
    {
        "id": 3,
        "query": "pavimentação asfáltica",
        "user_input": "Execução de obras de pavimentação asfáltica e recapeamento de vias urbanas"
    },
    {
        "id": 4,
        "query": "cesta básica",
        "user_input": "Aquisição de cestas básicas de alimentos para programas de assistência social"
    },
    {
        "id": 5,
        "query": "fábrica de software",
        "user_input": "Contratação de serviços de desenvolvimento de software sob demanda (fábrica de software)"
    },
    {
        "id": 6,
        "query": "manutenção predial",
        "user_input": "Contratação de serviços de engenharia contínuos de manutenção predial preventiva e corretiva"
    }
]

def call_llm_criteria(user_input: str) -> dict:
    """Gera critérios estruturados em JSON usando o TriageService oficial da aplicação."""
    from app.llm.router import RouterLLM
    from app.services.triage import TriageService
    
    router = RouterLLM()
    triage_service = TriageService(llm=router)
    criterios_obj = triage_service.gerar_criterios_de_busca(user_input)
    return criterios_obj.model_dump()

def fetch_pncp_results(query):
    """Fetches 20 results using the robust PNCPClient from the application."""
    from app.integrations.pncp import PNCPClient
    client = PNCPClient()
    res = client.buscar_contratacoes_por_texto(query=query, tamanho_pagina=20)
    return res.get("items") or res.get("data", [])

def parse_pncp_item(item):
    """Translates raw PNCP API result structure into clean simplified JSON."""
    modalidade_id = (
        item.get("modalidade_licitacao_id")
        or item.get("modalidade_id")
        or item.get("modalidadeId")
        or 0
    )
    valor = item.get("valorTotalEstimado") or item.get("valor_global")
    item_url = item.get("item_url", "")
    link = item.get("linkSistemaOrigem") or (
        f"https://pncp.gov.br/app{item_url}" if item_url else None
    )
    
    orgao_data = item.get("orgaoEntidade") or {}
    unidade_data = item.get("unidadeOrgao") or {}
    
    orgao_nome = item.get("orgao_nome") or orgao_data.get("razaoSocial") or ""
    unidade_nome = item.get("unidade_nome") or unidade_data.get("nomeUnidade") or ""
    esfera_nome = item.get("esfera_nome") or orgao_data.get("esferaId")
    uf = item.get("uf") or unidade_data.get("ufSigla")
    
    title = item.get("title") or item.get("objetoCompra") or item.get("objetoContratacao") or ""
    description = item.get("description") or item.get("informacaoComplementar") or ""
    
    return {
        "numero_controle_pncp": item.get("numero_controle_pncp") or item.get("numeroControlePNCP") or "",
        "orgao_nome": orgao_nome,
        "unidade_nome": unidade_nome,
        "esfera_nome": str(esfera_nome) if esfera_nome else None,
        "uf": uf,
        "modalidade_id": int(modalidade_id),
        "data_publicacao_pncp": item.get("data_publicacao_pncp") or item.get("dataPublicacaoPncp") or "",
        "valorTotalEstimado": float(valor) if valor is not None else None,
        "valorTotalHomologado": float(item.get("valorTotalHomologado")) if item.get("valorTotalHomologado") is not None else None,
        "linkSistemaOrigem": link,
        "title": title,
        "description": description
    }

def test_server_working() -> bool:
    """Tests if the database connection and the active LLM provider are working."""
    print("=== Testando Conexão com Banco de Dados e LLM ===")
    try:
        from app.db.session import SessionLocal
        from app.db.models import LLMProvider
        
        db = SessionLocal()
        try:
            active_provider = db.query(LLMProvider).filter(LLMProvider.enabled == True).order_by(LLMProvider.priority.asc()).first()
            if not active_provider:
                print("[-] ERRO: Nenhum LLMProvider ativo e habilitado encontrado no banco de dados!")
                return False
                
            print(f"[+] Provedor ativo encontrado no banco: {active_provider.name} ({active_provider.model})")
            print(f"[+] Chave API configurada no banco: {'Sim (Presente)' if active_provider.api_key else 'Não (Vazia)'}")
            
            # Test a minimal prompt call
            print("[...] Enviando chamada de teste para o LLM...")
            from app.llm.router import RouterLLM
            from langchain_core.messages import HumanMessage
            
            router = RouterLLM()
            start_time = time.time()
            response = router.invoke([HumanMessage(content="Responda apenas com 'OK'.")])
            latency = time.time() - start_time
            
            print(f"[+] Resposta do LLM: '{response.content.strip()}'")
            print(f"[+] Latência da resposta: {latency:.2f}s")
            print("[+] Conexão e integração ativas estão FUNCIONANDO!")
            return True
        except Exception as e:
            print(f"[-] Erro ao executar teste com o provedor de LLM: {e}")
            return False
        finally:
            db.close()
    except Exception as e:
        print(f"[-] Erro ao carregar dependências ou conectar ao SQLite: {e}")
        return False

def run_heuristic_label(cand, criterios) -> str:
    """Heurística simples para classificar itens do PNCP quando o LLM está indisponível."""
    title_desc = f"{cand.title or ''} {cand.description or ''}".lower()
    
    # Check simple mode search (Microsoft or Google)
    if "microsoft" in title_desc or "office 365" in title_desc or "m365" in title_desc or "google workspace" in title_desc or "gsuite" in title_desc:
        return "MATCH"
        
    # Check cleaning services (Limpeza)
    if "limpeza" in title_desc or "conservação" in title_desc or "asseio" in title_desc:
        if "posto" in title_desc or "dedicação" in title_desc or "terceirizado" in title_desc:
            return "COMPLETO"
        return "PARCIAL"
        
    # Check paving (Pavimentação)
    if "pavimentação" in title_desc or "asfáltica" in title_desc or "recapeamento" in title_desc:
        if "obra" in title_desc or "execução" in title_desc:
            return "COMPLETO"
        return "PARCIAL"
        
    # Check Baskets (Cestas)
    if "cesta básica" in title_desc or "cesta de alimentos" in title_desc or "gêneros alimentícios" in title_desc:
        return "MATCH"
        
    # Check Software factory (Fábrica de software)
    if "fábrica de software" in title_desc or "desenvolvimento de" in title_desc:
        if "ust" in title_desc or "ponto de função" in title_desc or "pontos de função" in title_desc:
            return "COMPLETO"
        return "PARCIAL"
    
    # Check building maintenance
        if "manutenção predial" in title_desc:
            return "COMPLETO"
        
    return "DISCARD"

def generate_ground_truth(input_path: str, output_path: str):
    """Carrega os dados do input_path, executa a triagem via IA para cada candidato
    e enriquece o JSON com triagem_resultado e triagem_justificativa.
    """
    print("=== Iniciando Geração de Ground Truth via Triagem IA ===")
    print(f"Lendo dados de entrada: {input_path}")
    
    if not os.path.exists(input_path):
        print(f"[-] ERRO: Arquivo de entrada {input_path} não encontrado!")
        sys.exit(1)
        
    with open(input_path, "r", encoding="utf-8") as f:
        data = json.load(f)
        
    from app.services.triage import TriageService
    from app.llm.router import RouterLLM
    from app.llm.parsers import parser_triagem
    from app.domain.models import CriteriosBusca
    
    print("[...] Inicializando o RouterLLM e TriageService da aplicação...")
    router = RouterLLM()
    triage_service = TriageService(llm=router)
    
    # Append \n/no_think exclusively for generate_ground_truth to support models without reasoning effort support (e.g. Xiaomi)
    triage_service.prompt_triagem.template += "\n/no_think"
    triage_service.chain_triagem = triage_service.prompt_triagem | triage_service.llm | parser_triagem

    total_scenarios = len(data)
    for s_idx, scenario in enumerate(data):
        print(f"\n---> Processando Busca {s_idx + 1}/{total_scenarios}: '{scenario.get('descricao_necessidade', '')[:50]}...'")
        
        criterios_dict = scenario.get("criterios", {})
        try:
            criterios_obj = CriteriosBusca(**criterios_dict)
        except Exception:
            print("    Critérios ausentes ou inválidos. Gerando critérios via TriageService...")
            try:
                criterios_dict = call_llm_criteria(scenario["descricao_necessidade"])
                scenario["criterios"] = criterios_dict
                criterios_obj = CriteriosBusca(**criterios_dict)
                print("    [+] Critérios gerados com sucesso.")
            except Exception as e:
                print(f"    [-] Falha ao gerar critérios: {e}")
                continue
        candidatos = scenario.get("candidatos", [])
        total_cands = len(candidatos)
        
        print(f"    Rotulando {total_cands} candidatos...")
        # Batch processing
        BATCH_SIZE = 5
        from app.domain.models import ContratacaoPNCP
        for batch_start in range(0, total_cands, BATCH_SIZE):
            batch = candidatos[batch_start:batch_start + BATCH_SIZE]
            batch_objs = [ContratacaoPNCP(**c) for c in batch]
            try:
                results = triage_service.avaliar_candidatos(
                    criterios=criterios_obj,
                    candidatos=batch_objs,
                    thread_id=None,
                    already_evaluated_ids=None,
                    reasoning_effort="none"
                )
                for orig_cand, res in zip(batch, results):
                    triagem = res.get("triagem_ia", {})
                    outcome = (
                        triagem.get("resultado", {}).get("value")
                        if isinstance(triagem.get("resultado"), dict)
                        else triagem.get("resultado")
                    )
                    reasoning = triagem.get("analysis") or triagem.get("justificativa") or ""
                    orig_cand["triagem_resultado"] = outcome
                    orig_cand["triagem_justificativa"] = reasoning
                    print(f"    [+] Batch {batch_start // BATCH_SIZE + 1} candidato {orig_cand.get('numero_controle_pncp')} rotulado.")
            except Exception as e:
                print(f"    [-] Erro ao avaliar batch starting at {batch_start}: {e}")
                # Fallback to individual processing for this batch
                for cand in batch:
                    title = cand.get("title")
                    desc = cand.get("description")
                    valor = cand.get("valorTotalEstimado")
                    num = cand.get("numero_controle_pncp")
                    try:
                        res_triagem = triage_service.avaliar_candidato_single(
                            criterios=criterios_obj,
                            candidate_title=title,
                            candidate_description=desc,
                            candidate_valor=valor,
                            metadata_dict=None,
                            reasoning_effort="none"
                        )
                        outcome = res_triagem.resultado.value if hasattr(res_triagem.resultado, "value") else str(res_triagem.resultado)
                        reasoning = res_triagem.analysis
                        cand["triagem_resultado"] = outcome
                        cand["triagem_justificativa"] = reasoning
                        print(f"    [+] Resultado individual: {outcome}")
                    except Exception as e2:
                        print(f"    [-] Erro ao avaliar candidato {num}: {e2}")
                        cand_obj = ContratacaoPNCP(
                            numero_controle_pncp=num,
                            orgao_nome=cand.get("orgao_nome") or "Desconhecido",
                            modalidade_id=cand.get("modalidade_id") or 0,
                            data_publicacao_pncp=cand.get("data_publicacao_pncp") or "",
                            valorTotalEstimado=valor,
                            title=title,
                            description=desc,
                        )
                        heuristic_outcome = run_heuristic_label(cand_obj, criterios_obj)
                        cand["triagem_resultado"] = heuristic_outcome
                        cand["triagem_justificativa"] = "Classificação gerada via heurística de fallback por falha de chamada LLM."
                        print(f"    [!] Fallback Heurístico: {heuristic_outcome}")
        # Simple sleep to prevent rapid requests
        time.sleep(2)
            
    # Save the output file
    out_dir = os.path.dirname(output_path)
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
        
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        
    print(f"\n[+] Ground Truth gerado com sucesso!")
    print(f"[+] Relatório salvo em: {output_path}")

def main():
    parser = argparse.ArgumentParser(description="Gerador de datasets baseado em critérios estruturados e buscas reais do PNCP.")
    parser.add_argument("--test", action="store_true", help="Apenas testa se a conexão com o banco e o LLM está funcionando")
    parser.add_argument("--generate-gt", action="store_true", help="Carrega o arquivo de review e gera o Ground Truth com a triagem do SLM")
    parser.add_argument("--input", type=str, default="data/pncp_dataset_review.json", help="Arquivo JSON de entrada")
    parser.add_argument("--output", type=str, default="data/benchmark_dataset_real.json", help="Arquivo JSON de saída")
    args = parser.parse_args()
    
    if args.test:
        success = test_server_working()
        sys.exit(0 if success else 1)
        
    if args.generate_gt:
        generate_ground_truth(args.input, args.output)
        sys.exit(0)
        
    print("Iniciando a geração de critérios e busca no PNCP usando o RouterLLM da aplicação...")
    
    dataset = []
    for obj in OBJECTS:
        print(f"\n--- Objeto {obj['id']}: '{obj['user_input']}' ---")
        
        # Call LLM via RouterLLM
        try:
            print("Gerando critérios estruturados via RouterLLM...")
            criterios = call_llm_criteria(obj["user_input"])
            print("Critérios gerados com sucesso.")
        except Exception as e:
            print(f"Erro ao gerar critérios via LLM: {e}")
            criterios = {
                "objeto": obj["user_input"],
                "sinonimos_tecnicos": [obj["query"]],
                "tipo_classificacao": 1,
                "criterio_completo": "",
                "criterio_parcial": "",
                "error": str(e)
            }
            
        # Call PNCP API
        print(f"Buscando no PNCP pelo termo '{obj['query']}'...")
        raw_items = fetch_pncp_results(obj["query"])
        print(f"Retornados {len(raw_items)} resultados do PNCP.")
        
        candidatos = []
        for item in raw_items:
            try:
                candidatos.append(parse_pncp_item(item))
            except Exception as e:
                print(f"Erro parseando item: {e}")
                
        dataset.append({
            "search_id": obj["id"],
            "descricao_necessidade": obj["user_input"],
            "criterios": criterios,
            "candidatos": candidatos
        })
        
        # Simple sleep to prevent rapid requests
        time.sleep(2)
        
    # Save the output file
    os.makedirs("data", exist_ok=True)
    output_path = "data/pncp_dataset_review.json"
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(dataset, f, indent=2, ensure_ascii=False)
        
    print(f"\nDataset de revisão gerado com sucesso em: {output_path}")

if __name__ == "__main__":
    main()
