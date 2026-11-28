# Resultado — substituição por LocalRuntime no Maestro

> Adendo posterior, 28/11: o impedimento de retenção descrito nesta tentativa
> foi corrigido por composição pública, mantendo os hosts nativos por workspace.
> Resultado focal: 51 testes passaram; saldo produtivo -281 linhas, incluindo
> o host novo. Isso não aprova a migração integral. Ver
> [resultado de retenção](2026-11-28-maestro-local-runtime-retention.md).
> O restante deste relatório preserva o resultado histórico anterior ao ajuste.

Data: 2026-11-28. **Decisão: REJEITAR este patch experimental.**
A economia textual veio acompanhada de regressão observável no retorno ao workspace com resposta ainda em andamento. Isso não demonstra impossibilidade geral de LocalRuntime; demonstra que esta substituição não preserva o fluxo X3 e não deve ser integrada.

## Base, ambiente e escopo

- HEAD inicial e final: 8f3a87ab9fca3603a5e991165759e197f58b6c5f.
- Worktree exclusiva: C:/Users/gusta/.codex/worktrees/maestro-local-runtime-substitution/inteligencia_licitacoes_ia.
- Branch criada: codex/maestro-local-runtime-substitution. Sem commits.
- Código de produto lido/editado somente aqui; o adendo corrigido no canônico foi consultado como documentação.
- npm ci --prefer-offline --no-audit --no-fund concluiu com 380 pacotes. Pins/lockfiles não alterados: react 0.15.37, core 0.3.37.
- React, hook Maestro e assistant-ui são reais nos testes. **Somente HTTP é controlado.** Não se executaram backend/AGY/provider/DB/Railway ou servidor/live.
- Aplicadas codebase-design e tdd às interfaces autorizadas, sem subagentes.

## O que foi substituído de fato — fase A

Em frontend/src/adapters/MaestroRuntimeAdapter.js:
- useCurrentMaestroThreadRuntime usa useLocalRuntime no lugar de useExternalStoreRuntime.
- Foram eliminados completeWorkspaceChatSnapshot, updateThreadMessages/setMessages, streamMessages/updateStreamMessages, updateRegularAssistantMessage e a construção manual de placeholders da conversa.
- runRootMessage é ChatModelAdapter.run: o parser existente produz o resultado da execução corrente; o runtime possui as mensagens. Não foi copiado dispatch para outro módulo.
- Retirados streamContext.messages e a restauração de arrays completos por esse contexto.
- Removidos saveChatHistory e o efeito que mantinha o espelho GET/PUT em Zustand. history.load lê história pública, converte para parentId/headId e filtra pending/paused; append não escreve resposta. A remoção da reconciliação tardia ainda não tem paridade comprovada.
- createMessageQueue externo continua sendo o único controlador de despacho. A fila interna Local está explicitamente desligada. Seu driver usa thread.append público.
- NORMAL durante A continua usando admissão durável existente; cancel conserva pausa; readiness existente governa a liberação.
- projectAssistantRuntimeMessages e seus mapas de domínio permanecem: associação root/child, partes seguras e trajetória não são fornecidas pelo LocalRuntime.

Em workspaceStore.js, retirou-se messages da criação/default do cache de conversa. Foram retiradas as props desse espelho de AgentChatWindow e MaestroConversationSurface; a renderização existente já utiliza ThreadPrimitive.Messages.
MaestroComposerExtensions passa todos os envios pelo callback customizado, inclusive os ociosos: o composer nativo sem fila não deve contornar admissão durante A. Busca, chips, menções e comandos permanecem.

O checkpoint foi escrito **antes da fase B** em [.scratch/maestro-agentic-migration/local-runtime-substitution-progress.md](../../.scratch/maestro-agentic-migration/local-runtime-substitution-progress.md), com o primeiro teste verde antes/depois e as pendências. O arquivo conserva esse registro e a atualização final.

## Toda a cola nova / residual

Nova: threadRuntimesRef associa workspace/conversa aos ThreadRuntime públicos para o driver; history.load; currentResult traduz eventos para partes da resposta; assinatura do runtime coordena seu término local com readiness. abortSignal é ligado ao transporte; maxSteps: 1 evita acrescentar outro loop local de ferramentas. Nenhuma fila privada/native internal foi acessada.
O teste expôs confusão entre ID nativo e client_message_id admitido. A correção preserva a identidade de aplicação de runConfig/metadata; o ID nativo pode ser diferente. B chegou ao novo HTTP com o mesmo client_message_id de sua admissão.

Residual: parsing/delta/snapshot, accumulatedText/reasoningParts, atividade/turnos/checkpoints, isolamento do transporte, correlação de IDs, admissão idempotente, envelope de refs, pausa/recuperação da fila e readiness/lease. O backend existente continua autoritativo para mensagens/execução; não há escritor novo.
A implementação não cria coluna, ledger, polling, serviço ou scheduler adicionais. O ganho vem da retirada de arrays completos e de sua manutenção, não da eliminação desses contratos.

## Prova executada — fase B

Arquivo novo: [frontend/src/adapters/maestroLocalRuntimeSubstitution.test.jsx](../../frontend/src/adapters/maestroLocalRuntimeSubstitution.test.jsx).
Todos os comandos npm abaixo usaram cwd frontend desta worktree.

| Comando / etapa | Resultado observado |
|---|---|
| npm test -- src/adapters/maestroLocalRuntimeSubstitution.test.jsx --reporter=dot — caracterização inicial no X3 | 1/1 passou, antes da alteração produtiva |
| Mesmo comando, após substituição inicial | 1/1 passou |
| Mesmo comando, ciclo de identidade/admissão | B revelou client_message_id trocado pelo ID nativo; corrigido; 2/2 passaram |
| Mesmo comando, execução final com os quatro fluxos | **3 passaram, 1 falhou**, exit 1 |
| npm test -- src/adapters/maestroLocalRuntimeSubstitution.test.jsx --reporter=dot -t 'preserves the in-flight public answer' — comparação com produto X3 original | **1 passou, 3 ignorados**, exit 0 |
| npm run build | Sucesso, exit 0; aviso de chunk grande |
| npx oxlint src/adapters/MaestroRuntimeAdapter.js src/components/AgentChatWindow.jsx src/components/MaestroComposerExtensions.jsx src/components/MaestroConversationSurface.jsx src/store/workspaceStore.js src/adapters/maestroLocalRuntimeSubstitution.test.jsx --format=unix | Exit 0; **10 warnings**, incluindo import sem uso e dependências de hooks; não é lint sem avisos |
| git diff --check | Sucesso |

A primeira execução da caracterização falhou por fixture sem cache inicial da conversa; foi corrigida antes de obter verde no X3. Não foi contada como RED de produto. O teste de workspace usa identidades de conversas distintas por workspace; a fixture inicial que reutilizava IDs foi corrigida antes da comparação final.

Os três fluxos verdes cobrem: história pública legada previamente persistida e sequência reasoning/tool/reasoning/text com candidateIds; A→admissão B com refs próprias→CANCEL→B pausada→readiness atrasada→NORMAL C→novo turno B antes de C, sem /steering nem PUT de resposta; troca A/B sem mistura, preservando parcial de A ao voltar.
No segundo fluxo, o HTTP de C só foi enviado depois de B atingir readiness e terminar seu ciclo local. O teste controla a resposta de readiness já persistida no GET; não exerce a implementação backend do lease.
Os testes verificam ausência de segundo escritor no caminho coberto. A fixture não implementa nem valida transações/idempotência reais.

## Impedimento concreto e comparação controlada

Reprodução do teste vermelho:
1. Carregar história pública de workspace 1; enviar A e receber um parcial ainda não finalizado/persistido.
2. Visitar workspace 2 e observar somente sua história.
3. Voltar ao workspace 1 antes da finalização backend.
4. **Esperado pelo fluxo X3:** reencontrar o parcial em andamento. **Substituto:** o parcial desaparece; history.load só consegue recuperar a história já persistida.

O mesmo teste passou com os cinco arquivos de produto temporariamente repostos ao conteúdo do SHA X3 nesta mesma worktree. Antes dessa comparação, o diff foi preservado em [.scratch/maestro-agentic-migration/phase-b-substitution.patch](../../.scratch/maestro-agentic-migration/phase-b-substitution.patch).
Depois, o patch foi reaplicado; hashes dos cinco arquivos, normalizados apenas para CRLF, confirmaram a restauração integral da substituição. Não houve reset nem edição em X3/canônico/prototype.
O teste final, com o substituto reaplicado e a mesma fixture válida, reproduziu 3 verdes/1 vermelho. [Log final](../../.scratch/maestro-agentic-migration/final-substitution-tests.log).

O patch retirou a retenção de mensagens que o contexto de stream usava no retorno de workspace, sem preservar um proprietário Local de vida equivalente. O registro de fachadas ThreadRuntime por si só não mantém a mensagem de um contexto descartado; history.scopeId separa os contextos, não retém o parcial remoto.
Para corrigir, seria necessário demonstrar retenção adequada dos runtimes durante navegação ou manter outra representação recuperável do parcial. Essa solução não foi implementada; não se adicionou um novo mecanismo de retenção/reattach nem escrita backend intermediária para salvar a hipótese.
A parada é pelo critério autorizado de não compensar perda funcional reconstruindo infraestrutura. **Não se afirma que toda solução pública com LocalRuntime é impossível.**

## Saldo real do patch e cobertura pendente

Contagem textual git diff --numstat contra o SHA base, com comentários/espaços, sem minificação:

| Categoria | Adições | Remoções | Saldo |
|---|---:|---:|---:|
| Produção frontend — 5 arquivos | 93 | 413 | **-320** |
| Produção backend / migrações | 0 | 0 | 0 |
| Teste novo | 200 | 0 | +200 |
| Documentação Markdown — relatório + checkpoint | 138 | 0 | +138 |
| CSS / configuração / lockfiles | 0 | 0 | 0 |

Detalhe frontend: MaestroRuntimeAdapter.js +90/-405; AgentChatWindow.jsx +0/-2; MaestroComposerExtensions.jsx +1/-1; MaestroConversationSurface.jsx +0/-2; workspaceStore.js +2/-3.
Documentação e evidência ficam separadas: este relatório, o checkpoint Markdown e os arquivos em .scratch/maestro-agentic-migration (patch, hashes, scripts de edição/comparação e logs). Nenhum desses arquivos entrou no saldo de produção. O patch preservado representa a tentativa, não uma entrega aprovada.
A redução de 320 linhas **não é ganho aceito**, pois o comportamento foi reduzido junto.

Ainda não verificados: reload da fila B pausada no substituto; reload de resposta recém-finalizada pelo backend; envio com runConfig arbitrário além do envelope coberto; default/legacy/elevador completos; verbose desligado e mudança da preferência em andamento; paginação/atualização de atividade após load; resposta tardia após desconexão; child versus root nos fluxos completos; checkpoint/HITL/restart 409; interações reais de links de citação/artefato/trajetória. O texto de citação sobrevive ao teste de partes, mas isso não testa o clique.
As suites antigas completas não foram executadas nem migradas; há testes acoplados aos exports/espelho removidos. A fila externa também não aparece em composer.getState().queue do LocalRuntime com fila interna desligada; o submit customizado funciona nos casos cobertos, mas essa interface anterior não foi preservada. Não há declaração de paridade nem de conjunto de testes inteiramente verde.

**Encerramento:** fase A produziu uma substituição real comparável; fase B encontrou regressão material antes de completar a cobertura. O relatório entrega a conclusão negativa e preserva a prova. Nenhuma integração, commit, push, merge, deploy ou mudança de plano/ticket foi feita.
