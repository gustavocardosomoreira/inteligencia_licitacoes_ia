# features.md

## 🚀 Planejamento de Funcionalidades Futuras

### 🔬 Otimização de Custo & Benchmark de Triagem
- [x] **Engenheirar testes de chamadas em grupo de filtragem**: Testar o envio de contratações em lotes (ex: enviar 3, 5, 10 itens por chamada) vs. o envio individual de 1 item aproveitando *Prompt Caching*, para determinar matematicamente a taxa ideal de acurácia, latência e custo por busca.
[x] Reasoning effort personalizado por chamada LLM
---

### 🛡️ Engenharia Reversa da API do PNCP
- [ ] **Suíte de Testes de Comportamento Oculto**:
  - [ ] Validar suporte nativo a operadores booleanos (`AND`, `OR`, `-termo`).
  - [ ] Mapear lematização/stemming (ex: "pavimentação" vs "pavimento").
  - [ ] Testar peso de relevância de campos (Título/Descrição vs. Arquivos Anexos).

---

### 🤖 Arquitetura de Agentes & Análise Profunda
- [x] **Orquestrador Antigravity SDK + Subagentes**:
  - [x] Configurar RouterLLM Tier System (`maestro` vs `worker` vs `any`) para isolar o orquestrador (modelos Pro) de micro-skills descartáveis (modelos Flash).
  - [x] Implementar subagentes/workers descartáveis utilizando modelos Gemini baratos (*Gemini Flash*) para execução paralela de micro-skills.
  - [x] Desenvolver *Skill System* em Markdown (`.md`) no diretório `backend/app/skills/` para regras de licitação e análises técnicas.
- [x] **Análise Profunda dos Arquivos da Contratação (Sistema Agêntico)**:
  - [x] **Pipeline de Extração de Texto**: Integrar `pdfplumber` + GCP Vision API (fallback `pytesseract`) para extrair texto dos PDFs filtrados pelo `FiltragemArquivosService`.
  - [x] **Análise em 2 Fases**:
    - [x] Fase 1 (Varredura Rápida): Classificar potencial de aprofundamento (`ALTO`, `MÉDIO`, `BAIXO`) de todos os aprovados usando metadados e nomes de anexos.
    - [x] Fase 2 (Análise Profunda Seletiva): Amostra inteligente com diversidade (UF, valor, órgão), expansável sob demanda pelo usuário via checkpoints intermediários HITL.
  - [x] **Micro-Skills Modulares (Antigravity SDK compatível)**:
    - [x] `extrair_texto_pdf` — Extração programática de texto de PDFs.
    - [x] `extrair_precos` — Valores, quantitativos, regime de execução, vigência.
    - [x] `analisar_escopo` — Delimitação do perímetro, inclusões/exclusões.
    - [x] `comparar_specs` — Comparação técnica com objeto referência.
    - [x] `avaliar_compatibilidade` — Grau ALTA/MÉDIA/BAIXA com justificativa.
    - [ ] `gerar_relatorio` — Síntese consolidada em PDF/JSON *(Próxima Fase 3)*.
  - [x] **Skills de Modo**: `pesquisa_mercado` (precificação Art. 23) implementado; `benchmarking` *(Próxima Fase 4)*.
  - [x] **Componente HITL & Checkpoints**: Endpoint SSE + `AnalysisProgressPanel` com opções `Expandir`, `Redirecionar Foco` e `Parar Aqui`.
  - [x] **UX de Verificação**: `DeepAnalysisView` (accordion inline nos cards) + `PdfCitation` com tooltip no hover e clique direto na página do PDF.
  - [x] **Acionamento Híbrido**: Botão em lote no workspace + botão individual em cada card.
- [ ] **Fase 3 — Relatório de Síntese Consolidado**:
  - [ ] Endpoint de geração do relatório consolidado (PDF + JSON) de Pesquisa de Mercado (Art. 23).
  - [ ] Cálculo estatístico automático (média, mediana, P25, P75, desvio padrão).
- [ ] **Integração de Banco de Arquivos Filtrados**:
  - [ ] Conectar os arquivos das contratações aprovadas (*PASS*) a um repositório centralizado (*Open Notebook* ou API do *NotebookLM*) para consultas com citação direta de páginas.


---

### ⚡ Resiliência & Tratamento de Rate Limits (Gemini API 429)
- [x] **Exponential Backoff e Retentativas Progressivas no Gemini**:
  - Implementar uma estratégia de retentativas robusta com backoff exponencial no roteador de LLMs ou nas chamadas de completion.
  - Lidar de forma resiliente com limites de taxa dinâmicos (RPM/RPD) do Gemini que retornam erro `429 Resource Exhausted`, em vez de depender apenas do tratamento de erro genérico.
- [x] **Integração com Padrão Circuit Breaker no Roteador**:
  - Evitar chamadas consecutivas a provedores offline ou instáveis, pulando-os temporariamente na fila de prioridades do `RouterLLM` se falhas persistentes forem detectadas no log de chamadas recente.
  - Implementar verificação automática de recuperação (estado *half-open*) após um período de cooldown para restabelecer a prioridade original.
  - Implementar status (toggable) pelo usuário, de status de LLM.
  - Implementar um status com contador de tokens, ou contador de tokens restantes (ou de uso) ou link para fácil acesso ao provedor para verificar essa info.
  - Implementar estimador de preço do modelo (com base nos preços publicados no site https://artificialanalysis.ai ou outra fonte oficial
  
  Frontend Feature
  [ ] So far the way I can change the order on routerLLM is clicking buttons up and down, thats bad, I want it to be drag-and-dropable.
  [ ] Convert the app to the CLEAN design https://github.com/bergside/awesome-design-skills (install the skill, then convert), it should look cleaner, closer to https://pncp.gov.br/app/editais?q=&status=recebendo_proposta&pagina=1.
  [ ] The interface currently wastes vertical space, I want to better implement it
  
  Backend Feature
  [ ] O agente ORCHESTRATOR DEVERIA USAR uM MODELO FORTE DO GOOGLE.
  Frontend bugs
  [x] Atualmente, o resultado de filtros tipo match/partial/discarded when updates the classification resets the viewport back to top, it should preserve the position of the viewport.
  [x] BUG, quando clico em configuracoes a tela fica branca vazia.
  [x] Os contadores de tokens consumidos, custo estimado, última latencia, e status de recuperação não estão atualizando conforme as chamadas. Fiz um teste chamando o provedor #1 e não mudou
  [x] O status de provedores está começando no numero 2, deveria comecar no 1.
  [ ] QUando pergunto para o agente quantas contratacoes deram match, ele responde 10, mas na verdade sao 29. Isso no workspace mais recente "Aquisição de materiais de consumo e itens diversos necessários para o funcionamento e atendimento do CAIMO." que foi feita pre filtragem em varias runs, fechando e abrindo o arquivo tbm, nao tudo de uma vez.
  Backend bugs
  [ ] OS prompts usados pelo classificador estão faltando os exemplos que eu criei, encontrado em data/knowledgebase/manual_classificacao_objetos.md.
  Bug
   
  
  


