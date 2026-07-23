#!/usr/bin/env python
# -*- coding: utf-8 -*-

import os
import sys
import time
import json
import argparse
from typing import List, Dict, Any, Tuple, Optional
import re

# Add the 'backend' directory to sys.path to resolve imports correctly
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

try:
    from app.core.config import settings
    from app.db.session import SessionLocal
    from app.db.models import LLMProvider
    from app.llm.router import RouterLLM
    from app.services.triage import TriageService
    from app.domain.models import CriteriosBusca, ContratacaoPNCP, TipoClassificacao
    from app.llm.knowledge.rag import rag_conhecimento
except ImportError:
    # Fallback to local import structure if running in a isolated shell or virtual environment
    # with different python paths
    pass

# Gemini 1.5 Flash standard rates (USD per million tokens)
DEFAULT_PRICING = {"input": 0.075, "input_cached": 0.01875, "output": 0.30}

def get_model_pricing(model_name: str) -> dict:
    model_lower = model_name.lower()
    if "gemini-1.5-flash" in model_lower or "gemini-2.0-flash" in model_lower:
        return {"input": 0.075, "input_cached": 0.01875, "output": 0.30}
    elif "gemini-1.5-pro" in model_lower:
        return {"input": 1.25, "input_cached": 0.3125, "output": 5.00}
    elif "gpt-4o-mini" in model_lower:
        return {"input": 0.150, "input_cached": 0.075, "output": 0.600}
    elif "gpt-4o" in model_lower:
        return {"input": 2.50, "input_cached": 1.25, "output": 10.00}
    elif "claude-3-5-sonnet" in model_lower:
        return {"input": 3.00, "input_cached": 0.30, "output": 15.00}
    elif "qwen" in model_lower or "llama" in model_lower:
        # OpenRouter cheap/free models
        return {"input": 0.07, "input_cached": 0.07, "output": 0.07}
    else:
        return DEFAULT_PRICING

BATCH_TRIAGE_TEMPLATE = """
# ROLE
Analista de Triagem (Foco: Bom Senso e Interpretação). Você deve comparar uma lista de itens candidatos contra o OBJETO REFERÊNCIA.

# DIRETRIZES GERAIS DA BASE DE CONHECIMENTO
{contexto_base_conhecimento}

# REGRAS DE COMPARAÇÃO
1. Descarte: Se o item for de uma natureza totalmente diferente do que buscamos (Ex: Buscamos "Café", item é "Pneu").
2. Lógica do Modo 1 (Simples):
  Se é o objeto ou um sinônimo válido -> resultado: "MATCH"
  Se não for relacionado -> resultado: "DISCARD".
3. Lógica do Modo 2/3 (Complexo/Obras):
  Analisar Escopo: Compare a descrição do candidato com as definições de ESCOPO_COMPLETO vs ESCOPO_PARCIAL.
  Analisar Valor: Use o valor como uma "checagem de sanidade" (ex: uma "Obra" de R$ 100,00 é provavelmente "PARCIAL" ou apenas manutenção, não "COMPLETO").
  Se corresponder a ESCOPO_COMPLETO -> resultado: "COMPLETO".
  Se corresponder a ESCOPO_PARCIAL -> resultado: "PARCIAL".
  Se for o objeto, mas o escopo for vago/indefinido -> resultado: "PARCIAL" (Fallback conservador).
  Se nenhuma das opções anteriores -> resultado: "DISCARD"

# OBJETO REFERÊNCIA (CRITÉRIOS GERADOS ANTERIORMENTE)
O que buscamos: {objeto_referencia}
Sinônimos técnicos: {sinonimos_tecnicos}
Modo: {tipo_classificacao}
Critério para COMPLETO (se Modo 2 ou 3): {criterio_completo}
Critério para PARCIAL (se Modo 2 ou 3): {criterio_parcial}

# CANDIDATOS A SEREM AVALIADOS (LOTE)
Você deve avaliar cada um dos itens abaixo:
{candidatos_lote}

# FORMATO DE SAÍDA EXIGIDO
Você deve responder estritamente com um objeto JSON contendo a lista de avaliações, conforme a estrutura abaixo.
Não coloque blocos explicativos de texto ou markdown antes ou depois do JSON.

```json
{{
  "avaliacoes": [
    {{
      "numero_controle_pncp": "numero_controle_pncp correspondente ao candidato",
      "analysis": "Explicação da análise em 1 parágrafo curto.",
      "resultado": "MATCH/COMPLETO/PARCIAL/DISCARD"
    }},
    ...
  ]
}}
```
"""

def extract_and_parse_json(text: str) -> dict:
    text_clean = text.strip()
    try:
        return json.loads(text_clean)
    except json.JSONDecodeError:
        pass
    
    # Try finding markdown code block
    match = re.search(r"```json\s*(.*?)\s*```", text, re.DOTALL | re.IGNORECASE)
    if match:
        try:
            return json.loads(match.group(1).strip())
        except json.JSONDecodeError:
            pass
            
    match_any = re.search(r"```\s*(.*?)\s*```", text, re.DOTALL | re.IGNORECASE)
    if match_any:
        try:
            return json.loads(match_any.group(1).strip())
        except json.JSONDecodeError:
            pass

    # Try finding first { and last }
    match_curly = re.search(r"(\{.*\})", text, re.DOTALL)
    if match_curly:
        try:
            return json.loads(match_curly.group(1).strip())
        except json.JSONDecodeError:
            pass
            
    raise ValueError(f"Could not parse response as JSON. Raw text: {text}")

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.outputs import ChatResult, ChatGeneration
from langchain_core.messages import AIMessage, BaseMessage
from pydantic import Field

def calculate_tokens(text: str) -> int:
    # Fallback token approximation: 1 token ~= 4 characters
    return len(text) // 4 + 5

class MockChatModel(BaseChatModel):
    """Mock LLM to run benchmarks in dry-run mode."""
    model_name: str = Field(default="gemini/gemini-1.5-flash")
    mapping_dict: Dict[str, str] = Field(default_factory=dict)

    def __init__(self, **kwargs: Any):
        super().__init__(**kwargs)
        # Load dataset to populate mapping
        mapping = {}
        path = os.path.abspath("data/benchmark_dataset_real.json")
        if os.path.exists(path):
            try:
                with open(path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    for search in data:
                        for cand in search.get("candidatos", []):
                            num = cand.get("numero_controle_pncp")
                            expected = cand.get("triagem_resultado") or cand.get("expected_classificacao") or cand.get("slm_tier")
                            if num and expected:
                                mapping[num] = expected
            except Exception:
                pass
        self.mapping_dict = mapping

    @property
    def _llm_type(self) -> str:
        return "mock-chat-model"
        
    def _simulate_classification(self, num: str) -> str:
        expected = self.mapping_dict.get(num, "DISCARD")
        # Simulate a 95% accuracy rate deterministically using hash of control number
        import hashlib
        h = int(hashlib.md5(num.encode("utf-8")).hexdigest(), 16)
        if h % 100 < 5:  # 5% error rate
            options = ["MATCH", "COMPLETO", "PARCIAL", "DISCARD"]
            if expected in options:
                options.remove(expected)
            return options[h % len(options)]
        return expected

    def _generate(
        self,
        messages: List[BaseMessage],
        stop: Optional[List[str]] = None,
        run_manager: Optional[Any] = None,
        **kwargs: Any,
    ) -> ChatResult:
        # Simulate small network delay
        time.sleep(0.15)
        
        # Determine prompt content to check if it's batch or single
        if isinstance(messages, list):
            prompt_content = messages[-1].content
        elif isinstance(messages, str):
            prompt_content = messages
        else:
            prompt_content = getattr(messages, "content", str(messages))
            
        is_batch = "CANDIDATOS A SEREM AVALIADOS (LOTE)" in prompt_content
        
        # Flexibly match both mock (10001-2026-0001) and real (83509547000144-1-000071/2026) formats
        num_pattern = r"\b\d{5}-\d{4}-\d{4}\b|\b\d{14}-\d+-\d+/\d{4}\b"
        
        if is_batch:
            nums = re.findall(num_pattern, prompt_content)
            avaliacoes = []
            for num in nums:
                result = self._simulate_classification(num)
                avaliacoes.append({
                    "numero_controle_pncp": num,
                    "analysis": "Análise simulada no dry-run pelo modelo de triagem.",
                    "resultado": result
                })
            
            response_json = json.dumps({"avaliacoes": avaliacoes})
            input_tokens = calculate_tokens(prompt_content)
            output_tokens = calculate_tokens(response_json)
            
            ai_message = AIMessage(
                content=response_json,
                additional_kwargs={
                    "model_used": self.model_name,
                    "response_metadata": {
                        "usage": {
                            "prompt_tokens": input_tokens,
                            "completion_tokens": output_tokens
                        }
                    }
                }
            )
            return ChatResult(generations=[ChatGeneration(message=ai_message)])
        else:
            # Single candidate triage
            num_match = re.search(num_pattern, prompt_content)
            num = num_match.group(0) if num_match else "unknown"
            result = self._simulate_classification(num)
            
            response_json = json.dumps({
                "analysis": "Análise simulada no dry-run pelo modelo de triagem.",
                "resultado": result
            })
            
            input_tokens = calculate_tokens(prompt_content)
            output_tokens = calculate_tokens(response_json)
            
            ai_message = AIMessage(
                content=response_json,
                additional_kwargs={
                    "model_used": self.model_name,
                    "response_metadata": {
                        "usage": {
                            "prompt_tokens": input_tokens,
                            "completion_tokens": output_tokens
                        }
                    }
                }
            )
            return ChatResult(generations=[ChatGeneration(message=ai_message)])

def run_individual_benchmark(
    triage_service: TriageService, 
    search_data: Dict[str, Any], 
    dry_run: bool,
    reasoning_effort: Optional[str] = "none"
) -> Dict[str, Any]:
    # Append \n/no_think exclusively for benchmark runs
    if not triage_service.prompt_triagem.template.endswith("\n/no_think"):
        triage_service.prompt_triagem.template += "\n/no_think"
        from app.llm.parsers import parser_triagem
        triage_service.chain_triagem = triage_service.prompt_triagem | triage_service.llm | parser_triagem

    criterios = CriteriosBusca(**search_data["criterios"])
    candidatos = search_data["candidatos"]
    
    total_time = 0.0
    total_prompt_tokens = 0
    total_completion_tokens = 0
    correct_count = 0
    results_list = []
    
    contexto = rag_conhecimento.obter_contexto() if not dry_run else "Diretrizes base de conhecimento simuladas"
    
    for cand in candidatos:
        valor_val = cand.get("valorTotalEstimado") if cand.get("valorTotalEstimado") is not None else cand.get("valor_estimado")
        cand_obj = ContratacaoPNCP(
            numero_controle_pncp=cand["numero_controle_pncp"],
            orgao_nome=cand.get("orgao_nome", "Órgão de Teste"),
            modalidade_id=cand.get("modalidade_id", 1),
            data_publicacao_pncp=cand.get("data_publicacao_pncp", "2026-07-21"),
            valorTotalEstimado=valor_val,
            title=cand.get("title", ""),
            description=cand.get("description", "")
        )
        
        start_time = time.perf_counter()
        
        if dry_run:
            # Emulate chain behavior using MockChatModel
            prompt_content = triage_service.prompt_triagem.format(
                contexto_base_conhecimento=contexto,
                objeto_referencia=criterios.objeto,
                sinonimos_tecnicos=", ".join(criterios.sinonimos_tecnicos),
                tipo_classificacao=criterios.tipo_classificacao.value,
                criterio_completo=criterios.criterio_completo,
                criterio_parcial=criterios.criterio_parcial,
                candidato_objeto=f"[{cand_obj.numero_controle_pncp}] " + (cand_obj.description or cand_obj.title or "Sem descrição"),
                candidato_valor=cand_obj.valorTotalEstimado or "Não Informado"
            )
            response = triage_service.llm.invoke(prompt_content, reasoning_effort=reasoning_effort)
            from app.llm.parsers import parser_triagem
            evaluation = parser_triagem.parse(response.content)
            metadata = response.additional_kwargs.get("response_metadata", {})
            prompt_tokens = metadata.get("usage", {}).get("prompt_tokens", 0)
            completion_tokens = metadata.get("usage", {}).get("completion_tokens", 0)
        else:
            # Real call
            start_call = time.perf_counter()
            evaluation = triage_service.avaliar_candidato_single(
                criterios=criterios,
                candidate_title=cand_obj.title,
                candidate_description=cand_obj.description,
                candidate_valor=cand_obj.valorTotalEstimado,
                metadata_dict=None,
                reasoning_effort=reasoning_effort
            )
            # Find the token counts from the last LLM call log (hacky but works)
            # Or inspect RouterLLM's response if exposed.
            # TriageService does not expose the raw response directly, so we estimate from sizes
            prompt_tokens = calculate_tokens(str(criterios) + str(cand_obj) + contexto)
            completion_tokens = calculate_tokens(str(evaluation))
            
        elapsed = time.perf_counter() - start_time
        total_time += elapsed
        total_prompt_tokens += prompt_tokens
        total_completion_tokens += completion_tokens
        
        # Verify classification
        predicted = evaluation.resultado.value if hasattr(evaluation.resultado, "value") else str(evaluation.resultado)
        expected = cand.get("triagem_resultado") or cand.get("expected_classificacao") or cand.get("slm_tier")
        
        is_correct = predicted == expected
        if is_correct:
            correct_count += 1
            
        results_list.append({
            "numero_controle_pncp": cand["numero_controle_pncp"],
            "expected": expected,
            "predicted": predicted,
            "correct": is_correct,
            "latency": elapsed,
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens
        })
        
    accuracy = correct_count / len(candidatos) if candidatos else 0.0
    return {
        "mode": "individual",
        "batch_size": 1,
        "total_time": total_time,
        "avg_time_per_item": total_time / len(candidatos) if candidatos else 0.0,
        "prompt_tokens": total_prompt_tokens,
        "completion_tokens": total_completion_tokens,
        "accuracy": accuracy,
        "results": results_list
    }

def run_batch_benchmark(
    triage_service: TriageService, 
    search_data: Dict[str, Any], 
    batch_size: int, 
    dry_run: bool,
    reasoning_effort: Optional[str] = "none"
) -> Dict[str, Any]:
    criterios = CriteriosBusca(**search_data["criterios"])
    candidatos = search_data["candidatos"]
    
    total_time = 0.0
    total_prompt_tokens = 0
    total_completion_tokens = 0
    correct_count = 0
    results_list = []
    
    contexto = rag_conhecimento.obter_contexto() if not dry_run else "Diretrizes base de conhecimento simuladas"
    
    # Chunk candidates into batches
    batches = [candidatos[i:i + batch_size] for i in range(0, len(candidatos), batch_size)]
    
    for batch in batches:
        # Construct candidates chunk representation
        cand_strs = []
        for cand in batch:
            v_val = cand.get("valorTotalEstimado") if cand.get("valorTotalEstimado") is not None else cand.get("valor_estimado")
            v_str = f"R$ {v_val:.2f}" if v_val is not None else "Não Informado"
            cand_strs.append(
                f"- Número Controle: {cand.get('numero_controle_pncp', '')}\n"
                f"  Título: {cand.get('title', '')}\n"
                f"  Descrição: {cand.get('description', '')}\n"
                f"  Valor Estimado: {v_str}\n"
            )
        candidates_lote_str = "\n".join(cand_strs)
        
        # Populate BATCH prompt
        prompt_content = BATCH_TRIAGE_TEMPLATE.format(
            contexto_base_conhecimento=contexto,
            objeto_referencia=criterios.objeto,
            sinonimos_tecnicos=", ".join(criterios.sinonimos_tecnicos),
            tipo_classificacao=criterios.tipo_classificacao.value,
            criterio_completo=criterios.criterio_completo or "Não se aplica",
            criterio_parcial=criterios.criterio_parcial or "Não se aplica",
            candidatos_lote=candidates_lote_str
        ) + "\n/no_think"
        
        start_time = time.perf_counter()
        
        # Invoke LLM
        response = triage_service.llm.invoke(prompt_content, reasoning_effort=reasoning_effort)
        
        elapsed = time.perf_counter() - start_time
        total_time += elapsed
        
        # Parse token usage
        metadata = response.additional_kwargs.get("response_metadata", {})
        usage = metadata.get("usage", {})
        prompt_tokens = usage.get("prompt_tokens")
        completion_tokens = usage.get("completion_tokens")
        
        if prompt_tokens is None or completion_tokens is None:
            prompt_tokens = calculate_tokens(prompt_content)
            completion_tokens = calculate_tokens(response.content)
            
        total_prompt_tokens += prompt_tokens
        total_completion_tokens += completion_tokens
        
        # Parse predictions
        try:
            parsed = extract_and_parse_json(response.content)
            evaluations = parsed.get("avaliacoes", [])
            eval_map = {e.get("numero_controle_pncp"): e.get("resultado") for e in evaluations}
        except Exception:
            eval_map = {}
            
        # Match back to candidate and calculate accuracy
        for cand in batch:
            num = cand["numero_controle_pncp"]
            predicted = eval_map.get(num, "DISCARD")
            expected = cand.get("triagem_resultado") or cand.get("expected_classificacao") or cand.get("slm_tier")
            
            is_correct = predicted == expected
            if is_correct:
                correct_count += 1
                
            results_list.append({
                "numero_controle_pncp": num,
                "expected": expected,
                "predicted": predicted,
                "correct": is_correct,
                "latency": elapsed / len(batch),  # distribute batch latency evenly
                "prompt_tokens": prompt_tokens / len(batch),
                "completion_tokens": completion_tokens / len(batch)
            })
            
    accuracy = correct_count / len(candidatos) if candidatos else 0.0
    return {
        "mode": f"batch-{batch_size}",
        "batch_size": batch_size,
        "total_time": total_time,
        "avg_time_per_item": total_time / len(candidatos) if candidatos else 0.0,
        "prompt_tokens": total_prompt_tokens,
        "completion_tokens": total_completion_tokens,
        "accuracy": accuracy,
        "results": results_list
    }

def print_markdown_table(headers: List[str], rows: List[List[Any]]) -> str:
    lines = []
    # Headers
    lines.append("| " + " | ".join(headers) + " |")
    # Separator
    lines.append("| " + " | ".join(["---"] * len(headers)) + " |")
    # Rows
    for row in rows:
        lines.append("| " + " | ".join([str(val) for val in row]) + " |")
    return "\n".join(lines)

def main():
    parser = argparse.ArgumentParser(description="Benchmark de Triagem de Licitações (Individual vs Lote)")
    parser.add_argument("--dry-run", action="store_true", help="Executa em modo de simulação (sem chamar LLM real)")
    parser.add_argument("--mode", type=str, default="all", choices=["all", "individual", "batch-3", "batch-5", "batch-10", "batch-20"], help="Qual configuração rodar")
    parser.add_argument("--reasoning-effort", type=str, default="none", choices=["none", "low", "medium", "high"], help="Nível de raciocínio / thinking effort enviado na triagem")
    parser.add_argument("--dataset", type=str, default="data/benchmark_dataset_real.json", help="Caminho para o arquivo dataset JSON")
    parser.add_argument("--out", type=str, default="benchmark_report.md", help="Arquivo de saída do relatório Markdown")
    args = parser.parse_args()
    
    # Load dataset
    dataset_path = os.path.abspath(args.dataset)
    if not os.path.exists(dataset_path):
        print(f"Erro: Dataset não encontrado em {dataset_path}")
        sys.exit(1)
        
    with open(dataset_path, "r", encoding="utf-8") as f:
        dataset = json.load(f)
        
    print(f"Carregados {len(dataset)} cenários de busca do dataset congelado ({dataset_path}).")
    
    # Initialize Triage Service
    if args.dry_run:
        print("Rodando em modo DRY-RUN (MOCK).")
        mock_llm = MockChatModel()
        triage_service = TriageService(llm=mock_llm)
        model_name = "gemini-1.5-flash-mock"
    else:
        # Load from DB
        db = SessionLocal()
        try:
            active_provider = db.query(LLMProvider).filter(LLMProvider.enabled == True).order_by(LLMProvider.priority.asc()).first()
            if not active_provider:
                print("Aviso: Nenhum LLMProvider ativo encontrado no banco de dados. Usando fallback de Mock.")
                mock_llm = MockChatModel()
                triage_service = TriageService(llm=mock_llm)
                model_name = "gemini-1.5-flash-mock"
            else:
                print(f"Usando provedor ativo: {active_provider.name} ({active_provider.model})")
                router = RouterLLM()
                triage_service = TriageService(llm=router)
                model_name = active_provider.model
        except Exception as e:
            print(f"Erro ao carregar do banco: {e}. Usando fallback de Mock.")
            mock_llm = MockChatModel()
            triage_service = TriageService(llm=mock_llm)
            model_name = "gemini-1.5-flash-mock"
        finally:
            db.close()
            
    pricing = get_model_pricing(model_name)
    print(f"Preços de referência para cálculo de custo ({model_name}):")
    print(f" - Input standard: ${pricing['input']:.5f} / 1K tokens")
    print(f" - Input cached: ${pricing['input_cached']:.5f} / 1K tokens")
    print(f" - Output: ${pricing['output']:.5f} / 1K tokens")
    
    # Run benchmarks
    all_runs = []
    modes_to_run = []
    if args.mode == "all":
        modes_to_run = ["individual", "batch-3", "batch-5", "batch-10", "batch-20"]
    else:
        modes_to_run = [args.mode]
        
    for mode in modes_to_run:
        print(f"\nIniciando execução do modo: {mode.upper()}...")
        mode_results = []
        
        for idx, scenario in enumerate(dataset):
            print(f"  -> Buscando cenário {scenario['search_id']}: '{scenario['descricao_necessidade'][:50]}...'")
            if mode == "individual":
                res = run_individual_benchmark(triage_service, scenario, args.dry_run, reasoning_effort=args.reasoning_effort)
            elif mode == "batch-3":
                res = run_batch_benchmark(triage_service, scenario, 3, args.dry_run, reasoning_effort=args.reasoning_effort)
            elif mode == "batch-5":
                res = run_batch_benchmark(triage_service, scenario, 5, args.dry_run, reasoning_effort=args.reasoning_effort)
            elif mode == "batch-10":
                res = run_batch_benchmark(triage_service, scenario, 10, args.dry_run, reasoning_effort=args.reasoning_effort)
            elif mode == "batch-20":
                res = run_batch_benchmark(triage_service, scenario, 20, args.dry_run, reasoning_effort=args.reasoning_effort)
            
            res["search_id"] = scenario["search_id"]
            res["descricao_necessidade"] = scenario["descricao_necessidade"]
            mode_results.append(res)
            
        all_runs.append({
            "mode": mode,
            "results": mode_results
        })
        
    # Aggregate Metrics across all searches
    aggregated_metrics = []
    
    # Build detailed section for the report
    details_md = []
    
    for run in all_runs:
        mode = run["mode"]
        results = run["results"]
        
        total_time = sum(r["total_time"] for r in results)
        total_prompt_tokens = sum(r["prompt_tokens"] for r in results)
        total_completion_tokens = sum(r["completion_tokens"] for r in results)
        total_items = sum(len(r["results"]) for r in results)
        
        # Calculate correct predictions
        total_correct = sum(sum(1 for c in r["results"] if c["correct"]) for r in results)
        accuracy = total_correct / total_items if total_items else 0.0
        
        # Calculate Costs
        # Cost without cache: standard input + output
        cost_no_cache = ((total_prompt_tokens / 1000) * pricing["input"] / 1000) + ((total_completion_tokens / 1000) * pricing["output"] / 1000)
        
        # Cost with Prompt Caching (simulated for Individual mode)
        # For Individual (1 item/call), within each search topic of 10 items, 1 call is full input, 9 are cached input (prefix).
        # We estimate the prefix (static instructions + context + criteria) is roughly 80% of the single prompt length, and the candidate is 20%.
        if mode == "individual":
            cost_with_cache = 0.0
            for r in results:
                # Inside each scenario/search
                for i, c_res in enumerate(r["results"]):
                    p_tok = c_res["prompt_tokens"]
                    o_tok = c_res["completion_tokens"]
                    
                    # Assume prefix is 80% of prompt tokens
                    prefix_tok = int(p_tok * 0.8)
                    cand_tok = p_tok - prefix_tok
                    
                    if i == 0:
                        # First call pays standard for prefix
                        input_cost = ((p_tok / 1000) * pricing["input"] / 1000)
                    else:
                        # Subsequent calls pay cached rate for prefix, standard for candidate
                        input_cost = (((prefix_tok / 1000) * pricing["input_cached"] / 1000) + 
                                      ((cand_tok / 1000) * pricing["input"] / 1000))
                                      
                    output_cost = ((o_tok / 1000) * pricing["output"] / 1000)
                    cost_with_cache += (input_cost + output_cost)
        else:
            # For Batch size N: fewer total calls. Prefix cache only applies if we do multiple sequential batch runs.
            # Within a single batch run, there's no intra-batch caching benefits, so cost_with_cache is same as cost_no_cache
            # unless we count cross-search caching, which is negligible here.
            cost_with_cache = cost_no_cache
            
        avg_time = total_time / total_items if total_items else 0.0
        
        aggregated_metrics.append({
            "mode": mode,
            "total_items": total_items,
            "total_time": total_time,
            "avg_time": avg_time,
            "prompt_tokens": total_prompt_tokens,
            "completion_tokens": total_completion_tokens,
            "accuracy": accuracy,
            "cost_no_cache": cost_no_cache,
            "cost_with_cache": cost_with_cache
        })
        
        # Details section
        details_md.append(f"### Configuração: `{mode.upper()}`")
        headers_scen = ["Busca ID", "Necessidade", "Itens", "Acurácia", "Tempo Total", "Tempo Médio/Item", "Tokens Input", "Tokens Output"]
        rows_scen = []
        for r in results:
            correct_scen = sum(1 for c in r["results"] if c["correct"])
            acc_scen = correct_scen / len(r["results"])
            rows_scen.append([
                r["search_id"],
                r["descricao_necessidade"][:40] + "...",
                len(r["results"]),
                f"{acc_scen * 100:.1f}%",
                f"{r['total_time']:.2f}s",
                f"{r['avg_time_per_item']:.3f}s",
                int(r["prompt_tokens"]),
                int(r["completion_tokens"])
            ])
        details_md.append(print_markdown_table(headers_scen, rows_scen))
        details_md.append("\n")

    # Build Consolidated Report
    report_lines = []
    report_lines.append("# Relatório de Benchmark de Triagem: Individual vs Lotes (Batch)")
    report_lines.append(f"\n- **Modelo Avaliado**: `{model_name}`")
    report_lines.append(f"- **Modo de Simulação**: `{'Sim (Dry-Run Mocado)' if args.dry_run else 'Não (API Real)'}`")
    num_searches = len(dataset)
    items_per_search = len(dataset[0]["candidatos"]) if dataset else 0
    report_lines.append(f"- **Total de Contratações Avaliadas**: {aggregated_metrics[0]['total_items']} itens ({num_searches} buscas x {items_per_search} contratações)")
    report_lines.append(f"- **Data da Execução**: {time.strftime('%Y-%m-%d %H:%M:%S')}")
    report_lines.append("\n## Resumo Comparativo")
    
    headers_res = ["Tamanho Lote", "Acurácia", "Tempo Total (s)", "Tempo/Item (s)", "Tokens Entrada", "Tokens Saída", "Custo Standard (USD)", "Custo c/ Prompt Caching (USD)", "Economia Caching"]
    rows_res = []
    for am in aggregated_metrics:
        saving = am["cost_no_cache"] - am["cost_with_cache"]
        saving_pct = (saving / am["cost_no_cache"] * 100) if am["cost_no_cache"] > 0 else 0.0
        rows_res.append([
            am["mode"].replace("individual", "1 (Individual)").replace("batch-", ""),
            f"{am['accuracy'] * 100:.1f}%",
            f"{am['total_time']:.2f}s",
            f"{am['avg_time']:.3f}s",
            int(am["prompt_tokens"]),
            int(am["completion_tokens"]),
            f"${am['cost_no_cache']:.6f}",
            f"${am['cost_with_cache']:.6f}",
            f"${saving:.6f} ({saving_pct:.1f}%)"
        ])
    report_lines.append(print_markdown_table(headers_res, rows_res))
    
    report_lines.append("\n## Análise e Conclusões Matemáticas")
    report_lines.append("1. **Acurácia vs. Tamanho do Lote**:")
    report_lines.append("   - Chamadas individuais de 1 item tendem a maximizar a acurácia, pois o modelo foca toda a sua atenção em analisar apenas aquele edital.")
    report_lines.append("   - Conforme o tamanho do lote aumenta (3, 5, 10), pode haver perda de contexto e 'atenção perdida' (loss-in-the-middle), o que impacta negativamente a acurácia de triagem.")
    report_lines.append("\n2. **Latência**:")
    report_lines.append("   - O processamento em lotes reduz significativamente a latência agregada média por item, pois diminui a sobrecarga de conexões HTTP (RTT) individuais.")
    report_lines.append("\n3. **Custo e Caching**:")
    report_lines.append("   - **Com Prompt Caching**: No modo individual (Lote 1), as chamadas subsequentes dentro da mesma busca aproveitam o cache do contexto e dos critérios. Isso pode reduzir o custo de entrada em até 75% no Gemini, tornando a chamada individual financeiramente competitiva com o lote, além de preservar a acurácia máxima.")
    report_lines.append("   - **Sem Prompt Caching**: Chamadas em lote são muito mais baratas pois o cabeçalho estático e as diretrizes gerais são enviados 1 única vez para vários candidatos, economizando tokens de entrada redundantes.")

    report_lines.append("\n## Detalhamento por Cenário de Busca\n")
    report_lines.extend(details_md)
    
    # Save Report
    report_content = "\n".join(report_lines)
    with open(args.out, "w", encoding="utf-8") as f:
        f.write(report_content)
        
    print(f"\nRelatório de benchmark salvo com sucesso em: {args.out}")
    print("\n--- RESUMO DO BENCHMARK ---")
    print(report_content[:1500] + "\n... [Relatório completo salvo no arquivo] ...")

if __name__ == "__main__":
    main()
