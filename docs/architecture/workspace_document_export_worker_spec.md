# Workspace — exportação assíncrona de documentos

`status`: IMPLEMENTED LOCALLY — o runtime mínimo wake → drain → idle está implementado na branch `codex/workspace-tools-consolidated`; validação/cutover no Railway DEV permanece pendente

`data`: 2026-11-22

`base`: branch `codex/workspace-tools-consolidated`; trabalho existente em `b60937a` e `aadfe88`, com o download global originado na linha de `855c3b2`

## Objetivo

Transformar os dois downloads coletivos do Workspace em exportações duráveis executadas por um serviço Railway próprio, sem manter a requisição HTTP aberta enquanto o PNCP é consultado e sem montar o ZIP inteiro em memória.

Os dois fluxos são:

1. **Baixar analisados**: a ação global do Workspace deixa de significar “todos os candidatos encontrados” e passa a exportar somente as contratações cuja análise LLM foi concluída.
2. **Baixar documentos selecionados**: a multisseleção visual existente passa a acionar o mesmo motor de exportação para os `candidate_id` escolhidos pelo usuário.

O botão de ZIP de uma única contratação continua fora deste escopo e pode conservar o fluxo atual.

## Decisões de produto

### 1. “Baixar tudo” passa a significar “Baixar analisados”

A ação global não deve mais iterar cegamente os primeiros candidatos do Workspace nem conservar o limite implícito de `get_candidates(..., limit=50)` como definição funcional.

Um candidato é elegível quando:

- pertence ao Workspace;
- é o candidato canônico (`merged_into_candidate_id IS NULL`);
- possui `CandidateDecisionState.analysis_lifecycle == "completed"`.

Estados `not_started`, `running`, `awaiting_input`, `failed`, `cancelled` e `stale` não entram no pacote. O código não deve inferir elegibilidade pelo conteúdo textual da análise nem pela posição do card.

Se a quantidade elegível exceder um limite operacional configurado, a exportação deve falhar de forma explícita com uma mensagem de limite; nunca truncar silenciosamente a população.

### 2. A multisseleção já tem a UX necessária

`CandidateSelectionPanel` já exibe “Baixar documentos selecionados”. Na base `main` ele está desabilitado; `aadfe88` já contém o trabalho que o liga ao download.

O fluxo final deve:

- usar exatamente os IDs presentes na seleção da sessão;
- remover duplicados preservando a ordem visual;
- validar no servidor que todos pertencem ao Workspace e são canônicos;
- não transformar a seleção em coorte e não enviá-la ao Maestro como efeito colateral.

A seleção não exige `analysis_lifecycle == completed`: o usuário escolheu explicitamente quais contratações deseja exportar.

### 3. Um único formato para os dois downloads coletivos

Os dois fluxos produzem **um único ZIP**, com uma pasta por contratação:

```text
workspace_<id>_arquivos.zip
├── cand_1_<numero_controle_pncp>/
│   ├── <id_documento>_<nome_arquivo>
│   └── ...
├── cand_2_<numero_controle_pncp>/
│   └── ...
└── omitted_files.json        # somente quando houver omissões
```

Não iniciar centenas de downloads no navegador e não criar ZIP dentro de ZIP como contrato final. A identidade PNCP permanece visível na estrutura do pacote.

## Arquitetura

### Serviço Railway `download-worker`

Adicionar um quinto serviço Railway, `download-worker`, executado a partir do mesmo repositório/backend e compartilhando o PostgreSQL do projeto.

Responsabilidades do backend web:

- autenticar e autorizar a solicitação;
- resolver o escopo (`analyzed` ou `selected`);
- criar o registro da exportação;
- enfileirar o trabalho;
- consultar status/progresso;
- entregar o arquivo pronto ao navegador sem reconstruí-lo.

Responsabilidades do `download-worker`:

- consumir a fila;
- consultar metadados/listas de arquivos por meio das interfaces de Procurement;
- baixar os documentos necessários;
- aplicar retries e limites;
- montar o ZIP incrementalmente;
- persistir o artefato temporário;
- atualizar progresso e estado final;
- servir o artefato ao backend pela rede privada do Railway.

Inicialmente usar uma réplica do worker. Escalar só se a carga real justificar.

### Wake → drain → idle

`WorkspaceDocumentExport` é a fonte durável de verdade e também a fila lógica das exportações. Não usar Huey, Redis nem qualquer consumer que faça polling contínuo do PostgreSQL.

O backend cria ou reutiliza o registro durável, confirma a transação e somente depois envia um `POST /wake` privado ao `download-worker`. O sinal de wake é descartável: perder esse HTTP não perde o trabalho, porque o job `queued` já está persistido.

Ao iniciar ou receber `/wake`, o worker reconcilia tentativas `running` com lease vencido e drena os jobs `queued` elegíveis até não restar trabalho. Quando o drain termina, o processo não consulta mais o banco e pode entrar em sleep pelo Railway.

O servidor HTTP deve ficar apto a responder antes de iniciar trabalho potencialmente longo. Startup reconciliation e `/wake` disparam o drain em uma thread de trabalho idempotente; eles não executam uma exportação longa na thread que atende HTTP. Assim, uma requisição de artefato que acorda o serviço consegue receber um ZIP já pronto sem esperar o término de outra exportação.

O drain processa **uma exportação por vez**. Jobs adicionais permanecem duravelmente em `queued` e são consumidos em sequência no mesmo ciclo. Essa política prioriza o menor consumo de RAM/CPU e reduz pressão concorrente sobre PostgreSQL e PNCP. Paralelismo futuro só deve ser introduzido com evidência de fila real e medição de custo.

O runtime deve ser um único processo Python mínimo, seguindo o padrão já comprovado pelo minimal hydrator: servidor HTTP leve, acesso PostgreSQL direto por `psycopg` e dependências específicas do worker. O desenho não deve importar FastAPI, Uvicorn, SQLAlchemy, Huey nem o conjunto completo de `backend/requirements.txt` apenas para manter o serviço residente.

Estados mínimos:

- `queued`
- `running`
- `completed`
- `completed_partial`
- `failed`
- `expired`

Campos úteis: `workspace_id`, `scope`, conjunto/assinatura dos candidatos, contadores de candidatos e arquivos, bytes processados, erro sanitizado, caminho/chave do artefato no worker, timestamps e expiração.

Clicks repetidos para o mesmo Workspace/mesmo conjunto enquanto houver job `queued` ou `running` devem reutilizar o job existente em vez de duplicar downloads.

### zipstream-ng

Usar **zipstream-ng** para gerar o pacote incrementalmente, removendo os `BytesIO` de ZIP coletivo e evitando manter o arquivo final inteiro em RAM.

O ZIP final deve ser gravado no staging/volume do `download-worker`. O navegador só inicia o download quando o job estiver pronto; portanto a latência do PNCP não mantém uma conexão HTTP do usuário aberta durante horas.

## Filesystem e cache

Backend e `download-worker` são serviços Railway distintos e **não compartilham filesystem**. O cache atual de `ProcurementDocumentStore` registra `CacheArquivo.caminho_disco`, que é um caminho local do processo que materializou o arquivo. O worker não deve publicar caminhos do seu volume nesse cache compartilhado nem assumir que caminhos gravados pelo backend são acessíveis nele.

Para a exportação coletiva:

- reutilizar identidade, descoberta de arquivos e transporte PNCP de Procurement;
- usar staging próprio do worker para os bytes necessários ao job;
- não sobrescrever `CacheArquivo.caminho_disco` com caminhos locais do worker;
- um adapter pequeno de staging de exportação pode materializar cada documento de forma bounded no volume do worker e depois entregá-lo ao `zipstream-ng`.

Uma evolução futura pode unificar cache de bytes em object storage compartilhado, mas isso não é requisito desta entrega.

O `download-worker` deve ter volume próprio para staging/artefatos. O backend acessa o artefato pronto por endpoint privado do worker e o repassa ao cliente como stream, sem carregar o ZIP inteiro em memória. O longo trabalho PNCP acontece antes dessa etapa.

## Falhas e retries

A indisponibilidade do PNCP é um estado operacional esperado.

- Cada aquisição usa a política bounded de retry/timeout do transporte PNCP.
- A recuperação de interrupção acontece pela linha durável `WorkspaceDocumentExport`: lease, `run_token`, fencing e `recovery_count` continuam protegendo contra publicação por tentativa obsoleta e contra recuperação infinita.
- Se o PNCP permanecer indisponível e o job não conseguir obter material suficiente para produzir um pacote válido, o job termina `failed`; não fabricar ZIP “vazio” como sucesso.
- Uma falha isolada de documento não precisa invalidar todo o pacote quando outros documentos foram obtidos. Nesse caso o job pode terminar `completed_partial` e incluir `omitted_files.json` com identidade do documento e motivo sanitizado.
- Ausência confirmada (404/204) continua diferente de falha de transporte.

O usuário pode iniciar uma nova tentativa após `failed`; o job anterior permanece auditável até expirar/ser limpo.

## Limites

Preservar como ponto de partida os limites já introduzidos por `aadfe88` para exportações coletivas:

- máximo de 50 candidatos por pacote;
- máximo de 25 MiB por documento;
- máximo de 250 MiB de fonte/pacote preparado;
- TTL configurável para o artefato preparado.

Esses valores são política operacional configurável, não definição semântica do botão. Se “Baixar analisados” encontrar mais candidatos do que o limite, informar isso explicitamente; não selecionar apenas os primeiros 50.

O TTL padrão é de sete dias (604800 segundos), contados a partir da conclusão do pacote. A UI deve mostrar claramente quando o pacote expirou e permitir gerar outro. A manutenção periódica também remove, após o mesmo prazo de carência, resíduos de staging e arquivos ZIP não publicados, preservando a tentativa em execução e os artefatos referenciados pelo job.

## Configuração operacional

Backend web e `download-worker` são processos separados; portanto, os overrides abaixo devem ser configurados no serviço que efetivamente os consome.

No backend web:

- `DOWNLOAD_WORKER_URL`: URL privada do `download-worker` usada para servir o artefato pronto;
- `DOWNLOAD_WORKER_TOKEN`: token compartilhado para autenticar essa chamada privada;
- `DOWNLOAD_EXPORT_MAX_CANDIDATES`: limite explícito de candidatos aceitos por exportação.

No `download-worker`:

- `DOWNLOAD_WORKER_TOKEN`: mesmo token esperado pelo endpoint privado de artefatos;
- `DOWNLOAD_EXPORT_STORAGE_DIR`: diretório/volume próprio para staging e artefatos;
- `DOWNLOAD_EXPORT_MAX_DOCUMENT_BYTES` e `DOWNLOAD_EXPORT_MAX_PACKAGE_BYTES`: limites de bytes efetivos do processamento;
- `DOWNLOAD_EXPORT_ARTIFACT_TTL_SECONDS`: TTL aplicado quando o job é marcado como pronto;
- `DOWNLOAD_EXPORT_LEASE_SECONDS`: duração da lease por tentativa, usada pelo fencing e pela recuperação de jobs interrompidos;

Não existe timer de manutenção residente. Reconciliação e limpeza rodam no startup, em `/wake` e ao final de um drain. Acesso a artefato expirado também pode disparar sua remoção. Um arquivo vencido pode permanecer no volume até o próximo desses eventos, sem manter worker ou PostgreSQL acordados apenas para limpeza.

O backend deve tentar o wake por uma janela curta compatível com cold start, usando três tentativas com backoff pequeno como ponto de partida. Uma consulta real de status de um job ainda `queued`, ou de um job `running` cujo lease já venceu, pode realizar novo wake best-effort e limitado. Não existe loop de retry em background.

## Contrato HTTP

Preferir um contrato único para os dois fluxos:

### Criar exportação

`POST /api/workspace/{workspace_id}/document-exports`

```json
{
  "scope": "analyzed"
}
```

ou

```json
{
  "scope": "selected",
  "candidate_ids": [12, 41, 57]
}
```

Retorno `202`:

```json
{
  "job_id": "...",
  "status": "queued"
}
```

### Consultar

`GET /api/workspace/{workspace_id}/document-exports/{job_id}`

Retorna status, progresso, contagens, erro quando houver e `download_ready`.

### Baixar

`GET /api/workspace/{workspace_id}/document-exports/{job_id}/download`

Só responde quando o job estiver pronto. O backend revalida escopo/autorização e faz streaming do artefato do worker pela rede privada; não usa `response.blob()` no frontend.

### Wake privado do worker

`POST /wake`

Autenticado pelo token privado já compartilhado entre backend e worker. O endpoint apenas aceita o sinal e garante que exista um drain em execução; chamadas repetidas são idempotentes. O trabalho real é descoberto no PostgreSQL após o wake, portanto o corpo não precisa transportar o job como fonte de verdade.

O endpoint síncrono `download-selected-files/prepare` de `aadfe88` pode desaparecer na história final da branch, já que é first-party e ainda não foi integrado à `main`. Evitar manter dois contratos equivalentes sem necessidade.

## UX

### Baixar analisados

A ação coletiva global passa a exibir texto inequívoco, por exemplo **“Baixar analisados”** ou **“Baixar ZIP dos analisados”**. Se não houver candidato concluído, fica desabilitada e explica o motivo.

Ao iniciar:

- o botão muda para estado de preparação;
- a página continua utilizável;
- progresso pode ser mostrado como `candidatos concluídos / total` e, quando conhecido, `arquivos concluídos / total`;
- reload do Workspace deve recuperar jobs ativos/prontos;
- ao concluir com a página aberta, iniciar o download nativo automaticamente ou apresentar ação “Baixar ZIP” pronta;
- após expiração, oferecer “Gerar novamente”.

### Selecionados

O botão existente no painel de multisseleção usa o mesmo estado/job. A seleção visual não precisa ficar bloqueada enquanto o job roda; o job guarda o conjunto exato solicitado no momento do clique.

## Critérios de aceite

1. “Baixar analisados” inclui todos e somente os candidatos canônicos com `analysis_lifecycle=completed`, sujeito a limite explícito e sem truncamento silencioso.
2. “Baixar documentos selecionados” usa exatamente a seleção enviada pelo usuário e não cria coorte.
3. Os dois botões criam o mesmo tipo de job e são processados pelo `download-worker`.
4. O backend web não baixa documentos PNCP nem monta ZIP coletivo durante a requisição de criação do job.
5. Um PNCP fora do ar esgota retries e termina o job como falha compreensível; não deixa a UI pendurada indefinidamente.
6. Falhas isoladas podem produzir pacote parcial com `omitted_files.json`.
7. O ZIP coletivo é um arquivo único com pastas por contratação e ID PNCP reconhecível.
8. O pacote não é mantido integralmente em RAM no backend, no worker ou no frontend.
9. O worker não grava caminhos locais do seu filesystem em `CacheArquivo` compartilhado.
10. Recarregar a página não cancela o job nem perde seu status.
11. Repetir clique enquanto o mesmo job está ativo não duplica a exportação.
12. O arquivo final expira e é removido conforme TTL.
13. O botão individual de uma contratação continua funcionando sem depender desta migração.
14. Com zero exportações pendentes, o worker não faz polling do PostgreSQL e pode dormir naturalmente no Railway.
15. Um wake perdido não perde uma exportação já confirmada no banco; uma chamada posterior limitada pode reativar o drain.
16. O runtime residente do worker usa um único processo e um conjunto mínimo de dependências.

## Validação mínima

- testes unitários do resolvedor `analyzed` e da validação de `selected`;
- teste de job queued → running → completed e queued → running → failed;
- PNCP totalmente indisponível com retries esgotados;
- falha de um arquivo com conclusão `completed_partial` e manifesto;
- limites por documento, pacote e candidatos;
- worker separado sem acesso ao caminho local do cache do backend;
- ZIP grande com memória bounded;
- autorização de status/download por Workspace;
- reload do frontend recuperando job em andamento/pronto;
- clique duplicado não criando segundo job.
- wake duplicado mantendo um único processamento efetivo;
- wake recebido exatamente na saída de um drain vazio não sendo perdido;
- interrupção/restart com recuperação de `running` stale sem publicação pela tentativa antiga;
- leitura de status de `running` com lease vencido reativando a recuperação sem polling residente;
- limpeza de ZIP final órfão e remoção de `artifact_key` expirado após exclusão/ausência confirmada;
- worker ficando DB-silent após drain vazio e entrando em sleep no Railway;
- PostgreSQL podendo entrar em sleep quando os demais serviços também estiverem ociosos;
- medição de RAM/CPU ativa do worker após a redução de dependências.

## Organização do histórico

A implementação deve ser reconciliada na branch `codex/workspace-tools-consolidated` antes da integração:

- `b60937a`/`aadfe88` devem terminar representando naturalmente o download coletivo selecionado, sem uma sequência de commits de correção;
- a ação global existente deve ser ressignificada para analisados no commit de Workspace/download mais adequado da série em preparação;
- a infraestrutura compartilhada do worker pode ficar em um único commit coeso se não houver um commit anterior que a comporte naturalmente;
- não reescrever `main` nem force-push de `main` para obter estética de histórico.

## Estado da implementação e validação local

Implementado em 2026-12-12:

- runtime HTTP mínimo em Python 3.12 com `psycopg` direto e `zipstream-ng`;
- `POST /wake`, `GET /health` DB-silent e streaming privado de `GET /artifacts/{job_id}`;
- drain sequencial sem polling de banco após a fila esvaziar;
- recuperação durável por lease, `run_token`, fencing e `recovery_count`;
- handoff de wake protegido contra a corrida entre a última leitura de fila vazia e a saída da thread de drain;
- descoberta PNCP equivalente ao escopo de Procurement para contratação, atas, contratos diretos e contratos vinculados por atas;
- wake best-effort com retry curto no backend e re-wake limitado para jobs `queued` ou `running` com lease vencido;
- limpeza de artefatos expirados e ZIPs finais órfãos com proteção da tentativa ativa, limpando também `artifact_key` expirado após remoção/ausência confirmada;
- imagem do worker configurada para instalar somente as dependências mínimas do runtime.

Validação local concluída:

- testes focados do worker/orquestração: 47 aprovados;
- suíte completa do backend: 1.759 aprovados e 17 pulados;
- testes focados do frontend de exportação/reload/seleção: 52 aprovados;
- importação do runtime não carrega SQLAlchemy, Pydantic, FastAPI, Uvicorn ou Huey;
- Linux/WSL, Python 3.12: cerca de 36,4 MiB RSS em idle e 36,6 MiB de pico em simulação com 20 MiB de fonte, com memória praticamente constante; CPU em idle ficou em 0,000% de um core na janela observada.

Os números acima são medições locais e não substituem a medição de billing/recursos no Railway DEV. O build Docker local permanece pendente porque o daemon Docker Linux não estava disponível nesta máquina durante a validação final.
