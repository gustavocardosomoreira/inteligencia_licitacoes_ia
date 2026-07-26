# features.md

## 🚀 Planejamento de Funcionalidades Futuras

### 🔬 Otimização de Custo & Benchmark de Triagem
- [x] **Engenheirar testes de chamadas em grupo de filtragem**
- [x] Reasoning effort personalizado por chamada LLM

---

### 🛡️ Engenharia Reversa da API do PNCP
- [ ] **Suíte de Testes de Comportamento Oculto**:
  - [ ] Validar suporte nativo a operadores booleanos (`AND`, `OR`, `-termo`).
  - [ ] Mapear lematização/stemming (ex: "pavimentação" vs "pavimento").
  - [x] Testar peso de relevância de campos (Título/Descrição vs. Arquivos Anexos).
  - [x] Análise de eficácia: Elasticsearch vs. Pré-filtragem (LLM) vs. HelBERT.

---

### 🤖 Arquitetura de Agentes & Análise Profunda
- [x] **Orquestrador Antigravity SDK + Subagentes**: (RouterLLM Tier System, Flash workers, Skill System)
- [x] **Análise Profunda dos Arquivos da Contratação**:
  - [x] Pipeline de Extração de Texto.
  - [x] Análise em 2 Fases (Varredura SLM rápida + Análise Profunda HITL).
  - [x] Micro-Skills Modulares (extrair_texto_pdf, extrair_precos, analisar_escopo, comparar_specs, avaliar_compatibilidade).
  - [x] Componente HITL, Streaming SSE & Checkpoints.
  - [x] UX de Verificação Agêntica (DeepAnalysisView, PdfCitation, Badge Desatualizada).
- [x] **Evolução da Ingestão e Buscas (Fase Inicial)**:
  - [x] Garantir o disparo simultâneo e consistente de **3 queries distintas** (baseadas na compreensão do objeto e sinônimos) no PNCP e Atas RP, integrando os resultados num pool único de candidatos.
  - [x] Enriquecimento de Metadados PNCP & Triagem Adaptativa (Top-K seleção inteligente de itens, Suporte a Resultados/Vencedores de itens, Diretriz de Ruído de Itens em Prompts e extração de prazos `dataEncerramentoProposta`).
- [x] **Integração NotebookLM & Roteamento**:
  - [x] Consolidar o acionamento híbrido: particionamento de queries (Chunked Map-Reduce) para API do NotebookLM vs. Workers Locais (Flash).
  - [x] Integração de Banco de Arquivos Filtrados (conectar os aprovados à API do NotebookLM).
  - [x] Descompactação automática e recursiva de pacotes (.zip, .7z, .rar) para extração de todos os documentos internos antes do envio ao NotebookLM / RAG Local.
  - [x] O agente ORCHESTRATOR/Maestro DEVE utilizar um modelo forte do Google (Gemini Pro).
  - [x] Inserir os exemplos do `manual_classificacao_objetos.md` nos prompts do classificador.
- [x] **Orçamentação e Fechamento (Fase 3 — Relatório de Síntese Consolidado)**:
  - [x] `gerar_relatorio` — Micro-skill para síntese consolidada.
  - [x] Endpoint de geração do relatório consolidado (Excel `.xlsx` 3 abas, PDF e JSON) de Pesquisa de Mercado (Art. 23).
  - [x] Cálculo estatístico automático (média, mediana, P25, P75, desvio padrão) com base no rol de candidatos consolidados (preservando decisões de aceitação de 50%+ de similaridade pelo usuário).
  - [x] Consolidação do relatório com embasamento técnico auditável e citações literais aos documentos pesquisados.

---

### ⚡ Resiliência & Tratamento de Rate Limits
- [x] **Exponential Backoff e Circuit Breaker no Roteador**
- [x] Rastreamento de tokens e status de LLM

---

### 🎨 Frontend & UI/UX Improvements
- [x] Transformar a ordenação do RouterLLM (atualmente botões up/down) em uma interface **Drag-and-Drop**.
- [x] Atualizar o aplicativo para o **CLEAN design** (via `awesome-design-skills`), priorizando um visual mais premium e menos denso, corrigindo o desperdício de espaço vertical.
- [x] Corrigir bug de Contexto/Agente: O agente se perde na contagem total de matches do workspace (ex: responde 10 quando na verdade são 29) devido a múltiplas sessões de varredura.
