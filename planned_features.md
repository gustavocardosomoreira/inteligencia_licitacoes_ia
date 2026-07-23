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
- [ ] **Orquestrador Antigravity SDK + Subagentes**:
  - [ ] Configurar Maestro em modelo topo de linha via assinatura fixa (*Gemini Pro*) para gestão do fluxo e *Grill-Me*.
  - [ ] Implementar subagentes paralelos descartáveis (*Workers*) utilizando modelos Open-Source ultrabaratos  (*Qwen 2.5 32B/72B* via Together AI/Groq/Ollama) se já estiverem implementados no routerllm OU (preferencialmente) o modelo Gemini barato.
  - [ ] Desenvolver *Skill System* em Markdown (`.md`) para regra de licitação aos subagentes sem alterar código do harness.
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
  
  Frontend bugs
  [x] Atualmente, o resultado de filtros tipo match/partial/discarded when updates the classification resets the viewport back to top, it should preserve the position of the viewport.
  
  Backend bugs
  [ ] OS prompts usados pelo classificador estão faltando os exemplos que eu criei, encontrado em data/knowledgebase/manual_classificacao_objetos.md.
  
  


