# 🏗️ Visão Macro: Sistema Agêntico de Análise Profunda e Pesquisa de Preços

> Documento consolidado e evoluído a partir das implementações de frontend SSE/HITL e da adoção da arquitetura **NotebookLM** (`philosophy_3_notebooklm.md`), mantendo retrocompatibilidade com o modo Local (Subagentes). Este documento substitui os fluxos antigos e serve como o guia definitivo do app.

---

## 1. Filosofia de Design e Dinâmica do App

```
"O agente orquestra e aprofunda via NotebookLM (ou Modo Local), o dashboard exibe em tempo real, o humano direciona."
```

O sistema é inteiramente dinâmico. Os *cards* das contratações no painel do aplicativo (Workspace) mantêm o usuário sincronizado e empoderado. A pesquisa de mercado não ignora candidatos; ela os avalia e ranqueia, deixando a decisão final na mão do humano, inclusive para contratações com grau de similaridade reduzido.

### 1.1. Ingestão e Compreensão do Objeto
O fluxo se inicia quando o usuário insere a necessidade, podendo ser:
- O **upload de um PDF de Termo de Referência (TR)**.
- Ou simplesmente **colando a especificação do objeto** em texto.
O **Agente Maestro** (via skill `analisar_tr_orgao.md` nativa) estrutura esses dados em um `criterios_dict` detalhado. O usuário pode validar ou alterar os critérios de busca livremente.

### 1.2. Múltiplas Queries e Abrangência (PNCP e Atas RP)
O aplicativo não se restringe a uma única busca restrita.
- O software automaticamente dispara **3 queries distintas** baseadas na compreensão do objeto para naturalmente ampliar o leque de resultados (sinônimos, termos correlatos, abordagens de contratação).
- O fluxo engloba tanto a pesquisa de editais/contratações diretas quanto a pesquisa robusta em **Atas de Registro de Preços**. 

---

## 2. Arquitetura Macro do Fluxo Agêntico

```mermaid
flowchart TB
    subgraph FASE_INICIAL ["Fase de Triagem (Múltiplas Queries)"]
        U["Usuário insere TR ou Texto"] --> O["Maestro gera CriteriosBusca"]
        O --> B["Busca PNCP e Atas RP<br/>(3 queries simultâneas)"]
        B --> T["Varredura SLM / Metadados<br/>(Classifica Potencial: ALTO/MÉDIO/BAIXO)"]
        T --> L["Cards Atualizados<br/>no Dashboard"]
    end

    subgraph FASE_PROFUNDA ["Fase 2: Análise Profunda (NotebookLM ou Local)"]
        L -->|"Usuário aciona<br/>Análise Profunda (Lote/Indiv)"| M["🎯 MAESTRO<br/>(Agente Orquestrador Pro)"]
        
        M --> N["Abstração de Micro-Skills<br/>(Interface Comum)"]
        
        N -->|Modo NotebookLM| NL["Ingestão Global +<br/>Queries Particionadas"]
        N -->|Modo Local| WK["Workers (Flash) via RouterLLM"]
        
        NL --> SSE
        WK --> SSE
        
        SSE["📡 Streaming SSE<br/>(Atualização UI em Tempo Real)"] --> C["Cards com Compatibilidade %<br/>(Até 50% mantidos disponíveis)"]
        
        C --> CP["🔔 Checkpoint HITL<br/>(Expandir / Redirecionar / Parar)"]
        
        CP -->|"Nova Instrução/Dúvida"| M
    end
```

---

## 3. Dinâmica HITL, Lotes e Conservação de Dados

A pesquisa de mercado obedece aos seguintes princípios arquiteturais:
1. **Nenhum Dado Jogado Fora:** Nenhuma contratação pesquisada e processada é sumariamente ignorada ou apagada. O usuário *sempre* pode solicitar visualizar contratações, mesmo que tenham obtido **50% de similaridade**. Como a computação (tokens do LLM) já foi gasta, os dados ficam armazenados e acessíveis via UI, para uso em caso de falha na obtenção de candidatos 100%.
2. **Chunked Map-Reduce e Lógica de Lotes (Compatível com NotebookLM):** A lógica de lotes particionados (ex: 5, 15, 30 itens) é estritamente mantida para preservar o Streaming SSE. Quando em Modo NotebookLM, o sistema faz upload de todos os arquivos candidatos de uma vez, mas o Maestro envia **queries particionadas** para a API do NotebookLM (ex: "Analise os contratos A, B, C, D e E"). Isso preserva os checkpoints HITL e evita timeouts colossais.
3. **Pausas Síncronas:** Se a IA encontrar inconsistências severas durante um lote, ela para a execução daquele chunk e envia uma mensagem síncrona no chat pedindo direcionamento humano explícito.

---

## 4. O Frontend em Ação (Fase 2 Real-Time HITL)

O aplicativo materializa o workflow agêntico em tempo real através dos seguintes componentes (desenvolvidos):

### 4.1. Backend — Endpoint SSE & Coordenação HITL
- `backend/app/api/analysis_stream.py`:
  - Endpoint `GET /api/workspace/{workspace_id}/deep_analysis/stream` emite eventos reais (`iniciando`, `varredura`, `checkpoint`, `analisando`, `candidato`, `concluido`, `erro`).
  - Coordenação de checkpoints usando `asyncio.Queue` por workspace, com endpoints auxiliares `POST /deep_analysis/iniciar` e `POST /deep_analysis/checkpoint`.

### 4.2. Frontend — Agnóstico à Origem do Dado (UX Agêntica)
A interface de usuário permanece 100% inalterada independentemente de o motor rodar via NotebookLM ou Modo Local, graças à manutenção da estratégia de Lotes (Chunked):
- **`AnalysisProgressPanel.jsx`:** Painel flutuante de progresso (`sticky top`), exibe `[N/Total]`, animação de varredura e barra de progresso. Oferece botões HITL: `✅ Continuar / Expandir`, `🔀 Redirecionar Foco`, `⏹️ Parar Aqui` e campo livre para instrução.
- **`DeepAnalysisView.jsx`:** Accordion expandível nos cards mostrando compatibilidade, perímetro do escopo, especificações chave e tabela de preços resumida.
- **`PdfCitation`:** Tooltip de hover com trecho do PDF gerado pelo modelo + clique direto para a página exata da evidência no PDF.
- **`CandidateCard.jsx` e Badge ⚠️ Desatualizada:** 
  - Renderiza o botão individual `🔬 Análise`. 
  - Exibe a flag de *Desatualizada* e opção de reanalisar caso o Maestro tenha recebido novas instruções (`maestro_instructions`) após a última análise do card específico.
- **`workspaceStore.js`:** Gerenciamento do ciclo de vida do `EventSource` para atualização progressiva da lista de candidatos.

### 4.3. Orquestração de Subagentes e Abstração de Micro-Skills
- **Interface Comum no Maestro (`maestro_agent.py`):**
  - As Micro-Skills (`extrair_precos`, `comparar_specs`, etc.) são abstraídas atrás de uma interface comum gerenciada pelo Maestro.
  - **Modo NotebookLM:** A skill constrói o prompt empacotado para o lote de documentos e envia para a API do NotebookLM (usando o contexto massivo do Notebook pré-carregado).
  - **Modo Local:** A skill repassa a tarefa individualmente aos subagentes/workers (modelos baratos via RouterLLM, como o Flash).
- **Evolução do Prompt por Workspace:** O sistema salva as instruções evoluídas baseadas no feedback do usuário (`Workspace.maestro_instructions`) controlando datas de atualização para coordenar cards desatualizados.
- **Acionamento Lote vs Individual:** Ao clicar no botão em lote, o sistema respeita a Varredura e Checkpoints. Ao clicar na análise individual em um `CandidateCard`, ele executa direto a Análise Profunda para aquele card com a instrução mais recente.

---


---

## 6. Soluções Implementadas & Arquitetura Atualizada (Julho 2026)

- **Correção do Bug "0 contratações analisadas" (RESOLVIDO)**:
  - **Causa Raiz Corrigida**: A filtragem estrita por potencial (`potencial_aprofundamento == "ALTO"`) retornava 0 candidatos quando os itens possuíam classificação preliminar `"MÉDIO"` ou não tinham metadados pré-classificados.
  - **Mecanismo de Fallback**: Implementado fallback automático em `MaestroAgentService.executar_analise_profunda_amostra` e `analysis_stream.py`. Se o filtro estrito não encontrar candidatos `ALTO`, o sistema expande automaticamente a busca para todos os candidatos aptos do workspace.
- **Auto-aprovação Condicional do Quórum (Art. 23)**:
  - O gerador SSE verifica a quantidade de candidatos com `MATCH 100%`. Se houver 3 ou mais contratações de alto match, o sistema aprova automaticamente o prosseguimento da análise profunda sem bloquear o usuário no Checkpoint 1.
  - O Checkpoint HITL (2 a 3 botões simples + 1 campo livre de instrução) é ativado apenas se houver dúvidas em itens parciais (<80%) ou escassez de dados.
- **Chat Agêntico Unificado (`AgentChatWindow.jsx`)**:
  - Toda a interação com o Agente Maestro foi centralizada no componente `AgentChatWindow.jsx`, com histórico mantido na sessão, formatação Markdown, accordion retrátil `<Reasoning>` para passos internos da IA (recolhido por padrão) e cartões de decisão HITL inline.
- **Tabela Visual de Itens e Especificações (`DeepAnalysisView.jsx`)**:
  - Exibição de tabela de itens extraídos (descrição, quantidade, unidade, valor unitário e total), além de citações de evidências em PDF com navegação por página.


