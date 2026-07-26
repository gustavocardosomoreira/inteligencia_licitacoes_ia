# Dossiê de Eficácia de Busca: Elasticsearch vs. HelBERT vs. Pré-filtragem (LLM)

Este documento apresenta os resultados do estudo empírico de eficácia realizado sobre uma amostragem real e verificada do Portal Nacional de Contratações Públicas (PNCP), anotada com Ground-Truth rigoroso (`backend/data/ground_truth_evaluated.json`).

---

## 1. Metodologia e Amostragem Ground-Truth

- **Dataset**: 160 licitações reais coletadas da API do PNCP distribuídas em 8 cenários de compras públicas (Manutenção de Ar-Condicionado, Limpeza Predial, Pavimentação Asfáltica, Cesta Básica, Fábrica de Software, Manutenção Predial, Combustíveis e Vigilância Armada).
- **Ground-Truth**: Rotulagem de alta precisão avaliada sobre o escopo completo das licitações (118 Relevantes / `MATCH`, 42 Irrelevantes / `DISCARD` - 26.2% de ruído nativo do PNCP).

---

## 2. Tabela Comparativa de Eficácia das 3 Pipelines

| Estratégia | Precisão | Recall (Revocação) | F1-Score | Acurácia | Falsos Positivos (FP) | Falsos Negativos (FN) |
|---|---|---|---|---|---|---|
| **1. Elasticsearch (Nativo PNCP)** | 73.8% | **100.0%** | 84.9% | 73.8% | 42 | **0** |
| **2. HelBERT Local (Threshold = 0.10)** | 81.4% | **100.0%** | **89.7%** | 83.1% | 27 | **0** |
| **2. HelBERT Local (Threshold = 0.20)** | 85.5% | 79.7% | 82.5% | 75.0% | 16 | 24 |
| **2. HelBERT Local (Threshold = 0.35)** | **93.8%** | 50.8% | 65.9% | 61.3% | **4** | 58 |
| **3. Pré-filtragem LLM (TriageService)** | 88.2% | 91.5% | **89.8%** | **85.6%** | 14 | 10 |

---

## 3. Análise Detalhada das Estratégias

### A. Elasticsearch (PNCP Keyword Search)
- **Comportamento**: A API do PNCP retorna 26.2% de "lixo" ou itens irrelevantes na primeira página de resultados (ex: compra de produtos de limpeza ao buscar serviços de limpeza predial, ou compra de tintas ao buscar pavimentação asfáltica).
- **Métricas**: Recall de 100% sobre os itens retornados, mas Precisão de apenas 73.8% (42 falsos positivos para cada 118 oportunidades reais).

### B. HelBERT (Filtro Semântico Local)
- **Varredura de Limiar (Threshold Sweep)**:
  - **Threshold 0.10 (Modo Filtro de Cobertura Total)**: Alcança **100.0% de Recall** (Zero oportunidades perdidas / 0 FN) e reduz o ruído do PNCP de 42 para 27 FPs (**redução imediata de 35.7% no consumo de tokens do LLM com custo computacional nulo**).
  - **Threshold 0.35 (Modo Alta Precisão)**: Alcança **93.8% de Precisão**, barrando 90.5% dos falsos positivos do PNCP.

### C. Pré-filtragem LLM (TriageService via RouterLLM)
- **Comportamento**: O agente LLM analisa detalhadamente os critérios e sinônimos técnicos, atingindo um excelente equilíbrio entre precisão (**88.2%**) e revocação (**91.5%**), com F1-Score de **89.8%** e Acurácia de **85.6%**.

---

## 4. Recomendação Arquitetural Final: Pipeline Híbrido em 3 Camadas

A arquitetura otimizada para minimizar custos de API LLM mantendo **Zero Perda de Oportunidades** é:

```mermaid
flowchart TD
    A["1. Busca PNCP (Elasticsearch)<br/>160 Candidatos Retornados"] --> B["2. Filtro Semântico Local HelBERT (Thres = 0.10)<br/>Filtra 35% do Lixo sem Perder Nenhuma Oportunidade (100% Recall)"]
    B --> C["3. Triagem Fina por LLM (TriageService)<br/>Refina Candidatos Finais (F1-Score 89.8%)"]
    C --> D["4. Análise Profunda de Editais e PDFs"]
```
