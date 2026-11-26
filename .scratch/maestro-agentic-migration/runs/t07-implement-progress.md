# T07 IMPLEMENT — progresso e evidências

- Modelo efetivo: `chatgpt-web/gpt-5.6-sol`, esforço `high`, conforme seleção original confirmada pela usuária. A metadata acessível ao turno não expôs esse identificador; segui a seleção original sem trocar modelo.
- Worktree: `C:\Users\gusta\.codex\worktrees\maestro-t07-ui\inteligencia_licitacoes_ia`.
- Branch: `codex/maestro-t07-ui`.
- Base recebida após cherry-pick X1: `926dd2c9f360ce775997abe44bc0fe2b62817517`.
- Commit da implementação T07: `f362e0e179029befc95fdf11467d4af8ccba5735`. O registro final de evidências é um commit documental subsequente.

## Implementação

`MaestroThreadListItem` agora aguarda a Promise já existente de `threadListItem.rename`. Só fecha o editor após sucesso; ao falhar, mantém o título persistido anterior, conserva o rascunho no editor e mostra a mensagem em `role=alert`. Enquanto a persistência está em curso, desabilita o campo e o botão para impedir envio duplicado. A única operação de persistência continua sendo `WorkspaceStore.renameThread`, chamada pelo adapter remoto do runtime.

A fixture do E2E de atividade agora envia `activity_id` público por execução (mesmo ID entre início/resultado e IDs distintos para execuções distintas), como exige X1. O cenário anterior usava apenas `step_id` interno sem `activity_id` e esperava deduplicação que o contrato público não permite inferir.

## TDD e validação

- Caracterização inicial: 62 testes passaram em 4 arquivos de UI, composer, trajetórias e switcher.
- RED real: o teste novo falhou antes da mudança porque o campo sumia enquanto a Promise de rename ainda estava pendente.
- GREEN: testes focais do switcher passaram, 7/7, cobrindo persistência pendente/sucesso, rejeição, erro visível, título anterior e editor preservado.
- E2E `npx playwright test e2e/maestro-assistant-ui.spec.js`: 21/21 passaram. Houve uma falha inicial no cenário de atividade por fixture sem `activity_id`; o caso isolado reproduziu a inconsistência da fixture e passou depois de alinhá-la ao contrato X1.
- Suíte completa `npm test`: 493/493 em 41 arquivos.
- `npm run build`: passou; permanece o aviso existente de chunk JS acima de 500 kB.
- `npm run lint`: passou com warnings preexistentes em outros arquivos; nenhum warning nos arquivos alterados.
- `git diff --check`: passou.
- QA visual Playwright: ambas variantes em 1440px; `current` e `assistant` em 390px e 320px; telas renderizadas incluem thread switcher, mensagens, atividade, referências e composer único. Capturas ficam em `frontend/test-results/e2e-artifacts/` (saída local ignorada pelo Git).

## Escopo, documentação e limites

- Nenhuma primitive nativa de queue ativada; nenhum código de T06/T08/T09, ferramentas da conversa, banco real, provider pago ou Railway acessado.
- Referências, @, slash, HITL, investigação, trajetórias, inspector e fallback Tool UI foram cobertos pela caracterização/E2E existentes; IME e integrações externas reais não foram testados nesta execução.
- Fixtures e QA local não são evidência de inspeção de workspace real. A matriz usa servidor E2E local e dados sintéticos.
- Dispensa documental: os documentos existentes continuam corretos; este slice não cria seam nem altera o contrato de domínio, só passa a respeitar a Promise já exposta pelo runtime. Este registro guarda a implementação e as evidências exigidas.
- A implementação original foi encerrada antes do review; o FIX visual autorizado após a revisão está registrado abaixo. PR, push, merge e ticket seguinte não foram iniciados.

## FIX visual pós-review

- Alteração mínima na fixture de `frontend/e2e/maestro-assistant-ui.spec.js`: a resposta de `/activity` agora declara explicitamente `has_more: false` e `next_cursor: null` junto de `activity`/`turns`, representando uma página completa. Nenhum código de produção, layout ou política de paginação foi alterado.
- Evidência pré-fix: `npx playwright test e2e/maestro-assistant-ui.spec.js -g "visual QA matrix"` passou 2/2, e a captura `qa-current-activity.png` exibiu o aviso amarelo de histórico potencialmente incompleto. A matriz já existente não falhava por esse texto, por isso a captura foi usada como caracterização visual.
- Evidência pós-fix: o mesmo comando passou 2/2; as capturas `qa-current-activity.png` e `qa-assistant-activity.png`, em `frontend/test-results/e2e-artifacts/`, não exibem mais o aviso. As capturas são artefatos locais ignorados pelo Git.
- Regressão do spec completo: `npx playwright test e2e/maestro-assistant-ui.spec.js` passou 21/21.
- `git diff --check`: passou no estado final do FIX.
- Limites mantidos: nenhum teste artificial foi criado; nenhum agente/review automático, T06/T09, integração/merge, push, deploy, Railway, banco do usuário ou provider pago foi usado. `t07-review-sol56.md` não foi editado.
- FIX encerrado para retorno à conversa principal; o próximo passo fica a cargo dela.
