# LocalRuntime — fila pública e comparação com X3

Data: 2026-11-28. Experimento local não commitado na branch
`codex/maestro-local-runtime-substitution`, sobre X3
`8f3a87ab9fca3603a5e991165759e197f58b6c5f`.
Esta evidência complementa os relatórios anteriores, sem substituir seus resultados históricos.

## Navegação real entre workspaces

O MESMO cenário Playwright foi executado contra o frontend X3 original,
servido na porta 5184, e contra a candidata na porta 5183.
Ambos desmontam a página ao trocar workspace, abortam a conexão local e,
ao retornar antes da persistência final simulada, exibem só o histórico HTTP.
O teste diagnóstico passou nos dois porque afirma esse comportamento observado;
isso não constitui aprovação funcional da perda do parcial.

O `key={currentWorkspace?.id}` de WorkspacePage e o cleanup de stream já
existem no X3. Logo, esse efeito NÃO é regressão introduzida pelo LocalRuntime.
Não alteramos a arquitetura global de navegação para corrigir um limite da base.
Os hosts por workspace só retêm a execução enquanto seu pai permanece montado.

## Fila visível sem outro mecanismo

Reproduzimos a falha no navegador: B era admitida e recuperada como pausada,
mas não havia representação visual. Acrescentada expectativa pública de texto
visível em “Mensagens pendentes”, o teste falhou antes da mudança.

A correção apresenta `MessageQueueController.adapter.items`, observando
`subscribe` com React `useSyncExternalStore`. Não copia itens para outro estado,
não modifica a fila, não cria scheduler, writer, schema ou polling.
O backend e o único controlador `createMessageQueue` existente mantêm admissão,
pausa, readiness e dispatch. A lista desaparece quando não há itens pendentes.

Os primitives de fila instalados consultam `composer.queue`, a fila INTERNA
do LocalRuntime, desabilitada nesta composição. Não aceitam itens externos como
prop. LocalRuntimeOptions não oferece injeção desse controlador externo.
Um provider/cliente espelhando a interface composer seria mais cola que a lista
somente de leitura. Por isso usamos apresentação simples e as APIs públicas do
controlador existente, sem fingir que ativamos a fila interna da biblioteca.

Texto é extraído das partes públicas `type: text`; a lista não acrescenta
ações de editar/remover nem indicação inventada de pausa. “Na fila” indica
pendência, não execução. Usa variáveis do tema e não reutiliza a classe de dicas
que o CSS oculta quando o teclado mobile abre.

Contratos conferidos na instalação fixada: assistant-ui/react 0.15.37,
core 0.3.37; `runtime/queue/message-queue.ts`,
`react/primitives/composer/ComposerQueue.tsx` e LocalRuntimeOptions.

## Verificação

- Playwright Chromium real, frontend real e HTTP/SSE interceptados. Sem backend,
  AGY, provider real, banco ou Railway nesta rodada.
- Comparação X3: `E2E_BASE_URL=http://127.0.0.1:5184`, teste
  `navegar para outro workspace`: **1 passou**, diagnóstico descrito acima.
- RED: candidata porta 5183, teste `fila|enfileira|pausada`: **1 falhou**,
  texto B ausente; GREEN após correção: **1 passou**.
- Rodada integral de navegador: **4 passaram**, incluindo diagnóstico de
  workspace. B visível durante A e após reload; CANCEL preserva B; novo envio C
  libera B antes de C; ao terminar, a lista de pendentes some.
- Visibilidade de B também verificada em viewport 390 × 844. Não é teste
  de teclado virtual real nem revisão visual completa das duas variantes.
- Vitest: `maestroLocalRuntimeSubstitution`, `AgentChatWindow`, `ChatComposer`:
  **58 passaram**. Quatro testes usam React/runtime/HTTP controlado; demais
  conservam os mocks dessas suítes. AbortError esperado no cleanup/cancel.
- Build passou; aviso de bundle grande. Oxlint exit 0 com **10 warnings**
  no adapter experimental, já presentes antes deste ajuste. Diff check passou.
- Evidências preservadas sob `.scratch/maestro-agentic-migration/`:
  `local-runtime-browser-validation/{x3-workspace-comparison,queue-visibility-green,queue-and-baseline-final,queue-final-mobile}`.

O reload final carrega respostas B/C colocadas na fixture pelo teste: não prova
gravação real. Nada valida aqui o histórico real do elevador, backend/HITL,
child completo, política de erros ou todos os testes antigos do adapter.

## Saldo e decisão

Saldo de TODO o patch produtivo contra X3, incluindo o host novo untracked:
**+160 / −424 = −264 linhas**, em sete arquivos. Testes e docs separados;
backend, CSS, dependências e lockfiles inalterados. A lista pendente custa
17 linhas líquidas além do recorte anterior de −281.

O experimento agora remove responsabilidade própria de armazenamento/projeção
de mensagens para o runtime nativo e mantém visibilidade básica da fila,
sem restaurar snapshots/mensagens no Zustand. É evidência favorável ao desenho,
não aceite da migração integral. Ainda requer cobertura dos contratos restantes
antes de substituir X3. Nenhum commit, push, merge ou deploy nesta rodada.
