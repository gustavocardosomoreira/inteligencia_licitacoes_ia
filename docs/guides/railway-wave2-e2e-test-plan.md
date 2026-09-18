# Plano E2E canônico — Investigation / Deep Analysis e Railway DEV

`status`: `CANÔNICO — MATRIZ PRÉ-GATE DA #97`

`versão`: `2026-09-17`

`escopo`: [#94](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/94),
[#147](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/147),
[#152](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/152),
[#148](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/148),
[#149](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/149),
[#153](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/153),
[#150](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/150),
[#151](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/151) e
gate [#97](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/97)

Este documento substitui, no mesmo arquivo, o plano histórico de 14 casos. Ele é a
lista executável e versionada que deve ser revisada antes de qualquer nova execução
contra Railway DEV. Não autoriza deploy, alteração de configuração, reset de dados,
execução remota ou mudança de produto.

## 1. Autoridade e referências

Esta matriz aplica, sem redefinir, os contratos de:

- [`deep_analysis_investigation.md`](../architecture/deep_analysis_investigation.md),
  especificação-pai da #94;
- [`deep_analysis_investigation_engineering_spec.md`](../architecture/deep_analysis_investigation_engineering_spec.md),
  contrato de engenharia e matriz de evals;
- [`deep_analysis_investigation_e2e_scenarios.md`](../architecture/deep_analysis_investigation_e2e_scenarios.md),
  narrativas canônicas de aceitação de produto;
- [ADR-006](../adr/ADR-006-subagent-architecture.md), sobre trajetórias filhas
  adaptativas;
- [ADR-016](../adr/ADR-016-workspace-first-adaptive-maestro-interaction.md), sobre
  interação Workspace-first, atividade segura e steering;
- [`wave2-final-handoff.md`](../handoffs/wave2-final-handoff.md), handoff corrente;
- [`INSTALL.md`](INSTALL.md), contrato operacional Railway/AGY;
- [`frontend/e2e/README.md`](../../frontend/e2e/README.md), operação da suíte atual;
- [`frontend/e2e/railway-wave2.spec.js`](../../frontend/e2e/railway-wave2.spec.js),
  os 19 casos Railway existentes.

Em conflito, vale a ordem de autoridade definida no handoff. O teste não pode
congelar uma topologia, ferramenta ou layout que a especificação deixou adaptativo.

## 2. Resposta de gate: o que testar antes de exigir pai/filho

**Sim: antes de procurar uma relação pai/filho, deve-se testar a própria Deep
Analysis pelos seus contratos públicos observáveis.** Uma execução live não deve
falhar porque o Maestro resolveu a pergunta diretamente, escolheu outra ferramenta,
não abriu filho ou não usou o layout imaginado pelo teste.

Em toda Deep Analysis live são obrigatórios:

1. conclusão finita dentro do timeout, sem loop ou repetição sem progresso;
2. uma única síntese terminal do Maestro para o turno raiz;
3. questão/escopo inteligíveis, fontes/proveniência para afirmações materiais e
   limitações ou lacunas explícitas;
4. persistência da resposta e do estado terminal após reload;
5. atividade pública apenas quando permitida, sempre redigida e atribuída por IDs da
   aplicação;
6. quando houver launch de filho, atribuição pai/filho verificada, estado somente
   leitura e ausência de IDs/payloads privados.

Não são obrigatórios em live: uma tool específica, `ler_documento`, um número de
tool calls, a existência ou quantidade de filhos, fan-out, retomada física de um
filho, reasoning visível, quantidade de pills ou uma composição visual específica.
Essas ramificações devem ser forçadas na camada determinística.

Há dois tipos obrigatórios de Deep Analysis na matriz:

- **pergunta limitada:** pode terminar diretamente no Maestro, sem child; o contrato
  determinístico deve provar explicitamente essa alternativa e o live deve aceitá-la;
- **pergunta realmente multidocumento:** pode gerar child ou fan-out; o contrato
  determinístico deve forçar launch, vínculo, síntese e persistência. No live, child
  e fan-out são observados e validados quando ocorrerem, nunca presumidos.

## 3. Classificação e regra de aprovação

| Classificação | Uso | Regra |
| --- | --- | --- |
| **Determinístico** | Backend/contract e adapter/UI com fixtures roteirizadas | Hard gate: todos os asserts devem passar; não há tolerância por escolha da LLM. |
| **Live probe** | Railway DEV com AGY/provider/configuração reais | Contratos públicos e invariantes de segurança são hard gate. Uma ramificação adaptativa não escolhida é registrada como `NÃO EXERCITADA`, não como falha nem como sucesso daquela capacidade. |
| **Ambos** | Mesmo comportamento provado deterministicamente e observado live | O determinístico prova a ramificação exata; o live prova integração e segurança sem congelar a trajetória. |

Estados válidos por cenário: `PASSOU`, `FALHOU`, `NÃO EXERCITADO` (somente
condição adaptativa) ou `ABORTADO NO PREFLIGHT`. `SKIP` genérico não é aceito.

### Obrigatório versus adaptativo no live

| Sempre obrigatório | Dependente da trajetória adaptativa |
| --- | --- |
| uma mensagem user durável por envio aceito e uma síntese assistant terminal por turno concluído | reasoning visível e existência/quantidade de pills |
| término finito, ausência de eco/duplicação/loop e estado terminal coerente | nome, quantidade e ordem concreta das ferramentas escolhidas pela LLM |
| persistência/reload, isolamento de conversa/workspace e timer terminal congelado quando houver atividade | criação, quantidade, papel ou modelo de filhos |
| segurança/redaction no DOM, SSE, histórico, activity, checkpoint, artifact e inspeção | fan-out, batch interno ou retomada física de trajetória |
| provenance/fontes/limitações para claims materiais e uma única síntese do Maestro | layout exato de painel, posição visual e sequência Thinking/Tool |
| atribuição verificada de qualquer child efetivamente lançado | existência de child em uma Deep Analysis multidocumento live |
| HITL, cancelamento, conflito e steering coerentes quando a respectiva interação foi alcançada | redação literal da LLM além de marcadores necessários ao oráculo semântico |

## 4. Fixtures, headers e artefatos

### 4.1 Fixtures determinísticas

| Fixture | Conteúdo mínimo | Headers |
| --- | --- | --- |
| `F-CONTRACT-BASIC` | Workspace descartável criado por `/api/e2e/workspaces`, duas conversas e cenários de mensagem/activity/cancel/HITL/conflito | `X-E2E-Token: <secret>` e `X-E2E-Scenario: <scenario>` |
| `F-CONTRACT-INV-LIMITED` | Candidate/Dossier estável com uma pergunta respondível por estado admitido ou uma leitura limitada | headers E2E; cenário que **proíbe launch** e emite síntese/proveniência determinísticas |
| `F-CONTRACT-INV-MULTIDOC` | candidato com ao menos dois documentos conhecidos, claims/fontes verificáveis, sentinel privado e Investigation vinculada | headers E2E; cenário que **força launch** e tool call/result conhecidos |
| `F-CONTRACT-WIDE` | população sintética de cerca de 200 candidatos, casos claros/ambíguos/contraditórios e delta posterior com duplicatas | headers E2E; cenários batch, selective fan-out, growth e duplicate-only |
| `F-CONTRACT-RETENTION` | Investigation aberta, trajetória ligada à conversa, checkpoint opcional e estado canônico suficiente para fallback | headers E2E; sem model/network call na transação de delete |

As fixtures acima descrevem o estado exigido pela matriz; sua implementação não faz
parte desta edição documental. A seleção por texto mágico de usuário é proibida. O
agente roteirizado só pode ser ativado por `E2E_TEST_MODE=true`, token válido e
ambiente não produtivo.

### 4.2 Fixture live

`F-LIVE-DEV` é um Workspace Railway DEV descartável cujo texto contém `[E2E]` (ou
`E2E_WORKSPACE_MARKER`) e que pertence integralmente à execução. Deve conter:

- uma conversa criada pelo fixture e uma segunda conversa para isolamento;
- ao menos um candidato/documento conhecido para as perguntas limitadas;
- ao menos um candidato com mais de um documento relevante para o probe
  multidocumento;
- IDs exatos dos recursos criados, usados no cleanup; nenhum recurso preexistente é
  apagado, truncado ou reconfigurado.

Live real **não envia** `X-E2E-Token` nem `X-E2E-Scenario`. Os headers E2E provam a
camada contract, não a integração real do AGY.

### 4.3 Evidência mínima por execução

- relatório Playwright/JUnit com ID do cenário, classificação e resultado;
- SHA esperado e observado, payloads de `/health` e preflight;
- trace, screenshot, vídeo e console em falha;
- transcrição SSE e respostas HTTP relevantes, já redigidas;
- snapshots JSON de histórico, activity, Investigation/trajectory/artifact usados nos
  asserts;
- para live adaptativo, registro explícito de quais branches ocorreram: reasoning,
  tool, HITL, child, fan-out, steering e artifact.

Segredos, credenciais, argumentos/resultados brutos de tools, payloads do provider,
assinaturas, IDs privados e hidden Chain-of-Thought nunca entram nos artefatos.

## 5. Preflight e liveness da matriz Railway live

O preflight é um único cenário (`L-00`) e roda antes de qualquer mutação. Se falhar,
**abortar toda a matriz live** com estado `ABORTADO NO PREFLIGHT`; não produzir 19 ou
mais falsos negativos em cascata.

Ordem do preflight:

1. validar que o destino declarado é Railway `dev`, nunca production, e que
   `E2E_BASE_URL`, URL de backend/health, `E2E_WORKSPACE_ID`, marcador e SHA esperado
   foram fornecidos;
2. `GET <backend>/health`: exigir HTTP 200, JSON, `status: "ok"`,
   `database: "ready"`, `agy_storage: "ready"` e `sha` igual ao commit esperado;
3. `GET <frontend>/api/config/llm`: exigir 2xx e JSON, não HTML/502/503;
4. `GET /api/workspace/{id}`: exigir 2xx, o marcador E2E e o Workspace esperado;
5. listar conversas e ler chat/activity de uma conversa de probe sem erro;
6. criar e apagar somente uma conversa efêmera de preflight para provar escrita
   pública e cleanup exato; se o delete falhar, parar antes da suíte;
7. abrir o frontend, entrar no Workspace e confirmar shell/composer utilizáveis sem
   erro de página.

Falha de DNS, timeout de bootstrap, 502/503, health não ready, SHA divergente,
workspace ausente, proxy retornando HTML ou API/config indisponível é falha ambiental
de preflight. Nenhum cenário funcional começa e nenhuma correção de produto é
inferida desse resultado.

Durante a execução, três falhas consecutivas de liveness em endpoints básicos ou uma
mudança de SHA abortam o restante da matriz como ambiente perdido. Uma falha isolada
do cenário continua sendo falha funcional e preserva seu primeiro trace; retries não
podem mascarar regressões determinísticas.

## 6. Matriz backend/contract determinística

| ID / cenário | Camada | Fixture / headers | Pré-condições | Passos | Oráculo / asserts | Evidência | Classificação |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `B-01` Limite E2E autenticado | Backend/API | `F-CONTRACT-BASIC`; headers ausentes, inválidos e válidos | ambiente local/dev; produção simulada separadamente | chamar identity, setup e chat roteirizado | 403 sem token/modo ou em production; 2xx com token válido; cenário não é selecionável por texto do usuário | respostas HTTP e logs redigidos | Determinístico |
| `B-02` Mensagem/SSE idempotente | Backend/runtime | `F-CONTRACT-BASIC`; cenário `simple` e chave idempotente fixa | conversa vazia | enviar uma vez, repetir transporte, ler histórico | uma user + uma assistant duráveis; sem eco, snapshot duplicado ou segunda resposta; mesmo `turn_id` | SSE, chat JSON e activity | Ambos |
| `B-03` Reasoning público seguro | Backend/runtime | cenário com reasoning visível e sentinel privado | modo detalhado e modo conciso | streamar reasoning, concluir e hidratar | reasoning nunca vira message; só resumo permitido persiste; modo conciso não expõe texto; nenhum payload/CoT privado | SSE/activity/checkpoint serializados | Ambos |
| `B-04` Tool call/result distintos | Backend/runtime | cenário com duas chamadas reais da mesma tool e sentinels | turno ativo | emitir call/result A e call/result B | duas atividades ordenadas e IDs de aplicação distintos; cada result fecha a chamada correta; sem colapso, args/result bruto ou IDs privados | activity antes/depois de reload | Ambos |
| `B-05` HITL, continuação e replay | Backend/turn control | cenário pergunta A → tool → pergunta B; replay exato de A | handle ativo | responder A, executar tool, responder B e repetir A | mesmo turno; dois checkpoints apenas para A/B; replay exato reutiliza resposta; até três opções; sem 409/segundo lease | projection do turno e checkpoints | Ambos |
| `B-06` Cancelamento terminal | Backend/turn control | cenários reasoning-wait e streamed-response | turno cancelável | cancelar antes e durante resposta; injetar evento tardio | `stopped`; texto/activity congelados; evento tardio rejeitado; sem assistant vazio; Investigation permanece aberta | turn/activity/chat JSON | Ambos |
| `B-07` Leases e concorrência | Backend/API | duas conversas e dois workspaces | um root ativo | tentar segundo root na mesma conversa e executar root em conversa/workspace diferente | 409 seguro só na mesma conversa; primeiro stream preservado; outros contextos independentes | respostas, leases e projections | Ambos |
| `B-08` Investigation idempotente e scoped | Módulo/API | `F-CONTRACT-INV-LIMITED` | revisão referencial ativa | iniciar via chat, `@candidate` e ação com mesma chave; consultar em outro workspace | uma Investigation/mensagem; zero/um/muitos candidates permitidos; revisão imutável; cross-workspace negado | Investigation JSON e contagem persistida | Determinístico |
| `B-09` Deep Analysis limitada sem child | Runtime/contract | `F-CONTRACT-INV-LIMITED`; cenário sem launch | pergunta resolvível diretamente | executar pela conversa normal | nenhum child; término finito; uma síntese; provenance/limitações; sem deep stream paralelo | SSE, turns, artifact/checkpoint | Ambos |
| `B-10` Deep Analysis multidocumento com child forçado | Runtime/contract | `F-CONTRACT-INV-MULTIDOC`; cenário launch explícito | dois documentos/claims conhecidos | forçar launch, reads, child report e síntese | child ligado uma vez; tools delimitadas; uma síntese do Maestro; resultado não é promovido sem admission; reload preserva | turns/activity/artifact/histórico | Determinístico |
| `B-11` Atribuição provider → aplicação | Runtime/security | launch aceito presente e omitido do step stream; SDK ID não verificado | AGY contract simulado | processar as três variantes | launch explícito vira child verified; launch omitido materializa um child sintético; ID sem relação fica no pai/unverified; nunca inferir tool por thought | public events e DB projection | Ambos |
| `B-12` Resume e successor honesto | Investigation/runtime | trajetória resumível, não resumível e storage perdido | checkpoint e Focus Packet conhecidos | preparar continuação nas três condições | resume só quando adapter prova; demais criam successor ligado e seeded; UI metadata não finge mesmo agente físico | trajectory plan/checkpoint/lineage | Determinístico |
| `B-13` Retenção na exclusão | Investigation/conversation | `F-CONTRACT-RETENTION` | conversa inativa; variante com lease e falha de preflight | excluir e depois retomar em nova conversa | Investigation/scope/checkpoint/evidência sobrevivem; fallback sem rede/modelo; falha aborta atomicamente; lease ativo rejeita; successor posterior é honesto | transação, storage refs e projection | Determinístico |
| `B-14` Steering ordenado | Runtime/API | turno com boundary de tool, child e HITL | composer envia enquanto root ativo | enviar duas orientações, recarregar e enviar uma tardia | sem segundo lease; ordem/idempotência preservadas; applied na boundary segura; late vira successor normal; resposta final separada; HITL continua distinto | steering/activity/chat JSON | Ambos |
| `B-15` Batch antes de fan-out | Investigation/wide | `F-CONTRACT-WIDE` | ~200 candidatos com ambiguidade controlada | planejar, cobrir batch, declarar razões e lançar filhos seletivos | batch ocorre antes; fan-out bounded; um child por candidato não é default; cada deepening consome razão; uma síntese com unresolved/contradictions | plano, razões, trajectories e artifact | Determinístico |
| `B-16` Crescimento incremental | Investigation/scope | `F-CONTRACT-WIDE` com delta e duplicatas | síntese histórica já vinculada a snapshot | ingerir nova página/query e recompor | dedup canônico; duplicate-only não cria snapshot; mesma revisão; novo snapshot só na Investigation atribuída; novos avaliados primeiro; histórico reproduzível | snapshots, memberships e artifacts | Determinístico |
| `B-17` Artifact, provenance e admission | Investigation/evidence | fontes/quotes válidas, ausentes, misattributed e Benchmarking pré-#100 | syntheses controladas | projetar artifacts e tentar admissions | claim válido aponta todas as fontes; unsupported/misattributed/fabricated locator falha duro; limitações/open questions presentes; Benchmarking não inventa Finding | artifact JSON e erros de eval | Ambos |
| `B-18` Retry/idempotência de efeito | Runtime/capability | replay de model/tool e chave de admission fixa | primeira operação concluída | repetir stream/decisão/tool/admission | chamadas não idempotentes concluídas não são repetidas; evidence/finding não duplica; dois calls deliberadamente distintos continuam dois | contagens e IDs canônicos | Determinístico |
| `B-19` Privacidade total | Security projection | sentinels em provider, tool, checkpoint, steering e trajectory | todas as projeções disponíveis | serializar live, persistido, artifact e inspeção | nenhum segredo, raw args/result, private IDs, assinatura, transcript ou hidden CoT; termos comuns como “secretaria” continuam legíveis | busca de sentinels nos payloads | Ambos |
| `B-20` Estado terminal e timer source | Backend/activity | turnos complete/stopped/failed | timestamps controlados | finalizar e reconsultar | `ended_at` terminal imutável; novo turno não reabre anterior; elapsed deriva de start/end estáveis | projection antes/depois | Determinístico |

Cobertura existente de referência: [`test_investigation_cases_147.py`](../../backend/tests/test_investigation_cases_147.py),
[`test_focused_investigation_148.py`](../../backend/tests/test_focused_investigation_148.py),
[`test_active_turn_steering_149.py`](../../backend/tests/test_active_turn_steering_149.py),
[`test_investigation_projection_150.py`](../../backend/tests/test_investigation_projection_150.py),
[`test_investigation_product_evals_151.py`](../../backend/tests/test_investigation_product_evals_151.py),
[`test_conversation_retention_152.py`](../../backend/tests/test_conversation_retention_152.py),
[`test_wide_investigation_153.py`](../../backend/tests/test_wide_investigation_153.py),
[`test_railway_agy_runtime.py`](../../backend/tests/test_railway_agy_runtime.py),
[`test_turn_control.py`](../../backend/tests/test_turn_control.py),
[`test_turn_activity.py`](../../backend/tests/test_turn_activity.py) e
[`test_workspace_trajectories.py`](../../backend/tests/test_workspace_trajectories.py).

## 7. Matriz adapter/UI determinística

| ID / cenário | Camada | Fixture / headers | Pré-condições | Passos | Oráculo / asserts | Evidência | Classificação |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `U-01` Mensagens sem eco/duplicação | Browser + adapter | `F-CONTRACT-BASIC`; `simple` | conversa vazia | enviar, concluir, reload | uma user/assistant, mesmo conteúdo e `turn_id`; welcome excluído do oráculo | DOM, chat e trace | Ambos |
| `U-02` Pills por turno | Browser + adapter | activity A/B/C e turno sem activity | quatro turnos | expandir, reload e alternar conversa | pill somente no turno com activity; sem pill global/herdado/vazio; IDs e grupos isolados; reasoning pode estar ausente | DOM e activity | Ambos |
| `U-03` Tool calls/results na UI | Browser + adapter | duas tools iguais, payloads privados | activity disponível | expandir pill/inspeção antes/depois de reload | duas entradas canônicas em ordem; nomes/status seguros; nenhum payload/ID privado | DOM, activity e screenshot | Ambos |
| `U-04` Isolamento e seleção durável | Browser + adapter | duas conversas e dois workspaces | conteúdo mutuamente exclusivo | trocar, hard reload e retornar | conversa selecionada restaurada; nenhum vazamento cruzado de messages/pills/turns | DOM e requests | Ambos |
| `U-05` Cancelamento e freeze | Browser + adapter | reasoning-wait e streamed-response | stop visível | cancelar, aguardar, reload | status `Stopped`; texto/timer/activity congelados; sem bolha assistant vazia; retry posterior funciona | vídeo, DOM e projection | Ambos |
| `U-06` HITL e replay | Browser + adapter | A → tool → B e replay A | modal disponível | responder e recarregar | um turno; modal fecha; replay não reabre; pergunta/escolha/activity persistem; máximo três opções | DOM e projection | Ambos |
| `U-07` Concorrência e steering distintos | Browser + adapter | duas páginas + endpoint steering | root ativo | segundo root pela outra página; orientação pelo composer dono | segundo root recebe 409 seguro; steering não recebe 409 nem abre stream/lease; primeiro stream íntegro | requests, DOM e activity | Ambos |
| `U-08` Turno sem activity | Browser + adapter | cenário `no_activity` | conversa vazia | concluir e reload | resposta visível; nenhum pill vazio/herdado; se o provider em live emitir activity real, aplica-se `U-02`, não este assert exato | DOM | Determinístico |
| `U-09` Timer terminal | Browser + adapter | turno com activity e relógio controlado | turno concluído/stopped | capturar label, esperar, reload e iniciar novo turno | label não cresce; reload mantém; novo turno não reanima o anterior | DOM e timestamps | Ambos |
| `U-10` Deep Analysis limitada | Browser + adapter | `F-CONTRACT-INV-LIMITED` | ação/chat apontam para Maestro | executar sem child | uma síntese com fontes/limitações; conversa não troca; ausência de child é válida; persistência após reload | DOM, artifact e history | Ambos |
| `U-11` Child forçado e inspeção | Browser + adapter | `F-CONTRACT-INV-MULTIDOC` | launch determinístico | executar, abrir Inspecionar e voltar | vínculo verified, painel read-only, status/questão/candidato/fontes; composer continua dirigido ao Maestro; sem IDs privados | DOM, trajectory projection e trace | Determinístico |
| `U-12` Artifact e escopo histórico | Browser + adapter | síntese velha + Workspace crescido | dois snapshots | abrir artifact histórico e atualizado | contagens/scope distintos; fontes, claims, limitações/open questions; histórico não parece cobrir novos candidates | DOM e artifact JSON | Determinístico |
| `U-13` Steering persistente | Browser + adapter | turn longo com boundaries | composer ativo | enviar duas orientações, reload/reconnect | user messages imediatas, estados queued/applied em ordem, uma resposta terminal refletindo foco; nenhuma conversa filha gravável | DOM, requests e activity | Ambos |
| `U-14` Continuidade após delete | Browser + adapter | Investigation aberta em conversa descartável | checkpoint conhecido | excluir conversa, localizar Investigation e continuar | conversa some; Investigation/artifact permanecem; successor/limitação explícitos; nenhum transcript antigo fingido | UI index, projection e trace | Ambos |
| `U-15` Wide/growth | Browser + adapter | `F-CONTRACT-WIDE` | snapshot histórico + delta | mostrar recente, abrir sínteses | candidatos deduplicados no browser; lens reversível; cobertura histórica e nova não se misturam; uma síntese reconciliada | DOM e snapshots | Determinístico |
| `U-16` Segurança e acessibilidade do estado | Browser + adapter | parent/child/HITL/error/cancel | teclado e viewport desktop/mobile | navegar, inspecionar e buscar sentinels | status não depende só de cor; foco/labels operáveis; um principal surface no mobile; nenhuma informação privada | axe/manual trace e DOM | Determinístico |

Asserções do adapter devem reutilizar os contratos exercitados em
[`MaestroRuntimeAdapter.test.js`](../../frontend/src/adapters/MaestroRuntimeAdapter.test.js)
e as specs em [`frontend/e2e/specs`](../../frontend/e2e/specs/), sem transformar
detalhes internos do store em API pública.

## 8. Matriz Railway DEV live

| ID / cenário | Camada | Fixture / headers | Pré-condições | Passos | Oráculo / asserts | Evidência | Classificação |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `L-00` Preflight/liveness | Railway frontend/backend | `F-LIVE-DEV`; sem headers E2E | variáveis e SHA esperados | executar §5 | todos os checks verdes ou abortar matriz sem cenários funcionais | payloads e screenshot | Live probe |
| `L-01` Bootstrap/hard refresh | Railway browser/API | conversa efêmera | `L-00` passou | abrir, hard reload, reabrir | mesma conversa selecionada, composer utilizável, APIs 2xx, sem erro de página | trace/requests | Ambos |
| `L-02` Mensagem simples e reload | Railway live AGY | conversa vazia | provider disponível | enviar saudação curta, concluir e reload | uma user + uma assistant, sem eco/bloco duplicado, terminal e persistida | DOM/chat/activity | Ambos |
| `L-03` Dois turnos e activity condicional | Railway live AGY | duas perguntas, uma potencialmente com tool | `L-02` passou | concluir ambas e expandir activity existente | dois turnos/mensagens isolados; qualquer pill pertence ao próprio turno; zero activity também é válido; nada herdado/vazio | DOM/activity | Ambos |
| `L-04` Isolamento de conversa | Railway browser/API | duas conversas criadas pelo teste | ambas vazias | enviar marcadores, alternar e reload | conteúdo/turn/activity não cruza; seleção durável | DOM/chat/activity | Ambos |
| `L-05` Cancelamento durante turno | Railway live AGY | prompt suficientemente longo, sem exigir reasoning/tool | turno fica ativo | cancelar no primeiro estado observável | `Stopped`, stream cessa, sem assistant vazia, texto/activity congelam | vídeo/activity/chat | Ambos |
| `L-06` Cancelamento após texto e reload | Railway live AGY | resposta longa | deltas visíveis | cancelar após conteúdo, esperar e reload | conteúdo não cresce; terminal stopped persiste; retry novo funciona | DOM antes/depois | Ambos |
| `L-07` Tool/activity/redaction probe | Railway live AGY | pergunta que pode justificar uma tool real | activity detalhada permitida | executar e observar SSE/DOM/API | conclusão é obrigatória; se tool ocorrer, call/result seguros e ordenados; nenhuma tool específica é exigida; sem tool, branch `NÃO EXERCITADO` | SSE/DOM/activity | Live probe |
| `L-08` HITL simples | Railway live AGY | prompt que solicita decisão material | handle no mesmo processo | aguardar pergunta, responder e concluir | se HITL ocorrer: até três opções, mesmo turno, modal fecha e persiste; se não ocorrer: branch `NÃO EXERCITADO`, sem inventar falha de produto | DOM/requests/activity | Live probe |
| `L-09` HITL replay/multi-etapas | Railway live AGY | prompt A → possível tool → B/replay | `L-08` exercitou HITL | conduzir sequência alcançada | checkpoints reais distintos não colapsam; replay idêntico não duplica; uma resposta terminal; ferramenta específica não é requisito live | DOM/activity | Live probe |
| `L-10` Deep Analysis limitada | Railway live AGY | pergunta factual limitada sobre candidato/documento conhecido | fonte acessível | solicitar análise/checagem limitada | término finito; síntese única; fonte/provenance/limitação; persistência; **zero child é válido**; sem loop | DOM/chat/activity/artifact disponível | Ambos |
| `L-11` Deep Analysis multidocumento | Railway live AGY | pergunta que realmente exige reconciliar mais de um documento | documentos conhecidos | solicitar investigação ampla e aguardar | término finito, uma síntese Maestro, fontes/limitações/coverage, persistência e ausência de loop; não exigir tool/child/fan-out/layout | DOM/chat/activity/artifact | Ambos |
| `L-12` Atribuição quando houver launch | Railway live AGY | reutiliza `L-11` ou nova tentativa limitada | launch ocorreu | abrir activity/Inspecionar | todos os children expostos são verified e application-owned; painel read-only; nenhum ID privado; sem launch, `NÃO EXERCITADO` | trajectory projection/DOM | Live probe |
| `L-13` Root concorrente real | Railway duas páginas | mesma conversa | root A ativo | página B inicia segundo root diretamente | 409 seguro apenas para B; nenhuma fake assistant; A continua; após terminal novo turno funciona | requests e dois traces | Ambos |
| `L-14` Steering ativo | Railway live AGY | uma página/composer dono | root longo ativo | enviar duas orientações pelo composer | mensagens persistem; sem segundo root/409; queued/applied em ordem ou promovidas honestamente; resposta final separada | DOM/steering/activity | Ambos |
| `L-15` Independência entre conversas | Railway live AGY | conversa A ativa/HITL se ocorrer e B livre | duas páginas | executar B enquanto A permanece ativa | B conclui com IDs próprios; A não é corrompida; nenhum estado cruza | activity/chat de A/B | Ambos |
| `L-16` Timer e retry | Railway live AGY | qualquer turno que produza activity pública | turno terminal | capturar timer, aguardar, reload, novo turno | timer congela; reload preserva; novo turno não reabre anterior; se não houver activity, timer branch `NÃO EXERCITADO` | DOM/timestamps | Live probe |
| `L-17` Artifact/provenance público | Railway live AGY | Deep Analysis que criou Investigation/artifact | `L-10` ou `L-11` concluiu | listar Investigation e abrir artifact | se artifact existir: question/scope/sources/conclusions/limitations coerentes, sem fonte/candidato incorreto nem Finding Benchmarking fictício; se a trajetória não criar artifact, branch `NÃO EXERCITADO` e a resposta continua sujeita ao oráculo público de provenance | endpoints/DOM | Ambos |
| `L-18` Retenção de conversa | Railway live AGY | conversa descartável vinculada a Investigation aberta | sem lease ativo | apagar somente a conversa do teste e continuar de outra | se houver Investigation: checkpoint/artifact sobrevivem e successor/limitação são honestos; storage loss não é simulado; sem Investigation criada pela trajetória, branch `NÃO EXERCITADO` | API/UI e IDs de cleanup | Ambos |
| `L-19` Inspeção/responsividade segura | Railway browser | child somente se observado; artifact/candidate disponível | `L-11` concluído | navegar entre browser/chat/inspection/document em desktop/mobile | Candidate Browser continua home; painel child read-only quando presente; composer fala com Maestro; sem vazamento; sem assert de layout pixel-perfect | screenshots/traces | Live probe |

## 9. Mapeamento dos 19 testes Railway atuais

Nenhum arquivo de teste é alterado nesta etapa. Antes do próximo gate, as expectativas
de [`railway-wave2.spec.js`](../../frontend/e2e/railway-wave2.spec.js) devem ser
reconciliadas assim:

| Caso atual | Cobertura futura | Decisão antes do gate | Expectativa a preservar ou mudar |
| --- | --- | --- | --- |
| 1. carregamento/hard refresh | `L-01` | **MANTER** | acrescentar preflight/SHA como dependência; comportamento funcional permanece. |
| 2. `oi` sem eco/duplicação | `L-02`, `B-02`, `U-01` | **MANTER** | resposta literal livre; oráculo continua cardinalidade, eco, repetição e persistência. |
| 3. duas mensagens/pills | `L-03`, `U-02` | **MUDAR EXPECTATIVA** | live não exige um pill por turno; quando houver, deve ser não vazio, exclusivo e ligado ao `turn_id`. Cardinalidade exata fica determinística. |
| 4. persistência/isolamento | `L-04`, `U-04` | **MUDAR EXPECTATIVA** | manter messages/turns isolados; remover requisito live de exatamente um pill se a LLM não emitir activity. |
| 5. stop durante pensamento | `L-05`, `B-06`, `U-05` | **MUDAR EXPECTATIVA** | cancelar um turno ativo no primeiro progresso observável; reasoning/pill específico é deterministicamente forçado, não exigido live. |
| 6. stop durante streaming | `L-06`, `U-05` | **MUDAR EXPECTATIVA** | manter freeze/stopped; remover assert live de zero pills. |
| 7. stop/pill após reload | `L-05`/`L-06`, `U-05` | **MUDAR EXPECTATIVA** | `Stopped` e freeze são obrigatórios; pill é validado somente se activity pública existiu. |
| 8. activity/redaction | `L-07`, `B-04`, `B-19`, `U-03` | **MUDAR EXPECTATIVA** | aceitar qualquer tool apropriada; tool ausente é `NÃO EXERCITADO`; qualquer activity emitida continua sujeita a redaction hard gate. |
| 9. três pills | `L-03`, `U-02` | **MUDAR EXPECTATIVA** | três turnos devem persistir; três pills exatos pertencem ao contract determinístico, não ao live adaptativo. |
| 10. checkpoint simples | `L-08`, `B-05`, `U-06` | **MUDAR CLASSIFICAÇÃO** | asserts exatos permanecem no contract; live é probe e pode registrar `NÃO EXERCITADO` se a LLM não abrir HITL. |
| 11. Deep Analysis finita | `B-09`, `B-10`, `U-10`, `U-11`, `L-10`, `L-11` | **SUBSTITUIR E DIVIDIR** | remover `ler_documento > 0`, teto de calls como oráculo genérico e child obrigatório. Criar caso limitado sem child e multidocumento; forçar child apenas no determinístico. |
| 12. atribuição pai/filho | `B-11`, `U-11`, `L-12` | **MUDAR EXPECTATIVA** | live valida atribuição somente quando launch ocorre; ausência de child não falha. Contract força verified/unverified e launch omitido pelo provider. |
| 13. sem activity/pill | `U-08`, `L-03` | **MUDAR EXPECTATIVA** | ausência exata de pill fica determinística; live exige apenas ausência de pill vazio/herdado, pois reasoning real pode existir. |
| 14. concorrência 409 | `B-07`, `U-07`, `L-13` | **MANTER E CLARIFICAR** | deve ser segundo root por outro cliente. Mensagem no composer do root ativo é steering e não deve receber 409. |
| 15. HITL multi-etapas | `B-05`, `U-06`, `L-09` | **MUDAR CLASSIFICAÇÃO** | sequência exata A → tool → B é determinística; live valida somente a sequência realmente alcançada. |
| 16. replay HITL | `B-05`, `U-06`, `L-09` | **MUDAR CLASSIFICAÇÃO** | replay exato é hard gate determinístico; live é probe sem promessa de a LLM repetir a chamada. |
| 17. duas calls iguais | `B-04`, `B-18`, `U-03`, `L-07` | **MUDAR CLASSIFICAÇÃO** | cardinalidade exata de duas calls fica determinística; live não exige obediência topológica literal, mas valida cada call real observada. |
| 18. conversa B durante A/HITL | `B-07`, `U-07`, `L-15` | **MUDAR CLASSIFICAÇÃO** | independência é hard gate; HITL específico em A é branch live adaptativo e determinístico na camada contract. |
| 19. timer/retry | `B-20`, `U-09`, `L-16` | **MUDAR EXPECTATIVA** | remover dependência de `listar_candidatos`; usar qualquer activity real. Sem activity, timer é `NÃO EXERCITADO`, mas retry continua obrigatório. |

Cobertura ainda ausente nos 19 atuais e que deve entrar antes do gate completo:
`L-10` limitado sem child, `L-14` steering, `L-17` artifact/proveniência,
`L-18` retention e os contratos determinísticos de wide/growth,
resume/successor, admission e launch omitido.

## 10. Ordem de execução

1. Validar arquivos, links e seleção de casos sem executar ambiente remoto.
2. Rodar `B-01`–`B-20`; qualquer falha interrompe a promoção ao browser E2E.
3. Rodar `U-01`–`U-16`; corrigir apenas em tarefa posterior autorizada.
4. Registrar SHA candidato e confirmar que não há mudança de código/configuração entre
   as camadas determinísticas e o deploy DEV.
5. Rodar somente `L-00`. Se falhar, abortar sem mutações funcionais.
6. Rodar o núcleo live de baixo risco: `L-01`–`L-07`.
7. Rodar controles: `L-08`, `L-09`, `L-13`–`L-16`.
8. Rodar Deep Analysis pública: primeiro `L-10`, depois `L-11`; somente então
   `L-12`, `L-17` e `L-19`.
9. Rodar `L-18` por último, somente sobre a conversa criada pela execução e após
   registrar os IDs preservados.
10. Fazer cleanup por IDs exatos e emitir relatório com `PASSOU`, `FALHOU`,
    `NÃO EXERCITADO` e `ABORTADO NO PREFLIGHT` separados.

Os cenários wide ~200, provider-storage loss, falha atômica de retention, retries de
admission e payloads maliciosos não devem ser provocados em Railway DEV. Eles são hard
gate determinístico.

## 11. Critérios de aprovação

O gate está aprovado somente quando:

- `B-01`–`B-20` e `U-01`–`U-16` passam sem retries mascarando falhas;
- `L-00` passa no SHA esperado e nenhum cenário live sofre perda posterior de
  liveness/SHA;
- todos os contratos live obrigatórios passam: mensagens, término finito, síntese
  única, persistência, cancelamento, isolamento, conflito verdadeiro, steering,
  privacidade, provenance/limitações e estado terminal;
- `L-10` passa aceitando corretamente conclusão direta sem child;
- `L-11` passa sem exigir tool/child/layout e sem loop;
- toda tool, reasoning, HITL, child ou fan-out realmente observado respeita ordem,
  redaction, atribuição e persistência;
- branches adaptativos não ocorridos aparecem como `NÃO EXERCITADO` e têm cobertura
  determinística verde correspondente; não são reportados como “live passou”;
- nenhum claim material sem fonte, misattributed ou com locator inventado é aceito;
- reload preserva message/turn/activity/checkpoint/steering/artifact conforme seu dono;
- cleanup remove apenas conversas/workspaces criados pelo teste e preserva todo o
  restante de Railway DEV.

Falham o gate: loop, resposta vazia concluída, síntese duplicada, eco, activity
herdada, tool colapsada, checkpoint reaberto, segundo root indevido, steering perdido,
timer stale, child não verificado exposto, provenance falsa, vazamento privado,
cross-conversation/workspace contamination ou história reescrita para um scope maior.

## 12. Fora de escopo: spans intercalados da #112

A futura [#112](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/112)
é dona de separar visual e duravelmente:

```text
Thinking 1 → Tool call 1 → Thinking 2 → Tool call 2 → Thinking 3 → answer
```

Esta matriz **não** cria asserts sobre:

- quantidade de blocos Thinking;
- um bloco de reasoning antes/depois de cada tool;
- expansão independente de cada reasoning span;
- schema, ID, sequence, persistência ou merge de spans;
- ordem pixel/DOM exata entre Thinking e tool cards.

O escopo atual exige apenas que tools reais distintas permaneçam distintas e
ordenadas, que reasoning público permitido não vire mensagem nem vaze conteúdo
privado, que pills pertençam ao turno correto e que reload preserve a projeção segura
que existe hoje. Providers sem reasoning visível não geram transcript sintético.

## 13. Comandos de referência — não executados por esta edição

Contract local:

```powershell
cd frontend
npm run test:e2e:contract
```

Railway live, somente após autorização operacional e `L-00`:

```powershell
cd frontend
$env:E2E_BASE_URL='https://frontend-dev-5151.up.railway.app/'
$env:E2E_WORKSPACE_ID='<workspace-descartável-com-marcador-E2E>'
$env:E2E_ALLOW_WORKSPACE_MUTATION='1'
$env:E2E_EXPECTED_SHA='<sha-do-deploy>'
npm run test:e2e:railway
```

Os comandos refletem a superfície corrente; a futura implementação da matriz deve
adicionar seleção/reporting explícitos sem mudar o contrato de produto.
