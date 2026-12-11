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
- O runtime AG-UI da Assistant UI recebe eventos do adaptador oficial
  `ag-ui-antigravity`. O histórico concluído vem da conversa AGY e só acrescenta
  um sidecar mínimo para o conteúdo de resultados de ferramentas frontend, que o
  AGY não persiste em `Conversation.history`.
- A fila de mensagens, o composer, o estado live e a montagem do transcript ficam
  no runtime nativo da Assistant UI; o backend não mantém scheduler paralelo.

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

O Maestro conserva somente extensões de produto que as bibliotecas não podem
assumir: auth/escopo de workspace, contexto e ferramentas de licitações,
RouterLLMBridge, o vínculo persistente
WorkspaceConversation -> conversa/save-dir do AGY, e pequenos adaptadores para
lacunas comprovadas nas versões instaladas.

A spec #193 substitui a regra de síntese via `StopHook` por registro de progresso
e conclusão explícita de perguntas no catálogo de domínio.

As duas lacunas técnicas atuais são delimitadas: tradução de subagentes AGY para
eventos nativos `SUBAGENT_*` do AG-UI e persistência do payload de resultado de
ferramenta frontend. Nenhuma delas mantém um segundo transcript ou scheduler.

O cancelamento explícito chama o servidor antes de abortar o run local e usa o
`Conversation.cancel()`/lock do próprio AGY para concluir a limpeza. Desconectar
o transporte não cria execução destacada nem uma máquina paralela de prontidão.
Se o processo morrer no meio do turno, esse turno pode falhar; o histórico já
concluído continua válido. Mensagens ainda não enviadas ficam sob a fila local da
Assistant UI e não precisam sobreviver a reinício do servidor.

Autocomplete de candidatos/comandos, referências canônicas, checkpoints,
investigações, artefatos e o shell responsivo continuam compostos com a conversa.
Reasoning/Chain-of-Thought pode continuar no lifecycle interno, mas não possui
projeção visual. A atividade pública do turno reúne ferramentas e comentários
explícitos, opcionais e breves, em um único `RunActivity`; a resposta final fica fora.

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
