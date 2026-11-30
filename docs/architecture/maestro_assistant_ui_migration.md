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

## Fontes

- [Catálogo de componentes](https://www.assistant-ui.com/components)
- [Composição de Thread](https://www.assistant-ui.com/elements/thread)
- [ExternalStoreRuntime e capacidades](https://www.assistant-ui.com/docs/runtimes/custom/external-store)
- [ComposerPrimitive](https://www.assistant-ui.com/docs/api-reference/primitives/composer)
- APIs verificadas no código dos pacotes instalados pelo lockfile:
  `@assistant-ui/react` 0.14.28 e `@assistant-ui/react-markdown` 0.14.7.
