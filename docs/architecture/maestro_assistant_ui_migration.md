# Maestro — conversa com Assistant UI

Status: implementação na branch `codex/maestro-assistant-ui`, em worktree isolada.
Decisão do usuário: 18/11/2026. Usar mais diretamente a biblioteca, reduzir código
personalizado e fortalecer a interface principal da conversa.

## Escopo

- `ThreadPrimitive.Viewport`, `Messages` e `ScrollToBottom` controlam a lista e
  sua rolagem. `MessagePrimitive.Root` e `Parts` renderizam as mensagens;
  `ActionBarPrimitive.Copy` oferece cópia da resposta original em Markdown.
- `MarkdownTextPrimitive` substitui o renderer manual. GFM preserva tabelas;
  estilos locais da superfície escura corrigem o contraste e oferecem rolagem
  horizontal acessível. Citações documentais continuam sendo extensão do domínio.
- `ComposerPrimitive.Root`, `Input` e `Send` oferecem rascunho no runtime,
  entrada multilinha, envio comum e tratamento de teclado/IME da biblioteca.
- O adaptador converte o formato persistido para o formato da Assistant UI:
  reasoning usa `text`, status fica restrito a mensagens do assistente e a
  identidade do turno é preservada nos metadados. Essa projeção não altera o
  formato persistido do Maestro, que continua carregando o status canônico.
  O transporte continua próprio.

Os componentes do catálogo são composições dos primitives. Este app usa os
primitives diretamente, com CSS local, sem adicionar uma segunda infraestrutura
de estilos para copiar o template completo. Esta é a fronteira de composição
documentada pela biblioteca para layouts específicos.

## Fronteiras após a simplificação estrutural

A conversa ficou dividida por responsabilidade, sem alterar contratos ou
funcionalidades do Maestro:

- `AgentChatWindow` mantém o shell responsivo, abertura/minimização, foco e a
  composição do runtime;
- `MaestroConversation` concentra a thread nativa da Assistant UI, mensagens,
  Markdown, cópia e rolagem;
- `ChatComposer` concentra a composição do `ComposerPrimitive`; autocomplete,
  referências canônicas e steering especial ficam isolados em
  `MaestroComposerExtensions`;
- `MaestroThreadSwitcher` concentra criação, troca, renomeação e exclusão das
  conversas persistidas;
- `MaestroCheckpointDialog` contém somente a apresentação HITL e
  `useMaestroCheckpointController` contém resolução/retomada do checkpoint;
- `MaestroConversationSurface` escolhe entre conversa, índice de investigações,
  inspeção de trajetória e Research Artifact, preservando exatamente as
  superfícies existentes.

Essa separação reduz o número de responsabilidades que compartilham o mesmo
componente. Investigações, trajetórias, artefatos, referências, steering e HITL
continuam com o mesmo comportamento e os mesmos contratos; a refatoração não
removeu nem reinterpretou essas funcionalidades.

## Extensões necessárias

Orientações enviadas durante a execução precisam chegar imediatamente ao
endpoint de steering. O envio padrão da biblioteca bloqueia o composer ocupado;
por isso, apenas esse caminho e o envio de referências canônicas usam o handler
do Maestro. Não há fila local de instruções. A sincronização do snapshot do
stream preserva essas mensagens nos deltas posteriores e na gravação final.

Autocomplete de candidatos/comandos, atividade por turno, filhos verificados,
checkpoints, investigações, artefatos e o shell responsivo continuam compostos
com a conversa. O campo principal permanece endereçado ao Maestro, inclusive
quando há uma pergunta pendente ou uma trajetória em inspeção.

### Prontidão real da execução no servidor

O cancelamento apenas solicita a interrupção (`202`, `cancel_requested` e
`ready_for_next_run: false`). A interface só considera o turno pronto para uma
nova execução quando a projeção pública do turno raiz confirma
`ready_for_next_run: true`, respaldado por `execution_ready_at` persistido.
Status terminal, resposta HTTP, fechamento do SSE ou interrupção local do
stream, isoladamente, não confirmam prontidão.

O servidor grava essa confirmação na mesma transação que libera o lease, depois
de o consumidor terminar, fechar o stream/runtime, persistir a finalização e
remover o controle de execução. A confirmação exige que o consumidor tenha
finalizado, que seu cleanup tenha sido bem-sucedido, que o resultado seja
terminal e que o lease ainda pertença à execução. Falha de cleanup, perda ou
falha de liberação do lease, finalização ausente e recuperação após reinício
mantêm a prontidão falsa. Turnos filhos não recebem essa confirmação.

O campo nullable `execution_ready_at` torna o resultado consultável por outra
requisição ou cliente depois do fechamento do SSE. Sem ele, a alternativa seria
inferir prontidão pela ausência do lease e pelo status terminal; isso também
classificaria incorretamente leases perdidos, expirados ou liberados após falha
de cleanup. Registros anteriores à migração permanecem sem confirmação.
Quando o subscriber permanece conectado até o fim normal do SSE, o servidor
também emite `execution_readiness` depois de fechar o lease. Esse evento é um
sinal de controle, não uma atividade da conversa; a projeção persistida em
`/activity` continua sendo a fonte consultável após desconexão ou erro.

Minimizar conserva a árvore, o rascunho, as referências e o foco. As regras
atuais de persistência de conversas e de rascunho não foram redesenhadas nesta
etapa. Edição de mensagens e regeneração não são anunciadas pela interface sem
contrato correspondente do backend.

## Validação

A suíte de componentes usa o provider e o runtime reais. Playwright verifica
contraste calculado em cabeçalhos/células, cópia do Markdown, linhas adicionais,
rascunho/foco ao reabrir, largura em 320/390 px, layouts flutuante/lateral,
posição de leitura durante atualizações e orientações sucessivas num único SSE.
Esses cenários interceptam transporte; não avaliam inferência nem Railway.

Após a separação estrutural, a suíte frontend completa passou com **441/441**
testes em 40 arquivos; build e `oxlint --quiet` passaram; o Playwright dedicado
à conversa Assistant UI passou **6/6** cenários.

## Fontes

- [Catálogo de componentes](https://www.assistant-ui.com/components)
- [Composição de Thread](https://www.assistant-ui.com/elements/thread)
- [ExternalStoreRuntime e capacidades](https://www.assistant-ui.com/docs/runtimes/custom/external-store)
- [ComposerPrimitive](https://www.assistant-ui.com/docs/api-reference/primitives/composer)
- APIs verificadas no código dos pacotes instalados pelo lockfile:
  `@assistant-ui/react` 0.14.28 e `@assistant-ui/react-markdown` 0.14.7.
