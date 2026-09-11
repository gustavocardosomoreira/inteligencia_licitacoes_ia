# Guia de Instalação Local (Clean Repo) 🚀

Este guia detalha o processo de instalação e configuração do projeto **Inteligência de Licitações IA** a partir de um repositório limpo (clean repo).

## Pré-requisitos
- **Python 3.10+** (Recomenda-se utilizar o Python Launcher `py` instalado no Windows).
- **Node.js** (LTS recomendado para rodar o frontend React/Vite).
- **Git**

---

## Passo a Passo de Configuração

### 1. Clonar o Repositório
Abra o terminal (PowerShell ou CMD) e clone o repositório:
```powershell
git clone https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia.git
cd inteligencia-licitacoes-ia
```

### 2. Configurar o Ambiente Virtual (Backend)
Crie o ambiente virtual Python na pasta `backend/venv`:
```powershell
py -m venv backend/venv
```
*(Nota: Se o comando `py` não estiver disponível, use `python -m venv backend/venv`)*

Atualize o `pip` no ambiente virtual para evitar problemas com versões antigas:
```powershell
backend\venv\Scripts\python.exe -m pip install --upgrade pip
```

Instale as dependências do backend a partir do arquivo de requisitos:
```powershell
backend\venv\Scripts\pip install -r backend/requirements.txt
```

### 3. Configurar o Frontend
Acesse a pasta `frontend` e instale as dependências de pacotes Node:
```powershell
cd frontend
npm install
cd ..
```

---

## 🏃 Como Executar a Aplicação

Para iniciar simultaneamente o servidor FastAPI do Backend (porta 8000) e o servidor Vite do Frontend (porta 5173), basta executar o script orquestrador na raiz do projeto:

```powershell
py run_local.py
```

O script irá validar automaticamente se o ambiente virtual e a pasta `node_modules` estão presentes e iniciará os servidores em paralelo com saída integrada no terminal. Pressione `Ctrl+C` a qualquer momento para encerrar ambos.

Se `DATABASE_URL` não estiver definida, o orquestrador local usa automaticamente
`data/local.db` (SQLite). Uma `DATABASE_URL` explícita continua tendo precedência.

## Railway

O deploy usa dois serviços e um PostgreSQL no mesmo projeto:

- **Backend:** adicione um serviço PostgreSQL e defina
  `DATABASE_URL=${{Postgres.DATABASE_URL}}` (ajuste `Postgres` para o nome real
  do serviço). Defina também `OPENROUTER_API_KEY` quando usar modelos cujo nome
  começa com `openrouter/`.
  Crie um **Volume** no serviço backend e monte-o em `/app/data`; defina
  `AGY_STORAGE_DIR=/app/data/agy`. O volume é obrigatório para as conversas
  do Maestro: sem ele o backend recusa a inicialização da sessão em produção,
  pois o filesystem efêmero do Railway não permite retomadas confiáveis.
- **Frontend:** defina
  `BACKEND_URL=${{backend.RAILWAY_PRIVATE_DOMAIN}}` (ajuste `backend` para o
  nome real do serviço). O proxy usa a porta Railway padrão `8080`; defina
  `BACKEND_PORT` somente se o backend usar uma porta explícita diferente.
  Mantenha `VITE_API_URL=/api` ou deixe o valor padrão.

Após o deploy, estes três endereços devem responder antes de configurar um
modelo pela interface:

### Runtime AGY e cutover

O runtime de produção usa `google-antigravity==0.1.8`, fixado em
`backend/requirements.txt`. O contrato do harness está coberto pelo teste
hermético `backend/tests/test_railway_agy_runtime.py`; qualquer atualização do
SDK deve atualizar esse contrato e passar a suíte de backend antes do deploy.
Para verificar manualmente se um provider sustenta o loop mínimo do AGY sem
fallback, use o [probe de compatibilidade por provider](agy-provider-compatibility-probe.md).

O volume do serviço backend deve permanecer montado em `/app/data`, com
`AGY_STORAGE_DIR=/app/data/agy`. O processo cria um diretório por workspace e
persiste o diretório de cada conversa junto do identificador AGY. O startup
executa uma verificação de criação e gravação antes de abrir o scheduler; com
PostgreSQL, a ausência de `AGY_STORAGE_DIR`, caminho relativo, arquivo no lugar
do diretório ou volume sem permissão faz o processo falhar com uma mensagem
explícita. Não use o filesystem efêmero para retomadas.

O ciclo de cutover é: (1) executar o `preDeployCommand` de Alembic; (2) esperar
`/health` com banco e storage prontos; (3) validar `/api/config/llm`; e (4)
executar o smoke abaixo no frontend Railway. Regular chat e análise profunda
entram pelo `WorkspaceAgentRuntime`; o bridge loopback apenas encaminha a
inferência ao `RouterLLM`. A activity enviada ao navegador é somente a
projeção segura; credenciais, argumentos/resultados de ferramentas, payloads
de provider, assinaturas e raciocínio privado não são persistidos nem enviados.
O antigo endpoint de lote `deep_mode` e o subagente Cross-Examiner não fazem
parte da superfície de produção; comparações devem ser solicitadas ao loop
principal AGY, que mantém a mesma conversa e a mesma trilha segura.

Smoke mínimo pós-deploy:

- iniciar um chat, recarregar/trocar a conversa e enviar o segundo turno;
- abrir `/api/workspace/{id}/activity`, conferir hidratação segura e excluir a
  conversa, confirmando que sua pasta AGY também foi removida;
- iniciar análise profunda, conferir o filho estático na atividade, cancelar um
  turno e responder um checkpoint de entrada;
- redimensionar o painel flutuante e o painel lateral, verificando que o layout
  é restaurado após recarregar;
- confirmar nos logs que não há payloads de provider ou pensamentos privados.

As interações ao vivo (cancelamento e entrada) usam handles em memória do
processo. Após reinício, um turno suspenso não pode ser respondido; deve-se
iniciar um novo turno, embora o contexto da conversa AGY possa ser retomado.
Subagentes suportados são de um nível, com a trajetória profunda declarada
estaticamente; subagentes aninhados e retomada de um HITL vivo entre réplicas
não são suportados. O volume deve seguir o ciclo de vida do workspace e ser
copiado/retido conforme a política operacional antes de sua exclusão.

```text
https://<dominio-backend>/health
https://<dominio-backend>/api/config/llm
https://<dominio-frontend>/api/config/llm
```

O primeiro deve retornar `database: "ready"`; os outros dois devem retornar
JSON. HTML, `502` ou `503` no último endereço indica configuração do proxy ou
indisponibilidade do backend, não um erro da chave OpenRouter.

---

## 🧪 Rodando os Testes (Desenvolvimento)

Se desejar rodar a suíte de testes unitários e de integração do backend:

1. Instale o framework de testes no ambiente virtual:
   ```powershell
   backend\venv\Scripts\pip install pytest
   ```
2. Execute a suíte de testes:
   ```powershell
   cd backend
   venv\Scripts\python.exe -m pytest
   ```
