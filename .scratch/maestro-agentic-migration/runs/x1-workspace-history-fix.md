# X1-S01 — descartar resposta de histórico de workspace anterior

Autorização humana: FIX mínimo na conversa principal. Base `f80bd6995033244d64aa4115a4fb57f0a9ef3955`, branch `codex/maestro-x1-integration`.

O teste reproduziu a regressão: após carregar B/default e resolver o corpo pendente de A/default, o checkpoint de A aparecia na atividade de B. RED real: expectativa `['current-activity']` recebia também `old-checkpoint`.

A correção revalida o workspace e o catálogo capturados na leitura e a existência da thread antes de publicar sucesso ou erro, depois dos awaits de fetch e json. Resposta obsoleta retorna false sem mutar o store. Sem camada, scheduler, schema ou persistência novos.

GREEN: 152 testes em MaestroRuntimeAdapter.test.js e AgentChatWindow.test.jsx. Três casos novos cobrem fetch atrasado, json atrasado e rejeição antiga, preservando atividade, turnos, checkpoint, status e metadados de B. Oxlint terminou sem erros, com três avisos preexistentes. `git diff --check` passou. Sem browser visual, backend, DB, provider ou Railway nesta correção.

Documentação proporcional: o contrato de isolamento já estava estabelecido; nenhuma interface pública mudou. Este relatório registra a correção e as evidências, sem criar nova spec. Parecer original X1 preservado. T07 permanece na base anterior e deverá incorporar este FIX antes de retomar; nenhuma nova etapa foi iniciada.
