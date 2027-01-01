# Verificação da #205

## Correções pós-revisão

Os sete patches incrementais foram aplicados e verificados por SHA-256.
O Git converteu automaticamente um teste para CRLF. A conversão de volta a LF
produziu o hash exato do manifesto. Nenhuma alteração funcional foi adicionada.

- RED/GREEN do marco 1 — 5 falhas backend e 6 frontend antes, 5 e 6 passes depois.
- RED/GREEN do marco 2 — 4 falhas e 1 passe antes, 5 passes depois.
- Caracterização — 11 testes backend e 1 frontend passaram.
- Backend completo — 1.828 passaram, 21 ignorados, 684 avisos.
- Frontend completo — 537 passaram. E2E — 23 passaram.
- Lint e build passaram com avisos. Pyright focado manteve 33 erros da baseline,
  sem diagnósticos novos nos cinco arquivos comparados.
- `git diff --check` passou.

Uma reprodução adicional encontrou perda do rascunho humano após a exigência
de tabela e a nova interpretação. O serviço envia a terceira tentativa sem
proposta editada. O resultado permanece pendente de decisão técnica.

Standards registrou duas preocupações heurísticas e nenhuma violação documental
confirmada. Spec apontou possível alteração de outros campos pelo cliente na
operação exclusiva de termos. A avaliação semântica real permanece pendente.
Não houve aceite definitivo.

## Base e escopo

- Branch `codex/issue-205-implementation`.
- Base efetiva `3b6aab3b12ccbf4a279574628aaf7418ca4464e7`.
- Implementação isolada em worktree dedicado. Sem integração em `main`, deploy
  ou encerramento da issue.

## Marcos

- A, seções A, B e D — instruções e contrato para preservar o objeto formal
  aplicável e o texto livre explícito, avisos de divergência e leitura parcial,
  lacunas documentais com tabelas e atualização exclusiva dos termos.
- B, seções C e F — itens opcionais em Benchmarking com os contratos existentes,
  importação e edição compartilhadas, regras de participação e base oficial,
  alternância de capacidade e bloqueio de comparação sem unidade resolvida.
- C, seção E — rótulo Arquivos, tamanho do texto da descrição e acordeão de
  Termos de apoio inicialmente fechado.

## TDD e verificações

Os testes de regressão para preservação da proposta após inclusão de documento,
revisão de termos após mudança de base e contexto do Maestro sem unidade falharam
antes das correções. A rodada focada posterior passou com 16 testes.

- Backend completo — 1.819 testes passaram, 21 foram ignorados.
- Frontend completo — 530 testes em 51 arquivos.
- Playwright local — 23 testes, com respostas HTTP simuladas. Abrange consulta,
  edição, comparação, histórico e alternância em desktop e mobile.
- Lint e build do frontend passaram com avisos existentes.
- Pyright focado nos arquivos Python avaliados — 123 erros no commit-base e 123
  após as correções, sem novos diagnósticos na comparação por arquivo, regra e
  mensagem. A verificação de tipos permanece com erros preexistentes.

## Avaliação semântica

Foi tentada uma execução do agente AGY real com um objeto explícito em texto e
um item. A execução terminou com `EntryPreparationAgentError` e zero publicações.
O roteador registrou ausência de `DATABASE_URL` e a conexão ao Ollama padrão
em `localhost:11434` foi recusada. Nenhum provider ou parâmetro foi alterado.
A fidelidade semântica real permanece pendente de ambiente local autorizado e
funcional. Os testes com agentes simulados comprovam processamento e contratos.

## Revisão Standards

A revisão independente apontou a projeção de itens sem unidade no contexto do
Maestro e a possibilidade de edição durante a troca assíncrona de modo. As
correções bloquearam o uso da base incompleta e desabilitaram a edição durante
a troca. A validação do limite de comparação permanece também na fronteira
de preços. A duplicação pontual de verificação foi mantida para preservar essa
fronteira independente.

## Revisão Spec

A revisão independente apontou perda de edições ao adicionar documentos,
termos inalterados após mudança material da base e ausência de avaliação
semântica real. Foram preservadas as propostas em revisão, invalidadas bases
oficiais removidas e exigida revisão dos termos quando a base muda. A avaliação
real continua pendente conforme descrito acima. As revisões antecederam essas
correções.

## Evidência visual

As [capturas](README.md) foram feitas no Chromium local com respostas HTTP de
teste. Incluem 1440 e 320 px para Início, consulta, edição e termos, além de
comparação e histórico em desktop e 390 px.

## Aceite

Os contratos, fluxos e estilos têm cobertura automatizada local. A fidelidade
semântica em TR, Edital e PB ainda requer avaliação com o modelo real. O aceite
da entrega permanece pendente.

## Arquivos alterados

- `backend/app/api/entry_preparation_endpoints.py`
- `backend/app/entry_preparation/__init__.py`
- `backend/app/entry_preparation/agent.py`
- `backend/app/entry_preparation/cases.py`
- `backend/app/entry_preparation/confirmation.py`
- `backend/app/entry_preparation/proposal.py`
- `backend/app/services/price_evidence_service.py`
- `backend/app/services/workspace_context.py`
- `backend/app/workspace_core/referential.py`
- `backend/app/workspace_core/referential_confirmation.py`
- `backend/app/workspace_core/referential_items.py`
- `backend/tests/test_entry_preparations_174.py`
- `backend/tests/test_entry_referential_205.py`
- `backend/tests/test_item_table_183.py`
- `backend/tests/test_shared_referential_205.py`
- `docs/architecture/home_item_fidelity_reference_documents_spec.md`
- `docs/architecture/home_item_table_preparation_183_spec.md`
- `docs/evidence/issue-205/03-diff-desktop.png`
- `docs/evidence/issue-205/04-diff-mobile.png`
- `docs/evidence/issue-205/05-historico-mobile.png`
- `docs/evidence/issue-205/05-revisao-anterior-desktop.png`
- `docs/evidence/issue-205/README.md`
- `docs/evidence/issue-205/consulta-1440.png`
- `docs/evidence/issue-205/consulta-320.png`
- `docs/evidence/issue-205/edicao-1440.png`
- `docs/evidence/issue-205/edicao-320.png`
- `docs/evidence/issue-205/home-1440.png`
- `docs/evidence/issue-205/home-320.png`
- `docs/evidence/issue-205/termos-1440.png`
- `docs/evidence/issue-205/termos-320.png`
- `docs/handoffs/wave2-final-handoff.md`
- `docs/roadmap/procurement_product_notebook.md`
- `frontend/e2e/home-transition.spec.js`
- `frontend/e2e/issue-205.spec.js`
- `frontend/e2e/workspace-referential-mobile.spec.js`
- `frontend/e2e/workspace-research-panel.spec.js`
- `frontend/playwright.issue205.config.js`
- `frontend/src/components/workspace-shell/ReferentialSourcesEditor.jsx`
- `frontend/src/components/workspace-shell/WorkspaceReferentialDialog.css`
- `frontend/src/components/workspace-shell/WorkspaceReferentialEdit.jsx`
- `frontend/src/components/workspace-shell/WorkspaceResearchPanel.css`
- `frontend/src/components/workspace-shell/WorkspaceResearchPanel.jsx`
- `frontend/src/components/workspace-shell/WorkspaceResearchPanel.test.jsx`
- `frontend/src/pages/HomePage.css`
- `frontend/src/pages/HomePage.jsx`
- `frontend/src/pages/HomePage.test.jsx`
- `frontend/src/services/homePreparation.js`
- `frontend/src/store/referentialEditItems.js`
- `docs/evidence/issue-205/verification.md`

## Complemento corretivo 2 e validação final — 2026-12-27

Aplicados e verificados os pares 06a/06b, 07a/07b, 08a/08b e o patch documental 09 sobre a árvore cumulativa prevista pelo manifesto. Os nove patches anteriores foram preservados.

### TDD e probes

RED/GREEN executado conforme os seletores do README. 06a: quatro casos ativos falharam antes e quatro inativos passaram. Após 06b, passaram os oito casos e sete regressões de autorização. 07a: dois testes backend e dois frontend falharam antes. Após 07b, passaram nove backend e três frontend. 08a: o teste de upload falhou pela ausência de table_items, e três cenários frontend falharam. Após 08b, passaram dois testes backend e seis frontend.

Probes do pacote: backend 20/20, frontend 13/13, upload via router isolado aprovado. Também passaram os probes anteriores de backend, estado, termos e tabela. O probe derivado da Luna confirma preservação em iterate e interpret com quantidade importada 8.

### Suítes completas e typecheck

Comando backend, a partir de backend/, sem outras suítes concorrentes e sem alterar timeout ou asserções:

    ./venv/Scripts/python.exe -m pytest tests/ -v --tb=short -n 4 --dist=worksteal

Resultado 1.839 aprovados, 21 ignorados e 1 falha, 686 avisos, em 412,56 s. A falha foi test_real_agy_allows_two_conversations_in_same_workspace_to_run_concurrently. O traceback termina em tests/test_railway_agy_runtime.py:1271, onde asyncio.wait_for(events_b, timeout=2) expira durante o fechamento de uma conexão WebSocket. O teste passou isoladamente no estado atual e na baseline 3b6aab3b12ccbf4a279574628aaf7418ca4464e7. Seu arquivo não difere da baseline. O teste foi reproduzido na baseline em um worktree detached temporário, no mesmo Python/venv, e passou em 19,61 s. O worktree temporário foi removido após a comparação. Classificação: instabilidade sensível à execução concorrente, sem evidência de regressão #205. O teste de contagem do router, que falhou na suíte anterior sob deadline LiteLLM de 2 s, passou na suíte controlada e isoladamente em 4,39 s.

Os quatro módulos backend afetados passaram 157 testes focados. Frontend completo passou 545 testes em 51 arquivos, com timeout Vitest de 15 s. E2E passou 23 testes. Lint e build passaram, com avisos existentes e aviso de bundle grande. git diff --check passou.

Pyright 1.1.414 foi localizado no cache npm existente em C:/Users/gusta/AppData/Local/npm-cache/_npx/110e52990071af13/node_modules/pyright/index.js. Node local 22.21.1. A invocação reproduzida, a partir de backend/, foi node C:/Users/gusta/AppData/Local/npm-cache/_npx/110e52990071af13/node_modules/pyright/index.js --outputjson app/api/entry_preparation_endpoints.py app/entry_preparation/__init__.py app/entry_preparation/agent.py app/entry_preparation/cases.py app/entry_preparation/proposal.py. Resultado: 32 diagnósticos. Comparada por arquivo, regra e mensagem com o JSON anterior, a execução teve zero novos e zero resolvidos. A referência anterior é 33 na baseline e 32 após as correções. Uma invocação exploratória com --pythonpath não correspondeu à rodada anterior e retornou 34. A verificação canônica reproduziu os 32. Nenhuma dependência ou configuração foi alterada.

### Revisões

Standards independente encontrou zero violações documentadas ou heurísticas acionáveis. Spec independente não confirmou defeito de código no complemento. A contradição documental anterior foi corrigida. A avaliação semântica real permanece requisito de aceite pendente.

### Plano operacional da avaliação semântica real

A configuração efetiva consultada usa provider Ollama, modelo configurado llama3, modelo roteado ollama/llama3 e base http://localhost:11434. A porta 11434 não está aceitando conexão. O tag exato instalado não pôde ser consultado. DATABASE_URL e AGY_STORAGE_DIR estão ausentes. Nenhuma chamada de modelo foi feita.

Dependências disponíveis: Python 3.12.16 do backend/venv, AGY, LiteLLM, FastAPI, SQLAlchemy e TestClient. Não instalar dependências. Não existe CLI de avaliação semântica de Entry Preparation. Após autorização e disponibilidade do Ollama já configurado, preparar um runner descartável em .scratch que monte o router existente, mantenha AgyEntryPreparationAgent real e reutilize EntryPreparationStore. Não integrar esse runner ao produto ou ampliar o harness AGY.

Comando planejado, após criar o runner temporário e aprovar a execução:

    $workspace = 'E:/gusta/Antigravity Projects/inteligencia_licitacoes_ia'
    $worktree = Join-Path $workspace '.worktrees/issue-205-implementation'
    $scratch = Join-Path $env:TEMP ('issue205-agy-' + [guid]::NewGuid().ToString('N'))
    $runner = Join-Path $workspace '.scratch/issue-205-semantic/run_entry_preparation_cases.py'
    $fixtures = Join-Path $workspace '.scratch/issue-205-semantic/fixtures'
    $output = Join-Path $workspace '.scratch/issue-205-semantic/results.json'
    $oldDatabase = $env:DATABASE_URL
    $oldAgyStorage = $env:AGY_STORAGE_DIR
    try {
      New-Item -ItemType Directory -Path $scratch -Force | Out-Null
      $env:DATABASE_URL = 'sqlite://'
      $env:AGY_STORAGE_DIR = Join-Path $scratch 'agy'
      & (Join-Path $worktree 'backend/venv/Scripts/python.exe') $runner --fixtures $fixtures --store-root (Join-Path $scratch 'preparation') --output $output
    } finally {
      if ($null -eq $oldDatabase) { Remove-Item Env:DATABASE_URL -ErrorAction SilentlyContinue } else { $env:DATABASE_URL = $oldDatabase }
      if ($null -eq $oldAgyStorage) { Remove-Item Env:AGY_STORAGE_DIR -ErrorAction SilentlyContinue } else { $env:AGY_STORAGE_DIR = $oldAgyStorage }
      Remove-Item -LiteralPath $scratch -Recurse -Force -ErrorAction SilentlyContinue
    }

O runner ainda precisa ser criado em .scratch após autorização. Ele montaria um TestClient local, sobrescreveria apenas store, contexto e autorização, e manteria o dependency do agente real. Os fixtures sintéticos e o runner ficariam em .scratch e os resultados seriam preservados ali. sqlite:// é banco em memória e só satisfaz o import do módulo. Store e persistência AGY ficariam em diretório temporário. Não conectar a banco externo.

Casos com fixtures sintéticas realistas e oracle independente definido antes da inferência: objeto formal curto, objeto formal longo, texto sem objeto formal, separação objeto/especificações, divergência entre documentos, importação de tabela com linhas e quantidades conhecidas, Benchmarking sem itens, Benchmarking com itens e relação extensa em Benchmarking. Avaliar fidelidade do objeto, lacunas, proveniência e publicação. Na tabela, as linhas e quantidades importadas são o esperado. Para relação extensa em Benchmarking, esperar ausência de transcrição parcial e lacuna explícita conforme o contrato ativo.

Estimativa ampla para nove casos: 10–18 turnos de modelo, 30–80 mil tokens de entrada e 5–20 mil de saída. O alias llama3 não revela o tag nem a tokenização. Ollama local não gera cobrança de inferência remota, mas consome compute local.

Recursos previstos: SQLite em memória, store temporário, diretório AGY temporário, fixtures sintéticas e resultados em .scratch. Não acessar Railway, produção, dados reais ou arquivos pessoais. Não iniciar, parar, baixar ou trocar modelo sem autorização. Limpeza prevista: fechar TestClient/store, restaurar variáveis do processo e remover apenas o diretório temporário criado. Não remover cache ou modelo do Ollama.

### Estado Git e limites

Commits locais: 5f011ab2206060d27929ec723167601a40c28b8b para os contratos e testes backend, c9fb7219bd882f5888d25da03ef1d66a525f5259 para o contexto frontend. Ambos descendem do HEAD anterior eb548cfd3b6b8a0231c9544e272b82d0bb1634ee na branch codex/issue-205-implementation. A documentação desta seção e o handoff serão commitados em marco separado. A avaliação semântica real não foi executada. Sem push, merge, deploy, acesso a produção ou encerramento da issue.
