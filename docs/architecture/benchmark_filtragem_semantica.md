# Dossiê de Eficácia de Busca: Elasticsearch vs. Pré-filtragem (LLM) vs. HelBERT

Este documento consolida os resultados do teste empírico de eficácia realizado sobre a amostragem real de licitações públicas (`mercury_2_dataset_real.json`).

---

## 1. Visão Geral e Amostragem

- **Base de Teste**: Ground Truth contendo 120 candidatos de licitações reais do PNCP com pareceres de triagem (`MATCH`, `DISCARD`, `PARTIAL`).
- **Objetivo**: Comparar a capacidade de cada mecanismo de filtrar oportunidades relevantes sem perder licitações de interesse (Recall) e sem poluir a triagem com candidatos irrelevantes (Precision).

---

## 2. Tabela Comparativa de Resultados

| Estratégia | Precisão | Recall / Revocação | F1-Score | Acurácia | Falsos Positivos (FP) | Falsos Negativos (FN) |
|---|---|---|---|---|---|---|
| **Elasticsearch (Nativo PNCP)** | **100.0%** | 15.4% | 26.7% | 87.9% | **0** | 11 |
| **Pré-filtragem Ampla (LLM)** | 21.4% | **92.3%** | 34.8% | 50.5% | 44 | **1** |
| **HelBERT (Filtro Semântico)** | 47.4% | 69.2% | **56.2%** | **84.6%** | 10 | 4 |

---

## 3. Análise Detalhada das Estratégias

### A. Elasticsearch (PNCP Keyword Search)
- **Pontos Fortes**: Zero taxa de falsos positivos (Precisão 100%). Quando a palavra-chave exata consta no Título ou Descrição curta, o resultado é certamente relevante.
- **Pontos Fracos**: Revocação extremamente baixa (15.4%). O Elasticsearch nativo perde a grande maioria das oportunidades relevantes quando os órgãos utilizam eufemismos, abreviações ou descrições genéricas no PNCP (ex: "Registro de Preços para aquisição de insumos").

### B. Pré-filtragem Ampla (LLM Rules)
- **Pontos Fortes**: Altíssimo Recall (92.3%). Praticamente nenhuma oportunidade relevante é descartada.
- **Pontos Fracos**: Baixa Precisão (21.4%) e excesso de Falsos Positivos (44 FPs), gerando custo computacional elevado se todos os candidatos passarem para a Análise Profunda em PDFs.

### C. HelBERT (Filtro Semântico Local)
- **Pontos Fortes**: Maior **F1-Score (56.2%)** e excelente Acurácia (84.6%). O modelo especializado em compras públicas calcula a similaridade semântica dos termos mesmo quando há variações de redação, reduzindo o volume de falsos positivos para apenas 10.
- **Pontos Fracos**: Requer ajuste fino de limiar de similaridade (threshold = 0.20-0.35) para equilibrar sensibilidade em objetos de alta complexidade.

---

## 4. Recomendação de Arquitetura em Camadas (Pipeline Híbrido)

A arquitetura ideal deve combinar o melhor das três abordagens:

```mermaid
flowchart TD
    A["Query Inicial no PNCP (Elasticsearch)"] --> B["Filtro Semântico Local (HelBERT)"]
    B -- "Score >= 0.20 (Pre-Filtered Candidates)" --> C["Triagem Fina por LLM / Agent (TriageService)"]
    C -- "Aprovados (MATCH)" --> D["Análise Profunda dos PDFs de Contratação"]
```

1. **Camada 1 (Elasticsearch)**: Coleta abrangente de candidatos no PNCP via `q` e `ordenacao="relevancia"`.
2. **Camada 2 (HelBERT Local)**: Ranqueamento semântico rápido e descarte de ~60% dos Falsos Positivos do PNCP antes da triagem LLM.
3. **Camada 3 (LLM TriageService)**: Validação final refinada com raciocínio contextual sobre os candidatos aprovados no HelBERT.
