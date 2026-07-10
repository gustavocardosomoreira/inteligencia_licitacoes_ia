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

- `[/]` **Fase 6: Interface de Usuário (Frontend)**
  - `[x]` React/Vite: Tela de Pesquisa e ETP (Layout e Design System).
  - `[ ]` Conexão Frontend <-> Backend.

- `[ ]` **Fase 7: Deploy Final e Testes**
  - `[ ]` Push para o GitHub.
  - `[ ]` Configuração dos Serviços e Volumes no Railway.
