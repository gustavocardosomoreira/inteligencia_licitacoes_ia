# Handoff — caso 11: correções documentais locais prontas para publicar

2026-09-02, 12:28 BRT. O usuário pediu passagem para um contexto limpo.

## Comece aqui

O caso 11 permanece vermelho no Railway. Há uma correção local com repro TDD e
**59 testes afetados verdes**, preparada neste checkpoint. Ela ainda não foi
publicada. Casos 12–14 não foram iniciados. Não recomece a investigação nem
repita os repros antigos sem necessidade.

1. Trabalhe em `E:/gusta/Antigravity Projects/inteligencia_licitacoes_ia_case10_20260902`,
   branch `codex/wave2-case10-checkpoint`. Confira `git status --short`, HEAD,
   `git log -3 --oneline` e `git ls-remote origin refs/heads/dev`.
2. O commit que contém este documento é o checkpoint local. Consulte `git log -1`
   para seu SHA. O remoto conferido antes do handoff ainda é
   `3869f265d3e7a0c6cdea4b4e522c622f6defc65c`.
3. Se o remoto não mudou, publique o checkpoint com `git push origin HEAD:dev`.
   Não use force-push. Se mudou, reconcilie sem tocar trabalho de outros checkouts.
4. Confirme frontend e backend Railway SUCCESS pelo **SHA completo publicado**
   usando os statuses GitHub. Então execute somente o caso 11 com o prazo normal,
   pasta nova de artefatos e conversas preservadas, conforme comando abaixo.
5. Se vermelho, registre conversa/turno e evidência pública, encerre somente esse
   turno de teste se ainda ativo, e corrija o defeito restante com repro no seam
   público. As correções locais não provam que toda a orquestração convergirá.
6. Quando 11 estiver verde, avance a 12, 13 e 14 **um por vez**, registrando tudo
   em `docs/handoffs/wave2-e2e-bugfix-live-handoff.md`.
7. Com 10–14 verdes, congele SHA, execute suítes focadas e faça **um único passe
   independente Standards + Spec** com a skill `code-review`. A análise pontual
   de ferramentas feita nesta retomada não foi esse passe de revisão.
8. Entregue checklist de testes locais e aguarde a aprovação explícita do usuário
   antes de squash, merge/publicação em `main`, fechamento de issues ou remoção de
   `dev`. Zerar issues e novas features são trabalho posterior.

Os checkouts raiz e `_dev` contêm outros estados/trabalho anterior: preserve-os.
O checkout raiz estava detached em `cb79a0e`; `_dev` na branch `dev`, `7edc933`.
`origin/main` anterior é `cb79a0e`; nenhuma mudança em `main` ocorreu aqui.
Há histórico de `git fetch` falhar por ref interna Codex inválida no repositório
compartilhado. Não repare ou remova refs/checkouts do usuário; se necessário,
use clone limpo. `ls-remote` e pushes normais funcionam.

## O que já aconteceu no caso 11

O caso 10 passou anteriormente em `01eeaf6`, frontend/backend SUCCESS, 65 testes
frontend verdes e build verde. Consulte o handoff antigo somente para esse histórico:
`docs/handoffs/wave2-case10-complete-handoff.md`.

Antes desta retomada, os cortes de caso 11 publicados foram:

- `bdd6fc7`: instrução de delegação explícita ao subagente de análise profunda.
- `a8fbaf5`: atribuição da trajetória filha após lançamento observado.
- `3869f26`: hook público AGY `pre_tool_call_decide` limita a um lançamento de
  subagente por turno. O teste real AGY pede duas delegações, mas só uma filha
  executa `ler_documento`. Os testes de runtime/trajetórias estavam em 16 passed.

Railway em `3869f265d3e7a0c6cdea4b4e522c622f6defc65c`:

- Frontend SUCCESS, deployment `38c2010d-d16f-4554-ba5b-0e67283c0cad`.
- Backend SUCCESS, deployment `e08a263f-7561-40d4-acaf-dcacbb42480a`.

Consulta de status (Railway CLI não está instalado/autenticado neste ambiente):

```powershell
$sha = git rev-parse HEAD
gh api "repos/gustavocardosomoreira/inteligencia_licitacoes_ia/commits/$sha/status" --jq '.statuses[] | {context,state,target_url}'
```

### Execução de cinco minutos em 3869f26

- Conversa `f6059134-14c5-468c-a7ad-17bfccb5c566`.
- Turno `52e0a287220e4282944c39372c300c77`.
- SDK conversation `f8ad0e1eeb4759f94f04c8b3adbd9a29`.
- Falhou em `railway-fixture.js:147`, composer desabilitado após 240 s.
- A API pública agora mostra `stopped`, concluído às 11:21:35 BRT.
- Projeção contém uma única delegação `start_subagent`, seguida de atividade
  documental (`obter_detalhes_candidato`, `extrair_tabela_de_precos`, `ler_documento`).
  Não confirma múltiplos lançamentos nessa rodada.
- Correção de interpretação: o texto no screenshot **não era resultado final**.
  Era o aviso de que o subagente analisava o candidato 103 e o pai aguardava.
- Candidato 103: Edital 028/2024, Natividade da Serra, PNCP
  `45686227000170-1-000019/2024`. A API pública lista um arquivo de edital.
  Não foi estabelecido que esse PDF específico tinha mais de 20 páginas.

Artefatos ignorados pelo Git, relativos ao checkout:

`frontend/test-results/case11-3869f26/`

Contém `public-activity.json`, `public-chat.json`, `candidate-103.json` e diretório
do Playwright com screenshot, vídeo e `trace.zip`.

### Sondagem de duração, ainda no produto 3869f26

Repetiu somente o caso 11 com `E2E_AGENT_TIMEOUT_MS=600000` e `--timeout 660000`.
Resultado: **1 failed (11.3m)**. Composer permaneceu desabilitado; o timeout total
do teste venceu antes da espera de 600 s, que começou após o primeiro texto.
Nenhuma asserção de conclusão foi relaxada permanentemente.

- Conversa `9ae19d8a-6fb0-4ff0-985f-d4692708da51`.
- Turno `66cb9c2e6bf74097b502bfdf0c593207`.
- SDK conversation `066d1d335c2aad7fd3c75f062c7a39c4`.
- Início 12:16:43 BRT; `stopped` às 12:27:54 BRT, confirmado pela API.
- Nenhum turno desse diagnóstico ficou ativo no handoff. O Playwright já encerrou.
- Nesta rodada, o modelo expandiu ferramentas na trajetória principal:
  listagem, detalhes, busca de evidências, extração e leitura. As últimas duas
  continuaram atualizando depois de nove minutos. Não houve trajetória filha na
  projeção observada. O problema de escolha/delegação pode continuar após o fix.
- Histórico de mensagens duráveis permaneceu vazio ao final do cancelamento.
- Artefatos: `frontend/test-results/case11-3869f26-duration-probe/`, incluindo
  `public-activity.json`, `public-chat.json`, screenshot, vídeo e trace.

Não derive quantidade exata de execuções da quantidade de linhas de atividade:
as ferramentas sem step ID próprio podem atualizar a mesma linha durável.

## Correção local pronta

Arquivos de produto: somente `backend/app/domain/tools.py`.

1. `extrair_tabela_de_precos` tentava `with_structured_output`, não implementado
   pelo `RouterLLM` concreto, e no fallback chamava `.chat()`, inexistente nesse
   router. Agora o fallback usa `.invoke()` e lê `AIMessage.content`.
2. O fallback validava `ItensList` omitindo seu `resumo_contextual` obrigatório,
   mesmo quando o JSON continha o campo. Agora fornece o valor ou string vazia,
   mantendo o schema dos itens e a verificação das citações contra a fonte.
3. `_resolve_referential_revision` referenciava `CandidateDecisionState` sem
   import. O import correto vem de `app.db.candidate_decision_models`.
4. `comparar_candidato` também usava `.chat()`. Agora usa `.invoke().content`.
5. `ler_documento(estrategia="auto")` escolhia `rag` não implementado para PDFs
   acima de 20 páginas. Agora usa o `full_context` já existente e limitado a
   100.000 caracteres. Não foi implementado RAG nem mudado o contrato público.

Repros em `backend/tests/test_wave2_document_tools.py`:

- Ferramentas retornadas por `create_domain_tools`, RouterLLM concreto, banco
  SQLite e PDFs reais gerados com PyMuPDF. Somente `litellm.completion` é double
  do provedor externo; `SessionLocal` aponta para o banco de teste.
- Extração: vermelho com AttributeError `.chat`; após corrigir a chamada,
  vermelho com NameError do modelo de revisão; verde com preço 20 e citação
  verificada, uma chamada ao provedor. A resposta JSON de teste não fornece resumo.
- Comparação: vermelho com status `erro` pelo `.chat` inexistente; verde com
  score 90 e item válido após extração pelo mesmo router.
- PDF de 21 páginas em modo automático: vermelho com `nao_implementado`; verde
  com texto-fonte e 21 páginas processadas.
- `backend/tests/test_new_tools.py`: três referências de mocks de comparação
  atualizadas para `.invoke`. Os demais testes antigos não foram reformulados.

Comando executado, **59 passed, 24 warnings, 17.65s**:

```powershell
Set-Location 'E:/gusta/Antigravity Projects/inteligencia_licitacoes_ia_case10_20260902/backend'
python -m pytest tests/test_wave2_document_tools.py tests/test_new_tools.py tests/test_domain_tools.py tests/test_ler_documento_routing.py tests/test_issue_97_legacy_paths.py tests/test_railway_agy_runtime.py tests/test_workspace_trajectories.py -q --tb=short
```

Python padrão é 3.14, com AGY 0.1.8 instalado. Não há `.venv` neste checkout.
`git diff --check` sem erros; apenas avisos de conversão LF/CRLF do Git.

## Próxima execução Railway, após publicar e conferir deploys

```powershell
Set-Location 'E:/gusta/Antigravity Projects/inteligencia_licitacoes_ia_case10_20260902/frontend'
$env:E2E_BASE_URL='https://frontend-dev-5151.up.railway.app/'
$env:E2E_WORKSPACE_ID='8c887baa-0cf9-4d56-acb5-29351300b6dd'
$env:E2E_ALLOW_WORKSPACE_MUTATION='1'
$env:E2E_KEEP_CONVERSATIONS='1'
Remove-Item Env:E2E_AGENT_TIMEOUT_MS -ErrorAction SilentlyContinue
$sha = git rev-parse --short HEAD
npx playwright test e2e/railway-wave2.spec.js --grep '11\. análise profunda' --project=railway-chromium --trace on --output "test-results/case11-$sha"
```

A fixture confere workspace descartável com `[E2E]` e presença entre os recentes.
Ela preserva conversas e pula cancelamento no teardown quando KEEP=1. Antes de
repetir após erro, capture os IDs pela API e cancele apenas o turno da tentativa
se ainda ativo em `/api/workspace/{workspace}/turns/{turn}/cancel`.

Use skills `diagnosing-bugs` e `tdd`; os seams públicos já estão autorizados
pelo escopo e foram usados nesta sessão. Não ampliar `AgentProtocol`,
`AgentEventType` ou `AgentInputContext`. AGY continua dono da orquestração,
Maestro único pai e `deep-document-analysis` única definição estática de filha,
sem subagentes aninhados. Não usar transcripts privados do SDK como contrato.

Se o caso 11 continuar vermelho, a hipótese de desvio do modelo para expansão
da pesquisa deve ser testada contra a nova execução, não resolvida por aumentar
timeout ou declarar verde apenas por haver texto. O teste de prompt antigo com
modelo-double prova o cenário local programado, não obediência do provedor real.
