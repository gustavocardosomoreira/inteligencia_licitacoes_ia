# T09 IMPLEMENT — candidata X3 composta

- Modelo selecionado pela criação da tarefa: `GPT-5.6 Sol (Web)`, esforço `high`.
- Worktree: `C:\Users\gusta\.codex\worktrees\maestro-t09-queue\inteligencia_licitacoes_ia`.
- Branch: `codex/maestro-t09-queue`.
- Base fixa: T07/X1 `361e61d01001c34fcdc2c6e1993805656d4f50dc` + T08 feature `b75e23420e9cc3cd62a7be400056913d117ee647` + T08 FIX `8b012fa6c10326b52d070bf97499a968dfba195c`, já compostos localmente em `81b1421` e `dd0ecaa`.

## Implementação

O corte T09 usa `createMessageQueue` do assistant-ui como único owner de scheduling/drain no browser. A fila é uma por thread/conversa, NORMAL usa `steer:false`, e o backend não agenda nem drena pendências. A admissão NORMAL é persistida primeiro no ledger `WorkspaceTurnSteering`, incluindo envelope estruturado, refs, `client_message_id`, identidade, ordem e estado de pausa; a Message Queue recebe a admissão somente depois do POST durável.

CANCEL pausa as NORMAL pendentes no backend antes de cancelar a chamada ativa e a notificação nativa de cancelamento mantém a fila browser pausada. Readiness T08 só chama `notifyIdle` após consumer/finalização/cleanup e lease release; o término de A, sozinho, não libera B após CANCEL. A próxima NORMAL C é a única operação que reativa a fila e a fila nativa entrega B antes de C. HITL permanece em `/input` e não toca na fila.

Reload/reabertura recupera as admissões duráveis, seus envelopes e o estado pausado, reidratando cada `client_message_id` uma vez. O vínculo do root consumido marca apenas a admissão correspondente como aplicada. Retry idempotente continua equivalente mesmo se o turno bloqueador já mudou; o `turn_id` original permanece como fato histórico da admissão. A coluna opcional `envelope_json` foi adicionada por migração aditiva `f181b2c3d4e5`, encadeada após T08 (`f180a1b2c3d4`).

O scheduler same-root foi removido de `TurnControl`, `WorkspaceAgentRuntime` e dos finalizadores HTTP: não existem mais `queue_steering`, `drain_steering`, reinjeção de prompt, promoção para successor ou continuação disparada por steering. O endpoint legado `/turns/{turn_id}/steering` é um tombstone HTTP 410 para clientes obsoletos. O ledger histórico permanece legível.

## TDD e validação local

- Caracterização/contrato da persistência T09: FIFO, envelope, pausa, C reativando B antes de C, replay idempotente, consumo por root, história legada e proteção contra downgrade de estado.
- Testes HTTP T09: admissão sem segundo root/scheduler, CANCEL durável, A/B/C, reload e HITL sem reativação.
- Frontend X3: matriz nativa cobre NORMAL durante A, CANCEL com B pausada, C liberando B antes de C, B/C/D FIFO com refs/IDs, reload de B pausada e HITL separado.
- Regressões de lifecycle: cancelamento na exaustão normal e por `CancelledError` não inicia nova continuação de síntese, `agent.chat` ou tool.
- RED adicional encontrado durante a revisão: replay idempotente da mesma NORMAL falhava se o blocking turn já tivesse mudado; GREEN após retirar `turn_id` da equivalência idempotente e preservar o turno original como histórico.
- Backend focado após o corte: `88 passed, 5 skipped` em queue/ledger/lifecycle/modular-refactor/workspace endpoints antes do ajuste idempotente final; os casos idempotentes finais passaram `2/2`.
- Validação backend final após os ajustes idempotente e do tombstone autenticado: `84 passed, 5 skipped` em queue/ledger/migration/modular-refactor/workspace endpoints. A matriz de lifecycle/AGY já estava coberta pelo passe anterior de `88 passed, 5 skipped` e não foi alterada depois.
- Migração T09: `3/3`, incluindo upgrade `f180 -> f181` e downgrade `f181 -> f180` em SQLite temporário isolado.
- Frontend: `191/191` em 5 arquivos (adapter, AgentChatWindow, WorkspacePage, ChatComposer e MaestroThreadSwitcher); o adapter T09 está incluído nessa execução.
- Busca estática de produção não encontrou scheduler/drain same-root ativo; a única rota `/steering` restante é o tombstone 410.

## Gates pendentes e limites

- **Pendente:** gate de concorrência com dois clientes + lease/DB real (Postgres). Os testes locais/fakes não substituem essa prova.
- **Pendente:** avaliação comportamental focal com Maestro/provider real, verificando que uma NORMAL enfileirada chega ao novo root com instrução e refs identificáveis e captura imutável pelo fluxo de avaliação.
- Não foram usados Railway, deploy, banco persistente do usuário nem provider pago. A única prova de migração usou SQLite temporário isolado.
- T11/post-tool shims e T06 permanecem fora deste branch. Nenhum review/FIX posterior, integração em outra branch, push ou merge faz parte desta execução.
