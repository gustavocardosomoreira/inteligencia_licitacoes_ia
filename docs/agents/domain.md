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

## 🛠️ Regras de Consumo de Documentação (Skill Consumption Rules)

Como as skills de engenharia devem consumir a documentação de domínio deste repositório ao explorar a base de código:

### Antes de explorar, leia:
- **`CONTEXT.md`** na raiz do repositório (se criado futuramente).
- **`docs/agents/domain.md`** (este documento) — leia as regras fundamentais e o glossário acima.
- **`docs/adr/`** — leia as ADRs que tocam a área em que você vai trabalhar. Se as decisões não estiverem em arquivos separados, consulte as regras fundamentais documentadas neste repositório.

Se algum desses arquivos não existir, **prossiga silenciosamente**. Não aponte a ausência deles nem sugira criá-los antecipadamente. A skill `/domain-modeling` os criará sob demanda.

### Estrutura de arquivos (Single-context)
Este repositório utiliza a estrutura de contexto único (single-context):
```
/
├── docs/agents/domain.md              ← Regras e glossário
├── docs/adr/                          ← Decisões de arquitetura (ADRs)
└── backend/ / frontend/ / ...
```

### Use o vocabulário do glossário
Quando sua saída nomear um conceito de domínio (título de issue, proposta de refatoração, hipótese, nome de teste), use estritamente os termos definidos no **Glossário de Domínio** acima (ex: `Pesquisa de Mercado`, `Quórum Legal`, `RouterLLM`, etc.). Evite sinônimos não mapeados.

### Apontar conflitos com ADRs
Se sua proposta ou alteração contradisser alguma decisão de arquitetura documentada nas ADRs, aponte explicitamente em vez de sobrescrever silenciosamente:
> _Contradiz a ADR-XXXX (descrição) — mas vale reabrir a discussão porque..._
