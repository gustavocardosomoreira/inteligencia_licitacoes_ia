# Domain & Architecture Rules for Agents

This document defines the ubiquitous domain language, architectural decisions (ADRs), and rules that agents working on **Inteligência de Licitações IA** must strictly follow.

---

## 📖 Glossário de Domínio (Ubiquitous Language)

### 1. Pesquisa de Mercado (Art. 23 da Lei 14.133/2021)
- **Pesquisa de Mercado**: Processo legalmente normatizado para estipular o valor estimado de uma contratação pública. Exige um rol de amostras de preços de contratações similares.
- **Meta de Coleta**: Objetivo ideal de **5 observações de preço diretamente válidas e de fontes distintas**, preservando espaço para exclusões justificadas.
- **Amostra Mínima Utilizável**: **3 observações diretamente válidas**. Com 3 ou 4, o relatório explicita a limitação; não se trata de afirmar um quórum legal universal.
- **Referencial da Pesquisa**: Entendimento confirmado e revisionado da necessidade, sintetizado de texto livre, TR, conjunto de documentos de planejamento e esclarecimentos do usuário.

### 2. Candidatos e Ordem de Busca PNCP
- **Ordem Natural de Relevância PNCP**: Ordem-base retornada pelo PNCP após deduplicação. A agenda de trabalho pode priorizar intenção explícita, prioridade do usuário e triagem sem reescrever a origem/rank natural do candidato.
- **Score de Similaridade (Análise Profunda)**: Pontuação de 0.0 a 1.0 calculada na análise profunda dos editais/documentos:
  - **MATCH 100% (score = 1.0)**: Especificação idêntica em objeto e escopo.
  - **Alta Similaridade ($\ge 80\%$)**: Especificação altamente compatível, tratada com a mesma equivalência do MATCH 100%.
  - **Match Parcial / Análogo ($50\% \le \text{score} < 80\%$)**: Objeto análogo que pode ser aceito pelo usuário via HITL para fechar quórum.
  - **Incompatível / Discard ($< 50\%$)**: Objeto com divergências graves de escopo.

### 3. Mecanismos Agênticos e Interface
- **Harness Agêntico (`google.antigravity` SDK)**: O orquestrador nativo que gerencia conversa, ferramentas, compactação, interações suportadas e trajetórias filhas. A aplicação projeta apenas atividade segura e nunca persiste raciocínio oculto.
- **RouterLLM**: Camada de infraestrutura que executa chamadas reais aos modelos, dividida em tiers:
  - `maestro`: Modelo primário configurado para planejamento, síntese e orquestração; pode ser um modelo Flash capaz.
  - `worker`: Modelo leve compatível com a tarefa para investigação, extração, implementação e testes, com escalonamento somente quando necessário.
- **Validade Direta**: Uma observação com evidência verificável e comparabilidade $\ge 80\%$ pode integrar automaticamente o conjunto elegível. Um candidato, isoladamente, não equivale a uma observação de preço válida.
- **Pedido de Decisão da Pesquisa (`solicitar_decisao_usuario`)**: HITL bloqueante usado somente quando uma escolha material é necessária para continuar responsavelmente, como ampliar candidatos, trocar termos de busca, parar abaixo da amostra, mudar abordagem ou confirmar alteração material do Referencial. O usuário sempre pode pedir busca adicional.
- **Proposta de Aprendizado**: Sugestão não bloqueante de promover um achado sustentado para Memória Experiencial. Pode aparecer numa projeção persistente do Workspace ou numa sugestão conversacional dispensável; não suspende a pesquisa.
- **Client Tool Calls**: Chamadas a ferramentas cliente (`destacar_candidato`, `filtrar_lista`, `rolar_para_card`) emitidas pelo agente via SSE em formato **Fire-and-Forget** (unidirecionais, sem travar o raciocínio da IA).
- **CandidateRankingEngine**: Módulo puro de domínio em `backend/app/domain/ranking.py` encarregado de preservar a ordem natural de relevância do PNCP (termo principal primeiro, seguido dos sinônimos técnicos com deduplicação).

### 4. Document Retrieval Library (`ler_documento`)
- **`ler_documento`**: Biblioteca de recuperação de documentos com arquitetura de estratégia dispatch (ADR-008). Fase 1 (Get) compartilhada: resolve → enrich → download → extract → verify → persist → `DocumentBundle`. Fase 2 (Query) despacha para `full_context`, `rag`, ou `notebooklm`.
- **`DocumentBundle`**: Dataclass que atua como a costura (seam) entre Fase 1 e Fase 2. Contém todos os metadados, caminhos e o texto bruto (`texto`).
- **Composite File ID**: Formato `"{source_type}__{id}"` (ex: `"ata__101"`, `"contratacao__1"`). A biblioteca faz o parse para rotear downloads ao endpoint PNCP correto.
- **Estratégias de Recuperação**: `full_context` (docs pequenos ≤20 pág), `rag` (docs grandes, modo local), `notebooklm` (docs grandes, modo cloud), `auto` (padrão, resolve automaticamente).

### 5. Profundidade de Análise
- **Profundidade**: Nível de profundidade da análise de um candidato. `quick` usa micro-skills com `ler_documento`. `deep` usa subagentes que iteram entre micro-skills em múltiplos arquivos.
- **Micro-skills**: Prompts internos de LLM que realizam uma tarefa específica (extração, comparação, Q&A). Chamam `ler_documento` internamente. NÃO chamam `IngestionService` ou `PNCPClient` diretamente.
- **Subagentes**: Agentes LLM autônomos que iteram entre micro-skills. Recebem `candidate_id`, `pergunta`, e `contexto` — NÃO recebem `pdf_text` bruto.

### 6. Critérios e Similaridade
- **`criterios_atuais`**: Projeção de compatibilidade dos critérios normalizados da revisão ativa do Referencial da Pesquisa; não é um estado mutável independente.
- **`similaridadeScore`**: Pontuação de 0 a 100 calculada por `comparar_candidato`. ≥80% = auto-aprovação. 50-79% = HITL. <50% = incompatível.
- **Dirigido**: Flag que indica se uma especificação do TR parece direcionada a um fornecedor específico. Detectado por LLM durante a análise.

### 7. Memória e Aprendizado
- **Research Ledger**: Evidências, achados, decisões, citações, freshness e progresso duráveis pertencentes à capacidade de pesquisa que os produziu.
- **Research Finding**: Conclusão ligada às suas evidências, a um candidato ou conjunto de candidatos, à capacidade ativa e à revisão do Referencial.
- **Learning Proposal**: Estado intermediário, não bloqueante, entre um achado sustentado e sua possível reutilização.
- **Experiential Memory**: Conhecimento textual reutilizável confirmado pelo usuário, escopado ao Workspace e, quando necessário, à capacidade que o produziu. Não é `maestro_instructions`, histórico de conversa ou Referencial.
- **Learning Curation Policy**: Diretriz futura configurável, alimentada por instruções explícitas e feedback de aceitar/editar/rejeitar, sobre quais achados Maestro deve propor. Prompts não estabelecem evidência nem promovem memória sozinhos.
- **`hitRate`**: Proporção de candidatos com preços utilizáveis vs total avaliado. Falhas técnicas (timeouts PNCP, PDFs ilegíveis) são excluídas do denominador.
- **Conhecimento de Domínio Estático**: Classificações, técnicas e orientações procedurais mantidas pelo produto. É distinto de Memória Experiencial e não deve reintroduzir os prompts ou scores da pré-triagem aposentada.

---

## 📐 ADRs (Architectural Decision Records)

| ADR | Title | Status |
|-----|-------|--------|
| ADR-001 | Agent-Platform Boundary | ACCEPTED |
| ADR-002 | PNCP Wire-Format Enums Layer | ACCEPTED |
| ADR-003 | Background Scheduler for PNCP Metadata | ACCEPTED |
| ADR-004 | buscar_pncp Search + Dedup + Ingest | ACCEPTED |
| ADR-005 | Deep Module Extraction & Evidence Verification | ACCEPTED |
| ADR-006 | Subagent Architecture for Deep Analysis | ACCEPTED |
| ADR-007 | HITL Aggregation Strategy & Pattern Reporting | ACCEPTED |
| ADR-008 | ler_documento Strategy Dispatch | ACCEPTED |
| ADR-009 | AGY Orchestration; RouterLLM Inference | ACCEPTED |
| ADR-010 | Revisioned Workspace Research Referential | ACCEPTED |
| ADR-011 | Workspace Directory + Focus Packet Context | ACCEPTED |
| ADR-012 | Auditable Price Evidence & Directional Objectives | ACCEPTED |
| ADR-013 | CATMAT/CATSER as Positive-Only Discovery Lane | ACCEPTED |
| ADR-014 | Modular Backend and Incremental Capability Extraction | ACCEPTED |
| ADR-015 | Research Knowledge Capture and Experiential Memory Promotion | ACCEPTED |

See `docs/adr/` for full decision records.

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
