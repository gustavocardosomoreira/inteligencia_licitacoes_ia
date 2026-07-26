# Comportamento de Busca e Pesos de Relevância na API do PNCP

Este documento detalha os achados empíricos sobre a tecnologia de busca do PNCP (`https://pncp.gov.br/api/search/`), resultantes da suíte de engenharia reversa do sistema.

---

## 1. Mapeamento de Parâmetros de Ordenação (`ordenacao`)

O endpoint `/api/search/` utiliza o mecanismo de busca **Elasticsearch / Lucene** e aceita o parâmetro `ordenacao`:

| Valor de `ordenacao` | Comportamento | Uso Recomendado |
|---|---|---|
| `"relevancia"` (ou `""` / omitido) | Ordena por pontuação de scoring `_score` do Elasticsearch. | **Padrão no sistema**: Prioriza contratações com correspondência nos campos principais (Título/Descrição). |
| `"-data"` | Ordena estritamente por data de publicação/atualização decrescente. | Para consultas temporais recentes onde a relevância textual é secundária. |
| `"score"` | Sinônimo de `"relevancia"`. | Alternativa ao modo de pontuação. |

---

## 2. Hierarquia de Pesos dos Campos (Field Weighting)

Ao realizar buscas textuais com `q=<termo>`, o PNCP pesquisa nos seguintes campos indexados:

1. **Título (`title` / `objeto`)**: Maior peso no scoring do Elasticsearch.
2. **Descrição (`description` / `informacao_complementar`)**: Segundo maior peso no scoring.
3. **Arquivos Anexos (`arquivos anexos`)**: Indexados via plugin de ingestão de documentos (ex: PDFs de editais/TRs). Possuem menor peso relativo no scoring.

### Conclusões do Benchmark Empírico:
- Quando `ordenacao="relevancia"`, **>= 50% dos primeiros resultados** contêm o termo diretamente no **Título ou Descrição**.
- Itens cujos termos ocorrem **exclusivamente nos Arquivos Anexos** recebem `_score` menor e aparecem em posições inferiores na paginação (ranks mais altos).
- Quando `ordenacao="-data"`, o ordenamento temporal sobrepõe o `_score`, fazendo com que itens com match exclusivo em anexos apareçam no topo caso tenham sido publicados mais recentemente.

---

## 3. Utilitários de Diagnóstico no Backend

O módulo `backend/app/integrations/pncp.py` disponibiliza duas funções utilitárias:

- `analisar_posicao_match(item: Dict[str, Any], termo: str) -> str`:
  Retorna `"BOTH_TITLE_DESC"`, `"TITLE"`, `"DESCRIPTION"`, `"ANNEX_ONLY"` ou `"NO_MATCH"`.
- `avaliar_relevancia_campos_resultado(items: List[Dict[str, Any]], termo: str) -> Dict[str, Any]`:
  Calcula a porcentagem de itens com match no título/descrição vs anexos e as posições médias na ranking.

---

## 4. Metadados Enriquecidos do PNCP & Estratégias de Triagem IA

### A. Estrutura de Metadados de Contratações e Atas
- **Prazos e Histórico (`dataEncerramentoProposta`, `existeResultado`)**:
  Contratações homologadas e encerradas são preservadas para inteligência competitiva e consulta de preços históricos. O parâmetro `existeResultado` sinaliza se o edital/item já possui homologação de vencedores.
- **Resultados de Itens (`/api/pncp/v1/orgaos/{cnpj}/compras/{ano}/{seq}/itens/{numero_item}/resultados`)**:
  Retorna a identidade do fornecedor vencedor (`niFornecedor`, `nomeRazaoSocialFornecedor`, `porteFornecedorNome`), quantidade e valor unitário homologado (`valorUnitarioHomologado`).

### B. Tratamento de Lista de Itens Ruidosa (Top-K Selection)
- Editais com grande quantidade de itens (>10 itens) passam por uma seleção dos **Top-K itens mais relevantes** (`max_k=7`) priorizando a similaridade textual contra o objeto e sinônimos pesquisados, acompanhados de resumo estatístico da licitação (`total de itens`, `faixa de valor unitário`).
- Prompts de triagem IA contêm uma diretriz explícita de tolerância a ruído: itens cadastrados erroneamente ou incompletos pelo servidor público não devem causar o descarte do candidato caso o Objeto da Licitação principal seja aderente.
