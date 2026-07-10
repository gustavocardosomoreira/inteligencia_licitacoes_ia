# Arquitetura do Sistema de Inteligência de Licitações IA

Este documento descreve a arquitetura do sistema de licitações, migrando de um fluxo acoplado no n8n para uma aplicação modular, robusta e escalável em Python, preparada para **deploy contínuo** e evolução futura.

## Compreensão do Escopo e Lógica de Negócio

1.  **Geração de Critérios (Pré-Processamento):** Uso de IA para interpretar a intenção do usuário e classificar complexidade. Com HITL, o usuário revisa e aprova os critérios antes de prosseguir.
2.  **Ingestão de Dados (API PNCP):** Busca de metadados de contratações públicas.
3.  **Triagem Inteligente:** LLM avalia candidatos contra os critérios. Com HITL, o usuário revisa, exclui individualmente e aprova os resultados.
4.  **Engenharia de Arquivos:** Download, organização e filtragem de ruído dos documentos das licitações.
5.  **Análise Profunda e Benchmarking:** Extração final e preparação para análise detalhada.

## Proposta de Pilha Tecnológica

*   **Backend & API:** `FastAPI` (Python 3.11+)
*   **Motor de LLM & Agentes:** `LangChain`, `LangGraph` e `LiteLLM` (roteador multi-provedor)
*   **Frontend (Interface Web):** `Vite` com `React` + Vanilla CSS
*   **Banco de Dados & Cache:** `SQLite` (via SQLAlchemy + LangGraph SqliteSaver) e `/data/cache`
*   **Versionamento:** `Git` e `GitHub` (Repositório Monorepo)
*   **Deploy (Produção):** `Railway` (via Docker/Nixpacks)

## Módulos do Sistema

### Módulo 1 — Roteador LLM (LiteLLM)
Abstração que gerencia múltiplos provedores de LLM com prioridade configurável e fallback automático.
- Configurável via GUI (sem editar arquivos)
- Prioridade: cloud gratuito → cloud pago → local (Ollama)
- Lógica de skip por limite de tokens antes de chamar
- Ver: `backend/app/llm/router.py`, `backend/app/llm/factory.py`

### Módulo 2 — Workflow Human-in-the-Loop (LangGraph)
Máquina de estados que pausa o fluxo em pontos críticos aguardando revisão humana.
- Etapa 1 (critérios): síncrona, edição direta + feedback textual
- Etapa 2 (triagem): assíncrona, notificação browser quando pronto
- Persistência em SQLite via `SqliteSaver`
- Ver: `backend/app/workflows/hitl.py`

### Módulo 3 — Integração PNCP
Busca e ingestão de metadados de contratações públicas na API do PNCP.
- Ver: `backend/app/integrations/pncp.py`, `backend/app/services/ingestion.py`

### Módulo 4 — Engenharia de Arquivos
Download, cache e filtragem de documentos PDF das licitações.
- Ver: `backend/app/services/files.py`

### Módulo 5 — Backup Google Drive
Rotina de backup do banco SQLite e arquivos relevantes.
- Ver: `backend/app/integrations/google_drive.py`

## Estratégia de Deploy (Railway + GitHub)

1.  **Versionamento (GitHub - Monorepo):** `main` é a branch de produção.
2.  **Deploy no Railway — dois serviços no mesmo projeto:**
    *   **Serviço Backend:** `/backend` → Railway detecta `requirements.txt` → FastAPI via `uvicorn`
    *   **Serviço Frontend:** `/frontend` → build Vite → serve estáticos
3.  **Railway Volumes:** montado em `/data` para persistência do SQLite e cache de PDFs entre deploys (Railway é efêmero por padrão). Backup no Google Drive como segurança dupla.

## Estrutura de Diretórios

```text
inteligencia-licitacoes-ia/
├── backend/
│   ├── app/
│   │   ├── api/                  # Endpoints FastAPI
│   │   ├── core/config.py        # Settings globais
│   │   ├── db/                   # SQLAlchemy models e session
│   │   ├── domain/models.py      # Pydantic models (CriteriosBusca, ContratacaoPNCP, etc.)
│   │   ├── integrations/         # PNCP, Google Drive
│   │   ├── llm/
│   │   │   ├── router.py         # RouterLLM (LiteLLM) — multi-provedor com fallback
│   │   │   ├── factory.py        # obter_llm() — ponto de entrada único
│   │   │   ├── prompts.py        # Templates de prompt
│   │   │   └── parsers.py        # Output parsers
│   │   ├── services/
│   │   │   ├── ingestion.py      # Busca PNCP
│   │   │   ├── triage.py         # Triagem IA
│   │   │   └── files.py          # Download e cache de documentos
│   │   ├── utils/
│   │   └── workflows/
│   │       └── hitl.py           # LangGraph HITL — máquina de estados com checkpoints
│   ├── tests/                    # Suite pytest
│   ├── pytest.ini
│   ├── requirements.txt
│   ├── Dockerfile                # (Opcional, para controle fino no Railway)
│   └── main.py
├── frontend/
│   └── src/
├── data/                         # Montado via Railway Volume
│   ├── db/sqlite.db
│   └── cache/
├── docs/
│   ├── implementation_plan.md    # Este documento — arquitetura geral
│   ├── plano_router_hitl.md      # Plano de implementação da fase atual
│   └── task.md                   # Lista de tarefas com status
├── PROJECT.md                    # Detalhamento técnico dos módulos Router e HITL
└── README.md                     # Apresentação do projeto
```
