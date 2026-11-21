# PostgreSQL sleep — evidências de execução

`status`: EM EXECUÇÃO — gate de plataforma pendente

`data`: 2026-11-21

`plano`: [transição segura](../architecture/postgres_sleep_transition_plan.md)

`branch`: `codex/postgres-sleep-transition-20261121`

`base`: `e1e47c1347a4cfdbe52484d158cd5364de20a811`

## Autorização e isolamento

O usuário autorizou executar o plano completo em 2026-11-21. A implementação só
será declarada concluída depois de todos os gates obrigatórios. Produção permanece
imutável. O PostgreSQL existente do DEV continua com `sleepApplication=false`.

Foram criados exclusivamente no ambiente DEV dois recursos temporários, sem dados
do usuário, para verificar a plataforma antes de alterar o app:

| Recurso | Identidade |
| --- | --- |
| Banco `pg-sleep-probe-20261121` | `eface84e-a159-4e6a-a908-551641afee6d` |
| Volume próprio `/var/lib/postgresql/data` | `eff488ee-5b09-46ad-8c7f-701b7921a567` |
| Cliente privado `pg-sleep-client-20261121` | `cbf59cab-787e-4102-83a3-789ca8f5c9a5` |

A consulta à lista de serviços de produção confirmou apenas seus três serviços
anteriores: Postgres, frontend e backend. Nenhum recurso de teste foi criado lá.
O cliente usa Psycopg 3.3.4, SQLAlchemy 2.0.52 e Python 3.12, sem agentes/LLMs.
Credenciais geradas não foram registradas em saída de comandos nem neste relatório.

O banco usa `ghcr.io/railwayapp-templates/postgres-ssl:18`, a mesma referência de
imagem do DEV, região `us-west2` e volume persistente próprio. O deployment
`f1239ba2-d9ca-4acd-87a6-ae5a0dcaab55` confirmou `sleepApplication=true` no manifest
efetivo. O cliente não faz SQL em `/health` nem possui consulta periódica ao banco.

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

## Publicação e produção

A auditoria de gatilhos encontrou backend e frontend de produção associados à
branch antiga `codex/fix-idle-resources-20261118`, assim como o DEV. Nenhuma
configuração desses gatilhos foi alterada. Uma branch local nova foi criada para
esta execução. Antes de publicar, revalidar todos os gatilhos e associar somente
os deployments DEV ao destino autorizado. Os workflows locais de deploy estão
restritos a `main` e `codex/railway-wave2-e2e`; não usar essas branches nesta tarefa.

## Gates pendentes

- [ ] T01: três ciclos naturais de sono/despertar por TCP privado, com sentinela.
- [ ] Etapa 1: inventário final/budgets e prova de plataforma aprovados.
- [ ] Etapa 2: conexão/startup/saúde preparados e testados.
- [ ] Etapa 3: reconciliação e continuidade aprovadas em PostgreSQL real.
- [ ] Etapa 4: backup/rollback, cutover DEV e ciclos completos do app.
- [ ] Janela representativa de 24 h e custo integrado.
- [ ] Remoção dos dois serviços de teste e de seu volume próprio.

Comandos do experimento estão em `scratch/pg-sleep-probe/` no worktree desta tarefa.
Não contêm credenciais persistidas; `state.json` contém somente IDs e domínio de
teste. Esses arquivos locais estão ignorados pelo Git. Registrar abaixo os
resultados finais e comandos necessários à reprodução antes de encerrar.
