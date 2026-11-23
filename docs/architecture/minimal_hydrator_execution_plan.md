# Plano de execução para um hidratador mínimo compatível com o aplicativo

Data: 2026-11-20. Estado: as ações 1–6 da otimização do seletor/hidratação foram
implementadas e validadas localmente. Em 2026-11-20, após auditoria do baseline web,
o usuário aceitou a direção de otimizar primeiro o processo Python e depois separar o
hidratador para permitir sleep independente. A sequência de implementação vigente está
em [backend runtime cost and hydration split](backend_runtime_cost_and_hydration_split_spec.md).
Este documento permanece como referência normativa para compatibilidade, coordenação,
benchmark, falhas, pacing e rollback do hidratador.

## Decisão e escopo

Primeiro construir, em etapa futura, uma versão mínima e verificável da hidratação.
Comparar Python enxuto e Go com o mesmo trabalho, política e resultados. Só depois
escolher a implementação e decidir a integração. Não reescrever o aplicativo inteiro.

O usuário autorizou expressamente que o plano contemple um hidratador implantável
separadamente da API **se a economia total for comprovada**. Isso é uma exceção
condicional à forma de implantação do ADR-014, não autorização para criar serviços,
alterar configuração ou fazer deploy sem passar pelos gates.

Este foi o plano canônico da exploração inicial e continua sendo o contrato técnico
detalhado do hidratador. O sequenciamento de implementação foi substituído pela
[spec de custo/split](backend_runtime_cost_and_hydration_split_spec.md), preservando
o contexto da [proposta inicial](idle_resources_and_global_hydration_proposal.md) e
as regras de abas ociosas. Não substitui os contratos de domínio de
[ADR-003](../adr/ADR-003-background-scheduler-for-pncp-metadata.md) e
[ADR-014](../adr/ADR-014-modular-backend-and-incremental-extraction.md).

Decisões fechadas para o planejamento:

- Hidratar todos os workspaces; a restrição ao workspace ativo no DEV não é o alvo.
- Preservar prioridades, cache, estados, limites do PNCP e isolamento de workspace.
- Não usar LLM, OCR, downloads de documentos ou infraestrutura web completa no
  runtime mínimo de hidratação.
- Não adicionar Redis, broker, cron de varredura ou segunda base de fatos.
- Tratar linguagem e implantação como decisões por evidência, não como promessa
  de uma quantidade de megabytes.
- Incluir as abas esquecidas no plano: um runtime menor não elimina tráfego inútil.
- Preservar código, dados e Railway atuais durante a avaliação e integração local.

## Resultado da execução e auditoria E0–E4

A auditoria desta rodada confirmou a implementação das ações 1–6 da proposta de
seleção eficiente, recuperando duas lacunas: a projeção global ainda materializava
todo o corpus e um novo candidato invalidava o índice global inteiro. O código agora
lê candidatos/cache em lotes de 256 e recompõe somente o workspace alterado.

- **E0:** comportamento global foi restaurado como referência: foco/workspace ativo
  primeiro, demais workspaces por recência, `wake -> drain -> idle`, sem polling em
  repouso. O comportamento restrito ao workspace ativo do hotfix deixou de ser o alvo.
- **E1/E2:** o seletor puro foi extraído para `app.hydration_selection`, sem importar
  SQLAlchemy, FastAPI ou Pydantic. Python e Go produzem exatamente o mesmo traço no
  corpus determinístico. Em medições WSL do núcleo puro, Go foi substancialmente menor
  e mais barato em CPU; isso demonstra vantagem do runtime isolado, não do conjunto.
- **E3:** a separação **não foi rejeitada por evidência suficiente**. Não existe ainda
  adaptação/coordenação PostgreSQL equivalente nos dois protótipos, portanto G2 e G3
  não podem ser demonstrados honestamente. Até essa comparação existir, o backend
  único otimizado é a escolha provisória de menor risco; Go não foi disprovido.
- **E4:** o monólito foi otimizado com leitura agrupada, projeção leve derivada do
  cache, índice de seleção por sessão, candidatos paginados em lotes de 256 e
  invalidação localizada por workspace em commits de candidatos. A migration aditiva
  `f180a7b8c9d0` introduz os campos derivados, faz
  backfill em lotes dos envelopes v1 existentes e o writer faz dual-write mantendo
  fallback para dados legados ou inválidos.

Benchmark PostgreSQL com 30 workspaces, 5.019 candidatos e 25.095 estados de cache,
após a correção de batching/invalidação: RSS 85,96 -> 101,79 MiB (+15,83 MiB),
construção inicial 1,0156 CPU-s e 100 seleções seguintes em 0,03125 CPU-s no total
(0,3125 ms/unidade), sem novas consultas SQL. Dez segundos em idle consumiram 0 CPU
e não aumentaram RSS. Ao inserir candidato em um workspace de 169 candidatos, somente
esses 169 foram relidos; o índice global de 5.020 candidatos não foi reconstruído.

Em um drain local integrado, 300 candidatos/1.500 aquisições falsas consumiram
32,14 CPU-s sem a cadência real. Normalizando esse trabalho pelos intervalos do
scheduler (10 s/unidade após as primeiras 30), a estimativa de longa duração fica em
aproximadamente 0,3% de 1 vCPU; 0,5% é adotado como envelope prudente até uma medição
do código otimizado implantado no Railway DEV.

A regressão auditada das áreas afetadas terminou com 195 testes passando, sem falhas,
incluindo hidratação, wake/foco, projeção de cache, falhas PNCP e escopo. Há testes
específicos provando lotes 256/256/88 para 600 candidatos e atualização apenas do
workspace afetado. A migration já havia sido exercitada em upgrade/downgrade/backfill.
O corpus Python/Go continua idêntico. A parte do G5 referente a abas esquecidas pertence
à E5 e permanece explicitamente pendente.

O fechamento da ação 6 acrescentou liberação explícita dos conjuntos reconstruíveis
`completed`, `deferred`, `excluded` e `yielded focus` quando o executor chega a idle,
além dos índices já descartados. A regressão afetada passou a 197 testes, incluindo
casos específicos de `idle_complete` e `idle_deferred` sem retenção dessas estruturas.

A suíte completa do backend terminou inicialmente em 1.602 passados, 11 pulados e três
falhas. Uma falha era um mock antigo da assinatura de `wake`, atualizado para verificar
também o workspace do commit; as outras duas eram timeouts de Maestro/LiteLLM fora do
caminho de hidratação. Os três testes passaram quando rerodados isoladamente.

## Evidência existente e suas limitações

| Medição já realizada | Memória aproximada | Interpretação |
| --- | --- | --- |
| Backend DEV leve e acordado | 105–111 MiB | Hidratação global está restringida; serve como base do processo, não como medida final global. |
| Índice global PostgreSQL, 5.019 candidatos | +15,83 MiB | Medição local do código otimizado contra PostgreSQL; projeta ~120–125 MiB no backend Railway já leve. |
| Python com psutil no Windows | 17 MiB | Base do processo e do medidor, não consumo de produção. |
| Import de Procurement em processo novo no Windows | 61 MiB | O pacote já carrega persistência e outras dependências. |
| Import do scheduler isolado no Windows | 71 MiB | Separar o scheduler atual sem reduzir dependências não basta. |
| Import da aplicação completa no Windows | 89–90 MiB | Sem executar hidratação; não comparar diretamente com o Linux. |

Os conjuntos de imports atuais são excessivamente amplos para essa tarefa:
`app.procurement.__init__` importa também discovery, documentos e arquivos;
`app.workspace_core.__init__` importa casos e serviços gerais; aquisição e cache
dependem diretamente de SQLAlchemy. Nenhuma dessas observações demonstra que Go
já consome menos no trabalho real. Imports tardios não descarregam bibliotecas
depois do uso do Maestro no mesmo processo.

Os orçamentos anteriores de 150–250 MiB e CPU abaixo de 5% não são o aceite do
hidratador mínimo. Eram estimativas provisórias para a arquitetura monolítica.

## Matriz obrigatória de compatibilidade

| Contrato | Resultado exigido |
| --- | --- |
| Ciclo de vida | Um executor: `wake -> drain -> idle_complete/idle_deferred`; nenhum polling em idle. |
| Escopo global | Candidato em foco, workspace ativo, depois demais workspaces por recência. |
| Ordenação | Metadados ausentes primeiro; cobertura complementar dinâmica 70/15/15, desempates e ordem natural atuais. |
| Resumo de Edital | Resumo rico aceito dispensa a primeira aquisição redundante de METADATA; Ata e legado esparso mantêm sua regra. |
| Recursos de background | METADATA, ITEMS, CONTRATACAO_FILES, ATA_ENTITIES e CONTRATO_ENTITIES; somente metadados/listas. |
| Ritmo | 300 ms nas primeiras cinco unidades, 5 s nas unidades 6–30 e 10 s nas seguintes; manter a unidade de contagem atual. |
| Foreground | Não passa pela fila de prefetch; novas unidades background esperam a aquisição foreground terminar. I/O já admitido não é cancelado. |
| Transporte | Política foreground de uma tentativa de até 5 s por rota; background mantém a política configurada, atualmente padrão de 27 s e três tentativas. |
| Cooldown | Respeitar o mesmo cooldown de 429/Retry-After, inclusive após a tentativa terminal. |
| Aquisição compartilhada | Preservar as chaves atuais: METADATA entre classes; demais recursos incluem a classe de execução. Não ampliar ou reduzir isso silenciosamente. |
| Estados | FRESH, EMPTY, STALE, FAILED e UNATTEMPTED permanecem distintos; erro não vira vazio confirmado. |
| TTL | Padrões atuais de 90 dias e 5 min para vazio; sucesso concluído na rodada não reentra por expiração. |
| Falha parcial | Recurso esgotado é adiado na sessão; irmãos continuam. Nova rodada natural pode tentar novamente. |
| Foco | Mudança afeta a próxima decisão; foco não inicia drain nem limpa adiamentos; fechamento antigo não remove foco novo. |
| Cache e projeção | Mesmo envelope, identidade, legado e resultados visíveis; falha/resultado antigo não apagam sucesso mais recente. |
| Concorrência | Commit durante a última checagem de fila vazia não é perdido; wake repetido não cria outro executor nem reinicia a sessão ativa. |
| Reinício | Reconstruir por candidatos/cache. A sessão em memória perdida não passa a ter persistência histórica de conclusão por recurso. |
| HTTP público | Preservar `/api/hydration/wake`, `/status`, foco e formatos de acknowledgement/lifecycle/session id. |
| Autoridade | Workspace Core autoriza escopo e aplica projeções; Procurement mantém aquisição/cache; scheduler escolhe e espaça trabalho. |

A leitura de browser/status continua local e não inicia aquisição. Abertura real
de workspace, startup lógico do aplicativo e commit elegível são eventos naturais
de despertar. Commit de candidato não deve roubar a prioridade do workspace que
o usuário abriu; restaurar a distinção existente antes da restrição de escopo.

## O mínimo a construir

Separar seleção pura, acesso local e aquisição por interfaces pequenas, preservando
a propriedade dos módulos. Um módulo não deve importar o aplicativo completo para
ler quatro campos de candidato ou decidir o estado de um recurso.

| Interface interna | Responsabilidade e dados mínimos |
| --- | --- |
| Hydration controller | `wake`, `set/clear_focus`, `snapshot`, `stop`; acknowledgements públicos existentes. |
| Selection | Escolher trabalho por identidades, estados compactos, cobertura, foco e relógio; sem I/O. |
| Workspace background adapter | Ler lotes autorizados em ordem e aplicar resultados no candidato ainda pertencente ao workspace. |
| Procurement acquisition | Obter recursos pela política comum, com cache, claims, prioridade e cooldown. |
| Procurement coordination | Admitir operações, compartilhar claims e cooldown entre os runtimes quando separados. |

O primeiro candidato Python deve usar biblioteca padrão para controle, cliente
HTTP mínimo e driver PostgreSQL direto onde a medição justificar, sem FastAPI,
Uvicorn, SQLAlchemy, Pydantic ou módulos de agente no processo de hidratação.
Extrair codec/transições/política de aquisição do acoplamento ao ORM e manter
compatibilidade dos imports públicos do backend. Não iniciar removendo regras.

O candidato Go deve implementar o mesmo contrato e passar pelos mesmos casos.
Ele não pode economizar memória omitindo fallback de rotas, paginação, falhas,
projeções, autorização ou coordenação. Um processo Python grande permanentemente
aceso por trás de um front Go conta integralmente no benchmark. Ao escolher,
remover o candidato experimental perdedor do caminho de produção; fixtures e
resultados comparativos podem permanecer.

Fixtures de conformidade também fixam UTC, null versus zero, inteiros/identidades
sem perda de precisão, valores conhecidos e o merge de itens/arquivos existentes.
Não usar decodificação numérica genérica que transforme identidades inteiras em
float, nem substituir as regras atuais de projeção por overwrite do payload.

Uma implementação Go de persistência/aquisição é parte da implementação do módulo
Procurement, com contrato versionado e testes de conformidade. Ela não transfere
essa autoridade ao scheduler nem torna o JSON bruto uma API de persistência pública.

## Seleção e memória

1. Ler candidatos por projeções pequenas, com lotes iniciais de até 256 registros.
   Conservar ranking, recência e associação, sem carregar objetos ORM completos.
2. Ler estados de cache em lote. O atual `read_cached_batch` faz leituras individuais
   em laços e precisa de implementação realmente agrupada.
3. Como `dados_json` é texto contendo também o payload inteiro, planejar colunas
   derivadas de estado/fetched_at/attempted_at/vazio/versão na tabela de cache,
   preenchidas pelo mesmo escritor numa transação curta. Não inferir vazio de
   contagem nula e não criar outra tabela de fatos.
4. Compatibilizar registros legados com o codec existente, em lotes limitados.
   Projeção derivada ausente/inválida usa fallback; fazer backfill local separado
   das medições frias e contabilizar seu custo. Todos os escritores foreground e
   background atualizam a projeção; uma leitura não substitui um cache recente.
5. Manter somente identidades, estados e contadores na memória da seleção. Buscar
   o corpo ao executar/aplicar a unidade e descartá-lo depois. Cobertura por
   workspace inclui o conjunto completo, não só a página que coube no lote.
6. Atualizar o índice com resultados próprios e invalidações de foreground,
   candidatos e ordenação. Revalidar a unidade escolhida antes do I/O remoto.
7. Preservar validade temporal durante o drain: mudanças de TTL de cache prévio
   podem afetar a próxima decisão; usar prazos em memória enquanto há drain,
   sem rearmar recursos concluídos nessa sessão ou criar timer depois de idle.
8. Não rescanear todo o acervo para cada unidade. Uma passagem inicial em lotes
   e atualização dos registros afetados devem substituir a repetição global.

Selecionar um recurso não materializa todos os itens/arquivos de todos os demais.
Não truncar resposta nem declarar paginação completa para cumprir uma meta de RAM.
Corpos grandes entram nos testes e podem exigir processamento incremental.

## Integração se a execução independente vencer

Apenas após os gates de comportamento e economia, preparar uma exceção limitada
ao ADR-014: API e hidratador podem ser processos/serviços separados no mesmo projeto
e ambiente, com o PostgreSQL existente. Separar processos dentro do mesmo container
mantendo a API carregada não prova que a API possa dormir.

O desenho alvo mantém o backend responsável pelos comandos autorizados e o runtime
mínimo responsável por drenar. Não chamar a API Python para cada seleção, aquisição
ou aplicação: isso a manteria acordada durante dias e anularia o objetivo.

### Controle e coordenação no PostgreSQL

Planejar migração aditiva, de propriedade dos módulos, com dados técnicos mínimos:

- Controle de hidratação: geração solicitada/observada, prioridade/foco, sessão,
  lifecycle e token/lease do executor. O token muda na troca de proprietário.
- Sinais pendentes coalescidos: wakes e invalidações locais por identidade, com
  confirmação; não uma cópia durável de todos os recursos pendentes. Um commit de
  candidato registra seu sinal na mesma transação, sem publicar dados antes dela.
- Coordenação Procurement: cooldown compartilhado por provider, presenças foreground
  e claims de recurso com proprietário, prazo e token de proteção de escrita.
- Estado do cache e projeções permanecem nas tabelas canônicas existentes.

Essas linhas não autorizam uma tabela universal de jobs nem histórico ilimitado
de eventos. Sinais já consumidos são compactados; o acervo canônico reconstrói a fila.
Não compartilhar locks locais como se fossem globais: hoje foreground, single-flight
e cooldown usam `Condition`, `Event` e `Lock` de processo.

Admissão usa transações curtas e ordem de locks consistente. Registrar foreground
antes de permitir uma nova unidade background; I/O já admitido pode terminar.
O claim de METADATA preserva o timeout do waiter, atualmente 27 s, sem liberar o
proprietário ao expirar apenas a espera do cliente. Liberar leases em `finally` e
renová-las somente enquanto houver operação/drain real; nunca em idle.

Usar o relógio do banco para prazos entre processos. Prazo de lease considera
timeouts/tentativas e paginação; renovação de operação legítima não depende de uma
resposta remota chegar. Perda de lease/DB impede novas aquisições e commits do
proprietário antigo. Toda gravação verifica o token e a precedência de sucesso;
não prometer exatamente uma requisição remota sob partição de rede e takeover.

Alterar o cliente PNCP comum para que também buscas, ferramentas e acessos
foreground relevantes respeitem o cooldown compartilhado, não apenas o hidratador.
Em falha de coordenação, não contornar o gate iniciando chamadas sem controle.

### Despertar e término sem manter a API viva

1. Um evento natural grava sinal/geração após autorizar o escopo e junto do commit
   correspondente; o startup lógico também reconcilia sinais anteriores.
2. Depois do commit, um dispatcher chama o endpoint privado de wake do hidratador.
   A chamada leva geração/idempotência: repeti-la não cria nova rodada nem limpa
   adiamentos. Erro de dispatch não desfaz o candidato já criado.
3. O runtime oferece apenas controle/health mínimo pela rede privada, sem endpoint
   público novo. Usar autenticação de serviço e segredos já resolvidos na futura
   configuração; nunca aceitar um ator de sistema vindo de corpo HTTP externo.
4. Cold start lê sinais duráveis. Uma verificação de health/status não cria geração
   de trabalho. O endpoint público de wake só anuncia `started` após aceitação;
   indisponibilidade retorna erro, não um sucesso fictício. Não segurar transação
   enquanto espera HTTP; despachos de composição não bloqueiam a navegação por
   toda a recuperação remota.
5. Um único proprietário obtém a sessão e drena todos os workspaces. Atualizações
   de prioridade chegam ao runtime ativo sem um segundo executor. Foco em idle
   atualiza preferência, mas não envia wake ao serviço dormindo.
6. Antes de ir a idle, conferir geração e sinais dentro da transição protegida.
   Não perder trabalho que chegou durante a última checagem vazia.
7. Ao ir a idle, encerrar o executor, liberar leases e conexões/pools/listeners.
   O controle HTTP mínimo pode ficar bloqueado aguardando tráfego; Railway decide
   o sleep. Não encerrar o processo de serviço em loop de restart.
8. Status público lê a projeção local; não consulta/acorda o outro serviço. Lease
   vencida produz estado observável de interrupção/adiamento, não `draining` eterno.

Dispatch tem retentativa limitada durante a ação que o iniciou e reconciliação
no próximo startup/evento natural. Se o processo cair entre commit e dispatch,
o sinal permanece para esse evento seguinte. Não prometer retomada autônoma sem
nenhum processo/evento vivo: isso exigiria outro mecanismo, fora do ADR atual.

Parâmetros iniciais do dispatcher: até três tentativas dentro de 30 s, com deadline
de cada chamada limitado pelo orçamento restante e backoff local. Despacho de
composição ocorre depois do commit, fora da resposta de navegação. O POST público
de wake espera aceitação por até 5 s; se ela não chegar, retorna indisponibilidade
e conserva o sinal pendente. GET de status não faz dispatch ou retentativa.

LISTEN/NOTIFY pode acelerar sinais entre processos **já ativos**, mas não é fila
durável nem mecanismo para acordar container dormindo. A autoridade continua nas
linhas transacionais. Não manter listener conectado depois de idle.

## Abas ociosas no mesmo plano

Implementar um único módulo de atividade para os consumidores de atualização:

- Aba escondida: suspender leituras automáticas imediatamente.
- Aba visível sem teclado, clique/toque ou rolagem por 120 s: suspender também.
- Ao voltar/interagir: coalescer eventos próximos (referência inicial: 200 ms),
  ler um snapshot atual e retomar só o acompanhamento necessário.
- Para hidratação, consultar a cada 10 s apenas enquanto visível, ativa e draining;
  ao chegar a idle, fazer uma última atualização local da página e parar.
- Ao retomar, ignorar o lifecycle terminal antigo em cache e permitir leitura de
  status nova; não chamar a abertura de workspace apenas para sincronizar, pois
  essa ação tem semântica de wake. Não reenviar comandos ou mensagens.
- ConfigPage deixa o intervalo incondicional de 15 s; configuração muda por ação
  e status acompanha somente enquanto o módulo de atividade permitir.
- Atualizações equivalentes entre abas visíveis ativas usam um líder por recurso
  na mesma origem, com Web Locks/BroadcastChannel e fallback de lease local.
  A coordenação é no navegador, sem heartbeat ao servidor. Mudança de liderança
  invalida o timer antigo antes de emitir requests.
- Retentativas de GET/observação param ao ficar passivo. Não abortar submissões,
  downloads explícitos ou streams de execução do Maestro por inatividade; separar
  observação de execução antes de desconectar qualquer stream acoplado ao trabalho.

Abas antigas continuam executando o JavaScript antigo até recarregar. A futura
validação precisa identificar a versão usada; deploy do frontend sozinho não prova
que uma aba anterior tenha adotado a política nova. Não introduzir reload forçado
durante trabalho ou heartbeat de versão para resolver isso.

## Protocolo de comparação e critérios de decisão

### Referências e cargas iguais

Não comparar só hello-world, import, SQLite ou versões com funcionalidades distintas.
Usar Linux com mesma arquitetura, PostgreSQL 18 local descartável e PNCP simulado
por HTTP. Fixar versões/artefatos e registrar revisão, ambiente e parâmetros.
Não extrair credenciais nem criar fixtures a partir de dados privados sem tratá-las.

Comparar:

1. Referência funcional global anterior a `55d1564`, com correções independentes
   de imports/threads mantidas. Congelar traços e resultados; não usar a restrição
   ao workspace ativo como oráculo de compatibilidade.
2. Backend único com seletor otimizado. Essa referência distingue ganho algorítmico
   de ganho por separar runtime ou trocar linguagem.
3. Runtime mínimo Python com a mesma seleção, coordenação e persistência.
4. Runtime mínimo Go com o mesmo contrato, incluindo sua coordenação real.

Os protótipos são locais e experimentais. O comparativo inicial não requer novo
serviço Railway. Depois de escolher, só um runtime pode gravar o acervo por vez.

Casos de carga:

| Carga | O que prova |
| --- | --- |
| 0, 1 e 400 candidatos | Custo fixo, início/parada, ordenação e tamanho de workspace comum. |
| 30 workspaces e cerca de 5.000 candidatos | Escala próxima do estoque observado no DEV. |
| 50.000 candidatos | Crescimento de seleção/memória; nenhuma varredura global por unidade. |
| Cache frio, quente, legado e compartilhado entre workspaces | Aquisição necessária, ausência de duplicação indevida e aplicação em todos os escopos. |
| Clock avança 6 min entre unidades | EMPTY expira sem reentrar na mesma sessão; rodada natural posterior pode atualizar. |
| 429/Retry-After, timeout, 5xx, 204, 404 suportado e 200 inválido | Mesmas tentativas, cooldown, vazio confirmado e preservação de fatos. |
| Foreground durante background; foco/ordem mudando | Mesma prioridade, aquisição compartilhada e resposta interativa. |
| Payload/paginação grande e falha da última página | Sem truncamento ou sucesso parcial tratado como completo. |
| Crash/partição entre aquisição, cache, projeção, commit e dispatch | Recuperação, idempotência e rejeição de proprietário antigo. |

Primeiro usar tempo virtual para correção e custo de CPU por unidade; isso não mede
consumo por dia. Para consumo sustentado, usar ritmo real, três repetições curtas
e uma execução de pelo menos seis horas com corpus maior que a capacidade desse
período. Acrescentar estado ocioso após conclusão, uso misto API/hidratador e API
que já carregou Maestro. O benchmark de hidratação não chama um LLM pago.

Fixar dois cenários mistos reproduzíveis: ação foreground a cada 60 s durante uma
hora; e cinco minutos de ações nesse ritmo seguidos de 55 min sem interação.
São cenários de teste, não afirmações sobre o padrão real do usuário. O caso de
Maestro usa um processo com a pilha importada ou replay controlado, sem custo de
inferência. Simulador PNCP e harness ficam em processos separados e não entram na
conta do aplicativo, mas têm a mesma configuração em todas as comparações.

### Métricas e metas técnicas propostas

Medir processo e container/cgroup: RSS/PSS quando disponível, memória faturável,
média/p95/pico, CPU-segundos, vCPU média, consultas SQL, bytes, conexões, throughput
útil e custo integrado de RAM/CPU. Acompanhar PostgreSQL separadamente e no total.
Contar filhos, listeners e processos auxiliares. Subtrair o baseline do banco só
para explicar o incremento; apresentar também o custo completo do conjunto.

Metas iniciais de aceite, sem mudar limites de infraestrutura:

- Runtime mínimo até 40 MiB ao ficar pronto; até 64 MiB de p95 durante o corpus
  representativo. Picos de payload grande são registrados integralmente e exigem
  análise de causa, sem truncar dados para passar no teste.
- CPU média até 1% de um núcleo no ritmo normal, com espera praticamente sem CPU.
  Medir CPU por unidade também; não baixar o ritmo ou omitir trabalho para passar.
- Memória estabilizada no soak; conjuntos de conclusão por sessão têm crescimento
  explícito por identidades, mas corpos adquiridos não se acumulam. Verificar
  liberação/reuso ao mudar de rodada, sem depender de `gc.collect()` em cada unidade.
- Passagem inicial proporcional a lotes; seleção de próxima unidade consulta só
  controle e mudanças relevantes, sem releitura de todos os candidatos/recursos.
- Nenhuma mudança de resultados/ordem nos traços determinísticos, além da restauração
  global explicitamente exigida. Testes específicos cobrem concorrência permitida.

As metas não são resultados medidos nem uma garantia de que o candidato as alcançará.
Se nenhum alcançar, registrar o custo dominante e corrigir o projeto antes de propor
substituição; não aumentar o orçamento silenciosamente para declarar sucesso.

### Gates

| Gate | Condição para avançar |
| --- | --- |
| G0 comportamento | Matriz de compatibilidade e falhas passa nos dois runtimes comparados; sem acesso a produção. |
| G1 tamanho | Metas do runtime mínimo e estabilidade sustentada atendidas, com payload completo. |
| G2 separação | Redução de pelo menos 50% na RAM-tempo de API+executor no período de background e pelo menos 25% no custo de RAM+CPU do conjunto, incluindo PostgreSQL, contra backend único otimizado. |
| G3 uso misto | Sem aumento superior a 10% no custo do caso misto e sem regressão material de latência interativa; testes preservam os limites por rota. |
| G4 linguagem | Escolher menor custo total entre os aprovados; se diferença ficar dentro de 10%, preferir Python pelo reaproveitamento. Go exige vantagem maior que a variabilidade das repetições e o contrato completo. |
| G5 integração local | Na opção separada, API pode permanecer parada enquanto o runtime termina o estoque; ambos ficam silenciosos depois. Em ambas as opções, abas esquecidas não geram tráfego recorrente. |

Não misturar os cenários num peso de uso inventado para fazer um candidato vencer.
Se o resultado depender do padrão de utilização, apresentar os cenários e só então
pedir uma decisão adicional. Não há decisão de produto pendente para escrever este
plano; esse gate futuro precisa de números que ainda não existem.

## Etapas futuras com entregáveis

| Etapa | Trabalho | Entrega e condição de saída |
| --- | --- | --- |
| E0 caracterização | Congelar contratos, fixtures, traços e referência global; localizar imports e limites de payload. | Casos independentes do SDK/LLM e relatório de baseline Linux. |
| E1 Python mínimo | Extrair núcleo puro e adapters pequenos; bulk, projeções e coordenação PostgreSQL de benchmark; driver direto quando necessário. | Runtime executável local, testes G0 e medição G1 com coordenação incluída. |
| E2 Go comparável | Implementar somente os contratos mínimos já congelados, sem ampliar produto ou escrever concorrente no DEV. | Mesmo corpus/resultados, relatório G0/G1 e custo completo. |
| E3 decisão | Comparar algoritmo, runtime e conjunto; aplicar G2–G4. | Escolha justificada ou conclusão explícita de que separar não compensa. |
| E4 integração local | Conectar os adapters já comparados à composição real da API, controle, wake pós-commit, migrations e rollback; aplicar G5. | Dois processos locais compatíveis, ou backend único enxuto se o gate negar separação. |
| E5 frontend | Módulo de atividade, consumidores, última sincronização e múltiplas abas. | Testes de tráfego/reentrada e caso de operação real em andamento. |
| E6 fechamento técnico | Soak, replay de falhas, documentação e revisão de contratos. | Código revisável e evidências completas, sem implantação automática. |

Dependências: E1 depende de E0; E2 usa o contrato congelado em E0/E1; E3 depende de
ambos; E4 depende da decisão. E5 pode ocorrer em paralelo depois do contrato de
status estar fixado, sem alterar o comportamento do Maestro. E6 depende de E4/E5.
E6 repete os gates de economia com a composição integrada; números de um protótipo
sem a coordenação real não autorizam promover o resultado experimental.

Arquivos/módulos previstos: scheduler/composição de startup; `BackgroundCases` e
adapters/projeções de Workspace Core; aquisição/cache/transporte de Procurement;
cliente PNCP comum e seus consumidores; endpoints de hidratação/foco; migrations;
runtime mínimo, harness e fixtures; módulo frontend de atividade e consumidores.
Preferir extrair dos módulos existentes a criar uma nova fachada que copie tudo.

O fallback se Python e Go não cumprirem os gates é manter backend único com seleção
global eficiente e abas silenciosas, publicar os números e não criar outro serviço.

## Migração e rollback a preparar

- Somente migrations aditivas para metadados derivados/coordenação, com backfill
  em lotes e dual-write canônico antes de exigir a projeção nova.
- Um modo ativo por vez: desabilitar o executor embutido antes de habilitar outro.
  Singleton/token no banco protege corrida de processo antigo com novo.
- Compatibilidade de protocolo inclui versão interna. Mismatch bloqueia ativação;
  não pode iniciar outro executor por fallback implícito.
- Não executar auto-migrações concorrentes em cada runtime; manter uma etapa dona
  da migração e readiness que confira a versão necessária.
- Rollback para executor global em processo, já otimizado e usando a coordenação
  compatível; drenar/liberar proprietário separado antes da troca. Não voltar ao
  binário restrito ao workspace ativo nem a um cliente que ignore o cooldown global.
- Preservar caches, dados, volumes, credenciais e novos campos aditivos. Não apagar
  fatos ou fazer downgrade destrutivo para reverter.

Provisionamento do serviço, variáveis/autenticação interna, sleep, limites e qualquer
validação por deploy em Railway DEV precisam de uma etapa posterior autorizada.
Produção permanece imutável. As ações 1–6 do seletor/hidratação foram implementadas
e a versão global otimizada foi implantada no Railway DEV no commit `394a393`. A
arquitetura separada da spec de custo/split também foi implementada e validada localmente
contra PostgreSQL DEV descartável; permanecem a implantação do serviço separado, a
medição Linux/Railway e o soak de sleep independente.

## Fontes e verificação futura

Regressões a reutilizar/ampliar: `test_hydration_coordinator_170.py`,
`test_hydration_wake_171.py`, `test_hydration_focus.py`,
`test_procurement_acquisition_117.py`, `test_procurement_consumers_117.py`,
`test_procurement_identity_projection_162.py`, `test_pncp_outage_semantics.py`,
`test_scheduler_wiring_45d.py`, `test_scoped_execution_121.py` e testes de
browser/store/ConfigPage. Confirmar nomes existentes ao executar; manter o teste
de EMPTY vencendo e restaurar os casos globais alterados por `55d1564`.

Manter a observabilidade normalizada do PNCP: classe de execução, recurso, tempos,
tentativa, estado e correlação. Não registrar corpos, credenciais, headers, URLs
completas ou identificadores PNCP nos eventos técnicos. Logs de corpo completo e
profilers permanentes não fazem parte do runtime mínimo ou da medição sustentada.

Referências externas, consultadas em 2026-11-20:

- [Railway Serverless](https://docs.railway.com/deployments/serverless): ausência de
  tráfego de saída permite sleep; tráfego privado pode acordar o runtime. Timers,
  conexões de banco e chamadas periódicas podem impedir o objetivo.
- [Railway private networking](https://docs.railway.com/networking/private-networking):
  comunicação interna isolada por ambiente para o controle entre serviços.
- [PostgreSQL 18 NOTIFY](https://www.postgresql.org/docs/18/sql-notify.html): sinal
  transacional para sessões ouvindo; usar junto de estado durável, não em seu lugar.
- [PostgreSQL 18 locks](https://www.postgresql.org/docs/18/explicit-locking.html):
  locks curtos e ordem consistente para transições; nunca manter transação durante
  espera remota. Locks de sessão não substituem o token de proteção após takeover.
