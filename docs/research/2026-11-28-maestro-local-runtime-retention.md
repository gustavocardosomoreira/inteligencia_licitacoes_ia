# Retenção de LocalRuntime por workspace — resultado focal

Data: 2026-11-28. Experimento isolado sobre X3 `8f3a87ab9fca3603a5e991165759e197f58b6c5f`.
Branch `codex/maestro-local-runtime-substitution`. Executado na conversa principal, sem subagentes.

## Resultado

A regressão observada no primeiro patch foi corrigida no recorte testado sem
restaurar arrays de mensagens no Zustand, snapshots próprios ou outro escritor.
Isso supera a rejeição da tentativa anterior **por aquele defeito específico**;
não aprova a migração completa nem demonstra equivalência em cenários não testados.

## Causa e interfaces públicas

`RemoteThreadListAdapter.storeKey` identifica a origem real dos dados. A chave
corretamente inclui o workspace. Ao trocar de origem, o runtime da lista descarta
corpos de conversas que a nova lista não contém. Conferido nos tipos instalados
`core/src/runtimes/remote-thread-list/types.ts:88–106,146–147` e na implementação
`react/client/RemoteThreadList.ts:109–121,828+`.

Não usar chave constante entre workspaces: o próprio contrato alerta que isso
transporta estado otimista e mutações de uma origem para outra. Não usar acessos
privados para impedir o descarte.

A composição agora conserva um host de runtime **montado por workspace visitado**.
`MaestroWorkspaceRuntimes.jsx` contém 28 linhas e guarda somente a lista de IDs;
mensagens permanecem nos runtimes assistant-ui. Cada host mantém seu próprio
adapter, catálogo com storeKey correto e hook de execução. O hook retém somente
a seleção da conversa daquele workspace; não segue a seleção global de outro.

O provider e o hook nativos ficam fora do `Activity` do React. Apenas a interface
fica dentro dele: quando oculta, seus efeitos param e seu estado é preservado;
o dono da execução continua montado. Referência pública:
https://react.dev/reference/react/Activity . React já instalado, sem upgrade.

`AgentChatWindow` usa essa mesma composição. O harness de contrato foi ligado a
ela, não a uma implementação simplificada paralela. Os cinco arquivos do patch
anterior não foram restaurados; a economia original foi mantida com a cola nova
explicitamente incluída na contagem.

## Evidência

1. Antes do ajuste: `npm test -- --run src/adapters/maestroLocalRuntimeSubstitution.test.jsx --reporter=dot`
   reproduziu **3 pass / 1 fail**, no retorno ao workspace sem persistência final.
2. Após a composição: os quatro testes passaram.
3. O teste de workspace foi reforçado: a resposta recebe mais um delta enquanto
   outro workspace está visível; ao retornar, mostra o texto atualizado. Verifica
   ausência de cancelamento remoto, de novo stream e de requests cruzando
   workspace e conversation incorretos. As expectativas originais não foram removidas.
4. Verificação focal final:
   `npm test -- --run src/adapters/maestroLocalRuntimeSubstitution.test.jsx src/components/AgentChatWindow.test.jsx --reporter=dot`
   — **51 pass / 0 fail** (4 de integração do adapter + 47 da janela).
5. `npm run build`: passou; aviso existente de chunk maior que 500 kB.
6. Oxlint nos arquivos afetados: exit 0, **10 warnings**, todos no adapter
   experimental. Não foi declarado lint sem avisos. `git diff --check`: passou.

Os quatro testes do adapter usam React/assistant-ui reais e HTTP controlado;
os 47 da janela usam a infraestrutura/mocks já existentes nessa suíte. Não são
51 testes de backend real. Mensagens de aborto no stderr ocorrem no cancel e no
cleanup das fixtures com stream aberto; não foram ocultadas.

## Saldo produtivo completo contra X3

| Arquivo | Adições | Remoções | Saldo |
| --- | ---: | ---: | ---: |
| MaestroRuntimeAdapter.js | 97 | 408 | -311 |
| AgentChatWindow.jsx | 13 | 8 | +5 |
| MaestroComposerExtensions.jsx | 1 | 1 | 0 |
| MaestroConversationSurface.jsx | 0 | 2 | -2 |
| workspaceStore.js | 2 | 3 | -1 |
| MaestroWorkspaceRuntimes.jsx (novo; incluído apesar de untracked) | 28 | 0 | +28 |
| **Total frontend** | **141** | **422** | **-281** |

Backend, migrations, pins, lockfiles e CSS inalterados. Testes e documentação
excluídos dessa contagem textual, que inclui comentários e linhas em branco.
A correção de retenção custa 39 linhas líquidas além da tentativa de -320.
Isso demonstra redução neste recorte; não anula todo o crescimento anterior do plano.

## Limites e decisão

- Os hosts visitados permanecem montados até a página ser desmontada. Há custo
  de memória por workspace visitado. Não foi criado algoritmo de eviction,
  serialização, scheduler ou persistência para escondê-lo.
- Não se mantém execução após desmontar a página inteira; esse caminho não foi
  ampliado nem validado. Os testes cobrem navegação entre workspaces no host vivo.
- Continuam pendentes os cenários enumerados no relatório original: reload da
  fila pausada e da resposta final, defaults/legado/elevador completos, preferência
  de verbose em andamento, paginação de atividade, reconciliação tardia,
  root/child, HITL/restart409, links e a apresentação da fila no composer.
- A fila externa continua única, com a fila interna Local desligada; ela ainda
  não aparece como `composer.queue` nesse desenho. Isso **não foi resolvido**.
- Não houve teste visual completo, backend/AGY/provider/BD real ou Railway.

**Decisão focal:** retenção pública por composição React + assistant-ui é viável
nos fluxos testados e conserva redução real. O LocalRuntime não precisa ser
abandonado por esse impedimento. O patch permanece candidato experimental; ainda
não deve ser integrado como migração equivalente. Nenhum commit, push, merge,
deploy, alteração de plano/ticket ou dado de usuário.

O relatório/patch/logs da primeira tentativa foram preservados como evidência.
