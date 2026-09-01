# Handoff vivo — correções Wave 2 guiadas pelos E2E Railway

Atualize este arquivo antes de cada mudança relevante. Ele deve permitir que um
agente sem contexto continue imediatamente caso o agente atual fique sem quota.

## Objetivo

Corrigir, na branch `dev`, as regressões cobertas pelos 14 testes Playwright em
`frontend/e2e/railway-wave2.spec.js`, trabalhando verticalmente: um E2E vermelho
→ repro determinístico curto → correção mínima → E2E Railway.

Não rodar code review em loop. Ao terminar a onda, fazer um único passe
independente Standards + Spec; aplicar apenas achados sustentados e parar.

## Estado atual (2026-09-01)

- Worktree: `E:\gusta\Antigravity Projects\inteligencia_licitacoes_ia_dev`
- Branch: `dev`, limpa ao iniciar esta correção.
- Tip inicial: `42c9835` (suíte E2E publicada).
- Railway dev frontend/backend: `SUCCESS` para `42c9835`.
- Workspace descartável: `8c887baa-0cf9-4d56-acb5-29351300b6dd`
  (`[E2E] Wave 2 chat acceptance`).
- Variáveis:
  - `E2E_WORKSPACE_ID=8c887baa-0cf9-4d56-acb5-29351300b6dd`
  - `E2E_ALLOW_WORKSPACE_MUTATION=1`
- Primeiro corte de produto publicado em `origin/dev`: `7f68283`
  (`fix: preserve chat delta semantics through public SSE`).
- Railway confirmou `SUCCESS` para frontend/backend contendo o corte.

Atualização Railway: backend e frontend implantaram o corte. A primeira
reexecução do caso 2 recebeu uma resposta única, sem `oiOi` e sem parágrafos
repetidos. O teste falhou por uma asserção defeituosa que rejeitava também a
saudação legítima `Oi!`; a asserção foi restringida ao eco observado `oiOi...`.
O teardown ainda encontrou `ECONNRESET` ao tentar limpar a conversa depois do
timeout; isso é efeito secundário da expiração, não a falha funcional original.

Após corrigir o falso positivo, o caso 2 passou no Railway em 23,2 s
(`1 passed`). Portanto, a regressão de eco/duplicação está fechada no deploy.

## Feedback loop original já confirmado

```powershell
cd frontend
$env:E2E_WORKSPACE_ID='8c887baa-0cf9-4d56-acb5-29351300b6dd'
$env:E2E_ALLOW_WORKSPACE_MUTATION='1'
npx playwright test e2e/railway-wave2.spec.js --grep "2\. oi produz" --project=railway-chromium
```

Resultado em `42c9835`: vermelho em ~31 s. A UI mostrou a mensagem do usuário
uma vez, mas a resposta começou com `oiOi!` e os parágrafos do Maestro foram
repetidos três vezes. A asserção final foi:

```text
Error: A resposta contém parágrafos grandes duplicados.
Expected: 13 paragraphs
Received: 6 unique paragraphs
```

Artefatos ficam em `frontend/test-results/e2e-artifacts/` (ignorados pelo git).

## Marco atual: causa da duplicação confirmada e corrigida localmente

Foi criado um repro determinístico na rota pública em
`backend/tests/test_workspace_endpoints.py::test_workspace_chat_stream_projects_agy_events_as_sse`.
Ele emite um snapshot (`delta=false`) seguido de um delta (`delta=true`) e exige
que os dois booleanos sobrevivam à projeção SSE pública.

- Antes da correção: vermelho; os dois campos `delta` desapareciam.
- Correção mínima: `public_agent_event_payload()` agora preserva somente o
  booleano seguro `delta` nos eventos `MESSAGE`.
- Depois da correção: `1 passed`.
- Motivo funcional: sem o booleano, o navegador tratava snapshots cumulativos
  como fragmentos e concatenava a resposta completa repetidas vezes; a versão
  corrompida também era persistida.
- O E2E do caso 2 também foi endurecido para rejeitar explicitamente `oiOi...`,
  além de blocos grandes repetidos.

Verificações locais deste marco:

- SSE público + regressão Wave 2 backend: `2 passed`.
- Adapter + ReasoningAccordion frontend: `35 passed`.
- Playwright `--list`: os 14 casos continuam sendo descobertos.
- `git diff --check`: limpo (somente avisos de conversão LF/CRLF).

Os arquivos de produto/teste deste marco foram commitados e publicados em
`7f68283`; somente esta atualização documental é posterior.

## Próximo passo exato

1. Rodar os testes backend relacionados a SSE/atividade e `git diff --check`.
2. A correção de produto já foi commitada/pushada; commitar a correção da
   asserção E2E depois que o caso 2 ficar verde.
3. O caso 2 já ficou verde; commitar/pushar esta correção do runner.
4. Executar o caso 3 e iniciar novo ciclo vermelho → repro curto → correção
   mínima.
5. Se ainda houver `oiOi` sem blocos repetidos, capturar apenas a sequência dos
   eventos `message` do SSE implantado; não remover prefixos especulativamente.

## Hipóteses ranqueadas (registradas antes da correção)

1. **Mais provável:** `public_agent_event_payload()` remove o booleano seguro
   `delta`. O runtime produz `delta=false/true`, mas o SSE público vira apenas
   `{text}`; o frontend então trata snapshots como deltas legados e concatena.
2. O SSE não emite `message.complete` e o frontend não muda o placeholder para
   `complete` ao EOF. Isso explica `data-message-status=in_progress` após 4 min,
   mesmo com resposta e composer liberado.
3. O SDK pode preencher `content_delta` com snapshots cumulativos. Se preservar
   `delta` não bastar no Railway, capturar os steps reais e classificar a
   cumulatividade no boundary do SDK.
4. O primeiro `oi` pode ser eco real do prompt pelo provedor. Só tratar depois
   de 1–3; não remover prefixos de usuário especulativamente.

Predições: (1) teste da rota pública fica vermelho por ausência da flag e verde
ao preservá-la; (2) teste do adapter fica vermelho porque EOF deixa a mensagem
`in_progress` e verde quando a conclusão visível e persistida usa o mesmo
snapshot final.

## Evidência já conhecida

- `frontend/src/adapters/MaestroRuntimeAdapter.js` acumula eventos SSE em
  `accumulatedText` e salva o snapshot concluído.
- A resposta Railway persistida já chega corrompida ao histórico; não é apenas
  uma duplicação visual de React.
- Commits externos anteriores (`4ac6731`, `dfb31d9`) tentaram distinguir
  snapshots de deltas, mas o E2E real continua vermelho.
- Não assumir que `message.complete` é delta ou snapshot sem capturar o contrato
  efetivamente emitido por `backend/app/services/maestro_agent.py` e projetado
  por `backend/app/api/workspace_endpoints.py`.

## Verificações já verdes da infraestrutura

- Playwright descobre 14 testes.
- Caso 1 Railway: passou em 8,5 s.
- Frontend build: verde.
- `AgentChatWindow`/`ReasoningAccordion`: 25 testes verdes.

## Trabalho ainda não feito

- A correção de produto está aplicada localmente, mas ainda não commitada,
  publicada nem validada no Railway.
- Casos 3–14 ainda não executados na suíte nova.
- Não fazer squash, merge em `main` ou apagar branches nesta tarefa sem pedido.
