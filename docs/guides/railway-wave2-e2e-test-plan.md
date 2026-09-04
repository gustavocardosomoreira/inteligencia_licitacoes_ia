# Plano E2E — Railway Dev / Wave 2

## Objetivo

Converter os 14 testes manuais do chat Maestro em uma suíte E2E repetível
contra o app publicado em:

`https://frontend-dev-5151.up.railway.app/`

A suíte deve detectar as regressões já observadas — eco da mensagem do usuário,
resposta repetida, pills agregados e perda de atividade após reload — e impedir
que voltem a ser declaradas resolvidas apenas por testes unitários insuficientes.

## Estado atual confirmado

- O ambiente Railway dev abre corretamente, mas inicia sem workspaces.
- O repositório usa Vitest, mas ainda não possui Playwright, Cypress ou outra
  infraestrutura E2E.
- Testes manuais atualmente vermelhos: 2, 3, 4, 7 e 9.
- Testes manuais atualmente verdes: 1, 5, 6 e 8.
- Testes 10–14 ainda precisam de validação conclusiva.

## Seams públicos propostos

Antes de implementar, confirmar estes três seams. Os testes não devem acessar
funções privadas nem consultar tabelas diretamente.

1. **UI do navegador:** DOM visível, ARIA e `data-testid` do app publicado.
2. **API pública:** endpoints HTTP/SSE usados pelo próprio frontend, incluindo
   histórico, conversas, activity, cancelamento e checkpoint.
3. **Identidade do deploy:** endpoint de saúde/versão que exponha o SHA
   publicado, para não executar E2E contra um deploy antigo.

Persistência será verificada recarregando/trocando conversas e consultando a
mesma API pública usada pelo frontend, nunca o banco diretamente.

## Estratégia em duas camadas

### 1. Contract E2E determinístico — obrigatório em cada deploy dev

Executa navegador, frontend, backend, PostgreSQL, SSE e persistência reais.
Somente o limite externo do agente é roteirizado. Um `E2E Agent` deve emitir
cenários públicos previsíveis, habilitado exclusivamente quando:

- `E2E_TEST_MODE=true` no ambiente dev;
- a requisição apresenta um token E2E secreto;
- o ambiente não é produção.

O agente roteirizado não deve ser escolhido por texto mágico enviado pelo
usuário em produção. A seleção acontece por contexto E2E autenticado no limite
do agente. Ele precisa suportar estes cenários:

- resposta curta única;
- deltas de texto lentos;
- pensamento longo cancelável;
- resposta final cancelável;
- ferramentas com payload contendo um sentinel secreto;
- checkpoint com três opções e continuação no mesmo turno;
- trajetória pai/filho confirmada e trajetória não confirmada;
- resposta sem atividade exibível;
- turno longo para conflito 409;
- sequência defeituosa de snapshots/steps repetidos usada para reproduzir a
  regressão do `oi`.

### 2. Live AGY smoke — noturno ou manual antes de release

Usa o AGY real e não deve bloquear todo push por variação do modelo. Cobre:

- uma mensagem simples;
- uma ferramenta real com projeção segura;
- um checkpoint real;
- uma análise profunda real com resultado final e limite de repetição de
  `ler_documento`.

Falhas live geram artefato e alerta; após confirmação de reprodutibilidade,
viram casos determinísticos na camada contract.

## Infraestrutura proposta

Adicionar ao frontend:

```text
frontend/
  playwright.config.ts
  e2e/
    fixtures/railway.ts
    support/api.ts
    support/assertions.ts
    specs/
      01-loading.spec.ts
      02-message-contract.spec.ts
      03-turn-activity.spec.ts
      04-interruption.spec.ts
      05-checkpoint.spec.ts
      06-deep-analysis.spec.ts
      07-concurrency.spec.ts
```

Scripts sugeridos:

```json
{
  "test:e2e:contract": "playwright test --grep-invert @live",
  "test:e2e:live": "playwright test --grep @live"
}
```

O fixture cria um workspace com nome único por execução, cria duas conversas,
seleciona uma conversa e guarda somente IDs pertencentes ao próprio teste. O
teardown remove apenas esses recursos, usando a API pública e identificadores
exatos. Em caso de falha, preservar recursos até os artefatos serem coletados.

## Seletores estáveis necessários

Adicionar atributos semânticos onde ainda não existem:

```text
data-testid="chat-window"
data-testid="chat-input"
data-testid="chat-send"
data-testid="chat-stop"
data-testid="chat-message"
data-message-role="user|assistant"
data-message-id="..."
data-turn-id="..."
data-testid="reasoning-pill"
data-testid="activity-item"
data-activity-type="..."
data-testid="conversation-switcher"
data-testid="checkpoint-option"
data-testid="subagent-trajectory"
data-attribution="verified|unverified"
data-testid="chat-safe-error"
```

Os testes devem localizar controles por role/label primeiro. `data-testid` é
reservado para identidade de mensagem, turno e atividade que não possui nome
acessível estável.

## Casos E2E

### E2E-01 — Carregamento e hard refresh (manual 1)

**Arrange:** workspace e conversa principal criados pelo fixture.

**Act:** abrir o workspace; aguardar hidratação; executar reload sem cache.

**Assert:** chat abre na mesma conversa, sem erro visível, sem console error
não permitido e com requests de workspace/conversations/chat/activity 2xx.

### E2E-02 — Mensagem simples sem eco ou duplicação (manual 2)

**Arrange:** cenário determinístico retorna `Resposta E2E única.`. O stream de
regressão também entrega um step/snapshot ecoando o input e snapshots completos
repetidos, para provar que o contrato os normaliza corretamente.

**Act:** enviar `oi-e2e-<run-id>` e aguardar o turno terminal.

**Assert UI:** exatamente uma mensagem user com o texto exato; exatamente uma
mensagem assistant; assistant não começa nem contém o input por eco; a literal
`Resposta E2E única.` aparece exatamente uma vez.

**Assert API:** GET do histórico retorna os mesmos dois papéis/conteúdos e um
único assistant. Reload repete as mesmas asserções.

Este é o primeiro tracer bullet e deve ficar vermelho antes da correção atual.

### E2E-03 — Duas mensagens, dois pills (manual 3)

**Arrange:** turno A emite steps `A1/A2`; turno B emite `B1/B2`.

**Act:** enviar duas perguntas curtas sequencialmente.

**Assert:** há dois assistant messages com `data-turn-id` distintos e dois
pills. Pill A contém somente A1/A2; pill B somente B1/B2. Nenhum step aparece
duas vezes.

### E2E-04 — Persistência e isolamento de conversa (manual 4)

**Act:** depois do E2E-03, reload; trocar para conversa B, enviar conteúdo B;
voltar à conversa A.

**Assert:** mensagens, respostas, pills, turn IDs e steps permanecem. Conteúdo
A nunca aparece em B e conteúdo B nunca aparece em A.

### E2E-05 — Interrupção durante pensamento (manual 5)

**Arrange:** cenário emite atividade de reasoning e aguarda cancelamento.

**Act:** enviar tarefa longa; aguardar pill/activity; clicar Interromper.

**Assert:** turno chega a `stopped`; mensagem segura de interrupção aparece;
stream deixa de produzir atividade; pill registra a etapa terminal uma vez.

### E2E-06 — Interrupção durante resposta (manual 6)

**Arrange:** resposta emite deltas conhecidos a cada intervalo controlado.

**Act:** interromper depois do segundo delta.

**Assert:** guardar texto no instante do stop; após uma janela maior que três
intervalos, texto e activity não aumentam. Estado final é `stopped`, não
`completed`.

### E2E-07 — Persistência da interrupção (manual 7)

**Act:** reload após E2E-05/06 e alternar conversa.

**Assert:** mensagem interrompida, status `stopped`, pill e atividade terminal
continuam visíveis e ligados ao mesmo `turn_id`.

Este caso deve ficar vermelho com a regressão atualmente publicada.

### E2E-08 — Atividade real-time e redaction (manual 8)

**Arrange:** tool call `buscar_evidencia_e2e` recebe internamente argumentos
com `E2E_SECRET_SENTINEL` e um ID privado.

**Act:** executar tarefa e observar DOM enquanto o stream está aberto.

**Assert:** activity aparece antes da resposta terminal e mostra somente nome e
estado seguro da ferramenta. Sentinel, argumentos, payload bruto, ID privado e
metadados de provider não aparecem no DOM, SSE público nem GET `/activity`.

### E2E-09 — Três pills separados após reload (manual 9)

**Arrange:** três turnos com marcadores mutuamente exclusivos A/B/C.

**Act:** expandir cada pill antes e depois de reload.

**Assert:** cardinalidade de pills é três; cada pill possui exatamente seu
conjunto esperado de steps e seu próprio `turn_id`; nenhum pill global aparece
no fim da conversa.

### E2E-10 — Checkpoint com até três opções (manual 10)

**Arrange:** cenário emite pergunta real com três opções.

**Act:** escolher opção 2.

**Assert:** modal/pill mostra pergunta e no máximo três opções; continuação usa
o mesmo `turn_id`; nenhuma segunda execução concorrente é aberta; não ocorre
409; resposta continua e termina. Após reload, pergunta, escolha e continuação
permanecem na activity do turno.

### E2E-11 — Análise profunda finita e persistida (manual 11)

**Arrange:** candidato fixture com arquivos conhecidos; cenário pai/filho
determinístico e, no smoke live, um candidato real estável.

**Act:** solicitar análise profunda.

**Assert:** conversa atual não muda; progresso do pai e filho aparece;
`ler_documento` respeita um limite explícito por documento/cenário; existe uma
resposta final não vazia; turno termina; reload preserva resultado e activity.

No smoke live, falhar se houver repetição sem progresso do mesmo documento
acima do limite acordado ou ausência de resultado terminal dentro do timeout.

### E2E-12 — Atribuição confirmada do filho (manual 12)

**Arrange:** emitir uma trajetória com relação explícita pai/filho e outra com
somente um SDK ID não verificado.

**Assert:** relação explícita aparece como verified; a inferida é ocultada ou
rotulada unverified; nenhum nome de ferramenta é deduzido de thought text.

### E2E-13 — Turno sem atividade não cria pill (manual 13)

**Arrange:** resposta curta sem activity exibível.

**Act:** enviar pergunta e recarregar.

**Assert:** resposta aparece, mas nenhum pill vazio ou herdado aparece antes ou
depois do reload.

### E2E-14 — Concorrência com erro seguro (manual 14)

**Arrange:** primeiro turno fica controladamente ativo.

**Act:** tentar enviar segunda mensagem antes do término.

**Assert:** UI mostra erro seguro/compreensível correspondente ao 409; nenhuma
mensagem assistant falsa é criada; primeiro turno não é corrompido; após seu
término a conversa aceita uma nova mensagem normalmente.

## Ordem TDD de implementação

Executar verticalmente, um teste vermelho e uma correção mínima por vez:

1. E2E-02 — eco/duplicação e persistência.
2. E2E-03 — associação message/turn/pill.
3. E2E-04 + E2E-09 — hidratação e isolamento.
4. E2E-07 — `stopped` durável.
5. E2E-05, E2E-06 e E2E-08 — travar os comportamentos atualmente verdes.
6. E2E-10 — checkpoint.
7. E2E-11 + E2E-12 — deep analysis e atribuição.
8. E2E-13 + E2E-14 — ausência de pill e concorrência.
9. E2E-01 — smoke final de bootstrap/hard refresh em todos os projetos.

Não escrever todos os testes primeiro. Cada slice deve ficar vermelho na
regressão correspondente, receber a menor correção e ficar verde antes do
próximo.

## Execução no CI/Railway

1. Push no branch dev dispara deploy Railway.
2. Job E2E aguarda backend e frontend reportarem `healthy` **e o mesmo SHA do
   push**. Apenas HTTP 200 não basta.
3. Executar contract suite com um workspace por worker; testes de concorrência
   usam worker isolado.
4. Em falha, publicar trace Playwright, screenshot, vídeo, console, requests
   relevantes e transcrição SSE redigida.
5. Não esconder falhas determinísticas com retries. Um retry de infraestrutura
   pode existir somente para falha de navegação/502 do deploy e deve preservar
   o primeiro trace.
6. Live smoke roda nightly e por `workflow_dispatch` antes de release.

## Critério de conclusão

- Os cinco casos atualmente vermelhos falham antes das respectivas correções e
  passam depois.
- Os casos atualmente verdes permanecem verdes.
- Os 14 casos passam no Railway dev no SHA esperado.
- E2E-02 prova no histórico durável que não há eco/duplicação.
- E2E-03/04/07/09 provam que pills e `stopped` sobrevivem reload por turno.
- Nenhum teste depende de sleeps arbitrários, ordem de candidatos PNCP ou texto
  livre imprevisível do modelo real.
