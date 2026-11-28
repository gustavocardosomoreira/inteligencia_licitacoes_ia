# Validação de LocalRuntime no navegador — resultado

> Adendo posterior da conversa principal: [comparação X3 e correção da fila](2026-11-28-maestro-local-runtime-queue-and-baseline.md).
> O relato abaixo preserva a observação original. A navegação foi depois reproduzida
> também no X3, e a apresentação da fila foi corrigida na candidata.

Data: 2026-11-28. Escopo: validação exploratória client-side da candidata, sem implementação ou correções.

## Base e fingerprint

- Worktree: `C:/Users/gusta/.codex/worktrees/maestro-local-runtime-substitution/inteligencia_licitacoes_ia`.
- Branch `codex/maestro-local-runtime-substitution`; HEAD antes/depois: `8f3a87ab9fca3603a5e991165759e197f58b6c5f`.
- O patch candidato pré-existente permaneceu intacto. Fingerprint atual dos sete arquivos de fonte/teste do candidato: `.scratch/maestro-agentic-migration/local-runtime-browser-validation/candidate-patch-fingerprint.json` (SHA-256 `3d955fbae11617773017f2508841f062d440702d23a63f07926280e5b6033584`). O manifesto histórico `substitution-file-hashes.json` foi preservado.
- Novo teste exploratório: `frontend/e2e/maestro-local-runtime-validation.spec.js` (SHA-256 `d9c1949f39b38c87eb0c8c8389df9961a657e9ab0fc94834b4631d556eed0e56`).

## Ambiente e execução

- Frontend real servido por Vite `8.1.4`; Chromium real `151.0.7922.34`; Playwright `1.62.1`; dependências já instaladas na worktree.
- `npm run dev -- --host 127.0.0.1 --port 5173`.
- `$env:E2E_BASE_URL='http://127.0.0.1:5173'; npx playwright test e2e/maestro-local-runtime-validation.spec.js --project=railway-chromium --reporter=list` (cwd `frontend`). Resultado final: **4 passed, 0 failed, 25.5 s**.
- Página, componentes React, hook/adapters e assistant-ui/LocalRuntime são reais. APIs foram interceptadas por fixtures Playwright; `/chat/stream` usou `ReadableStream` controlado no browser. Não foi instanciado miniapp nem runtime substituto.
- **Não é backend live:** nenhum backend, AGY/provider, DB ou Railway foi iniciado/consultado. Nenhuma chamada paga, migration, dado de usuário ou credencial foi usada. O teste não prova execução nem persistência real no backend.

## Cenários e resultado

| Cenário | Resultado observado |
|---|---|
| Abrir chat e carregar histórico persistido | PASSOU: LocalRuntime carregou mensagens retornadas pelo endpoint HTTP fixture. |
| Selecionar `@candidate-37` e enviar | PASSOU: composer real enviou `candidate_ids: [37]`, referência textual e `conversation_id` correto ao stream interceptado. |
| Trocar conversa durante A e voltar | PASSOU: stream não abortou e o parcial de A reapareceu ao retornar. |
| Fila B enquanto A roda | **FALHOU em visibilidade:** POST de admissão B ocorreu, mas B não apareceu na conversa/composer enquanto A rodava. Confirmado no DOM e screenshot. |
| Cancelar A e manter B pausada | PASSOU no cliente/fixture: cancelamento solicitado e estado retornado como `stopped`, pronto para próxima execução; B permaneceu pendente. |
| Reload com B pausada | PASSOU quanto à recuperação/pausa: GET da fila ocorreu após reload e B não foi despachada automaticamente. **B continuou sem representação visual.** |
| Enviar NORMAL C após reload | PASSOU: a fila despachou B antes de C, na ordem esperada, quando a fixture indicou readiness. |
| Reload após respostas finais B/C | PASSOU no cliente: histórico retornado pela fixture foi carregado e exibiu ambas as respostas. O teste atualizou a fixture para simular persistência; não valida gravação real no servidor. |
| Trocar workspace durante A e voltar | **FALHOU funcionalmente no browser:** o stream local foi abortado ao trocar workspace; ao voltar, o parcial de A não reapareceu, somente o histórico retornado pela fixture. |

## Falhas e impacto

- **Fila pendente invisível:** a admissão durável funciona no caminho exercitado, mas a fila externa não aparece na UI do LocalRuntime. Compatível com `unstable_enableMessageQueue: false`/capability `queue: false` já registrado nos testes de integração. Impacto: usuário não consegue inspecionar visualmente B enquanto A executa ou após reload, embora B possa ser retomada e executada antes de C.
- **Troca de workspace aborta o stream:** no app real, `App.jsx` remonta `WorkspacePage` por `key={currentWorkspace?.id}`; isso desmonta `AgentChatWindow` e seu `MaestroWorkspaceRuntimes`. A conexão HTTP local foi abortada. Ao retornar, o novo runtime só carregou o histórico da fixture. Isso contradiz a retenção observada ao trocar conversas dentro do mesmo workspace. O teste não determina se um backend real continua e persiste a execução após desconexão; esse efeito permanece desconhecido.
- `AbortError` apareceu no log do Vite nos cenários de cancelamento/troca de workspace, em consequência dos aborts observados. Não foi tratado como falha ambiental.
- Uma execução intermediária do teste teve apenas falhas do próprio harness (seletor Playwright ambíguo e promessa de `page.evaluate` durante a troca de workspace); foram ajustadas no arquivo exploratório. A execução final integral passou 4/4.

## Evidências visuais

Todas em `.scratch/maestro-agentic-migration/local-runtime-browser-validation/`:

- `persisted-history-and-reference-send.png`
- `conversation-a-stream-before-switch.png`, `conversation-a-second-selected.png`, `conversation-a-after-return-partial-retained.png`
- `queue-b-while-a-runs.png`, `queue-b-after-reload-paused.png`
- `history-after-final-response-reload.png`
- `workspace-a-stream-before-navigation.png`, `workspace-a-after-return-partial-lost.png`

## Limites e conclusão

- Cobertura real de browser/frontend/hook/library com HTTP interceptado; **não** avaliação live de backend, AGY, provider, banco ou Railway.
- A navegação entre conversas no mesmo workspace preservou o parcial no cenário testado. A navegação entre workspaces desmontou o host e abortou o stream. A fila retomou B antes de C, mas permaneceu invisível.
- São duas lacunas funcionais observadas que impedem declarar paridade visual/operacional completa. Não atribuo prioridade sem análise de produto/severidade adicional.
- Não alterei código produtivo, SDK, pins, lockfiles, fixtures existentes, testes existentes, plano ou tickets. Sem commit, push, merge, deploy ou alteração de dados.
