# Arquitetura do Sistema de Inteligência de Licitações IA

Este documento descreve a arquitetura proposta para a reescrita do sistema de licitações, migrando de um fluxo acoplado no n8n para uma aplicação modular, robusta e escalável em Python, agora preparada para **deploy contínuo**.

## Compreensão do Escopo e Lógica de Negócio

1.  **Geração de Critérios (Pré-Processamento):** Uso de IA para interpretar intenção e classificar complexidade.
2.  **Ingestão de Dados (API PNCP):** Busca de metadados.
3.  **Triagem Inteligente:** LLM avalia candidatos contra os critérios.
4.  **Engenharia de Arquivos:** Download, organização e filtragem de ruído.
5.  **Análise Profunda e Benchmarking:** Extração final e preparação para swarms.

## Proposta de Pilha Tecnológica e Infraestrutura

*   **Backend & API:** `FastAPI` (Python 3.11+)
*   **Motor de LLM & Agentes:** `LangChain` e `LangGraph`
*   **Frontend (Interface Web):** `Vite` com `React` + Vanilla CSS
*   **Banco de Dados & Cache:** `SQLite` (via SQLAlchemy) e `/data/cache`.
*   **Versionamento:** `Git` e `GitHub` (Repositório Monorepo).
*   **Deploy (Produção):** `Railway` (via Docker/Nixpacks).

## Estratégia de Deploy e Versionamento (Railway + GitHub)

Para garantir que o código vá para o ar de forma profissional e automatizada:

1.  **Versionamento (GitHub - Monorepo):** 
    *   Tanto o backend quanto o frontend residirão no mesmo repositório git. 
    *   A branch `main` será a branch de produção.
2.  **Deploy no Railway:**
    *   O Railway possui suporte excelente a monorepos. Criaremos dois "Serviços" no mesmo projeto do Railway:
        *   **Serviço 1 (Backend):** Apontado para a pasta `/backend`. O Railway detectará o `requirements.txt` ou usaremos um `Dockerfile` para subir o FastAPI (`uvicorn`).
        *   **Serviço 2 (Frontend):** Apontado para a pasta `/frontend`. O Railway fará o build do Vite e servirá os estáticos.
    *   *Nota sobre o Banco de Dados no Railway:* Como o Railway é efêmero, os arquivos no disco (`sqlite.db` e `/data/cache`) seriam perdidos a cada deploy. Para resolver isso, utilizaremos o recurso de **Railway Volumes** montado na pasta `/data`, garantindo que o banco de dados e os PDFs cacheados não se percam a cada atualização, além da rotina de backup no Google Drive que manteremos para segurança dupla.

## Estrutura Inicial de Diretórios (Atualizada)

```text
inteligencia-licitacoes-ia/
├── .git/                     # Repositório Git inicializado
├── .gitignore                
├── backend/
│   ├── app/                  # (api, core, db, domain, integrations, llm, services, utils)
│   ├── data/                 # sqlite.db, cache/, knowledge_base/ (Montado via Railway Volume)
│   ├── requirements.txt      
│   ├── Dockerfile            # (Opcional, para controle fino no Railway)
│   └── main.py
├── frontend/
│   ├── src/                  # Código React/Vite
│   └── package.json
└── railway.json              # Configurações de serviços (Opcional)
```

## User Review Required

> [!IMPORTANT]
> A infraestrutura foi atualizada para **GitHub + Railway** com **Railway Volumes** para não perder seu banco SQLite e Cache. 
> 
> *Aviso Importante sobre o seu Computador Local:* Tentei rodar os comandos para criar a base agora pouco, mas percebi que o **Python e o Node.js/NPM** parecem não estar instalados ou configurados no "Path" do seu Windows local. Você possui o Python e o Node instalados na sua máquina para rodarmos localmente antes de mandar pro GitHub/Railway?

## Open Questions

> [!WARNING]
> Podemos prosseguir com essa estratégia de Infraestrutura? Como deseja lidar com a instalação do Python/Node.js localmente?
