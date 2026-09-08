# Handoff vivo — correções Wave 2 guiadas pelos E2E Railway

Atualize este arquivo antes de cada mudança relevante. Ele deve permitir que um
agente sem contexto continue imediatamente caso o agente atual fique sem quota.

## Estado vigente — caso 12: ferramentas documentais expostas ao pai, 2026-09-02

- Publicado continua `83221ef8d974388df2d38a71a916ce54294e5322`: caso 11 verde,
  caso 12 vermelho por timeout; IDs e artefatos detalhados no histórico abaixo.
- Repro atualizado no seam AGY real: provedor externo double repete a leitura
  enquanto a ferramenta estiver no menu do pai, ignorando a rejeição do hook.
  Os prompts exatos de 11 e 12 ficaram vermelhos (`2 failed`, 8,26 s), sem filha.
  Isso prova que rejeição textual não limita as opções do modelo; não prova por
  si só que cada tentativa da rodada Railway chegou a executar a ferramenta.
- Wheels oficiais Windows/Linux 0.1.8 comparados: zero arquivos Python diferentes.
  Artefatos de comparação em `case12-83221ef-20260902-191830/sdk-comparison/`.
- Correção local: em comandos diretos de análise profunda, o pai recebe somente
  seleção de candidato e capacidades AGY; a filha mantém o conjunto documental.
  O SDK exige o registro compartilhado e volta a expor tools da filha mesmo após
  filtrar HarnessConfig. Esse experimento foi removido. A política está agora em
  `_DeepAnalysisInference`, dentro da implementação do Maestro: filtra apenas as
  definições de ferramentas nas chamadas do pai, identificado pela capacidade
  `invoke_subagent` (filhas não a possuem). Mensagens, resultados, opções restantes
  e execução continuam no mesmo RouterLLM/AGY. Sem mudança no contrato público,
  no bridge HTTP ou no loop do SDK. Repros reais: `6 passed` (21,98 s).
- Suíte backend focada: `73 passed, 5 skipped` em 42,40 s; contrato congelado
  aprovado e `git diff --check` limpo. Nada deste corte foi publicado ainda.
  Próximo: publicar, validar ambos os deployments pelo SHA e repetir caso 12;
  repetir 11 depois, pois o novo corte afeta ambos. Casos 13–14/revisão pendentes.

## Histórico — caso 11: delegação e atribuição pelo hook público, 2026-09-02

- Corte publicado: `83221ef8d974388df2d38a71a916ce54294e5322`. Frontend e backend
  Railway SUCCESS no SHA completo, deployments `fae00dfb-5192-4e5f-9f3c-de0872454c16`
  e `d2df07a2-52aa-4536-a57a-e234978af281`, antes do E2E.
- Caso 11 iniciado às 19:14 BRT, prazo normal e conversas preservadas. Artefatos:
  `frontend/test-results/case11-83221ef-20260902-191417/`. **1 passed (3.1m)**,
  incluindo resposta única, filha visível e persistência após reload. Conversa
  `5daa8ed5-23ce-4995-a7e3-2e5b3bbf69c5`, pai `66f6938e2cb343dcb686b326d11fa804`,
  filha `45adc7b8a2b24661a101eecfe7bf2a5a`; ambos `completed` às 19:17:19 BRT.
  Atividade e chat públicos preservados na pasta da rodada. Próximo: caso 12.
- Limite do verde do caso 11: a resposta final relata ausência de arquivos nos
  candidatos consultados e divergência entre candidato pedido pelo pai (104) e
  candidato analisado pela filha (101). Essas são afirmações do modelo, não uma
  auditoria independente de seus argumentos. O E2E prova término, UI e persistência,
  mas não exige citações verificadas nem valida a qualidade documental. Registrar
  essa limitação na aceitação manual; não declarar análise substantiva completa.
- Caso 12 iniciado no mesmo SHA; artefatos
  `frontend/test-results/case12-83221ef-20260902-191830/`.
  **1 failed (4.7m)**: composer desabilitado por 240 s; conversa
  `aa340380-6f59-436f-933a-f116a9b3cc33`, pai `9d30d5ab901b4ba78861976c3193c923`,
  já `stopped` às 19:23:16 BRT quando inspecionado. Histórico vazio, nenhuma filha
  pública. Atividade/chat e trace preservados; nenhum turno de teste ativo.
  As tentativas de ler/extrair podem ter sido bloqueadas pelo hook (a projeção
  atual não distingue isso). Investigar obediência à rejeição, diferenças do SDK
  e destino do proxy antes de concluir que as ferramentas realmente executaram.
  Painel Railway no navegador interno não está autenticado; statuses GitHub
  confirmam ambos os deployments no SHA. Casos 13–14 ainda não iniciados.
- Corte frontend `3795c27106bb1e00719a21295a9125e71f525319` publicado em `dev`;
  frontend/backend Railway SUCCESS antes do E2E. Deployments
  `3745950e-941b-4664-a715-e5308f609f3f` e `37ef7107-113f-404b-add2-8cfd09b35888`.
- Caso 11: `1 failed (4.8m)`, composer desabilitado por 240 s. Conversa
  `0dfeb7bd-aa22-43f8-86ae-28b6199a4ed2`, turno
  `520b45da2be84af98cbbf10196d1256a`, confirmado `stopped` às 16:29:05 BRT.
  A projeção registrou apenas o pai com leitura/extração/expansão; não mostrou filha.
  Isso não prova ausência de execução filha: o repro abaixo identificou também
  perda de atribuição quando o SDK omite o lançamento no stream de steps.
  Artefatos em `frontend/test-results/case11-3795c27-20260902-162413/`, incluindo
  atividade antes/depois e histórico público (vazio). Nenhum turno ficou ativo.
- Novo repro AGY real com provedor externo double que ignora inicialmente a
  instrução e lê no pai: vermelho em 6,4 s, concluindo sem filha. O cenário
  anterior de prompt-double não provava obediência do provedor real.
- Correção local: hook público impede ferramentas documentais/expansão
  antes da primeira delegação somente em comandos diretos de análise profunda;
  permite escolher candidato via diretório/detalhes e libera o trabalho da filha
  após o lançamento. AGY continua dono da escolha/delegação e do loop. Sem mudança
  em AgentProtocol/AgentEventType/AgentInputContext. Ainda não publicado.
- Instrumentação restrita a nomes/tipos/IDs de teste confirmou que AGY chama
  `pre_tool_call_decide(start_subagent)`, mas pode omitir esse lançamento de
  `receive_steps()`. A filha lê e retorna, porém ficava sem atribuição porque a
  associação dependia exclusivamente do step ausente. O hook aceito agora arma
  a mesma associação de trajetória já existente; nenhum transcript privado é lido.
- Repro real AGY agora exige achado atribuído à filha e resposta final do pai:
  vermelho com atribuição ausente → verde em 5,1 s. Desativando somente o bloqueio
  de expansão pré-delegação, voltou a vermelho em 5,2 s; bloqueio restaurado.
  Leituras comuns e pedidos negando análise profunda têm regressões próprias.
  Logs temporários `[DEBUG-case11-*]` removidos.
- Validação backend em dois blocos: runtime/trajetórias/SDK/contrato `43 passed`;
  controle/SSE/endpoints `29 passed, 5 skipped` (72 passed no total).
  O primeiro conjunto ampliado foi interrompido porque um teste antigo escolhia
  `config.hooks[0]` como interação. Ele agora seleciona `OnInteractionHook` pelo
  tipo e limita a espera a 5 s; o teste passou. Nenhuma mudança de produto nesse
  ajuste da fixture. `git diff --check` limpo, apenas aviso LF/CRLF.
- Próximo: publicar o corte por push normal em `dev`, confirmar ambos os
  deployments no SHA completo e repetir somente o caso 11 no prazo normal.

## Histórico — associação visual pai/filha, 2026-09-02 15:06 BRT

- Checkpoint publicado por push normal em `dev`:
  `faafb5fcf314308f436eb85705585c15857c833a`.
- Frontend e backend Railway confirmados como `SUCCESS` no SHA completo antes
  do E2E; deployments `00012458-a27d-4790-b0cf-641623321183` (frontend) e
  `80e84b3d-56f6-48c5-9a1a-ae967a7ef7a7` (backend).
- Caso 11 isolado iniciado com prazo normal, workspace E2E autorizado e
  conversas preservadas. Artefatos novos em
  `frontend/test-results/case11-faafb5f-20260902-145240/`.
- Conversa `c7b49466-0211-4dd6-8253-244962aad83b`; turno principal
  `0fa43670f50a43468af8ed09c7a9dd7a`. A projeção pública mostra uma filha
  verificada. Ambos concluíram `completed` às 14:55:07 BRT, sem turno ativo.
- E2E: `1 failed (2.7m)` na linha 218, filha ausente dentro do pill. A resposta
  final e o composer chegaram antes do prazo; leitura foi observada. A API
  persistiu a resposta, mas ela relata limitações por candidato 115 sem arquivos
  e sugere candidato 103. Não declarar análise documental completa por esse texto.
- Evidências `public-activity.json` e `public-chat.json` estão na pasta da rodada.
- Novo repro HTTP → adapter → componente reais em
  `frontend/src/components/AgentChatWindow.trajectories.test.jsx`: vermelho em
  5,6 s (`expected 1 pill, got 2`). A filha usa seu próprio `turn_id`, e o filtro
  da mensagem pai omitia `parent_turn_id` verificado. Correção mínima verde.
- Segundo repro HTTP/SSE → chat real: vermelho com filha ausente quando pai e
  filha compartilham step `response`. A chave de atualização agora inclui a
  trajetória, preservando ambas as atividades. Dois repros verdes; regressão
  frontend focada `67 passed`, build verde, `git diff --check` limpo.
- Asserção de persistência do caso 11 corrigida: a API contém Markdown, portanto
  compara-se texto renderizado antes/depois do reload, mantendo vínculo do mesmo
  turno, resposta única e filha visível após recarga. A rodada preservada já
  mostrou títulos/listas, que tornavam inválida a antiga comparação com Markdown.
- Próximo: publicar esse corte frontend em `dev`, aguardar ambos os deploys pelo
  SHA completo e repetir somente o caso 11 no prazo normal.
- Checkout limpo antes da execução na branch `codex/wave2-case10-checkpoint`.
  Outros checkouts preservados. Casos 12–14 ainda não iniciados; gate manual
  de squash, integração/publicação em `main`, issues e remoção de `dev` mantido.

## Histórico — caso 11 vermelho; checkpoint local, 2026-09-02 12:28 BRT

- O usuário pediu handoff para um contexto limpo. Retomar pelo
  [handoff do caso 11](wave2-case11-document-tools-handoff.md).
- `origin/dev` permanece em `3869f265d3e7a0c6cdea4b4e522c622f6defc65c`, com
  frontend/backend Railway SUCCESS. O caso 11 ainda não passou nesse SHA.
- A tentativa preservada `f6059134-14c5-468c-a7ad-17bfccb5c566` terminou
  `stopped`; houve uma delegação, seguida de leituras/extrações. O screenshot
  mostra somente o aviso de espera pelo subagente, não uma resposta final.
- Repetição diagnóstica com prazo ampliado: **1 failed (11.3m)**, timeout total
  660 s, composer desabilitado. Conversa `9ae19d8a-6fb0-4ff0-985f-d4692708da51`,
  turno `66cb9c2e6bf74097b502bfdf0c593207`, já `stopped` pela API pública.
  Essa execução expandiu busca na trajetória principal e repetiu leitura/extração;
  a projeção não mostrou trajetória filha. Nenhum prazo permanente foi alterado.
- Repros novos usam ferramentas públicas, `RouterLLM` real, SQLite e PDF reais;
  somente LiteLLM externo é substituído. Extração falhou em `.chat()` inexistente,
  depois na resolução de revisão por import ausente; comparação retornou erro pelo
  mesmo `.chat()`; leitura automática de 21 páginas retornou `nao_implementado`.
- Correção local: usar `.invoke().content` nos fallbacks de extração/comparação,
  validar o resumo opcional do JSON, importar `CandidateDecisionState`, e manter
  leitura `auto` no `full_context` já implementado e limitado. **59 testes afetados
  passaram**. Esses ajustes ainda não foram publicados nem testados no Railway.
- O próximo contexto deve conferir Git, publicar o checkpoint local por avanço
  normal de `HEAD` para `dev`, confirmar ambos os deploys no SHA exato e repetir
  somente o caso 11. Se continuar vermelho, construir o próximo repro a partir
  das novas evidências; não assumir que os erros documentais explicam tudo.
- Casos 12–14 não iniciados. Caso 10 mantém seu verde anterior. Revisão
  independente Standards + Spec ainda não executada. Gate manual para `main`,
  squash, merge, encerramento de issues e remoção de `dev` continua obrigatório.

As seções abaixo são histórico e não substituem o estado vigente acima.

## Histórico — caso 10 verde, 2026-09-02 07:30 BRT

- Produto publicado em `dev`: `01eeaf6132045aa3cc8a1b3e9dc9cbffe48abac1`.
- Frontend e backend Railway: `SUCCESS` no SHA exato.
- Caso 10 isolado: **`1 passed (29.1s)`**, incluindo modal fechado antes e
  depois do reload, POST de escolha 200, mesmo turno e estado durável `completed`.
- Conversa verde preservada: `20328698-eb1d-48f5-9cf7-92a0c58f8474`;
  turno `7e98348ea73e4f45b56259f7803e8bb9`;
  resposta persistida: `DECISÃO REGISTRADA`.
- Regressão frontend: `65 passed`; build verde; repros TDD vermelhos antes das
  correções e verdes depois. Não houve novo corte backend nesta retomada.
- Handoff de saída: [wave2-case10-complete-handoff.md](wave2-case10-complete-handoff.md).
  **Encerrar aqui. Casos 11–14 somente na próxima conversa.**
- Retomada documental conferida às 07:46 BRT: `origin/dev` em `98c6e77`,
  frontend/backend Railway `SUCCESS`, sem diferença de produto frente a `01eeaf6`.
  O handoff de saída agora contém o comando isolado do caso 11 e os gates de
  continuação. Esse comando não foi executado nesta conversa.
- Nenhum code review, squash, merge ou alteração de `main`; nenhum encerramento
  de issue nesta etapa. O gate manual antes da integração continua obrigatório.

As seções seguintes preservam a investigação histórica; não substituem este
estado vigente nem autorizam repetir trabalho já concluído.

## Retomada Windows — investigação e correção do caso 10

- Checkout isolado: `E:/gusta/Antigravity Projects/inteligencia_licitacoes_ia_case10_20260902`,
  baseado em `c471f9ea1473f481e78d626e800d93c5b3bedf9f`, que já estava publicado.
  Frontend e backend Railway confirmados como `SUCCESS` nesse SHA pelo GitHub.
- A cópia Linux do handoff anterior não existe no WSL desta máquina. Nenhuma
  alteração foi feita nos checkouts anteriores ou nos documentos não commitados deles.
- Caso 10 executado isoladamente: falhou em 1,6 min na linha 191, modal visível
  após a resposta. A API pública confirmou `DECISÃO REGISTRADA`, um único
  checkpoint e turno `completed`. O POST da escolha foi 200.
- Conversa preservada: `035fcd7a-5182-4377-9406-8e310e4b53f1`; turno:
  `cc57718af67c4e7cbf95d75217d2e9be`. Trace/screenshot em
  `frontend/test-results/e2e-artifacts/railway-wave2-Railway-Wave-f1b09-ma-o-mesmo-turno-e-persiste-railway-chromium/`.
- Repro pelo hook real + HTTP/SSE simulado ficou vermelho: depois de aceitar a
  escolha e receber a resposta, `analysisStatus` volta de `analisando` para
  `checkpoint`. A projeção local reaplica o checkpoint histórico ainda pendente.
- Correção local: ao aceitar a escolha, resolver somente a atividade do checkpoint
  respondido e retomar o turno local. A hidratação só reabre checkpoints cujo
  turno durável ainda aguarda entrada e preserva `waiting_for_input` como status
  válido. O caso 10 agora também exige modal fechado depois do reload.
- TDD: repro SSE vermelho (`checkpoint` em vez de `analisando`) → verde;
  quatro cenários de hidratação vermelhos → verdes. Suíte frontend relacionada:
  `65 passed`; build verde; `git diff --check` limpo.
- Corte publicado em `01eeaf6`; os dois deploys e o caso 10 ficaram verdes,
  conforme o estado vigente acima. Não há próximo trabalho nesta conversa.

## Objetivo

Corrigir, na branch `dev`, as regressões cobertas pelos 14 testes Playwright em
`frontend/e2e/railway-wave2.spec.js`, trabalhando verticalmente: um E2E vermelho
→ repro determinístico curto → correção mínima → E2E Railway.

Não rodar code review em loop. Ao terminar a onda, fazer um único passe
independente Standards + Spec; aplicar apenas achados sustentados e parar.

## Ordem terminal desta conversa

Determinação explícita do usuário: **terminar somente o caso 10 e fazer handoff
imediatamente depois que ele ficar verde**. Atualizar este documento com o SHA,
o repro, a correção, os testes e a evidência Railway; então criar o handoff para
uma conversa limpa e encerrar. O caso 11 e os seguintes pertencem à próxima
conversa, mesmo que ainda haja contexto ou quota disponível.

O objetivo posterior continua sendo fechar todas as issues abertas do
repositório, não apenas a Wave 2. A fila-mestra e os gates estão em
`docs/handoffs/repository-open-issues-closure-plan.md`; carregá-la somente após
o handoff do caso 10.

## Estado atual (2026-09-01)

- Worktree: `E:\gusta\Antigravity Projects\inteligencia_licitacoes_ia_dev`
- Branch: `dev`, limpa ao iniciar esta correção.
- Tip inicial: `42c9835` (suíte E2E publicada).
- Railway dev frontend/backend: `SUCCESS` para `42c9835`.
- Workspace descartável: `8c887baa-0cf9-4d56-acb5-29351300b6dd`
  (`[E2E] Wave 2 chat acceptance`).
- Variáveis:
  - `E2E_WORKSPACE_ID=8c887baa-0cf9-4d56-acb5-29351300b6dd`
  - `E2E_ALLOW_WORKSPACE_MUTATION=1`
- Primeiro corte de produto publicado em `origin/dev`: `7f68283`
  (`fix: preserve chat delta semantics through public SSE`).
- Railway confirmou `SUCCESS` para frontend/backend contendo o corte.

Atualização Railway: backend e frontend implantaram o corte. A primeira
reexecução do caso 2 recebeu uma resposta única, sem `oiOi` e sem parágrafos
repetidos. O teste falhou por uma asserção defeituosa que rejeitava também a
saudação legítima `Oi!`; a asserção foi restringida ao eco observado `oiOi...`.
O teardown ainda encontrou `ECONNRESET` ao tentar limpar a conversa depois do
timeout; isso é efeito secundário da expiração, não a falha funcional original.

Após corrigir o falso positivo, o caso 2 passou no Railway em 23,2 s
(`1 passed`). Portanto, a regressão de eco/duplicação está fechada no deploy.

## Caso 3 — vermelho atual

Com o caso 2 fechado, o caso 3 foi executado isoladamente no Railway. As duas
mensagens de usuário e as duas respostas do assistente apareceram, mas a UI
renderizou somente **1 pill**; esperado: 2. Falha exata:

```text
getByTestId('reasoning-pill')
Expected: 2
Received: 1
```

Artefato:
`frontend/test-results/e2e-artifacts/railway-wave2-Railway-Wave-8cfed-lls-próprios-e-não-herdados-railway-chromium/`.
Ainda não há correção de produto para este caso. Próximo agente deve inspecionar
o vínculo `turn_id` entre mensagens e atividades/hidratação e criar um repro
curto no adapter/componente antes de editar.

Uma segunda execução, preservando a conversa, passou ao vivo, porém confirmou
o defeito durável pela API pública. Conversa preservada:
`0ec842e6-1b81-48fc-9544-e05319800eaf`.

- GET do histórico: 4 mensagens corretas, mas todas com `turn_id: null`.
- GET de `/activity?conversation_id=...`: `turns: []`, `activity: []`.
- Causa backend localizada: `workspace_chat_stream()` chama
  `activity.record_event(workspace_id, turn_id, event)` sem
  `conversation_id=conversation.id`; `_append()` então resolve a primeira
  conversa do workspace, não a conversa atual.
- Causa frontend localizada: no `finally` do chat regular,
  `activeStreamTurnIdRef.current` é zerado antes de
  `completeWorkspaceChatSnapshot()`, que ainda é chamado sem `turnId`.

Próximo trabalho obrigatório: teste público vermelho de escopo da atividade por
conversa + teste unitário vermelho do snapshot final com o turn capturado;
depois corrigir somente esses dois boundaries.

Correções TDD aplicadas:

- `workspace_chat_stream()` passa `conversation.id` a `record_event()` e
  `finish_turn()`; sem o segundo passe, `finish_turn()` ainda sobrescrevia a
  conversa do turno com o fallback da primeira conversa.
- `completeWorkspaceChatSnapshot()` associa usuário e assistente ao turn.
- O `finally` captura o turn antes de zerar a ref, atualiza o estado local com
  o snapshot concluído e persiste esse mesmo snapshot.

Resultados:

- Repro público backend: vermelho (`turns: []`) → verde (`1 passed`).
- Repro frontend: vermelho (user `turn_id: null`) → verde; adapter `31 passed`.
- Adapter + AgentChatWindow + ReasoningAccordion: `56 passed`.
- SSE público + `test_wave2_sse.py`: passaram antes de a execução ampliada
  continuar para a suíte de conversas.
- `test_workspace_conversations.py` possui 9 falhas não causadas por este diff
  (entre elas método `_can_pin_directory_fd` ausente, sentinel `default` 404 e
  ACL Windows). Não expandir esta correção para esses problemas sem novo repro
  ligado ao roteiro.

Próximo passo: commit/push deste corte, aguardar Railway pelo SHA e executar os
casos 3 e 4 no deploy novo. A conversa de diagnóstico preservada pode ser
apagada depois: `0ec842e6-1b81-48fc-9544-e05319800eaf`.

Railway `bcc5c6e`: frontend/backend `SUCCESS`. Caso 3 passou (46,9 s). Caso 4
falhou antes da persistência porque a conversa B foi criada pela fixture via
API depois que a página carregou a lista; o seletor não tinha essa opção. O E2E
agora chama `reloadConversation(page, conversation)` depois da criação externa
e antes de selecionar B. Repetir somente o caso 4; não exige deploy novo.

Segunda tentativa avançou até voltar de B para A. A UI voltou corretamente e
mostrou A com seu pill/resposta, mas a fixture esperava obrigatoriamente um GET;
o app reutilizou o histórico em cache e nenhum GET ocorreu. `selectConversation`
agora valida o título selecionado e consulta o recurso público durável via
`page.request`, comparando as contagens com a UI sem impor estratégia de cache.

Com a fixture corrigida, o caso 4 passou no Railway em 20,9 s. Casos 2, 3 e 4
estão verdes contra o produto implantado; próximo caso é 5 (interrupção durante
pensamento), seguido de 6 e 7.

Caso 5 vermelho antes do clique: o E2E esperava 30 s que a resposta ficasse
vazia, dando tempo para o turno terminar com erro do modelo. Essa exigência não
faz parte do comportamento; foi removida para clicar assim que pill/turno estão
streaming. A execução também reproduziu o bug de eco do usuário: o assistant
mostrou o prompt inteiro antes do erro. Causa localizada no boundary AGY:
`_events_for_step()` trata todo `TEXT_RESPONSE` como saída do assistant, embora
o SDK exponha `Step.source` e `Step.target`; a própria implementação oficial de
`receive_chunks()` só publica texto quando `source=MODEL` e
`target=TARGET_USER`. Foi adicionado repro com um step `source=USER`; deve ser
filtrado sem depender de comparação textual do prompt.

Repro confirmou vermelho: 3 mensagens em vez de 2, sendo a primeira o step do
usuário. `_events_for_step()` agora só projeta THINKING/TEXT_RESPONSE/unknown
textual quando a origem/destino são compatíveis com MODEL→TARGET_USER; campos
ausentes/UNKNOWN continuam aceitos para compatibilidade, mas USER/SYSTEM e
targets não públicos são excluídos. Regressão AGY/trajectory: `13 passed`.

Próximo passo: commit/push, aguardar Railway pelo SHA e repetir caso 5 com o
clique imediato. Se passar, executar 6 e 7; não alterar interrupção com base no
erro do modelo anterior, pois o teste ainda não chegou ao clique naquela rodada.

Railway `d50db8a`: caso 5 passou (34,2 s). Caso 6 reproduziu bug real: depois
do clique o texto cresceu de 129 para 218 caracteres. `cancelTurn()` esperava o
POST de cancelamento e só então chamava `stopStream()`. Correção local: abortar
o transporte imediatamente após resolver o turn, com
`preserveTurnContext=true`, deixando o `finally` persistir o snapshot congelado;
o POST durável continua depois. Publicar e repetir caso 6.

Railway `15c7f7b`: frontend/backend `SUCCESS`. Caso 6 passou (28,7 s), inclusive
texto estável por 10 s e snapshot idêntico após reload. Caso 7 também passou
(8,2 s): turno e pill `Stopped` sobreviveram ao reload. Casos 2–7 estão verdes.
Próximo: casos 8 e 9, atividade segura em tempo real e separação de três pills.

Caso 8 passou (39,8 s). Caso 9 preservou 3 pills/turn IDs, mas a comparação
falhou somente porque incluía timestamps relativos (`agora` vs `35s atrás`). A
fixture `expandedActivityByPill()` agora compara apenas o conteúdo funcional
`.thought-bubble__content`, não o relógio relativo. Repetir caso 9; sem deploy.

Nova rodada mostrou que os 3 grupos tinham legitimamente o mesmo conteúdo
genérico (`Resposta atualizada` + `agent_run completed`). Removida a exigência
de textos diferentes; isolamento é provado pelos 3 `turn_id` distintos, por
cada grupo ser não vazio e pela estabilidade dos pares após reload.

Caso 9 passou na rodada final (42,7 s). Casos 2–9 estão verdes no Railway.
Próximo: caso 10 (checkpoint real com até três opções, retomada no mesmo turno,
sem 409 e persistência da decisão).

Caso 10 falhou após 240 s sem um único assistant/pill/checkpoint; composer ficou
desabilitado. Causa arquitetural localizada: em `WorkspaceAgentRuntime.stream_run`,
`response = await agent.chat(...)` acontece antes de a fila do `TurnControl` ser
drenada. Se o hook ASK_QUESTION roda dentro de `chat()`, ele enfileira CHECKPOINT
e espera `answer()`, mas o SSE não pode receber esse checkpoint enquanto ainda
aguarda `chat()` — deadlock. Próximo: teste fake-agent em que `chat()` chama
`handle_interaction()` e só retorna após resposta; exigir CHECKPOINT antes de
responder, então corrigir com chat task + drenagem concorrente.

Repro assíncrono confirmou o deadlock: o checkpoint só aparecia após o timeout
cancelar `anext()`, e então `control.answer()` já retornava falso. Correção:
quando há `TurnControl`, `agent.chat()` roda em task e a fila de eventos é
drenada concorrentemente até a resposta existir; o CHECKPOINT chega ao SSE e a
resposta do usuário libera o mesmo `chat()`. Repro verde e regressão AGY/turn
input: `15 passed`. Próximo: publicar, aguardar Railway e repetir caso 10.

## Feedback loop original já confirmado

```powershell
cd frontend
$env:E2E_WORKSPACE_ID='8c887baa-0cf9-4d56-acb5-29351300b6dd'
$env:E2E_ALLOW_WORKSPACE_MUTATION='1'
npx playwright test e2e/railway-wave2.spec.js --grep "2\. oi produz" --project=railway-chromium
```

Resultado em `42c9835`: vermelho em ~31 s. A UI mostrou a mensagem do usuário
uma vez, mas a resposta começou com `oiOi!` e os parágrafos do Maestro foram
repetidos três vezes. A asserção final foi:

```text
Error: A resposta contém parágrafos grandes duplicados.
Expected: 13 paragraphs
Received: 6 unique paragraphs
```

Artefatos ficam em `frontend/test-results/e2e-artifacts/` (ignorados pelo git).

## Marco atual: causa da duplicação confirmada e corrigida localmente

Foi criado um repro determinístico na rota pública em
`backend/tests/test_workspace_endpoints.py::test_workspace_chat_stream_projects_agy_events_as_sse`.
Ele emite um snapshot (`delta=false`) seguido de um delta (`delta=true`) e exige
que os dois booleanos sobrevivam à projeção SSE pública.

- Antes da correção: vermelho; os dois campos `delta` desapareciam.
- Correção mínima: `public_agent_event_payload()` agora preserva somente o
  booleano seguro `delta` nos eventos `MESSAGE`.
- Depois da correção: `1 passed`.
- Motivo funcional: sem o booleano, o navegador tratava snapshots cumulativos
  como fragmentos e concatenava a resposta completa repetidas vezes; a versão
  corrompida também era persistida.
- O E2E do caso 2 também foi endurecido para rejeitar explicitamente `oiOi...`,
  além de blocos grandes repetidos.

Verificações locais deste marco:

- SSE público + regressão Wave 2 backend: `2 passed`.
- Adapter + ReasoningAccordion frontend: `35 passed`.
- Playwright `--list`: os 14 casos continuam sendo descobertos.
- `git diff --check`: limpo (somente avisos de conversão LF/CRLF).

Os arquivos de produto/teste deste marco foram commitados e publicados em
`7f68283`; somente esta atualização documental é posterior.

## Próximo passo exato

1. Rodar os testes backend relacionados a SSE/atividade e `git diff --check`.
2. A correção de produto já foi commitada/pushada; commitar a correção da
   asserção E2E depois que o caso 2 ficar verde.
3. O caso 2 já ficou verde; commitar/pushar esta correção do runner.
4. Caso 3 está vermelho: criar repro curto que alimente dois turnos com
   atividades distintas e prove que apenas um pill é renderizado/hidratado.
5. Se ainda houver `oiOi` sem blocos repetidos, capturar apenas a sequência dos
   eventos `message` do SSE implantado; não remover prefixos especulativamente.

## Hipóteses ranqueadas (registradas antes da correção)

1. **Mais provável:** `public_agent_event_payload()` remove o booleano seguro
   `delta`. O runtime produz `delta=false/true`, mas o SSE público vira apenas
   `{text}`; o frontend então trata snapshots como deltas legados e concatena.
2. O SSE não emite `message.complete` e o frontend não muda o placeholder para
   `complete` ao EOF. Isso explica `data-message-status=in_progress` após 4 min,
   mesmo com resposta e composer liberado.
3. O SDK pode preencher `content_delta` com snapshots cumulativos. Se preservar
   `delta` não bastar no Railway, capturar os steps reais e classificar a
   cumulatividade no boundary do SDK.
4. O primeiro `oi` pode ser eco real do prompt pelo provedor. Só tratar depois
   de 1–3; não remover prefixos de usuário especulativamente.

Predições: (1) teste da rota pública fica vermelho por ausência da flag e verde
ao preservá-la; (2) teste do adapter fica vermelho porque EOF deixa a mensagem
`in_progress` e verde quando a conclusão visível e persistida usa o mesmo
snapshot final.

## Evidência já conhecida

- `frontend/src/adapters/MaestroRuntimeAdapter.js` acumula eventos SSE em
  `accumulatedText` e salva o snapshot concluído.
- A resposta Railway persistida já chega corrompida ao histórico; não é apenas
  uma duplicação visual de React.
- Commits externos anteriores (`4ac6731`, `dfb31d9`) tentaram distinguir
  snapshots de deltas, mas o E2E real continua vermelho.
- Não assumir que `message.complete` é delta ou snapshot sem capturar o contrato
  efetivamente emitido por `backend/app/services/maestro_agent.py` e projetado
  por `backend/app/api/workspace_endpoints.py`.

## Verificações já verdes da infraestrutura

- Playwright descobre 14 testes.
- Caso 1 Railway: passou em 8,5 s.
- Frontend build: verde.
- `AgentChatWindow`/`ReasoningAccordion`: 25 testes verdes.

## Trabalho ainda não feito

- A correção de produto está aplicada localmente, mas ainda não commitada,
  publicada nem validada no Railway.
- Casos 3–14 ainda não executados na suíte nova.
- Não fazer squash, merge em `main` ou apagar branches nesta tarefa sem pedido.

## Continuação consolidada — 2026-09-01, casos 3–10

Commits publicados em `dev` depois do marco acima:

- `bcc5c6e`: associa atividade e turno à conversa correta e persiste `turn_id` no snapshot frontend.
- `d50db8a`: não projeta steps do usuário como resposta do assistente.
- `15c7f7b`: interrompe o stream do navegador antes de aguardar a confirmação durável do cancelamento.
- `124fc71`: compara somente atividade estável por turno no E2E.
- `80bcf02`: drena checkpoints do `TurnControl` enquanto `agent.chat()` aguarda a decisão.

Resultados Railway no commit `80bcf02`:

- Casos 1–9: verdes isoladamente.
- Caso 10: o defeito de produto anterior foi corrigido. O checkpoint real apareceu em cerca de 22 s e o modal abriu automaticamente.
- A primeira repetição do caso 10 falhou somente porque o runner tentou clicar em `Responder Pergunta` atrás do modal já aberto. O teste está sendo corrigido para aceitar modal automático ou abertura manual.
- A repetição seguinte alcançou o modal e revelou um segundo defeito real: AGY devolveu 6 opções. Foi criado teste unitário vermelho e o boundary `TurnControl.handle_interaction()` agora limita a projeção pública às três primeiras opções. Suíte HITL/SSE relacionada: `16 passed`.
- No commit Railway `7cebd97`, o POST da escolha retornou 200, mas o turno não produziu resposta final antes do timeout. A inspeção encontrou perda semântica no frontend: a escolha do radio era enviada apenas como `answer` livre, embora o endpoint e o SDK suportem `selected_option_ids`. O modal agora envia `{selectedOptionIds: [id]}`; texto digitado continua como `freeform_response`. Dois testes TDD foram vermelhos antes da função de projeção e a suíte adapter/componente ficou em `53 passed`.
- No commit Railway `22f26b0`, o trace confirmou que `selected_option_ids` chegou corretamente e a primeira decisão avançou o agente. A aparente espera era o runner ignorando um segundo checkpoint no mesmo turno: após `listar_candidatos`, AGY fez outra pergunta. O caso 10 agora responde até quatro checkpoints sucessivos, exige no máximo três opções e POST 200 em todos, preserva o mesmo `turn_id` e falha se não convergir.
- A tentativa multi-checkpoint chegou a uma quinta pergunta; o prompt de “pesquisa completa” estava misturando o teste do protocolo HITL com decisões reais de uma pesquisa inteira. O caso 10 foi tornado determinístico: pede exatamente uma pergunta com duas opções e, após a escolha, resposta curta sem novas ferramentas/perguntas. Cadeias e loops agênticos permanecem responsabilidade do caso 11.
- O caso determinístico revelou que o mesmo modal reaparecia após POST 200. Causa: o adapter limpava apenas o checkpoint da thread atual, enquanto o estado raiz legado continuava com a pergunta; a janela ainda suporta ambos durante a migração. Um teste TDD falhou com `state.checkpointData` ainda preenchido. A aceitação agora limpa explicitamente thread capturada + raiz legada; adapter/componente: `55 passed`.
- No Railway `bf3ea5d`, o modal deixou de reaparecer, mas a resposta pós-hook ainda não veio. O trace confirmou body correto `selected_option_ids:["1"]`. A inspeção do SDK mostrou que ele converte o ID em índice; a comparação com execuções anteriores mostrou que este harness só continuou quando também recebeu conteúdo livre. `TurnControl.answer()` agora preserva ambas as representações, usando o primeiro ID selecionado como fallback textual quando não há resposta livre. TDD vermelho/verde; HITL/SSE: `16 passed`.
- Frontend e backend Railway do commit exato `80bcf02` estão em `SUCCESS`.

Próximo passo exato: publicar o fallback textual compatível, aguardar Railway no commit exato e repetir o caso 10 determinístico. Se verde, atualizar este arquivo, gerar um handoff para uma conversa limpa e parar. Os casos 11–14 começam somente nessa próxima conversa. Ainda não executar a revisão independente até todos os casos e correções desta onda terminarem.

### Continuação do caso 10 após `7edc933`

- O fallback textual foi publicado em `7edc933` e o Railway confirmou frontend e
  backend em `SUCCESS` para o commit exato. O corte posterior `0b12727` corrigiu
  somente a associação do turno do assistente e também foi implantado com sucesso.
- A repetição isolada do caso 10 ainda falhou. O primeiro checkpoint apareceu com
  `Qual prioridade?`, opções `Rapidez`/`Precisão`, e o POST da escolha retornou 200
  no mesmo turno com `selected_option_ids:["1"]`.
- O trace mostrou que o provedor concluiu uma segunda chamada, mas abriu novamente
  a mesma pergunta com um novo `checkpoint_id`; por isso o assistant permaneceu
  vazio e o runner expirou após 240 s. O 404 e `context canceled` posteriores são
  efeitos do teardown.
- Um probe local com o agente AGY real mostrou que a representação dupla vira o
  resultado de tool `A1: Rapidez, 1`; o mesmo harness consegue continuar quando o
  modelo tolera esse formato, portanto a serialização dupla isolada não explica
  todos os provedores. A captura Railway, porém, torna falsificável a sensibilidade
  do provedor ao resultado ambíguo.
- Está sendo criado um repro curto no seam real
  `WorkspaceAgentRuntime + RouterLLMBridge + Agent`, substituindo somente o modelo
  externo. Ele repete o checkpoint quando recebe `A1: Rapidez, 1` e exige que uma
  escolha produza um único checkpoint seguido de `DECISÃO REGISTRADA`. A primeira
  execução atingiu o SDK mas usou o wire shape incorreto para opções; a fixture foi
  corrigida para strings. A execução seguinte alcançou a pergunta real e revelou
  também o evento genérico `WAITING_FOR_USER`, sem `checkpoint_id`; o driver passa
  a responder e contar somente checkpoints com handle de aplicação antes de medir
  a duplicação. O primeiro detector procurou um `ToolMessage`, mas o resultado do
  hook atravessa o bridge como mensagem de assistente (`A1: Rapidez, 1`), conforme
  o probe real anterior; a fixture foi alinhada a esse formato. Nenhuma mudança de
  produto havia sido feita nesse ponto. O repro correto ficou vermelho em 2,9 s
  com dois checkpoints respondíveis em vez de um. A correção mínima em andamento
  separa escolha estruturada de resposta livre: `selected_option_ids` continua
  carregando a escolha e `freeform_response` só é preenchido por texto realmente
  enviado pelo usuário. O mesmo repro AGY real ficou verde em 2,3 s após essa
  mudança; a asserção unitária antiga que exigia o ID duplicado como texto livre
  foi alinhada ao contrato corrigido.
- A primeira suíte backend ampliada após o green teve `55 passed, 5 skipped` e
  uma falha independente em
  `test_workspace_runtime_reuses_persisted_sdk_identity_after_restart`: o teste
  fixa `E:/agy-test-storage`, que é relativo sob `pathlib` no Linux desta cópia.
  Não expandir o caso 10 para essa fixture Windows; rerodar o conjunto excluindo
  somente esse baseline e manter a evidência explícita.
- Verificação local focada concluída: backend `55 passed, 5 skipped, 1 deselected`
  ao excluir somente o baseline Windows acima; frontend
  `MaestroRuntimeAdapter + AgentChatWindow + ReasoningAccordion` ficou em
  `60 passed`. Próximo: revisar o diff, commit/push em `dev`, aguardar o Railway
  no SHA exato e repetir somente o caso 10.
- O corte foi publicado em `5893bc5`; frontend e backend Railway ficaram em
  `SUCCESS` para esse SHA. O caso 10 avançou e persistiu exatamente
  `DECISÃO REGISTRADA` no mesmo turno, mas falhou porque um modal genérico ficou
  visível depois da conclusão. O trace teve um único POST de input e o modal
  restante usou a pergunta/opções default, não `Qual prioridade?`.
- Causa localizada no seam AGY real: além do checkpoint respondível emitido pelo
  `TurnControl`, `receive_steps()` repassa o step histórico `WAITING_FOR_USER` e
  `_events_for_step()` o converte em outro `CHECKPOINT` sem `checkpoint_id`, pergunta
  ou opções. O frontend abre corretamente esse evento inválido como modal default.
  O repro será endurecido para exigir um único evento `CHECKPOINT` total antes da
  correção mínima no boundary. O teste ficou vermelho em 3,0 s com dois eventos;
  a correção descarta somente o replay `WAITING_FOR_USER` sem handle. O repro
  voltou a verde em 2,5 s e a suíte backend focada repetiu
  `55 passed, 5 skipped, 1 deselected`.
- O corte foi publicado em `e01af54`; frontend/backend Railway ficaram em
  `SUCCESS`. Nova repetição do caso 10 voltou a expirar com assistant vazio.
  O trace mostrou o mesmo `Qual prioridade?` aberto novamente como checkpoint
  respondível após o primeiro POST 200. O provedor estava saudável e concluiu a
  chamada em ~8,9 s; a rodada anterior do caso chegou a `DECISÃO REGISTRADA`,
  confirmando retry/não determinismo do modelo.
- Próximo repro: o modelo-double AGY real repetirá exatamente uma vez a mesma
  pergunta mesmo com resposta estruturada válida. O `TurnControl` deverá tornar a
  interação idempotente por pergunta+opções dentro do mesmo turno, reaplicando a
  decisão aceita sem publicar outro checkpoint ao usuário.

Próximo passo exato atualizado: commit/push deste corte em `dev`, validar frontend
e backend Railway no SHA exato e repetir somente o caso 10. Quando verde,
completar este handoff, criar a conversa limpa e encerrar conforme a ordem
terminal acima.

## Gate manual obrigatório antes da integração em `main`

Quando os casos 10–14 estiverem verdes, congelar o SHA de `dev`, executar as
suítes locais focadas e fazer o único passe independente Standards + Spec
previsto para a onda. Em seguida, **parar e entregar ao usuário uma checklist
de testes locais**.

O usuário executará esses testes no próprio ambiente e dará feedback. E2E
Railway verde, testes automatizados verdes e code review não substituem essa
aceitação. Somente uma aprovação explícita do usuário depois dos testes locais
autoriza:

1. consolidar os commits `main..dev` por squash;
2. integrar o resultado em `main`;
3. publicar e validar o SHA definitivo de `main` no Railway;
4. fechar as issues Wave 2 restantes com evidência do SHA permanente;
5. remover a branch remota `dev`, depois de confirmar que `main` contém toda a
   árvore de produto validada.

Se o usuário encontrar qualquer regressão, continuar as correções em `dev`,
repetir somente os testes afetados e apresentar novamente a checklist. Não
fazer squash, merge, force-push ou exclusão de branch enquanto essa aprovação
manual estiver pendente.

## HANDOFF IMEDIATO — 2026-09-02 00:15 BRT

Determinação mais recente do usuário: interromper esta conversa e fazer handoff
agora. O caso 10 **ainda não está verde**. Não executar casos 11–14 até fechá-lo.

### Estado Git e Railway

- Cópia de trabalho válida:
  `/home/gustavo/codex-work/inteligencia_licitacoes_ia-20260901`.
- Branch `dev`; HEAD publicado: `e01af54`
  (`fix: suppress stale AGY waiting checkpoint replay`).
- `e01af54` está em `SUCCESS` no frontend e backend Railway.
- Commit anterior publicado: `5893bc5`
  (`fix: keep AGY option answers unambiguous`).
- Dois arquivos preexistentes não rastreados pertencem ao usuário e devem ser
  preservados: `docs/handoffs/repository-open-issues-closure-plan.md` e
  `docs/research/agy-sdk-usage-audit-2026-09.md`.
- No momento do handoff há mudanças deliberadamente **não commitadas** somente em
  `backend/tests/test_railway_agy_runtime.py` (novo repro vermelho de retry) e
  neste handoff. Não há mudança de produto não commitada.

### O que os dois cortes resolveram

1. `5893bc5` separou escolha estruturada de texto livre no
   `TurnControl.answer()`. `selected_option_ids:["1"]` não é mais duplicado como
   `freeform_response:"1"`; o tool-result deixou de ser ambíguo
   (`A1: Rapidez, 1`).
2. O teste usa `WorkspaceAgentRuntime + RouterLLMBridge + Agent` reais e substitui
   somente o modelo externo. O primeiro ciclo foi vermelho com dois checkpoints
   e verde após a separação da resposta.
3. A primeira execução Railway em `5893bc5` persistiu exatamente
   `DECISÃO REGISTRADA` no mesmo `turn_id`, mas abriu depois um modal default.
   Causa: `receive_steps()` reemitia um marcador histórico `WAITING_FOR_USER` sem
   handle; `e01af54` passou a descartar somente esse marcador. Repro real:
   vermelho com dois eventos CHECKPOINT totais, verde com um.

### Vermelho atual e causa mais provável

A repetição isolada do caso 10 em `e01af54` recebeu o primeiro checkpoint real,
enviou um único POST `/input` 200 com `selected_option_ids:["1"]`, mas o provedor
abriu novamente **a mesma pergunta respondível** (`Qual prioridade?`, mesmas duas
opções) com novo `checkpoint_id`. O runner não responde o segundo checkpoint e
expirou após 240 s com assistant vazio. O status do provedor estava saudável e a
última chamada registrada terminou em ~8,9 s. A rodada anterior havia concluído,
portanto é retry/não determinismo do modelo, não transporte travado.

O repro local foi atualizado, mas ainda não commitado:

```bash
backend/.venv/bin/pytest -q \
  backend/tests/test_railway_agy_runtime.py::test_real_agy_choice_resumes_once_without_reopening_the_same_checkpoint
```

Resultado atual: vermelho em ~2,9 s, `Expected 1 checkpoint, got 2`. O
`_RetryingChoiceCheckpointRouter` chama a mesma interação exatamente duas vezes e
depois retorna `DECISÃO REGISTRADA`. Isso reproduz o comportamento Railway pelo
seam AGY real.

### Próximo passo único

Implementar em TDD a idempotência da interação dentro de uma instância de
`TurnControl`:

- criar uma chave exata e segura por pergunta + opções normalizadas;
- quando uma decisão for aceita, guardar o `QuestionHookResult` correspondente
  somente nessa instância/turno;
- se `handle_interaction()` receber novamente a mesma chave no mesmo turno,
  retornar a decisão guardada sem criar `checkpoint_id` novo e sem publicar outro
  evento ao usuário;
- perguntas diferentes continuam interrompendo normalmente; não criar cache
  global/durável e não ampliar `AgentProtocol`, `AgentEventType` ou
  `AgentInputContext`.

Primeiro observar o repro acima ficar verde. Depois rodar:

```bash
backend/.venv/bin/pytest -q \
  backend/tests/test_turn_control.py \
  backend/tests/test_wave2_sse.py \
  backend/tests/test_workspace_endpoints.py \
  backend/tests/test_railway_agy_runtime.py \
  backend/tests/test_maestro_antigravity_sdk.py \
  -k 'not test_workspace_runtime_reuses_persisted_sdk_identity_after_restart'
```

Baseline esperado antes do novo cache: `55 passed, 5 skipped, 1 deselected`. O
teste deselected fixa `E:/agy-test-storage`, que não é absoluto em Linux e não
pertence ao caso 10. Frontend relacionado está em `60 passed` e não mudou.

Quando verde: atualizar este documento, commit/push em `dev`, aguardar frontend e
backend Railway no SHA exato e repetir **somente o caso 10**. Só depois do caso 10
verde a próxima conversa pode avançar ao caso 11. Não fazer revisão, squash, merge
em `main` ou exclusão de branch neste ponto.

### Continuação após o handoff — idempotência local verde

- O repro de retry foi confirmado vermelho antes da mudança de produto:
  `Expected 1 checkpoint, got 2` em ~2,6 s.
- `TurnControl` agora deriva uma chave efêmera da pergunta projetada e das opções
  públicas normalizadas (`id` + `label`). Quando uma resposta é aceita, o
  `QuestionHookResult` fica guardado somente naquela instância/turno.
- Se o AGY repetir exatamente a mesma interação no mesmo turno, o hook devolve a
  decisão já aceita sem gerar novo `checkpoint_id` e sem publicar outro evento.
  Perguntas/opções diferentes continuam seguindo o fluxo HITL normal.
- O mesmo repro ficou verde em ~2,3 s e terminou com um único checkpoint seguido
  de `DECISÃO REGISTRADA`.
- Regressão backend focada: `55 passed, 5 skipped, 1 deselected`; o único teste
  excluído continua sendo o baseline Windows `E:/agy-test-storage` documentado
  acima. `git diff --check` limpo.
- Próximo passo: commit/push deste corte em `dev`, confirmar Railway no SHA exato
  e repetir somente o caso 10 determinístico.
