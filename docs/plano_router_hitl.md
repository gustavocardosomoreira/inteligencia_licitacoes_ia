# Plano: Roteador LLM + Human-in-the-Loop

> Consolidação das decisões de design da sessão /grill-me
> 
> **Status:** 100% Implementado e Validado com Testes de Integração e E2E.

---

## 1. Roteador LLM

### Decisões de Design

| Aspecto | Decisão |
|---|---|
| Implementação | Módulo interno Python (LiteLLM SDK), sem proxy separado |
| GUI — acesso rápido | Toggle "Modo: Local / Cloud" na tela principal |
| GUI — configuração completa | Tela separada "Configurações de LLM" |
| Lógica de seleção | Ordem de prioridade (drag-and-drop) + pula provedores se prompt excede limite de tokens |
| Feedback visual | Painel de status em tempo real + histórico de uso por provedor |

### Campos por Provedor (na tela de configurações)

| Campo | Tipo | Obrigatório? |
|---|---|---|
| Nome/rótulo custom | Texto | ✅ |
| Modelo exato (ex: `gemini/gemini-1.5-flash`) | Select / Texto | ✅ |
| Chave de API | Senha (mascarado) | Opcional |
| URL base custom | Texto | Opcional (Ollama) |
| Limite de tokens de entrada (input) | Número | Opcional |
| Limite de tokens de saída (output) | Número | Opcional |
| Limite de custo mensal estimado (USD) | Número | Opcional |
| Timeout por chamada (segundos) | Número | Opcional |
| Retries antes de avançar | Número (0-3) | Opcional |
| Habilitado/Desabilitado | Toggle | ✅ |

### Exemplo de Configuração Padrão Sugerida

```
Prioridade 1: Gemini Flash (Google AI Studio) — gratuito, 1M tokens/min
Prioridade 2: Qwen via OpenRouter — gratuito, fallback
Prioridade 3: Ollama local (llama3) — último recurso, sem internet
```

### Arquitetura Técnica do Roteador

```
GUI → FastAPI PUT /config/llm → salva em SQLite (tabela llm_providers)
                                        ↓
Qualquer chamada LLM → RouterLLM._generate()
    1. Carrega lista ordenada de provedores habilitados do SQLite
    2. Estima tokens do prompt (via tiktoken ou heurística)
    3. Pula provedores com limite de tokens excedido
    4. Tenta o primeiro, captura exceções LiteLLM específicas
    5. Se falhar → log + tenta próximo → status SSE emitido
    6. Se todos falharem → raise RouterAllProvidersFailedError
```

---

## 2. Human-in-the-Loop (HITL)

### Decisões de Design

| Aspecto | Decisão |
|---|---|
| Etapa 1 (Critérios) | **Síncrona** — tela bloqueia e espera aprovação (~3s de LLM) |
| Etapa 2 (Triagem) | **Assíncrona** — backend processa, notificação browser quando pronto |
| Notificação | Browser Notification API (funciona em produção web) |
| Interação critérios | Edição direta nos campos + campo de feedback textual para regenerar |
| Interação triagem | Lista com score/justificativa IA + excluir individualmente + feedback para retriar |
| Persistência | SQLite via `SqliteSaver` do LangGraph |
| Histórico | Sessões listadas na GUI (data, descrição da busca, status) |

### Fluxo Completo com GUI

```
TELA PRINCIPAL
┌─────────────────────────────────────────────────────────┐
│ [Sidebar: Status do Fluxo]  │  [Área Principal]         │
│                             │                            │
│ ● Etapa 1: Critérios ✓     │  [conteúdo muda conforme  │
│ ⏳ Etapa 2: Triagem...     │   a etapa ativa]           │
│ ○ Etapa 3: Resultados      │                            │
│                             │                            │
│ [Toggle: ☁️ Cloud / 💻 Local]│  [Status LLM em tempo real]│
└─────────────────────────────────────────────────────────┘

ETAPA 1 — CRITÉRIOS (síncrono, bloqueia UI)
  → LLM gera critérios → PAUSA LangGraph → UI mostra:
    ┌─ Objeto: [campo editável] ──────────────────────────┐
    │ Sinônimos: [tags editáveis]                          │
    │ Tipo: [SIMPLES / COMPLEXO / OBRAS]                   │
    │ Critério Completo: [textarea]                        │
    │ Critério Parcial: [textarea]                         │
    │                                                      │
    │ 💬 Feedback para regenerar: [textarea opcional]      │
    │                                                      │
    │ [🔄 Regenerar com feedback]  [✅ Aprovar e Buscar]  │
    └──────────────────────────────────────────────────────┘

ETAPA 2 — TRIAGEM (assíncrono, notificação quando pronto)
  → Backend busca PNCP + LLM tria → notificação browser → UI mostra:
    ┌─ Contratos Encontrados (N) ──────────────────────────┐
    │ ✅ #1 — Prefeitura XYZ — R$150k  Score: 92%          │
    │    Justificativa IA: "Atende critério completo..."   │
    │    [❌ Excluir]                                       │
    │                                                      │
    │ ⚠️ #2 — Ministério ABC — R$80k   Score: 61%          │
    │    Justificativa IA: "Atende parcialmente..."        │
    │    [❌ Excluir]                                       │
    │                                                      │
    │ 💬 Feedback para refinar e retriar: [textarea]       │
    │                                                      │
    │ [🔄 Retriar com feedback]  [✅ Confirmar Seleção]   │
    └──────────────────────────────────────────────────────┘
```

### Arquitetura Técnica do HITL

```
Frontend (React)                    Backend (FastAPI + LangGraph)
─────────────────                   ──────────────────────────────
POST /workflow/start          →      Cria thread_id, inicia grafo
GET  /workflow/{id}/stream    →      SSE stream de eventos do grafo
                             ←      event: criteria_ready {criterios}
                             ←      event: status {msg: "Buscando PNCP..."}
                             ←      event: triage_ready {contratos}
POST /workflow/{id}/approve   →      Injeta aprovação no LangGraph state
POST /workflow/{id}/feedback  →      Injeta feedback + seta approved=False
GET  /workflow/history        →      Lista sessões do SQLite
GET  /workflow/{id}/result    →      Resultado final consolidado
```

### Grafo LangGraph (refinado)

```python
# State atualizado
class WorkflowState(TypedDict):
    thread_id: str
    descricao_necessidade: str
    data_inicial: str
    criterios: CriteriosBusca        # Gerado + editável pelo humano
    criterios_aprovados: bool
    feedback_criterios: str           # Feedback textual do usuário
    candidatos: List[ContratacaoPNCP]
    resultados_triagem: List[Dict]
    excluidos_ids: List[str]          # IDs removidos manualmente
    resultados_aprovados: bool
    feedback_triagem: str
    mensagem_erro: Optional[str]

# Checkpointer — persistência real
checkpointer = SqliteSaver.from_conn_string("data/db/sqlite.db")
workflow_app = workflow.compile(
    checkpointer=checkpointer,
    interrupt_after=["node_gerar_criterios", "node_buscar_e_triar"]
)
```

---

## 3. O Que Aproveitar do Teamwork-Preview

### ✅ Aproveitar (com ajustes)

| Artefato | Ajuste necessário |
|---|---|
| `router.py` — estrutura base do `RouterLLM` | Adicionar: estimativa de tokens, carregar config do SQLite dinamicamente |
| `factory.py` — `obter_llm()` | Nenhum |
| `config.py` — campos `LLM_ROUTER_*` | Manter como fallback; config principal virá do SQLite |
| `hitl.py` — estrutura dos nós e grafo | Migrar `MemorySaver` → `SqliteSaver`, atualizar state com novos campos |
| `tests/mocks.py` — `RouterLLM` mock | Nenhum |
| `tests/test_router_e2e.py` | Adicionar casos de estimativa de tokens |
| `tests/test_hitl_workflow.py` | Atualizar para novo state e `SqliteSaver` |
| `requirements.txt` — `litellm`, `pydantic-settings` | Adicionar: `langgraph-checkpoint-sqlite` |
| `pytest.ini` | Nenhum |

### ❌ Descartar / Reescrever

| Artefato | Motivo |
|---|---|
| `test_hitl_workflow_e2e.py` | Usa `MockCompiledGraph`, não o grafo real. Reescrever com grafo real + mocks de serviços |
| `test_scenarios_e2e.py` | Mesma razão. Reescrever |
| `test_cross_feature_e2e.py` | Mesma razão |
| Arquivos `.agents/` | Andaimes do teamwork-preview, descartáveis |

---

## 4. Pendências e Decisões Abertas

> [!IMPORTANT]
> **Configuração de LLM via GUI → SQLite**: Precisamos criar uma tabela `llm_providers` no SQLite e endpoints FastAPI para CRUD. O `RouterLLM` deve carregar provedores do banco em runtime, não só do `.env`.

> [!NOTE]
> **Browser Notification API**: O React precisará solicitar permissão de notificação ao usuário (uma vez). Ao voltar à aba/app, o SSE `/workflow/{id}/stream` permite continuar monitorando o estado.

> [!NOTE]
> **`langgraph-checkpoint-sqlite`**: Pacote separado para o `SqliteSaver`. Adicionar ao `requirements.txt`.

---

## 5. Próximos Passos (Ordem Sugerida)

1. **Backend — Roteador v2**: tabela `llm_providers` + endpoints CRUD + `RouterLLM` carrega do SQLite
2. **Backend — HITL v2**: migrar para `SqliteSaver` + state refinado + endpoints SSE + aprovação/feedback
3. **Frontend — Tela de Configurações LLM**: drag-and-drop de provedores + toggle cloud/local na main
4. **Frontend — Fluxo HITL**: sidebar de status + tela de critérios + tela de contratos + notificação browser
5. **Testes**: atualizar suite para o estado final
