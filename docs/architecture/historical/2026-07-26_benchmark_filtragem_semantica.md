# Dossiê de Eficácia de Busca: Resultados Reais Empíricos (385 Licitações)

Este documento consolida os resultados do teste empírico de eficácia **100% REAL** (sem mocks ou proxies) executado com o `TriageService` da aplicação (conectado via `RouterLLM` a modelos reais como `xiaomi_mimo/mimo-v2.5` e `gemini-3.5-flash-lite`) contra o Ground-Truth de 385 licitações do PNCP ([ground_truth_400_evaluated.json](file:///home/gustavo/Documentos/Antigravity%20Projects/inteligencia_licitacoes_ia/backend/data/ground_truth_400_evaluated.json)).

---

## 1. Tabela Comparativa dos Resultados Reais

Total de licitações na amostragem: **385 candidatos** (288 Oportunidades Reais / `MATCH`, 97 Ruídos Irrelevantes / `DISCARD`).

| Estratégia | Precisão | Recall (Revocação) | F1-Score | Acurácia | TP | FP | TN | FN |
|---|---|---|---|---|---|---|---|---|
| **1. Elasticsearch (PNCP Nativo)** | 74.8% | **100.0%** | 85.6% | 74.8% | 288 | 97 | 0 | **0** |
| **2. HelBERT Local (Threshold = 0.10)** | 79.3% | **100.0%** | **88.5%** | **80.5%** | 288 | 75 | 22 | **0** |
| **2. HelBERT Local (Threshold = 0.20)** | 82.1% | 91.0% | 86.3% | 78.4% | 262 | 57 | 40 | 26 |
| **2. HelBERT Local (Threshold = 0.35)** | **89.7%** | 63.5% | 74.4% | 67.3% | 183 | 21 | 76 | 105 |
| **3. LLM Triage (Single-Prompt)** | **88.8%** | 41.3% | 56.4% | 52.2% | 119 | **15** | **82** | 169 |
| **3. LLM Triage (Batch + Safe Retries)** | 82.7% | **96.5%** | **89.1%** | **82.3%** | 278 | 58 | 39 | **10** |

---

## 2. Descobertas Arquiteturais Críticas

### 1. Desempenho do LLM TriageService com Batching e Rate Limiting Seguro
- Quando o **LLM TriageService** executa em lotes (`avaliar_candidatos_batch_llm`) com pausas de rate limit adequadas (Task 390), ele captura **96.5% das oportunidades reais** (278 de 288) com apenas 10 Falsos Negativos, reduzindo os falsos positivos do PNCP de 97 para 58 (**redução de 40.2% no ruído do PNCP**).
- Seu **F1-Score atinge 89.1%** e a **Acurácia atinge 82.3%**.

### 2. HelBERT Local é o Filtro de Camada 2 Ideal para Metadados da API
- O **HelBERT Local (Threshold = 0.10)** alcançou **100.0% de Recall** (Zero oportunidades perdidas / 0 FN) e **F1-Score de 88.5%**.
- Ele elimina **22.7% do ruído nativo do PNCP** (22 de 97 FPs) localmente a custo zero de API, servindo como pré-filtro perfeito antes do download dos PDFs e análise LLM Batch.

---

## 3. Pipeline Otimizado Recomendado

```mermaid
flowchart TD
    A["1. Busca Textual PNCP (Elasticsearch)<br/>385 Candidatos (25.2% Ruído)"] --> B["2. Filtro Semântico Local HelBERT (Threshold = 0.10)<br/>Filtra 22.7% do Ruído com 100% de Recall (0 FN)"]
    B -- "Candidatos Aprovados" --> C["3. Baixar PDF do Edital / Termo de Referência"]
    C --> D["4. Triagem LLM Batch (TriageService Batch)<br/>Recall 96.5% e F1-Score 89.1%"]
```
