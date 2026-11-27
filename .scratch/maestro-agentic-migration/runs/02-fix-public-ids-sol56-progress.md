# T04 FIX — IDs públicos de activity

- Data: 2026-11-25
- Branch: `codex/maestro-assistant-ui`
- Worktree: `C:/Users/gusta/.codex/worktrees/maestro-assistant-ui/inteligencia_licitacoes_ia`
- Base fixa/HEAD inicial: `5d54055630eab7326e43359f3c84dc2ffc19eb11`
Escopo: somente o P2 SPEC do T04. Nenhum subagente foi aberto.

## Decisão e implementação

O SDK `step_id` (`agy:{trajectory}:{index}`) continua sendo produzido e persistido
internamente para correlação/deduplicação. A projeção pública passa a usar a identidade
de domínio já existente: `activity_id` no SSE e `id` no GET de activity.

- `public_agent_event_payload` não emite mais `step_id` para `tool_call`/`tool_result`.
- O payload SSE de `/chat/stream` mantém `activity_id`, sequência e atribuição da
  trajetória, sem copiar `activity_row.step_id`.
- `serialize_activity` mantém o ID da linha, omite `step_id` e não altera a linha persistida.
- `updateThreadActivity` agrupa pela identidade estável da activity. Deltas da mesma
  activity e o par tool start/result reconciliam; chamadas separadas da mesma tool
  permanecem distintas. O fallback `step_id` do adapter continua disponível para
  compatibilidade de entradas antigas, mas deixa de definir a identidade nova.

Sem schema/migração, registry/cache/serviço novo, hash/wrapper adicional, alteração de
IDs persistidos, reescrita de histórico, reasoning novo persistido ou execução de tool
no browser. A projeção allowlist, `providerExecuted`, IDs de trajetória e atribuição
child verified/unverified, HITL e modo verboso permanecem nos caminhos existentes.

## TDD e validação

**RED antes do código:**

- Backend: 6 falhas focais demonstraram `step_id` na projeção SSE/GET/helper e ausência
  de ocultação do identificador interno na serialização.
- Frontend: o teste do adapter falhou porque, sem `step_id`, os deltas de reasoning
  da mesma `activity_id` apareciam como duas activities.

**GREEN após a alteração mínima:**

- `python -m pytest -q tests/test_turn_activity.py tests/test_workspace_trajectories.py`
  — **31 passed**.
- `python -m pytest -q tests/test_workspace_endpoints.py::test_get_workspace_activity_returns_only_safe_ordered_projection tests/test_workspace_endpoints.py::test_workspace_chat_stream_preserves_thinking_steps_around_a_tool tests/test_workspace_endpoints.py::test_workspace_chat_stream_projects_agy_events_as_sse`
  — **4 passed**.
- `npm test -- src/adapters/MaestroRuntimeAdapter.test.js` — **91 passed**.
- `npm test -- src/components/AgentChatWindow.trajectories.test.jsx` — **4 passed**.
- `npm run lint -- src/adapters/MaestroRuntimeAdapter.js` — executado; dois avisos preexistentes
  de hooks em outras linhas do adapter (1065 e 1319), sem erro.
- `npm run build` — aprovado; Vite emitiu aviso de chunk acima de 500 kB.
- `python -m compileall -q app/services/turn_activity.py app/api/workspace_endpoints.py`
  e `git diff --check` — aprovados.

O comando `pytest` disponível no PATH chama Python 3.12, cujo ambiente local não tem
metadados da distribuição `google-antigravity` e não expõe `AgentBehavior`; seis testes
de runtime falharam por esse motivo. A validação backend foi repetida com o Python 3.14
instalado (`python -m pytest`), que contém o SDK 0.1.23/`AgentBehavior`; as 31 provas
de activity/trajectory passaram. Não foi alterado nenhum ambiente ou pacote.

## Arquivos próprios

- `backend/app/services/turn_activity.py`
- `backend/app/api/workspace_endpoints.py`
- `frontend/src/adapters/MaestroRuntimeAdapter.js`
- `backend/tests/test_turn_activity.py`
- `backend/tests/test_workspace_endpoints.py`
- `frontend/src/adapters/MaestroRuntimeAdapter.test.js`
- `.scratch/maestro-agentic-migration/issues/02-atividade-ordenada-sem-thoughts-duplicado.md`
- este registro de progresso.

## Contrato para integração futura com T05

T05 está em checkout separado e toca serializer/adapter. A integração coordenada deve
preservar: `serialize_activity` expõe `id` sem `step_id`; SSE expõe `activity_id` sem
`step_id`; o adapter reconcilia live e reload pela identidade de activity; tool start/result
da mesma activity atualizam uma linha, enquanto chamadas distintas da mesma ferramenta
continuam distintas. Nenhum arquivo/commit de T05 foi copiado ou integrado.

## Limites e encerramento

Não rodei a suíte backend integral nem repeti os gates amplos já registrados na base T04.
Não houve browser real, provider pago, DB/histórico real, workspace elevador, Railway,
push, merge, deploy ou revisão independente. A spec canônica r9 já cobre o contrato;
as docstrings e o ticket registram a mudança sem nova spec/ADR.

FIX concluído. Parar aqui: sem REVIEW, novo FIX, próximo ticket ou integração automática.
