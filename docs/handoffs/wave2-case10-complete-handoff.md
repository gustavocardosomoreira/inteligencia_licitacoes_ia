# Handoff — caso 10 concluído; casos 11–14 na próxima conversa

Registrado em 2026-09-02, 07:30 BRT. Retomada conferida às 07:46 BRT.

## Resultado e limite

O caso 10 passou no Railway: **`1 passed (29.1s)`**, com duração do teste de
25,4 s. A conversa retomou o mesmo turno após a escolha, concluiu e permaneceu
sem modal pendente após reload. O próximo agente começa pelo caso 11.

Casos 11–14 não foram executados. Não houve revisão independente, squash,
merge, mudança em `main`, exclusão de branch ou encerramento de issue.

## Comece aqui — instruções para o próximo agente

1. Use o checkout isolado indicado abaixo ou uma cópia limpa do `origin/dev`
   atual. Confira `git status --short`, HEAD e o tip remoto antes de editar.
   O checkout raiz deste projeto e o checkout Windows com sufixo `_dev`
   contêm trabalho anterior e estão em estados diferentes.
2. Leia `frontend/e2e/railway-wave2.spec.js` e
   `frontend/e2e/support/railway-fixture.js`. Confirme que o workspace de teste
   ainda existe, contém `[E2E]` na descrição e aparece entre os 20 mais recentes.
   Comece pela execução isolada abaixo; ela ainda **não foi executada**.
3. Se o caso 11 falhar, preserve o trace, identifique o sintoma e construa um
   repro curto no seam público antes de corrigir. Use as skills `diagnosing-bugs`
   e `tdd` disponíveis no projeto. Depois do repro verde, rode os testes afetados,
   publique em `dev`, confirme Railway no SHA exato e repita somente o caso afetado.
4. Avance aos casos 12, 13 e 14, um por vez, após fechar o anterior. Registre
   resultado, SHA e evidência de cada caso no
   [handoff vivo](wave2-e2e-bugfix-live-handoff.md). As seções antigas desse
   documento são histórico; consulte-as quando o sintoma exigir, sem retomar
   automaticamente os antigos itens chamados “próximo passo”.
5. Com os casos 10–14 verdes, congele o SHA, rode as suítes locais focadas,
   faça o único passe independente Standards + Spec previsto e entregue ao
   usuário a checklist de testes locais. A aprovação manual explícita após
   esses testes é o gate para squash, integração/publicação em `main`, fechamento
   das issues Wave 2 com evidência e remoção de `dev`.

Primeiro comando funcional, no próximo contexto, após as verificações acima:

```powershell
Set-Location 'E:/gusta/Antigravity Projects/inteligencia_licitacoes_ia_case10_20260902/frontend'
$env:E2E_BASE_URL='https://frontend-dev-5151.up.railway.app/'
$env:E2E_WORKSPACE_ID='8c887baa-0cf9-4d56-acb5-29351300b6dd'
$env:E2E_ALLOW_WORKSPACE_MUTATION='1'
$env:E2E_KEEP_CONVERSATIONS='1'
npx playwright test e2e/railway-wave2.spec.js --grep '11\. análise profunda' --project=railway-chromium --trace on --output test-results/case11-first-run
```

O caso 11 exige resposta não vazia, de uma a oito chamadas visíveis de
`ler_documento`, trajetória de subagente visível e texto persistido igual ao
mostrado na UI. O modelo e as ferramentas são reais; o caso 10 verde não prova
que a análise profunda funciona. Use uma pasta nova de artefatos nas repetições.
Com `E2E_KEEP_CONVERSATIONS=1`, a fixture preserva a conversa e também pula o
cancelamento do teardown; se falhar com turno ativo, registre seus IDs e encerre
somente esse turno de teste pela API pública antes de repetir.

## Git e cópia de trabalho

- `origin/dev` conferido antes desta atualização documental:
  `98c6e775739d64f5aa08ce1f4139eb6f7d1b66fa`; checkout local limpo no mesmo SHA.
- `origin/main` conferido: `cb79a0ee483211e13abff95242df30c8390c188d`.
- SHA de produto testado e publicado em `dev`:
  `01eeaf6132045aa3cc8a1b3e9dc9cbffe48abac1`
  (`fix: keep accepted checkpoints closed during chat replay`).
- Base encontrada ao retomar: `c471f9ea1473f481e78d626e800d93c5b3bedf9f`,
  já publicada com a idempotência de decisões AGY implementada.
- Checkout desta retomada:
  `E:/gusta/Antigravity Projects/inteligencia_licitacoes_ia_case10_20260902`.
- Branch local: `codex/wave2-case10-checkpoint`; publicação feita por avanço
  normal de `HEAD` para `origin/dev`, sem force-push.
- `98c6e77` registra o primeiro handoff. O diff de `backend` e `frontend` entre
  `01eeaf6` e `98c6e77` é vazio. Esta atualização também é apenas documental;
  consulte `git log -1` para o commit que a publicou.
- Os checkouts Windows anteriores e suas mudanças foram preservados. A cópia
  `/home/gustavo/codex-work/inteligencia_licitacoes_ia-20260901` não está no WSL
  desta máquina. A fila-mestra e o audit não commitados mencionados no contexto
  anterior não foram transferidos nem substituídos.
- Na retomada anterior, `git fetch` encontrou um `bad object` em uma ref interna
  `refs/codex/turn-diffs/checkpoints/...` do repositório Windows compartilhado.
  O checkout e os pushes funcionaram. Se isso impedir nova sincronização, use
  um clone limpo em outra pasta e preserve as refs e os checkouts existentes.

## Causa e correção final

O primeiro E2E desta retomada, em `c471f9e`, falhou com modal genérico visível
depois da resposta. A API já continha `DECISÃO REGISTRADA`, um único checkpoint
e turno `completed`; portanto a retomada backend havia funcionado.

Ao receber texto no SSE, o adapter recalculava a atividade inteira e tratava
novamente o checkpoint histórico como pendente. Isso mudava `analysisStatus`
para `checkpoint` após a aceitação e abria o modal com os textos default.
Além disso, o reload restaurava qualquer checkpoint histórico sem verificar
seu turno durável, e descartava o status legítimo `waiting_for_input`.

O adapter agora resolve a atividade local do checkpoint aceito, retoma seu
turno local e só restaura perguntas pertencentes a turnos ainda aguardando
entrada. O E2E também exige modal fechado depois do reload. Nenhum contrato
de agente ou código backend foi alterado neste corte.

## Testes

- Repro pelo hook real e HTTP/SSE simulado: vermelho (`checkpoint` em vez de
  `analisando`) antes da correção; verde depois.
- Hidratação de turnos `completed`, `stopped`, `running` e `waiting_for_input`:
  quatro cenários vermelhos antes da correção; verdes depois. O último prova
  que uma pergunta ainda pendente continua sendo restaurada.
- `npx vitest run src/adapters/MaestroRuntimeAdapter.test.js src/components/AgentChatWindow.test.jsx src/components/ReasoningAccordion.test.jsx`:
  **65 passed**.
- `npm run build`: verde. `git diff --check`: limpo.
- Baseline backend de `c471f9e`, registrado pelo agente anterior, não repetido
  nesta retomada: `55 passed, 5 skipped, 1 deselected`.

Execução E2E verde, a partir de `frontend` no checkout acima:

```powershell
$env:E2E_BASE_URL='https://frontend-dev-5151.up.railway.app/'
$env:E2E_WORKSPACE_ID='8c887baa-0cf9-4d56-acb5-29351300b6dd'
$env:E2E_ALLOW_WORKSPACE_MUTATION='1'
$env:E2E_KEEP_CONVERSATIONS='1'
npx playwright test e2e/railway-wave2.spec.js --grep '10\. checkpoint' --project=railway-chromium --trace on --output test-results/case10-01eeaf6
```

## Evidência Railway

Na conferência de 07:46 BRT, ambos os deploys do commit documental `98c6e77`
também estavam em `SUCCESS`:
[frontend](https://railway.com/project/7c3d5110-4b24-46f5-b80f-dcefd175b915/service/fa18b42a-addf-4e80-a680-7fded595f652?id=6ea9183c-22e1-4613-8f00-a6a5981517a8&environmentId=f2d6e1e7-fc8a-46a8-b0a2-4ab6b316a369) e
[backend](https://railway.com/project/7c3d5110-4b24-46f5-b80f-dcefd175b915/service/a0583175-4721-4642-b1b8-c3b0213e602b?id=f8d596af-83e3-4a2b-8aca-a1b044910b74&environmentId=f2d6e1e7-fc8a-46a8-b0a2-4ab6b316a369).
O E2E abaixo foi executado em `01eeaf6`; a atualização deste documento não
reexecutou testes nem iniciou os casos 11–14.

Ambos os status GitHub do SHA `01eeaf6` retornaram `success` antes do E2E:

- [Frontend SUCCESS](https://railway.com/project/7c3d5110-4b24-46f5-b80f-dcefd175b915/service/fa18b42a-addf-4e80-a680-7fded595f652?id=b74b1d8a-4d87-46fd-8861-bc1e2e5eeef5&environmentId=f2d6e1e7-fc8a-46a8-b0a2-4ab6b316a369).
- [Backend SUCCESS](https://railway.com/project/7c3d5110-4b24-46f5-b80f-dcefd175b915/service/a0583175-4721-4642-b1b8-c3b0213e602b?id=b5a5b091-fd3c-42ce-9fbc-0a2f43d7b44f&environmentId=f2d6e1e7-fc8a-46a8-b0a2-4ab6b316a369).

Conversa verde preservada: `20328698-eb1d-48f5-9cf7-92a0c58f8474`.
Turno: `7e98348ea73e4f45b56259f7803e8bb9`.
Checkpoint: `input-865c3de5a79044e58b59b2eed7ab164f`, pergunta `Qual prioridade?`,
duas opções: `Rapidez` e `Precisão`. A primeira foi selecionada; POST `/input`
retornou 200 e `accepted`. O histórico público contém exatamente um usuário e
um assistente, cuja resposta é `DECISÃO REGISTRADA` e cujo `turn_id` é o mesmo.
A projeção pública confirma `outcome_status=completed`, concluído às
`2026-09-02T07:29:52.47322-03:00`.

Trace verde local (ignorado pelo Git):
`frontend/test-results/case10-01eeaf6/railway-wave2-Railway-Wave-f1b09-ma-o-mesmo-turno-e-persiste-railway-chromium/trace.zip`.

Conversa vermelha anterior também preservada:
`035fcd7a-5182-4377-9406-8e310e4b53f1`; seu trace/screenshot ficam em
`frontend/test-results/e2e-artifacts/railway-wave2-Railway-Wave-f1b09-ma-o-mesmo-turno-e-persiste-railway-chromium/`.

## Fila posterior à Wave 2

O objetivo posterior informado pelo usuário é zerar as issues abertas do
repositório, com evidência para cada encerramento. As 27 issues eram a contagem
do handoff anterior, não uma contagem reconferida nesta atualização.

Ao retomar essa fila, recupere da cópia Linux anterior os arquivos
`docs/handoffs/repository-open-issues-closure-plan.md` e
`docs/research/agy-sdk-usage-audit-2026-09.md`: ambos continuam ausentes deste
checkout. Isso não impede iniciar o caso 11. Preserve esses documentos do
usuário e reconcilie a fila com o GitHub atual antes de trabalhar nela.

Esta conversa apenas preparou a passagem. A execução das instruções de retomada
pertence ao próximo agente.
