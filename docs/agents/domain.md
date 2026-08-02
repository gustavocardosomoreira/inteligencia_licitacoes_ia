# Domain & Architecture Rules for Agents

This document defines the ubiquitous domain language, architectural decisions (ADRs), and rules that agents working on **Inteligência de Licitações IA** must strictly follow.

---

## 📖 Glossário de Domínio (Ubiquitous Language)

### 1. Pesquisa de Mercado (Art. 23 da Lei 14.133/2021)
- **Pesquisa de Mercado**: Processo legalmente normatizado para estipular o valor estimado de uma contratação pública. Exige um rol de amostras de preços de contratações similares.
- **Quórum Legal**: Mínimo recomendado de **3 amostras de preços válidas** para compor a estatística do relatório (média, mediana, P25, P75).
- **Termo de Referência (TR) / Objeto**: O documento de especificação da necessidade pública inserido pelo usuário.

### 2. Candidatos e Ordem de Busca PNCP
- **Ordem Natural de Relevância PNCP**: Os candidatos mantêm estritamente a ordem de busca por relevância retornada pelo PNCP (sem reordenação/pre-filtragem). Resultados do termo primário (`objeto`) aparecem primeiro, seguidos pelos resultados dos sinônimos técnicos, mantendo a deduplicação ativa (`numero_controle_pncp`).
- **Score de Similaridade (Análise Profunda)**: Pontuação de 0.0 a 1.0 calculada na análise profunda dos editais/documentos:
  - **MATCH 100% (score = 1.0)**: Especificação idêntica em objeto e escopo.
  - **Alta Similaridade ($\ge 80\%$)**: Especificação altamente compatível, tratada com a mesma equivalência do MATCH 100%.
  - **Match Parcial / Análogo ($50\% \le \text{score} < 80\%$)**: Objeto análogo que pode ser aceito pelo usuário via HITL para fechar quórum.
  - **Incompatível / Discard ($< 50\%$)**: Objeto com divergências graves de escopo.

### 3. Mecanismos Agênticos e Interface
- **Harness Agêntico (`google.antigravity` SDK)**: O orquestrador nativo que gerencia o loop de raciocínio (`thoughts`), acionamento de ferramentas (`tool_calls`), compactação de contexto (50k tokens) e ID de sessão (`sdk_conversation_id`).
- **RouterLLM**: Camada de infraestrutura que executa chamadas reais aos modelos, dividida em tiers:
  - `maestro`: Modelo Pro (Gemini Pro) para planejamento e orquestração.
  - `worker`: Modelo Flash (Gemini Flash) para tarefas paralelas e micro-skills.
- **Auto-aprovação Silenciosa**: Candidatos com $\text{score} \ge 0.8$ são incluídos automaticamente na amostragem **sem incomodar o usuário no HITL**. A tabela de especificações é salva no card.
- **HITL Agêntico (`solicitar_decisao_usuario`)**: Ferramenta chamada autonomamente pelo Agente Maestro para pausar o fluxo e solicitar direcionamento do usuário quando há dúvidas em itens parciais ($<80\%$) ou quando a amostragem não atinge 3 preços.
- **Client Tool Calls**: Chamadas a ferramentas cliente (`destacar_candidato`, `filtrar_lista`, `rolar_para_card`) emitidas pelo agente via SSE em formato **Fire-and-Forget** (unidirecionais, sem travar o raciocínio da IA).
- **NotebookLM Integration**: Engine primária para análise profunda de PDFs massivos em lote (`NotebookLMDeepAnalysisTool`). Se falhar, é feito fallback gracioso automático para `LocalDeepAnalysisTool` (PyPDF + workers locais Flash).
- **CandidateRankingEngine**: Módulo puro de domínio em `backend/app/domain/ranking.py` encarregado de preservar a ordem natural de relevância do PNCP (termo principal primeiro, seguido dos sinônimos técnicos com deduplicação).

---

## 🛡️ Regras Fundamentais do Agente (Rules of Engagement)

1. **Sempre Usar o Python da Virtualenv Local**:
   `backend\venv\Scripts\python.exe -m <package_name> <args>`
2. **Preservar a Conservação Incremental de Dados**:
   Nenhum candidato analisado deve ser descartado ou apagado do banco SQLite ao alterar ou relaxar os critérios.
3. **Persistência de Conversa**:
   O histórico da thread de chat deve ser persistido cross-session (`workspace_chats` + `sdk_conversation_id` no `Workspace`).
4. **Sem Snippet Tunnel Vision**:
   Sempre inspecione o arquivo completo ou a definição original antes de realizar alterações ou refatorações.
5. **Verificação com Testes**:
   Após alterar código do backend ou frontend, sempre execute a suíte de testes correspondente.

---

## 📁 Estrutura de Documentação do Domínio (Domain Docs)

Como as habilidades de engenharia (engineering skills) devem consumir a documentação de domínio deste repositório ao explorar a base de código.

### Antes de explorar, leia estes arquivos:

- **`CONTEXT.md`** na raiz do repositório, ou
- **`CONTEXT-MAP.md`** na raiz do repositório se ele existir — ele aponta para um `CONTEXT.md` por contexto. Leia cada um relevante para o tópico.
- **`docs/adr/`** — leia as ADRs que tocam a área em que você está prestes a trabalhar. Em repositórios de contexto múltiplo, verifique também `src/<context>/docs/adr/` para decisões escopadas por contexto.

Se algum desses arquivos não existir, **prossiga silenciosamente**. Não aponte a ausência deles nem sugira criá-los antecipadamente. A skill `/domain-modeling` (acessada via `/grill-with-docs` e `/improve-codebase-architecture`) os cria de forma preguiçosa (lazy) quando termos ou decisões são realmente resolvidos.

### Estrutura de arquivos recomendada:

Repositório de contexto único (a maioria dos repositórios):

```
/
├── CONTEXT.md
├── docs/adr/
│   ├── 0001-event-sourced-orders.md
│   └── 0002-postgres-for-write-model.md
└── src/
```

Repositório de múltiplos contextos (presença de `CONTEXT-MAP.md` na raiz):

```
/
├── CONTEXT-MAP.md
├── docs/adr/                          ← decisões de todo o sistema
└── src/
    ├── ordering/
    │   ├── CONTEXT.md
    │   └── docs/adr/                  ← decisões específicas do contexto
    └── billing/
        ├── CONTEXT.md
        └── docs/adr/
```

### Use o vocabulário do glossário:

Quando sua entrega nomear um conceito de domínio (no título de uma issue, em uma proposta de refatoração, em uma hipótese, no nome de um teste), use o termo conforme definido em `CONTEXT.md` (ou `docs/agents/domain.md` enquanto `CONTEXT.md` não existir). Não utilize sinônimos que o glossário explicitamente evita.

Se o conceito que você precisa ainda não estiver no glossário, isso é um sinal — ou você está inventando uma linguagem que o projeto não usa (reconsidere) ou há uma lacuna real (anote para `/domain-modeling`).

### Sinalize conflitos com ADRs:

Se sua entrega contradizer uma ADR existente, exponha isso explicitamente em vez de sobrescrever silenciosamente:

> _Contradiz ADR-0007 (pedidos com event sourcing) — mas vale a pena reabrir porque..._
