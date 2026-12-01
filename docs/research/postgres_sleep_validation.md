# PostgreSQL sleep — evidências de execução

`status`: REGISTRO DE EVIDÊNCIAS; IMPLANTAÇÃO ENCERRADA; ACEITAÇÃO OPERACIONAL NÃO CERTIFICADA

`observações Railway`: 2026-11-21; `consolidação local`: 2026-11-22

`plano`: [transição segura](../architecture/postgres_sleep_transition_plan.md)

`branch`: `codex/postgres-sleep-transition-20261121`

`commit implantado`: `1b174d3f8f7b61e2a7b0c4b7b389aaf3e67741cd`

## Autorização e isolamento

O usuário autorizou executar o plano em 2026-11-21 e encerrou a etapa de
implantação em 2026-11-22. Este registro preserva os resultados e os limites de
aceitação, sem agendar sua continuação. Produção permanece imutável.
As observações abaixo são datadas; não descrevem uma consulta atual ao Railway. O PostgreSQL real do DEV foi alterado para `sleepApplication=true` e
redeployado; o deployment atual é `d2cca528-cd99-4da0-8b86-a669019dc7af`.

Foram criados exclusivamente no ambiente DEV dois recursos temporários, sem dados
do usuário, para verificar a plataforma. Ambos os serviços foram removidos após os
probes; o volume isolado está destacado e com exclusão automática agendada para
2026-11-23 21:15 BRT:

| Recurso | Identidade |
| --- | --- |
| Banco `pg-sleep-probe-20261121` — removido | `eface84e-a159-4e6a-a908-551641afee6d` |
| Volume próprio `/var/lib/postgresql/data` — exclusão automática agendada | `eff488ee-5b09-46ad-8c7f-701b7921a567` |
| Cliente privado `pg-sleep-client-20261121` — removido | `cbf59cab-787e-4102-83a3-789ca8f5c9a5` |

A consulta à lista de serviços de produção confirmou apenas seus três serviços
anteriores: Postgres, frontend e backend. Nenhum recurso de teste foi criado lá.
O cliente usa Psycopg 3.3.4, SQLAlchemy 2.0.52 e Python 3.12, sem agentes/LLMs.
Credenciais geradas não foram registradas em saída de comandos nem neste relatório.

O banco de probe usou `ghcr.io/railwayapp-templates/postgres-ssl:18`, a mesma
referência de imagem do DEV, região `us-west2` e volume persistente próprio. O
deployment `f1239ba2-d9ca-4acd-87a6-ae5a0dcaab55` confirmou `sleepApplication=true`
no manifest efetivo do probe. O cliente não fazia SQL em `/health` nem possuía
consulta periódica ao banco. O proxy TCP temporário foi removido; a lista atual
de proxies está vazia.

## Evidência inicial

- Baseline do DB DEV, janela até `2026-11-21T20:57:05Z`: RAM atual 204,32 MB,
  média 204,19 MB; CPU média
  0,000392 vCPU. Usar o timestamp ISO como referência; a janela não é carga ativa.
- 21:02:48 UTC: cliente criou tabela sintética `sleep_sentinel`, confirmou a linha
  `preserve-across-sleep`, encerrou conexão e confirmou acesso TCP privado em
  0,089 s com o banco acordado. Não é ainda prova de despertar.
- Banco sem tráfego público registrado na janela até 21:04:07 UTC; tráfego privado
  não aparece nessa métrica e a ausência pública não prova inatividade por si só.
- SSH do Railway falhou por timeout em `ssh.railway.com:22`. O cliente HTTP de
  teste substitui somente o transporte de comandos; o acesso PostgreSQL continua
  sendo SQL privado entre serviços no mesmo ambiente.
- Regressão inicial das interfaces de hidratação, gateway, wake, health, descoberta
  e atividade de turno: **50 passed**, 35,73 s, sem alterações de código do app.
- Os artefatos `cycle-1.json`, `cycle-2.json` e `cycle-3.json` registram três
  tentativas no banco isolado. Nos ciclos 1 e 2, a conexão inicial falhou e depois
  recuperou (1,612 s e 16,738 s); no ciclo 3, a primeira conexão teve sucesso
  (1,106 s). Portanto, esses arquivos não comprovam três ciclos naturais completos.
- Backup pré-sleep do DEV: 17.842.416 bytes, SHA-256
  `9ea2eea22cc667d857ccedc7a9024a0feb48923fedfac304bb2c08a22f342542`. Os 44
  contadores de tabelas do banco de origem e do restore rehearsal são idênticos.
  O cabeçalho é `PGDMP`; `pg_restore` não está instalado localmente para executar
  `pg_restore --list`.

## Publicação e produção

Os três gatilhos DEV (backend, frontend e hydrator) foram atualizados para
`codex/postgres-sleep-transition-20261121`. Os gatilhos de produção não foram
alterados. O backend foi publicado no DEV pelo deployment
`9e25cf75-0ea4-490f-af20-c3b79579dcdc`; frontend `eb0edc5d-50cc-4d61-8108-c70bf416c639`;
hydrator `e9f02d3d-a863-4d62-a977-d21b2cf57cd8`. Os três arquivos centrais do
hydrator foram comparados com o worktree após normalizar CRLF do container e
coincidem byte a byte. Na observação registrada, backend e frontend estavam `SLEEPING`.

## Testes da implantação inicial — 2026-11-21

A regressão backend reportou **1.626 passed / 22 skipped**, excluindo um arquivo
de teste preexistente inválido. A suíte específica em PostgreSQL real descartável
reportou **10 passed / 4 warnings**. São evidências da implantação inicial,
não aprovação integral de todos os cenários T01–T18. A matriz consolidada ao final
registra os limites e os gates não certificados; as correções locais posteriores
possuem seus próprios resultados de teste.

## Estado do DEV após o cutover — 2026-11-21 21:39 BRT

- Snapshot mais recente do hydrator (2026-11-21 21:39 BRT): `lifecycle=draining`,
  `requested_generation=6`, `observed_generation=0`, lease do executor ativa e
  quatro sinais pendentes. Claims de recurso estavam em zero no instante da leitura.
  O cache tinha 22.545 linhas (`success`: 21.404; `failed`: 49; `cache_state` nulo:
  1.092), com atualização mais recente em 21:37:22 BRT. Não reiniciar até o executor
  liberar a lease e o drain terminar naturalmente.
- O backend (`9e25cf75-0ea4-490f-af20-c3b79579dcdc`) e o frontend
  (`eb0edc5d-50cc-4d61-8108-c70bf416c639`) estão `SLEEPING`, enquanto o hydrator
  (`e9f02d3d-a863-4d62-a977-d21b2cf57cd8`) continua ativo. O PostgreSQL permanece
  online durante o trabalho do hydrator. Isso é evidência parcial de T16.
- Janela Railway de 5 min, `2026-11-22T00:11:22Z` a `00:16:24Z`: PostgreSQL
  158,67 MB / 0,01360 vCPU; hydrator 45,11 MB / 0,01107 vCPU. Backend ainda
  apresentou 112,69 MB / 0,00180 vCPU na telemetria embora o serviço constasse
  como `SLEEPING`; não interpretar essa amostra como RAM ativa durante sono.
- `/live` e `/health` responderam 200 após o cutover. Escrita, leitura e remoção de
  Workspace sintético passaram pelo endpoint E2E; o Workspace
  `518aca6a-2763-4364-a46a-5d2bda5b9444` foi removido com sucesso.
  O arquivo de resposta original do probe de Initial Discovery registra `pending`,
  mas a leitura posterior do banco confirmou o recibo do Workspace
  `2e4c0d2f-472f-41c3-8d54-1c7da2f7ed1a` como `complete`, sem lease ativa, Workspace
  em `ready` e zero candidatos. O cursor terminou na fonte `atas`, termo 1, página 1.
  A descoberta foi concluída sem duplicação observável; o Workspace sintético ainda
  deve ser removido depois do drain.
- A gravação de candidato sintético foi localizada: candidato `5669`, chave
  `E2E-PGSLEEP-20261121-0001`, no Workspace sintético
  `bdcbd325-3dc1-4264-9fd1-bb94eb8854ed`, nome
  `[PGSLEEP-E2E-20261121] postgres sleep transition`. A exclusão deve ocorrer pelo
  endpoint E2E depois do drain, removendo apenas esse Workspace de teste.
- Snapshot SQL único durante o drain: quatro sinais pendentes (gerações 1, 3, 4 e 6),
  lease do executor ativa, zero claims de recurso e zero presenças foreground. O
  contador registrou 29 Workspaces e 5.020 candidatos; não inferir conclusão a partir
  desses totais.
- Detalhe dos sinais persistidos: geração 3 (`candidate_committed`) e geração 4
  (`wake`) apontam para o Workspace sintético `bdcbd325-3dc1-4264-9fd1-bb94eb8854ed`;
  isso confirma que a intenção de hidratação do candidato 5669 ficou durável. A geração
  6 aponta para o Workspace sintético `518aca6a-2763-4364-a46a-5d2bda5b9444`, já
  removido pelo teste E2E; o sinal deve ser consumido pelo drain global antes do sono.
- Amostra Railway posterior de 10 min (`00:12:34Z`–`00:22:36Z`): PostgreSQL
  159,76 MB / 0,01312 vCPU; hydrator 47,00 MB / 0,00973 vCPU. Backend e frontend
  não tiveram métricas de processo na janela e constavam `SLEEPING`.
- O serviço de probe e seu cliente foram removidos. O volume isolado está destacado,
  `Ready` e com exclusão automática agendada para 2026-11-23 21:15 BRT; ainda não foi
  excluído. O volume real `postgres-volume` permanece intacto.

## Consumo faturado — projeto supportive-delight

Consulta `railway usage projects --project 7c3d5110-4b24-46f5-b80f-dcefd175b915`:

| Período | Uso acumulado | Backend | PostgreSQL | Frontend | Hydrator/probes |
| --- | ---: | ---: | ---: | ---: | ---: |
| 08/10–08/11/2026 (ciclo completo anterior) | US$ 3,4208 | US$ 1,9929 | US$ 1,4184 | US$ 0,0095 | — |
| 08/11–08/12/2026 (ciclo atual, consultado em 21/11) | US$ 4,3893 | US$ 2,9850 | US$ 1,3632 | US$ 0,0307 | US$ 0,0103 |

O ciclo atual tem apenas 13 dias transcorridos e mistura consumo anterior ao cutover,
hidratação extraordinária e os serviços de probe já removidos (aprox. US$ 0,0092).
Não é uma medição do novo regime nem uma projeção mensal. O projeto, sozinho, já
acumulou US$ 4,3893 neste ciclo; portanto, ainda não há evidência para afirmar que
o gasto agregado dos dois apps ficará abaixo dos US$ 5 incluídos no Hobby. O outro
projeto Railway não foi consultado, conforme o limite de escopo desta execução.

Tarifas oficiais consultadas: RAM US$ 10/GB-mês, CPU US$ 20/vCPU-mês, volume
US$ 0,15/GB-mês e egress US$ 0,05/GB. O Hobby custa US$ 5/mês e inclui US$ 5 de
uso de recursos. Referências: [planos e tarifas](https://docs.railway.com/pricing/plans)
e [composição da fatura](https://docs.railway.com/pricing/understanding-your-bill).
O custo final pós-cutover depende da janela de 24 h e dos ciclos naturais de sono;
não extrapolar o snapshot de 10 min como previsão de mês.

Como referência provisória, manter DB e hydrator continuamente nos níveis desse
snapshot de 10 min corresponderia a aproximadamente US$ 2,60–2,66/mês somando RAM,
CPU, egress observado e os volumes atuais. Se os quatro serviços realmente dormirem,
o custo de compute deverá zerar durante o sono; os volumes persistentes atuais
representam cerca de US$ 0,13/mês. São cenários calculados pelas tarifas publicadas,
não valores medidos em uma janela de 24 h.

## Correções consolidadas — 2026-11-22

Os pacotes temporários de revisão e a proposta inicial foram removidos após a
consolidação dos contratos e evidências. O histórico Git preserva seu conteúdo.
A revisão Astra e a revisão Standards/Spec/riscos de Gauss foram concluídas.
A re-revisão até `ce5ddc2` confirmou as quatro correções abaixo, sem novo defeito
Standards, e identificou um P2 adicional no classificador.

| Correção | Comportamento e evidência local |
| --- | --- |
| Fencing de recuperação (`ee7fd99`) | Protege turnos sem streaming e configuração/rate limits; falha do DB não autoriza bypass. |
| Wake transacional (`d67a973`) | Um aviso por lote que introduz candidato canônico, com ou sem resultado. Rollback atômico e replay sem aviso duplicado cobertos em SQLite com recorder de teste. |
| Órfãos após restart (`ce5ddc2`) | Lease substituta comprovada permite reconciliar somente a própria conversa; dono vivo e conversas alheias permanecem protegidos. |
| Filhos vivos no startup (`ce5ddc2`) | `parent_turn_id` vincula o filho à posse viva da raiz; posse expirada encerra ambos. |
| Projeção após cache (`ce5ddc2`) | Unidade/resultados retidos até aplicar projeção; retry de persistência não repete PNCP já executado, inclusive fonte falha. |
| Prazo por incidente (`ce5ddc2`) | Tempo saudável não consome recovery; reset exige unidade/cursor commitado, não simples renovação de lease. |
| Erro encapsulado (incluído no commit desta consolidação) | `transient_database_error` examina `orig` e `__cause__`, com conjunto de visitados, sem contexto implícito. Queda SQL envolvida em `CoordinationUnavailable` segue recuperação limitada; credencial inválida não vira retry. |

O último defeito ocorre no registro transacional do wake; o notifier posterior
ao commit captura suas próprias falhas e não é a origem desse cenário.
O rollback preserva candidato/cursor; o dano corrigido é marcar indevidamente a
descoberta como falha PNCP definitiva. A revisão classificou a probabilidade como
baixa, sem frequência medida. A correção não acrescenta SQL, conexões, polling ou
replay universal. Não foi ensaiada com falha injetada no recorder PostgreSQL real,
nem re-revisada por Gauss após o patch nesta evidência.

Validação reportada de `ce5ddc2`: **161 passed, 5 skipped, 0 failed**, com as
quatro falhas reproduzidas antes das correções. A suíte usa SQLite, adaptadores
em memória e injeção de falhas/relógio. Isso não certifica concorrência PostgreSQL.

Validação do patch de classificação: **45 passed, 0 failed**, na raiz:

```text
python -m pytest backend/tests/test_minimal_hydrator.py backend/tests/test_router_database_availability.py backend/tests/test_database_connectivity.py backend/tests/test_entry_discovery_174.py -q
```

Os testes novos verificam transporte encapsulado e rejeição de credencial inválida.
A consolidação documental não adiciona medição de custo ou evidência de deployment.
O último commit implantado registrado continua sendo `1b174d3`; as correções
posteriores são locais. O split e as correções não mudam propriedade de dados
ou ADRs e não introduzem tabela/serviço/polling de manutenção.

## Cobertura operacional não certificada

A tabela preserva as lacunas do pacote encerrado; não representa aprovação de
um cenário inteiro por um teste parcial. As correções locais acima complementam
essa evidência, sem substituir os gates de plataforma.

| Gate | Evidência disponível / lacuna a fechar |
| --- | --- |
| T01 | Três arquivos de probe isolado; sono anterior a cada conexão não comprovado. Três ciclos naturais completos pendentes. |
| T02 | Conexões/retries testados; frio simultâneo API+hidratador+DB com concorrência e UX não comprovado. |
| T03 | Teste PostgreSQL de conexão antiga, falha de consulta e recuperação; verificar encerramento de sessões/transações. |
| T04 | Autenticação, tabela inexistente e rede indisponível testadas; permissões e todos os budgets não demonstrados. |
| T05 | Migração/startup normais; banco naturalmente frio e sobreposição de deployments não demonstrados. |
| T06 | Candidato+sinal/ACK/dispatch cobertos parcialmente; consumo efetivo após queda sem wake externo não demonstrado. |
| T07 | Falha ao persistir resultado PNCP e claim expirado testadas; drain completo com lease vencendo/worker antigo retornando não demonstrado. |
| T08 | Testes do seletor/runtime existentes; finitude com vazios expirando, duplicatas e reconexões exige auditoria específica. |
| T09 | Retomada de cursor real e descoberta sintética em DEV; falhas em todas as fronteiras da confirmação/fontes não demonstradas. |
| T10 | Lease perdida testada e regressões de turno; SSE desconectado+DB indisponível+mensagem final única não demonstrado integralmente. |
| T11 | Steering idempotente; HITL/checkpoint/commit incerto e ausência de efeitos repetidos não demonstrados integralmente. |
| T12 | Regressões gerais existentes; reconciliação de evidências/decisões/referenciais/relatórios/arquivos sob falha não demonstrada integralmente. |
| T13 | Configuração e falha de log parcialmente cobertas com provider fake; revisar limites do teste e demais caminhos. |
| T14 | Regressão frontend registrada; aceitação integrada de abas esquecidas e retries de comandos não registrada. |
| T15 | Liveness e health testados, proxy removido; inventário de monitores/conexões de manutenção precisa ser fechado. |
| T16 | API/frontend dormindo durante drain comprovados; término do drain e sono natural conjunto pendentes. |
| T17 | Esperas naturais longas PNCP/HITL, posse/checkpoint e reconexão ainda sem prova completa. |
| T18 | Procedimento descrito; ensaio de rollback operacional com reconexão dos dois runtimes não registrado como concluído. |

Os três ciclos naturais de sono/despertar, frio simultâneo, término/sono conjunto,
rollback ensaiado e custo integrado em janela representativa de 24 horas continuam
sem comprovação integral. Não há heartbeat nem monitor configurado por esta tarefa.
A implantação foi encerrada; não retomar automaticamente esperas ou novos probes.

## Limpeza operacional ainda não confirmada

Remover documentos temporários não remove recursos Railway. O último registro
identifica apenas os seguintes recursos sintéticos pendentes; confirmar identidade
e estado antes de qualquer ação sobre eles:

- Workspace Initial Discovery `2e4c0d2f-472f-41c3-8d54-1c7da2f7ed1a`, recibo completo.
- Workspace `bdcbd325-3dc1-4264-9fd1-bb94eb8854ed`, candidato `5669`, chave
  `E2E-PGSLEEP-20261121-0001`.
- Volume de probe destacado `eff488ee-5b09-46ad-8c7f-701b7921a567`, exclusão
  automática prevista para 2026-11-23 21:15 BRT; exclusão final não confirmada.

Comandos locais do experimento estavam em `scratch/pg-sleep-probe/`, ignorado
pelo Git. Não são interface do app ou fonte canônica de estado.
O worker de ZIP das conversas paralelas não foi integrado nesta branch e deve
entrar no inventário de consumidores do DB quando for integrado.
