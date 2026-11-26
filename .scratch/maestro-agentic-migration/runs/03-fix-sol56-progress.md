# T05 FIX — GPT-5.6 Sol Web High

## Checkpoint inicial — 2026-11-25

- Autorização humana vigente: corrigir somente o P2 de restauração HITL com `has_more` ausente/null, se reproduzido por teste legítimo, e simplificar os dois mapas single-flight redundantes com caracterização/paridade.
- Exclusões explícitas: não alterar desempate por ID; não tocar outros tickets, branches, worktrees, manifesto, status global ou handoff do coordenador; não abrir subagentes; não integrar T04; sem push, `main`, Railway, deploy, banco de usuário, provider pago, reset ou clean.
- Modelo/effort: coordenação atestou nos metadados primários do rollout `model='chatgpt-web/gpt-5.6-sol'`, `effort='high'`, turno `01a21580-bef3-7a63-8cae-c04f566c5024`. Aceito o atestado direto da coordenação como cumprimento do gate.
- Checkout: `C:/Users/gusta/.codex/worktrees/maestro-t05-history/inteligencia_licitacoes_ia`; branch `codex/maestro-t05-history`.
- Base/HEAD inicial: `f36a6e3bebd6efee987ad1179bb925e15c2fca30` (idênticos).
- Skills e referências lidas: `implement`, `tdd`, `codebase-design`, `AGENTS.md`, `.agents/AGENTS.md`, ticket T05, parecer `.scratch/maestro-agentic-migration/runs/03-review-sol56.md`, `ORCHESTRATION.md`, handoff atual no checkout de integração, `CONTEXT.md` e ADR-007.
- Interfaces de teste autorizadas pelo ticket: hook público `useMaestroRuntimeAdapter`/`loadMoreActivity` com HTTP de leitura simulado; não será criada seam nova.
- Estado inicial do checkout: somente os artefatos não rastreados preexistentes `.scratch/maestro-agentic-migration/`, `docs/architecture/maestro_agentic_architecture_audit_spec.md` e `docs/architecture/maestro_agentic_migration_tickets.md`; preservá-los fora do commit.
- Nenhum código ou teste alterado neste checkpoint. Próximo passo: reproduzir o P2 no seam do adapter e caracterizar concorrência single-flight antes da simplificação.

## Execução e validação — 2026-11-25

- **P2 RED real:** no hook público `useMaestroRuntimeAdapter`, respostas HTTP legadas contendo um checkpoint antigo com `has_more` ausente e com `has_more: null` restauravam `checkpointData` e `analysisStatus: checkpoint`. Quatro variantes falharam antes da correção: as duas respostas reabriam o checkpoint antigo e sobrescreviam um checkpoint live preexistente.
- **P2 GREEN:** `canRestoreCheckpoint` agora exige `hasMore === false`. Com metadado ausente/null, a hidratação deixa `checkpointData` e `analysisStatus` intactos; portanto não reabre checkpoint histórico e não substitui o checkpoint live. O teste preexistente de restauração legítima declara `has_more: false`, como exige a confirmação positiva de fim.
- **P3 caracterização/paridade:** antes de remover o mapa interno, duas chamadas concorrentes a `loadMoreActivity` já compartilhavam a mesma Promise e geravam uma única requisição HTTP. Após a simplificação, a caracterização continua verde. `activityHistoryLoadsRef` é a única fonte single-flight e segue protegendo o efeito de montagem; `fetchActivityHistoryPage` tem um único caller (`loadActivityHistory`). Não foi criado wrapper ou seam novo.
- **Regressões verificadas:** a suíte inteira `frontend/src/adapters/MaestroRuntimeAdapter.test.js` passou com 103/103. Isso inclui continuação paginada/live, erro e retry, preservação do histórico existente, cursor rejeitado e restauração HITL na página final.
- **Checks:** build Vite aprovado (aviso existente de chunk >500 kB); Oxlint sem erros e três warnings em linhas preexistentes não alteradas (ref em cleanup, dependência ausente em callback e catch não utilizado); `git diff --check` aprovado.
- **Arquivos de código/teste:** `frontend/src/adapters/MaestroRuntimeAdapter.js` e `frontend/src/adapters/MaestroRuntimeAdapter.test.js`.
- **Documentação própria:** ticket atualizado com evidências, limites e contrato de composição futura X1. Nenhuma mudança à spec/ADR foi necessária porque não houve alteração de interface pública, cursor, paginação ou semântica de erro. Este progresso é o registro próprio da execução.
- **Contrato para X1/T04:** T05 permanece na base `f36a6e3`, sem incorporar T04 `968693d`. Na composição futura, preservar `id`/`activity_id` público e a remoção de `step_id` público no serializer T04, mantendo o fallback de `conversation_id` pelo turno em T05; no adapter, combinar a identidade/dedupe `byActivity` do T04 com o merge paginado/live de T05. Cobertura combinada pendente: A→tool→B, tool repetida com IDs distintos, start/result com mesmo ID, SSE+GET sem `step_id`, página histórica durante live, cursor/retry.
- **Limites:** testes com fixtures e mocks locais; sem DB/elevador real, provider, browser real, PostgreSQL distribuído, Railway ou validação de ambiente implantado. Nenhuma REVIEW, integração, push ou deploy foi iniciada.
