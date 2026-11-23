# Sono do PostgreSQL — contrato de recuperação e aceitação

`status`: IMPLEMENTAÇÃO E CORREÇÕES LOCAIS CONCLUÍDAS; IMPLANTAÇÃO ENCERRADA; ACEITAÇÃO OPERACIONAL NÃO CERTIFICADA

`data da auditoria`: 2026-11-21

`base implementada`: `codex/postgres-sleep-transition-20261121`, commit `1b174d3f8f7b61e2a7b0c4b7b389aaf3e67741cd`

`worktree`: `E:\gusta\Antigravity Projects\inteligencia_licitacoes_ia\.worktrees\fix-idle-resources-20261118`

## 1. Objetivo, conclusão e limite desta entrega

Permitir que o PostgreSQL DEV durma quando não houver atividade útil, acorde por
demanda e preserve as funcionalidades existentes, reduzindo o custo total de
memória e CPU. O banco continua sendo a fonte canônica de estado e coordenação.

A implementação inicial foi implantada em DEV em `1b174d3`; as correções
posteriores de revisão estão concluídas localmente, sem implantação posterior
registrada. A etapa de implantação foi encerrada pelo usuário em 2026-11-22.
Isso não transforma lacunas de evidência em testes aprovados: os três ciclos
naturais, os cenários integrados ainda incompletos e a janela representativa de
24 horas não foram certificados.

Este documento mantém o inventário e os contratos que futuras alterações devem
preservar. A seção 6 registra a sequência original de implantação; não é uma
fila de trabalho a retomar automaticamente. Estado e evidências estão no
[registro de validação](../research/postgres_sleep_validation.md).
A [spec do split](backend_runtime_cost_and_hydration_split_spec.md#railway-service-configuration--2026-11-22)
define o build dos quatro serviços.

### Recuperação implementada

- Adquirir conexões dentro de um prazo; não repetir SQL, commits incertos ou
  inferências por um retry universal.
- Registrar candidato e intenção de hidratação na mesma transação, uma vez por
  lote que introduza candidato canônico, independentemente de resultado PNCP.
  O envio HTTP acontece depois do commit.
- Reconciliar órfãos da própria conversa após comprovar a lease substituta;
  preservar turnos filhos quando o turno raiz tem dono vivo.
- Reter a unidade admitida e seus resultados até concluir a projeção, sem
  repetir aquisição PNCP já executada por falha na persistência.
- Iniciar o prazo de recuperação no incidente e reiniciá-lo somente após
  progresso confirmado; renovar a lease, isoladamente, não é progresso.
- Classificar falhas encapsuladas por `orig` e causas explícitas, com proteção
  contra ciclos. Não percorrer contexto implícito; manter a classificação
  SQLSTATE/mensagem para distinguir transporte de autenticação/configuração.

Os testes locais e seus limites estão no registro de validação. Estas correções
reutilizam a coordenação existente, sem nova tabela, polling idle ou mudança de ADR.

### Escopo operacional

- Projeto permitido: `supportive-delight` (`7c3d5110-4b24-46f5-b80f-dcefd175b915`).
- DEV: `f2d6e1e7-fc8a-46a8-b0a2-4ab6b316a369`.
- PostgreSQL DEV: `0d4661ac-1156-4c19-93e2-fd683b9351e1`.
- Produção `ed70593f-6ba6-43ec-8ecf-9546e26c0e2e` permanece imutável.
- Preservar dados, volumes, credenciais e mudanças alheias. Não acessar outro
  projeto para completar este plano. Uma autorização anterior de consulta ao
  segundo app não é autorização permanente para novas consultas ou modificações.
- Sem migração para outro banco/provedor, PgBouncer, novo serviço permanente,
  polling de manutenção ou mudança de linguagem.
- Tuning de `shared_buffers`/`max_connections` é complementar, mas separado:
  manter a configuração do banco constante na comparação de sono para atribuir
  corretamente os resultados. Não aplicar ambos na mesma medição.
- Não remover proteções de durabilidade, autovacuum ou coordenação para economizar.

## 2. Contratos de produto e arquitetura preservados

| Referência canônica | Obrigação desta transição |
| --- | --- |
| [ADR-003](../adr/ADR-003-background-scheduler-for-pncp-metadata.md) e [spec do split](backend_runtime_cost_and_hydration_split_spec.md#compatibility-and-regression-contract) | Hidratar todos os Workspaces; prioridade ativa/foco; cobertura 70/15/15; pacing 300 ms/5 s/10 s; TTL, resultados vazios, falhas e cooldown preservados. Nenhum timer por staleness ou polling em idle. |
| [ADR-014](../adr/ADR-014-modular-backend-and-incremental-extraction.md) | Workspace Core, Procurement, Price Research e Agent Runtime mantêm propriedade dos dados. Transações locais curtas, sem I/O remoto dentro delas. O hidratador continua mínimo e independente da API. |
| [ADR-001](../adr/ADR-001-agent-platform-boundary.md), [ADR-009](../adr/ADR-009-agy-orchestration-routerllm-inference.md) | Não alterar contratos agnósticos do agente, trocar orquestrador, políticas de providers ou reexecutar inferência por falha de persistência. |
| [ADR-004](../adr/ADR-004-buscar-pncp-side-effects.md) | `buscar_pncp` pode gravar candidatos: repetir uma busca não é automaticamente uma operação somente de leitura. Preservar autorização e deduplicação. |
| [ADR-010](../adr/ADR-010-revisioned-workspace-research-referential.md), [ADR-012](../adr/ADR-012-auditable-price-evidence-and-directional-objectives.md), [ADR-015](../adr/ADR-015-workspace-knowledge-capture-and-memory-promotion.md) | Preservar revisões, proveniência, observações, avaliações, amostras congeladas, decisões e separação entre conhecimento e memória. Não implementar funcionalidades futuras dessas ADRs nesta tarefa. |
| [Maestro](maestro_workspace_intelligence.md#1-core-model) e [Investigation §15](deep_analysis_investigation_engineering_spec.md#15-failure-retry-and-cancellation) | Histórico AGY, checkpoints e atividade segura são registros distintos. Fechar SSE/aba não cancela o turno nem descarta sua resposta final. Retomar não pode repetir efeitos concluídos. |
| [Entrada/confirmar](home_intake_backend_spec.md) e [evolução #183](home_item_table_preparation_183_spec.md) | Confirmação cria Workspace/revisão/fontes uma vez; descoberta inicial é recuperável. Preservar arquivos e proposta em falha de confirmação. Preparação transitória não vira novo sistema durável. |
| [Contrato de avaliação](price_research_evaluation_contract.md) | Replay de pacote congelado não depende do banco. Captura/exportação e execução live são os caminhos que podem acessá-lo. |

Compatibilidade: dormir é uma política operacional, sem transferência de propriedade
dos dados. Recuperação limitada de **trabalho já admitido** não é novo wake por TTL.
Se a implementação exigir timer permanente, novo estado público ou novo gatilho de
hidratação em idle, isso viola este plano e deve ser reconciliado com a ADR antes
do cutover. Nenhuma ADR foi alterada nesta etapa.

Documentos históricos não reduzem este inventário: por exemplo, a frase antiga da
ADR-004 sobre haver apenas duas ferramentas que gravam não descreve todas as
gravações atuais. Aplicam-se também as ADRs posteriores e os donos atuais abaixo.

## 3. Inventário auditado de acesso ao banco

As linhas representam famílias de acesso; os caminhos partem da raiz do repositório.
Na execução, atualizar o inventário caso a base tenha mudado. Cada família deve
ter teste de recuperação, evidência de cobertura compartilhada ou justificativa
explícita de não aplicabilidade. Não basta corrigir `get_db()`.

| ID | Família e pontos de implementação | O que precisa ser preservado |
| --- | --- | --- |
| A01 | `backend/main.py`; `app/db/session.py` | Startup: seed de providers, reconciliação de turnos, wake de hidratação e descoberta. Conexão ORM lazy, pool e sessões por requisição. |
| A02 | `app/api/{endpoints,workspace_endpoints,entry_preparation_endpoints,price_evidence_endpoints}.py`; `app/workspace_core/{cases,service,referential,referential_sources,read_ports}.py` | Leituras e mutações de Workspaces, candidatos, conversas, revisões, fontes e decisões; escopo e revisão checados no commit. |
| A03 | `app/entry_preparation/{confirmation,initial_discovery}.py` | Recibo idempotente da confirmação, arquivos vinculados, cursor/estado de descoberta, claim e ingestão deduplicada, notificação do hidratador. |
| A04 | `app/procurement/{acquisition,cache_store,documents}.py`; `app/services/ingestion.py`; `app/integrations/pncp.py` | Cache, fontes/documentos/manifests, acesso foreground e estado do transporte. Um GET de domínio pode hidratar/gravar; classificar pelo efeito real. |
| A05 | `app/runtime_coordination.py`; `app/hydration_gateway.py` | Presença foreground, claims, fencing, cooldown, gerações e sinais persistidos; envio HTTP é separado da confirmação durável. Falha de banco não autoriza bypass local. |
| A06 | `app/minimal_hydrator/{db,runtime,server}.py`; `app/services/scheduler.py` | Psycopg direto, startup, posse única, drain global, projeções e saída idle. Incluir scheduler embutido enquanto ele for fallback suportado. |
| A07 | `app/services/{conversation_lease,turn_activity,turn_steering,workspace_trajectory,maestro_agent}.py`; casos de conversa em Workspace Core | Lease renovado durante execução, início/fim de turno, mensagem final, SSE desconectado, steering ordenado, HITL e vínculo com conversa AGY. |
| A08 | `app/investigation/{cases,persistence,checkpoint_safety}.py`; `app/price_research/retention.py` | Investigações, trajetórias, snapshots e checkpoints; retomada/deleção sem apagar fatos admitidos ou repetir ferramentas concluídas. |
| A09 | `app/services/{price_evidence_service,candidate_decision_service,workspace_context_service,cross_examiner,report_service}.py`; `app/price_research/search_state.py` | Evidência, comparabilidade, aprendizado atual, paginação, decisões, congelamento de amostras e relatórios. Artefatos em disco também entram na reconciliação. |
| A10 | `app/llm/{router,circuit_breaker,telemetry}.py`; `app/services/agy_provider_probe.py` | Configuração de providers, rate limits/circuito e registros de chamadas; erro de DB não é indisponibilidade do provedor e não deve gerar nova inferência. |
| A11 | `backend/alembic/env.py`; `backend/railway.toml`; scripts administrativos/exportação e `app/price_research/evaluation_export.py` | Engine próprio do Alembic, predeploy, captura sob demanda, backups e encerramento das conexões de manutenção. |
| A12 | `/health` em `backend/main.py`; `/health` do hidratador; sondagens e monitores externos | Saúde de processo distinta de consulta ao DB. Verificar os consumidores reais antes de mudar contratos. |
| A13 | `frontend/src/hooks/{useActivePolling,useSSEStream}.js`; `services/crossTabPolling`; `adapters/MaestroRuntimeAdapter.js`; configurações e rotas de API | O frontend não usa SQL: pode acordar serviços por HTTP, repetir POST/SSE e manter polling. Preservar aba inativa, liderança entre abas e recuperação sem duplicação. |
| A14 | `app/services/agy_storage.py`; armazenamento de Entry Preparation e fontes/documentos | AGY usa volume persistente, além dos registros PostgreSQL. Não substituir arquivos por memória nem prometer durabilidade nova para rascunhos transitórios. |

Varredura reproduzível inicial (com `rg`, a partir da raiz):

```text
rg -n "SessionLocal|sessionmaker|create_engine|engine_from_config|psycopg|PostgresSaver|DATABASE_URL" backend/app backend/main.py backend/alembic evals
rg -n "commit\(|rollback\(|consume.*checkpoint|wake_after_candidate_commit|reconcile_orphaned" backend/app
rg -n "refetchInterval|setInterval|handleRetry|EventSource|/health" frontend/src frontend/e2e
```

Também seguir as chamadas por sessões injetadas: uma busca por `DATABASE_URL`
isoladamente não encontra todos os consumidores. As menções a `PostgresSaver`
encontradas no código atual são comentários/helper legado; não foi identificado
um saver ativo adicional na varredura. Não introduzir LangGraph por causa delas.

## 4. Diagnóstico anterior à implementação

Os itens abaixo registram o baseline auditado em 2026-11-21. Não descrevem
defeitos ainda abertos; as correções atuais estão na seção 1 e no registro de
validação. Preservam o motivo das regras de recuperação.

1. `app/db/session.py` tem `pool_pre_ping=True`, pool 5 + overflow 10, mas não
   implementa um orçamento comum de recuperação. Sessões derivadas também usam
   esse engine. A criação de `Session` não significa que uma conexão foi adquirida.
2. `main.startup_event()` faz consultas antes de atender. `reconcile_orphaned_turns()`
   altera turnos ativos para falha; não pode ser chamado a cada reconexão nem
   tratar um turno vivo de outra instância/deployment como órfão.
3. `main.health_check()` executa `SELECT 1`; o health do hidratador não acessa DB.
   Não há evidência de que Railway faça essa consulta continuamente: seu healthcheck
   de deploy não é monitor periódico. Inventariar monitores/testes externos também.
4. `DirectHydrationStore.connection()` abre Psycopg diretamente, sem timeout explícito
   no código. `server.run()` chama `reconcile_startup()` antes de servir HTTP.
   Exceções de drain podem encerrá-lo e limpar estado em memória sem recuperação
   automática suficiente para uma indisponibilidade transitória.
5. `wake_after_candidate_commit()` registra a geração em operação posterior ao
   commit de candidatos. Auditar a janela entre ambos: candidato confirmado não
   pode ficar sem intenção durável de hidratação por uma queda nesse intervalo.
6. `InitialDiscoveryWaker` encerra seu worker após uma exceção sem outro wake pendente.
   Sua retomada e seu lease precisam entrar nos testes, além da hidratação.
7. `ConversationLease` renova a posse a cada 60 s durante o stream de execução,
   inclusive com cliente SSE desconectado. Esse é tráfego de trabalho ativo. Falha
   da tarefa de renovação ou perda da posse não pode deixar o agente gravando sem dono.
8. Há operações de consumo, como `consume_agent_checkpoint()`, que limpam estado
   antes de retornar. Repetição cega após commit de resultado incerto pode perder
   o checkpoint ou repetir trabalho; a reconciliação pertence ao dono do caso.
9. RouterLLM tem caminhos que registram erro de persistência e retornam fallback.
   Testar configuração/rate limits indisponíveis e falha de telemetria separadamente;
   não trocar provider, ignorar restrições ou repetir chamada paga por causa do sono.
10. Há retry no transporte SSE do frontend. Não assumir que todos os retries são
    leituras seguras ou que todo erro indica que o servidor não aceitou o comando.

## 5. Interface e regras de recuperação propostas

Concentrar classificação de falha transitória, deadline e espera em um módulo pequeno
de disponibilidade de conexão, reutilizável pelos adapters SQLAlchemy e Psycopg.
Usar dependências leves e relógio/sleeper substituíveis para teste. O hidratador não
deve importar ORM, FastAPI, Pydantic ou SDK de agente por esse caminho.

Essa interface cobre **obter uma conexão utilizável antes da unidade de trabalho**.
Ela não recebe callbacks arbitrários de negócio para reexecutar tudo. Cada módulo
de domínio mantém transações, idempotência e reconciliação dos seus efeitos.

### Política de repetição

| Situação | Tratamento obrigatório |
| --- | --- |
| Falha transitória antes de SQL/efeitos | Nova conexão com espera crescente, jitter e prazo total. Sem reutilizar sessão quebrada. |
| Credencial, TLS/configuração inválida, schema incompatível ou permissão | Erro claro e imediato; não mascarar como cold start nem entrar em retry contínuo. |
| Leitura local sem efeitos | Pode repetir em sessão nova, dentro do mesmo prazo, se não houve resposta parcial que tornaria a repetição incorreta. |
| Transação abortada com rollback conhecido | Repetir a unidade inteira apenas se seu dono comprovar ausência de efeitos externos ou idempotência. |
| Commit enviado, confirmação perdida | Resultado incerto: consultar recibo/chave/identidade e reconciliar antes de repetir. Ausência de resposta não prova ausência de commit. |
| PNCP, inferência, arquivo ou ferramenta já executados | Recuperar persistência/reconciliar resultado; não repetir efeito remoto por decorator genérico. |
| Lease expirou ou não foi possível renová-lo | Suspender novos efeitos; adquirir/revalidar posse e fencing. Dono antigo nunca escreve usando token vencido. |
| Prazo de recuperação acabou | Erro/estado interrompido explícito e trabalho recuperável; jamais declarar conclusão. Sem espera ou memória acumulada ilimitadas. |

Orçamentos iniciais a validar na etapa 1: conexão individual de até 3 s; espera
por DB dentro de requisição de até 5 s; startup de até 20 s; recuperação de worker
de até 120 s por incidente. São limites de projeto, não tempos já medidos.
Documentar valores finais; incluir DNS/TLS, checkout e tentativas no deadline total.
Não somar retries de várias camadas multiplicando o prazo. O wake público mantém
seu contrato de 5 s e o dispatch assíncrono atual de 30 s deve ser considerado.
Compatibilizar startup/importação com o healthcheck atual de 30 s; não ampliar
todos os timeouts de consultas/PNCP como solução.

Requisição ainda não aceita deve terminar com indisponibilidade temporária
identificável, sem vazar credenciais, e orientação de retry limitado. Requisição
cujo commit é incerto não deve ser apresentada como seguramente rejeitada.
Após iniciar SSE, usar o contrato existente de eventos/estado de turno, não tentar
trocar o status HTTP. Não ampliar `AgentProtocol` sem tratar a exigência da ADR-001.

Reconexão por si só não executa seed, migração, recuperação global de turnos ou novo
drain. Não há heartbeat global novo. Tentativas em background só existem enquanto
há execução admitida a recuperar; ao terminar, devem cessar threads/timers e tráfego.
Se uma pane ultrapassar os budgets, recuperação operacional explícita pode ser
necessária. Não prometer retomada automática após qualquer duração de pane com
zero mecanismos de wake; os testes devem distinguir essa pane de um cold start.

## 6. Sequência original de implantação e critérios de saída

Referência histórica de execução. O encerramento da implantação não certifica
os critérios sem evidência nem autoriza novos probes ou alterações de ambiente.

### Etapa 1 — comprovar viabilidade e fechar o inventário

1. Revalidar branch, base, configuração efetiva, imagem/versão PostgreSQL, URL privada,
   topologia, volumes, restart/healthchecks e fontes de tráfego de A01–A14. Nunca
   imprimir URLs com credenciais. Verificar Git autodeploy de todos os ambientes
   **antes de qualquer push**: abortar publicação que dispararia produção; não
   corrigir configuração de produção por iniciativa própria.
2. Capturar baseline com versão e janela: RAM/CPU, sessões e transações abertas,
   tráfego, tempos de startup e efeitos da atividade das abas. Observação não pode
   manter o app acordado por consultar seus endpoints continuamente.
3. Provar sono e despertar TCP privado em instância descartável isolada no projeto
   DEV, com mesma imagem/versão/rede/volume, após autorização para executar este
   plano incluindo esse recurso temporário. Usar dados sintéticos. Parar/limpar
   apenas recursos de teste criados para esta tarefa e contabilizar seu custo.
   Se isso não for possível, registrar o bloqueio e preparar uma janela controlada
   no DEV para aprovação; não reiniciar o banco existente como teste improvisado.
4. Realizar pelo menos três ciclos reais de sono/despertar com cliente Psycopg e
   cliente ORM a partir da rede privada. Medir primeira tentativa, sucesso final,
   DNS/conexão/autenticação, logs de parada/inicialização e manutenção de um registro
   sentinela. Teste local de restart não substitui esse gate de plataforma.
5. Fechar a matriz de consumidores e fixar os budgets com a evidência. Uma conexão
   aberta, pool, proxy ou monitor que impeça sono deve ser identificado e tratado,
   sem assumir que a existência do pool, isoladamente, é a causa.

**Saída:** TCP privado desperta o banco de modo reproduzível; tempo compatível com
os budgets/UX; dados preservados; nenhuma família omitida. Se o transporte não
suportar o caso, encerrar a opção automática com evidência. Não construir um
orquestrador permanente ou colocar o banco de produção para dormir como alternativa.

### Etapa 2 — preparar conexão, startup e saúde, mantendo o DB DEV acordado

1. Implementar a interface de disponibilidade nos adapters; cobrir engine principal,
   sessões derivadas, Psycopg direto e engine de migração. Não usar uma transação
   aberta para esperar que o banco volte.
2. Tornar startup/recovery finitos e explícitos. Separar aquisição de conexão de
   reconciliação de turnos. Preservar turnos vivos durante sobreposição de deploys;
   recuperação de órfãos precisa comprovar perda da execução, não apenas DB reiniciado.
3. Alembic deve aguardar conexão antes da migração com limite e falhar o deploy se
   não conseguir. Não repetir cegamente uma migração com efeitos parciais nem
   permitir servir contra schema ainda não migrado.
4. Preservar `/health` como diagnóstico compatível que pode acessar DB sob demanda.
   Se houver consumidor recorrente, fornecer liveness sem SQL e direcioná-lo para
   ela. Separar readiness de deploy sem declarar `database=ready` por uma simples
   verificação de processo. O healthcheck nativo do Railway é de deploy; não
   mudar seu caminho apenas com a suposição de que ele faz polling contínuo.
5. Tratar indisponibilidade HTTP/SSE e reconexão de pool; preservar a interface e
   as proteções de abas inativas. Retry de comando depende de identidade/recibo,
   não apenas de ser HTTP 503. Leitura que grava cache exige análise de seus efeitos.

**Saída:** testes de conexão fria/quebrada passam para os adapters reais;
startup/predeploy não giram em loop; operação normal com DB sempre ligado não
regrediu; sondagens de liveness não executam SQL.

### Etapa 3 — recuperar trabalho e reconciliar efeitos com segurança

1. Hidratação: recuperação de falha de infraestrutura permanece ligada ao trabalho
   admitido; preserva sinal pendente, foco, fairness, pacing e cache. Não consumir
   geração, marcar `idle_complete` ou transformar DB indisponível em erro PNCP/EMPTY.
   Após reconectar, revalidar lease/claims/cooldown e reconstruir trabalho necessário.
   Reabertura de sessão não reinicia tentativas sem limite nem cria loops por TTL.
2. Fechar a janela commit de candidato → registro de wake. Preferir intenção durável
   na mesma transação de ingestão, usando estado de coordenação existente e adapter
   pertencente ao dono correto. Se exigir schema novo, justificar migração aditiva
   e compatibilidade de rollback. Não acrescentar polling de outbox em idle.
3. Descoberta inicial: preservar recibo/cursor, posse e deduplicação ao reconectar;
   confirmar uma preparação não deve criar dois Workspaces nem perder suas fontes.
4. Turnos, SSE, steering e HITL: falha de renovação interrompe admissão de novos
   efeitos; não manter execução desprotegida. Reconciliar início/fim e mensagens por
   identidade durável. Consumo de checkpoint e retomada precisam tolerar resultado
   incerto sem apagamento prematuro nem segunda execução da decisão.
5. Evidências, decisões, revisões e relatórios: usar identidades/recibos existentes
   quando disponíveis; implementar apenas a proteção faltante necessária. Checar
   novamente escopo/revisão após reconexão. Não inventar atomicidade entre arquivo,
   resposta de provider e commit SQL; documentar e testar sua reconciliação.
6. RouterLLM: impedir que indisponibilidade do banco burle a configuração vigente ou
   gere chamadas adicionais. Falha de log após inferência não torna a inferência
   elegível para replay. Telemetria não essencial tem falha limitada e observável,
   sem fila ilimitada ou retry periódico em repouso.

**Saída:** matriz da seção 7 aprovada em PostgreSQL real isolado, incluindo falhas
antes/depois do commit e posse vencida. Não basta mock de `OperationalError`.
Manter schemas e políticas de negócio; não criar uma fachada universal de Storage.

### Etapa 4 — ativar gradualmente em DEV e medir o resultado completo

1. Antes do cutover, registrar configuração anterior, commit compatível e procedimento
   de retorno. Ter backup recuperável e ensaiar restauração em destino descartável,
   sem sobrescrever DEV. Confirmar ausência de migração em curso e proteger trabalho
   ativo na janela de reinício. A recuperação de falha em plena execução é testada
   no ambiente isolado, não por derrubar pesquisas reais do usuário.
2. Publicar/deployar somente código aprovado para DEV e com banco ainda acordado;
   validar startup, consultas, gravações, descoberta e hidratação. Depois habilitar
   sono apenas no PostgreSQL DEV, preservando imagem, dados, volume e credenciais.
   A configuração precisa vigorar no container novo; leitura do flag não é prova.
3. Executar a matriz de aceitação em dados de teste identificados, com cenários de
   sono natural, requisições simultâneas, abas esquecidas e hidratação desacoplada.
   Manter cliente SQL/SSH desconectado durante a janela de sono. Consultar estado
   da plataforma e métricas, sem despertar o alvo para verificar se dormiu.
4. Comprovar três ciclos de sono/despertar e uma janela de 24 h representativa com
   uso + repouso; distinguir métricas agregadas antigas da amostra atual. Se a etapa
   não terminar na mesma sessão, marcar validação pendente e registrar início/fim
   da janela; não chamar a entrega de concluída nem criar monitor sem solicitação.
5. Relatar custo integrado de API + frontend + hidratador + DB + volumes/egress,
   junto com consumo durante atividade e percentual efetivo de tempo dormindo.
   Separar custo dos testes, projeção de mês completo e gasto já acumulado.

**Saída:** todos os gates técnicos e econômicos atendidos, rollback ensaiado e
evidências registradas. Caso contrário, restaurar DB DEV sempre ligado conforme
seção 9 e informar qual condição faltou, sem esconder testes pendentes.

## 7. Matriz mínima de testes e evidências

| ID | Cenário | Resultado exigido |
| --- | --- | --- |
| T01 | DB dormindo; só o primeiro cliente SQL privado tenta conectar | Despertar real comprovado e sentinela intacta; sem chamada HTTP artificial ao banco. |
| T02 | API, hidratador e DB frios; primeiro acesso e várias requisições simultâneas | Conexões dentro dos budgets; recuperação UX limitada; sem múltiplos workers/turnos ou tempestade de retries. |
| T03 | Pool com conexão antiga; nova sessão; falha durante consulta | Conexão substituída; sessão anterior encerrada; erro temporário coerente; sem transação presa. |
| T04 | Autenticação/schema/permissão inválidos e pane maior que o budget | Falha explícita sem loop, sem operação indevida e sem mascarar como base vazia. |
| T05 | Migração/predeploy e startup com DB frio; sobreposição de deployments | Schema validado antes do tráfego; turnos de dono vivo preservados; sem seed/migração a cada reconnect. |
| T06 | Candidato commitado; queda antes do sinal e durante dispatch | Intenção durável e retomada sem outra aba aberta; um executor efetivo; nenhum candidato esquecido. |
| T07 | DB falha durante drain; PNCP respondeu; lease expira; worker antigo retorna | Retomada limitada de trabalho pendente, fencing efetivo, cache/projeção consistentes; nenhuma chamada sem coordenação ou falso EMPTY/completed. |
| T08 | Falha de recurso PNCP, staleness e DB reconnect repetidos | Falhas de fonte continuam diferidas; não reiniciar sessão/budget para criar loop de stale; demais Workspaces completam cobertura. |
| T09 | Confirmação da Início/descoberta interrompidas e repetidas | Um recibo/Workspace/revisão inicial; cursor recuperável; fontes mantidas; candidatos deduplicados. |
| T10 | Chat/child trajectory ativo, cliente SSE fecha, DB indisponível | Turno não depende do navegador; resposta final persiste uma vez; renovação/perda de lease tem tratamento observável e nenhum efeito sem posse. |
| T11 | HITL aguardando, resposta enviada, steering, checkpoint consumido, queda no commit | Decisão/mensagem processada uma vez; checkpoint não perdido; ordenação preservada; não reiniciar inferência/ferramentas concluídas. |
| T12 | Salvar evidência/decisão, revisar referencial, congelar amostra/gerar relatório, apagar conversa | Resultado incerto reconciliado por identidade; escopo/revisão/proveniência válidos; histórico e arquivos retidos conforme contrato. |
| T13 | Falha de DB na configuração do RouterLLM e após resposta do provider | Sem bypass de provider/rate limit e sem chamada paga duplicada por falha de log; telemetria não mantém idle ativo. |
| T14 | Abas ocultas/inativas e SSE encerrado; acesso posterior | Polling cessa; wake só por trabalho real; retries de POST não duplicam comando. |
| T15 | Health/monitores, CLI SQL, backup e exportação | Consumidores identificados; diagnóstico explícito pode despertar; sem sondagem SQL periódica inadvertida. Replay offline não acessa DB. |
| T16 | API dorme durante hidratação; drain termina; todos ficam sem trabalho | Hidratação global termina e o sono é natural; nenhuma supressão de trabalho para forçar economia. |
| T17 | Espera longa de PNCP/HITL, sem SQL por mais que a janela de sono | Retomada não perde posse/checkpoint nem duplica efeitos; registrar tráfego necessário de lease enquanto a execução estiver ativa. |
| T18 | Desabilitar sono e redeploy do banco; reconectar os dois runtimes | Recuperação sem reset/restauração destrutiva, dados intactos e nenhuma posse concorrente. |

T01 e sono natural de T02/T16 exigem Railway; restart local é só teste de falha.
T03–T13 e T17 devem usar também PostgreSQL real descartável e falhas injetadas no
cliente/proxy/servidor de teste, com verificações independentes do estado persistido.
Simular perda da confirmação **após** commit é diferente de falhar antes dele.
Não testar interrupção destrutiva em dados reais nem chamar provedores pagos em massa.
Reusar adapters/fakes de PNCP/AGY para controle determinístico; se alterar comportamento
agêntico, acrescentar a avaliação correspondente, não apenas testes de infraestrutura.

Suites existentes a estender, conforme os caminhos alterados: `test_health.py`,
`test_minimal_hydrator.py`, `test_hydration_gateway.py`, `test_hydration_coordinator_170.py`,
`test_hydration_wake_171.py`, `test_hydration_focus.py`, testes de coordenação,
`test_entry_discovery_174.py`, `test_entry_preparations_174.py`, `test_turn_activity.py`,
`test_turn_activity_checkpoints.py`, `test_agy_turn_completion.py`,
`test_active_turn_steering_149.py`, `test_conversation_retention_152.py`, testes de
Investigation, Price Research, documentos e RouterLLM. Frontend: atividade entre
abas, transporte SSE, confirmação e mensagens. Executar regressão backend e
frontend/build pertinentes ao final; skips que cobrem um gate precisam de execução
equivalente documentada. Números antigos de testes não aprovam esta transição.

## 8. Aceitação econômica e operacional

Referência observada em 2026-11-21, antes desta mudança: DB DEV aproximadamente
204,3 MB, média de 0,00038 vCPU na janela de uma hora; `shared_buffers=128 MiB`,
`max_connections=500`. Essa amostra ociosa não representa carga de pesquisa.
Hidratador havia medido cerca de 41–43 MB durante drain curto; API cerca de 103 MB
acordada. Não confundir delta de memória de algoritmo com RSS total do processo.

Critérios técnicos: dados confirmados preservados; zero duplicação nas falhas
ensaiadas; zero execução sem posse; nenhum loop novo em idle; recuperação automática
nos cold starts e panes transitórias dentro do budget; panes prolongadas explicitadas.
Meta inicial de UX para o cenário frio: conclusão da primeira ação segura em até
30 s, com espera/erro temporário tratado e sem repetição cega. Se a plataforma não
permitir isso, não relaxar silenciosamente o critério: registrar a limitação antes
do cutover. O wake público continua limitado a 5 s, podendo exigir retomada separada.

Medir média, pico, CPU integrada, tempo acordado e latência; comparar a mesma carga
com DB sempre ligado e dormível. A janela de 24 h deve reduzir custo total sem
regressão material da carga ativa; registrar tempos e número de operações iguais.
Se retries, despertares ou leituras extras anularem a economia, o gate econômico falha.

Modelo: custo mensal projetado = soma, por serviço, de GB-hora e vCPU-hora integrados
nas tarifas vigentes, mais volumes e egress. Sono não elimina armazenamento e não
apaga o gasto do ciclo atual. Tratar MB/MiB/GB de forma consistente com a exportação
das métricas. Usar tarifa e período verificáveis no relatório, sem comparar gasto
histórico de período desconhecido com projeção de mês completo.

Orçamento pretendido do usuário: todos os apps dentro de US$ 5, com alvo operacional
de US$ 3,50 para margem de US$ 1,50. O plano não garante esse teto sob qualquer carga.
Não acessar outro projeto sem nova autorização; usar dados já autorizados como
referência datada ou pedir atualização quando necessário. Produção futura exige
projeção explícita; não tratá-la como segundo DB já ativo nem modificar sua configuração.
Relatório final deve separar aceitação técnica do sono e adequação ao orçamento total.

Sono economiza enquanto há ociosidade real. Hidratação frequente mantém atividade
no DB; esperas longas podem permitir sono e exigem reconexão. Turnos ativos, inclusive
sem navegador, não devem ser encerrados para alcançar o orçamento. Tuning de RAM
continua útil para os períodos em que o banco precisa permanecer acordado.

## 9. Riscos, mitigação e reversão

| Risco | Mitigação e evidência |
| --- | --- |
| TCP privado não desperta corretamente | Gate 1 isolado; não ativar no DB existente sem prova. |
| Primeira ação falha ou startup reinicia continuamente | Budgets coerentes, tratamento HTTP/SSE e T02–T05. |
| Hidratação/descoberta param silenciosamente | Intenção durável, recuperação limitada, status/logs explícitos e T06–T09. |
| Dupla gravação, inferência repetida, checkpoint perdido | Sem retry universal; recibos/identidades/reconciliação e T10–T13. |
| Posse vencida permite execução concorrente | Suspender efeitos, revalidar fencing, teste de dono antigo e sobreposição de deploy. |
| Monitor/pool/retry impede sono | Medir fontes reais de tráfego, encerrar conexões de teste e T14–T17. |
| Alteração afeta produção por autodeploy | Conferir gatilhos antes do push; não publicar enquanto produção puder ser acionada. |
| Economia inferior à esperada | Comparação integrada; não extrapolar apenas RAM do DB ou gráfico agregado. |

Gatilhos de rollback: qualquer perda/duplicação confirmada, violação de posse,
trabalho pendente silencioso, repetidos cold starts fora do budget, incapacidade
de dormir ou custo total pior na carga equivalente.

Reversão operacional: desabilitar sono **somente no PostgreSQL DEV**, aplicar a
configuração ao novo container em janela controlada e verificar conexão/consistência
da API e do hidratador. Manter código de reconexão compatível se estiver correto;
se ele for a causa, voltar ao commit previamente registrado sem disparar produção.
Não apagar tabelas/cache/volumes, não restaurar backup por cima de dados recentes
como rollback rotineiro, não fazer reset de estado de negócio. Usar restauração
somente diante de dano comprovado e procedimento específico autorizado.

## 10. Fontes técnicas verificadas e pontos de retomada

- [Railway Serverless](https://docs.railway.com/deployments/serverless): a inatividade
  depende do tráfego de saída; sono costuma ocorrer após 5–10 minutos. O setting
  vale para container novo. A documentação geral de despertar por tráfego não
  substitui a prova PostgreSQL/TCP privado exigida neste plano.
- [Railway Healthchecks](https://docs.railway.com/deployments/healthchecks): verificar
  o contrato de deploy e seus consumidores; não presumir monitoramento contínuo.
- [SQLAlchemy — disconnect handling](https://docs.sqlalchemy.org/en/20/core/pooling.html#disconnect-handling-pessimistic):
  pre-ping trata conexões antigas, mas não salva uma transação interrompida; sua
  recuperação precisa de política da aplicação.
- [Psycopg — transações](https://www.psycopg.org/psycopg3/docs/basic/transactions.html):
  até uma leitura pode abrir transação; encerrar/rollback antes de esperar ou refazer.
- [Railway — preços](https://docs.railway.com/pricing/plans) e
  [backups](https://docs.railway.com/volumes/backups): verificar tarifa, período e
  procedimento efetivo antes da futura execução.

### Aceitação não certificada — fechamento de 2026-11-22

- [x] Auditar docs/ADRs e mapear consumidores e lacunas no código.
- [x] Formalizar os quatro passos, testes, orçamento, limites e rollback.
- [x] Implementação autorizada e encerramento da etapa de implantação registrado.
- [ ] Etapa 1: comprovar três ciclos naturais de sono/despertar por TCP privado; os
      probes isolados existentes não satisfazem este gate.
- [x] Etapa 2: conexão/startup/saúde com DB acordado, regressão e migração validadas.
- [ ] Etapa 3: implementação e testes específicos em PostgreSQL real isolado
      concluídos (`test_postgres_sleep_real.py`: 10 passed / 4 warnings); aceite
      de todos os cenários de recuperação/reconciliação sujeito à revisão da matriz.
- [ ] Etapa 4: cutover DEV aplicado; concluir drain, testes integrados no app real,
      três ciclos naturais e relatório de aceitação.
- [ ] Janela representativa de 24 h e custo integrado de todos os serviços.
- [ ] Excluir os dois Workspaces sintéticos após o drain; confirmar exclusão final
      do volume de probe (agendada automaticamente para 2026-11-23 21:15 BRT).

A implantação foi encerrada. As caixas abertas acima registram ausência de
comprovação; não são instruções para retomar esperas, probes ou automações.
Consultar o [registro de validação](../research/postgres_sleep_validation.md)
para evidências datadas e limpeza operacional pendente. Preservar a checkout
principal e não confundir o aceite do split com aceite do sono do banco real.
