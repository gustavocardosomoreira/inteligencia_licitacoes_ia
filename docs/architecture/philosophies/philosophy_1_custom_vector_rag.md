# Architectural Intelligence Ideas

> [!NOTE]
> **Status:** HISTORICAL IDEATION / PENDING EVALUATION — NON-NORMATIVE.
> The concepts outlined below (such as HelBERT, FAISS/Milvus, and structured validation) represent the "North Star" for a Deep Document Understanding architecture. These are **future ideas** and have not yet been implemented in the active pipeline or `INSTALL.md`.
> - **FAISS/Milvus**: Undecided if it will run locally in-memory or as a hosted service.
> - **HelBERT Filter**: Planned as a future feature that will run *locally*.
> None of these technologies is a prerequisite or selected primary strategy for issue #94.
> Consult [`../deep_analysis_investigation.md`](../deep_analysis_investigation.md) and the
> [current handoff](../../handoffs/wave2-final-handoff.md) before turning an idea here into work.

---

Aqui está o dossiê técnico consolidado da arquitetura ideal de IA para o sistema de **Pesquisa de Preços (Lei 14.133/2021)**, integrando o modelo multiagente com o estado da arte em Processamento de Linguagem Natural (NLP) para compras públicas.

# Dossiê de Arquitetura: Pipeline de IA para Pesquisa de Preços (Lei 14.133/2021)

O desafio central da automação de compras públicas no Brasil é a assimetria e a baixa qualidade dos dados. A interface do PNCP (Portal Nacional de Contratações Públicas) sofre com descrições curtas (frequentemente de apenas 4 linhas), erros de preenchimento humano e classificações incorretas de itens.

Devido a essas limitações, a validação de equivalência para habilidades como `comparar_preco` e `comparar_especificacoes` não pode depender apenas da API. É obrigatório ler o texto não estruturado dos PDFs originais (*Editais* e *Termos de Referência*). Para evitar que uma arquitetura baseada em agentes (composta por um `orquestrador`, `verificador` e `auditor`) sofra com alucinações, excesso de contexto e custos proibitivos ao ler milhares de páginas, a literatura de 2025+ recomenda um pipeline de processamento de documentos em estágios.

Abaixo está o detalhamento de como implementar essa arquitetura no seu sistema, dividida em quatro camadas práticas.

### Camada 1: Triagem e Pré-Filtragem Rápida

O objetivo desta camada é evitar o download e o processamento de PDFs inúteis. Ela atua sobre a "rede larga" de milhares de resultados da API do PNCP.

* **Abordagem Atual:** Utilização de prompts/Modelos de Linguagem Pequenos (SLMs) para filtrar o metadado da Lei 14.133 (modalidade, critério de julgamento, datas) e as descrições curtas.
* **Avanço Proposto (Filtro Semântico):** A incorporação opcional de encoders especializados como o **HelBERT** atua de forma complementar ao seu SLM. O HelBERT é um modelo pré-treinado especificamente em um vasto corpus de documentos de compras públicas em português brasileiro (leis, editais e contratos), superando modelos genéricos como BERTimbau em precisão. Ele permite calcular a similaridade semântica entre o seu Termo de Referência base e os eufemismos ou descrições ruidosas do PNCP em milissegundos, ranqueando os candidatos mais prováveis. *(Nota: Planejado para rodar localmente no futuro).*

### Camada 2: Busca Vetorial (A "Agulha no Palheiro" do PDF)

Em vez de enviar um Edital de 50 a 150 páginas para os agentes analisarem, o sistema fatiará o documento para encontrar apenas o que importa.

* **A Mecânica (FAISS/Milvus):** Documentos longos têm a extração altamente dependente de como o texto é convertido e segmentado (chunking). O PDF baixado passa por um parse (preferencialmente que compreenda layout e tabelas) e é armazenado em um banco de dados vetorial como o FAISS. *(Nota: Hospedagem local vs cloud a decidir).*
* **O Valor para os Agentes:** Quando o agente `comparar_especificacoes` é acionado, ele executa uma busca vetorial para recuperar exclusivamente as 2 ou 3 páginas que contêm as planilhas de quantitativos e especificações técnicas. Essa técnica de RAG (Retrieval-Augmented Generation) focado em documentos longos reduz a latência e elimina a diluição de contexto, ancorando as respostas em fatias precisas do documento. Abordagens similares utilizando ontologias e recuperação vetorial baseada em grafos provaram ser eficazes na análise de contratos de compras públicas.

### Camada 4: Extração JSON "Validator-First" (Gestão de Casos de Borda)

Esta é a ponte crítica entre os PDFs extraídos e o seu ecossistema de agentes. Ela transforma a leitura de texto livre em contratos de dados auditáveis, permitindo que a interface do usuário exiba as "miniaturas" das páginas de onde a informação foi tirada.

* **A Arquitetura:** O estado da arte em extração não utiliza mais prompts de texto livre de passagem única. A abordagem moderna exige esquemas JSON rígidos com validadores explícitos.
* **O Fluxo de Execução:**
  1. **Esquema Executável:** Define-se um JSON rigoroso contendo apenas os campos exigidos pela Pesquisa de Preços (ex: `valor_unitario`, `unidade_fornecimento`, `exigencia_amostra`).
  2. **SLM de Extração:** Um modelo pequeno e eficiente lê os trechos recuperados pelo FAISS e é forçado a preencher o JSON. Modelos focados em seguir esquemas estritos atingem altíssima validade em tarefas de extração estruturada.
  3. **Validação por Código:** Um script valida se os dados fazem sentido matemático e legal.
  4. **Fallback para LLM Grande:** Se (e somente se) o validador falhar devido a um dos "milhares de casos de borda" (uma tabela complexa, múltiplos lotes agrupados), o sistema aciona um modelo maior (como o GPT-4o) para tentar corrigir a extração.
* **Benefício para o Sistema:** Como essa extração estruturada guarda as coordenadas exatas do texto, o seu front-end pode renderizar facilmente as miniaturas da página do PDF ao lado do dado extraído. Simultaneamente, o seu `orquestrador` recebe um JSON limpo e determinístico para passar aos agentes de auditoria, garantindo conformidade legal.

---

### Referências Bibliográficas

* **Extração Estruturada e JSON Fallback:**
  * Sharma, R., & Mehta, M. (2025). *Small Language Models for Agentic Systems: A Survey of Architectures, Capabilities, and Deployment Trade-offs*. URL: [https://doi.org/10.48550/arxiv.2510.03847](https://www.google.com/search?q=https://doi.org/10.48550/arxiv.2510.03847)
  * Agarwal, B., Joshi, I., & Rojkova, V. (2025). *Think Inside the JSON: Reinforcement Strategy for Strict LLM Schema Adherence*. URL: [https://doi.org/10.48550/arxiv.2502.14905](https://www.google.com/search?q=https://doi.org/10.48550/arxiv.2502.14905)
  * Ferguson, N., et al. (2026). *ExtractBench: A Benchmark and Evaluation Methodology for Complex Structured Extraction*. URL: [https://doi.org/10.48550/arxiv.2602.12247](https://www.google.com/search?q=https://doi.org/10.48550/arxiv.2602.12247)

* **Modelos Específicos para Compras Públicas (Português):**
  * Lima, W., Silva, V., Silva, J., Rabelo, R. A. L., & Paiva, A. (2026). *HelBERT: A BERT-Based Pretraining Model for Public Procurement Tasks in Portuguese*. URL: [https://doi.org/10.5753/jbcs.2026.5511](https://www.google.com/search?q=https://doi.org/10.5753/jbcs.2026.5511)

* **RAG, Chunking e Busca Vetorial em Contratos Longos:**
  * Ristov, B., Eftimov, S., Trajanoska, M., & Trajanov, D. (2025). *Ontology-Based Structuring and Analysis of North Macedonian Public Procurement Contracts*. URL: [https://doi.org/10.48550/arxiv.2505.09798](https://www.google.com/search?q=https://doi.org/10.48550/arxiv.2505.09798)
  * Shin, J., et al. (2026). *MultiDocFusion: Hierarchical and Multimodal Chunking Pipeline for Enhanced RAG on Long Industrial Documents*. URL: [https://doi.org/10.18653/v1/2025.emnlp-main.1062](https://www.google.com/search?q=https://doi.org/10.18653/v1/2025.emnlp-main.1062)
  * De Aquino, I. V., et al. (2024). *Extracting Information from Brazilian Legal Documents with Retrieval Augmented Generation*. URL: [https://doi.org/10.5753/sbbd_estendido.2024.244241](https://www.google.com/search?q=https://doi.org/10.5753/sbbd_estendido.2024.244241)

* **Classificação Zero-Shot para Taxonomia de Compras (Ontologias):**
  * Moiraghi, F., et al. (2024). *Zero-Shot Hierarchical Classification on the Common Procurement Vocabulary Taxonomy*. URL: [https://doi.org/10.1109/compsac61105.2024.00045](https://www.google.com/search?q=https://doi.org/10.1109/compsac61105.2024.00045)

* **Agentes em Administração Pública e Rewriting:**
  * Islam, M. M., et al. (2026). *IDP Accelerator: Agentic Document Intelligence from Extraction to Compliance Validation*. URL: [https://doi.org/10.48550/arxiv.2602.23481](https://www.google.com/search?q=https://doi.org/10.48550/arxiv.2602.23481)
  * Shankar, S., Parameswaran, A. G., & Wu, E. (2024). *DocETL: Agentic Query Rewriting and Evaluation for Complex Document Processing*. URL: [https://doi.org/10.14778/3746405.3746426](https://www.google.com/search?q=https://doi.org/10.14778/3746405.3746426)
