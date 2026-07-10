# Tarefas do Projeto: Inteligência de Licitações IA

- `[/]` **Fase 0: Configuração de Versionamento e Deploy**
  - `[x]` Inicializar repositório Git (`git init`).
  - `[x]` Criar arquivo `.gitignore`.
  - `[x]` (Usuário) Instalar Python e Node.js localmente caso não possua.
  - `[ ]` Preparar arquivos para deploy (`Dockerfile` backend, Railway config).

- `[x]` **Fase 1: Configuração Inicial e Infraestrutura (Scaffolding)**
  - `[x]` Criar estrutura de diretórios do Backend.
  - `[x]` Criar estrutura de diretórios de Dados.
  - `[x]` Criar `requirements.txt` base.
  - `[x]` Criar o ponto de entrada da API (`main.py`) com FastAPI.
  - `[x]` Inicializar o ambiente virtual Python (`venv`).
  - `[x]` Inicializar o projeto Frontend com React/Vite.

- `[x]` **Fase 2: Modelagem de Dados (Domain & Database)**
  - `[x]` Definir os modelos Pydantic (`CriteriosBusca`, `ContratacaoPNCP`, etc).
  - `[x]` Configurar o SQLite com SQLAlchemy (instanciação do db_session).
  - `[x]` Criar modelos de Banco de Dados.

- `[x]` **Fase 3: Integrações Essenciais**
  - `[x]` API do PNCP.
  - `[x]` Backup com Google Drive.

- `[x]` **Fase 4: Motor de Inteligência Artificial (LangChain)**
  - `[x]` Configurar LangChain (instanciação do modelo LLM dinâmico).
  - `[x]` Output Parsers e Prompts.
  - `[x]` Módulo RAG para Manuais.

- `[x]` **Fase 5: Lógica de Negócio e Serviços**
  - `[x]` `ingestion.py`
  - `[x]` `triage.py`
  - `[x]` `files.py` (Filtragem e Downloads).
  - `[x]` Lógica de Cache.

- `[x]` **Fase 6: Interface de Usuário (Frontend)**
  - `[x]` React/Vite: Tela de Pesquisa e ETP (Layout e Design System).
  - `[x]` Conexão Frontend <-> Backend.

- `[x]` **Fase 7: Deploy Final e Testes**
  - `[x]` Push para o GitHub.
  - `[x]` Configuração dos Serviços e Volumes no Railway.

---

## Fase 8: Roteador LLM (LiteLLM) ← NOVO

- `[x]` Adicionar `litellm>=1.40.0` e `pydantic-settings` ao `requirements.txt`.
- `[x]` Implementar `backend/app/llm/router.py` — `RouterLLM(BaseChatModel)` com fallback sequencial.
- `[x]` Atualizar `backend/app/llm/factory.py` — `obter_llm()` retorna `RouterLLM`.
- `[x]` Atualizar `backend/app/core/config.py` — `LLM_ROUTER_MODELS`, `router_models_list`.
- `[x]` Criar `backend/pytest.ini` para configuração correta do test path.
- `[x]` Criar `backend/tests/mocks.py` com `RouterLLM` mock e `MockCompiledGraph`.
- `[x]` Criar `backend/tests/test_router_e2e.py` — 10 casos de teste.
- `[x]` Instalar dependências: `pip install -r requirements.txt` no venv.
- `[x]` Rodar e verificar: `pytest tests/test_router_e2e.py`.

## Fase 9: Workflow Human-in-the-Loop (LangGraph) ← NOVO

- `[x]` Implementar `backend/app/workflows/hitl.py` — Grafo LangGraph com `interrupt_after` e `MemorySaver`.
- `[x]` Criar `backend/tests/test_hitl_workflow.py` — Teste de lifecycle completo.
- `[x]` Criar `backend/tests/test_hitl_workflow_e2e.py` — 10 casos E2E.
- `[x]` Criar `backend/tests/test_cross_feature_e2e.py` — Integração Router + HITL.
- `[x]` Criar `backend/tests/test_scenarios_e2e.py` — 5 cenários reais.
- `[x]` Rodar e verificar: `pytest tests/test_hitl_workflow_e2e.py tests/test_scenarios_e2e.py`.
- `[x]` Conectar `hitl.py` ao FastAPI (endpoints para iniciar, consultar e aprovar).
- `[x]` Conectar Frontend ao fluxo HITL.
