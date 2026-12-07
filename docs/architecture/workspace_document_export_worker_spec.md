# Workspace — exportação assíncrona de documentos

`status`: IMPLEMENTED LOCALLY — implementação concluída na branch `codex/workspace-tools-consolidated`; serviço Railway ainda não configurado/deployado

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

### Huey

Usar **Huey** como fila de jobs com armazenamento PostgreSQL. Não adicionar Redis apenas para esta funcionalidade.

Huey coordena execução, retry do job e recuperação de trabalho. O estado visível do produto deve continuar em uma pequena projeção própria (`WorkspaceDocumentExport` ou equivalente), para que o backend consiga responder de forma estável mesmo após reload da página.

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
- Huey pode repetir o job em falha transitória de execução, mas não deve criar uma tempestade de retries além da política do transporte.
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
- `DOWNLOAD_EXPORT_WORKERS`: quantidade de consumers Huey;
- `DOWNLOAD_EXPORT_MAX_DOCUMENT_BYTES` e `DOWNLOAD_EXPORT_MAX_PACKAGE_BYTES`: limites de bytes efetivos do processamento;
- `DOWNLOAD_EXPORT_ARTIFACT_TTL_SECONDS`: TTL aplicado quando o job é marcado como pronto;
- `DOWNLOAD_EXPORT_LEASE_SECONDS`: duração da lease por tentativa, usada pelo fencing e pela recuperação de jobs interrompidos;
- `DOWNLOAD_EXPORT_CLEANUP_INTERVAL_SECONDS`: intervalo da manutenção periódica que reconcilia jobs e remove artefatos expirados.

O scheduler do Huey deve permanecer habilitado para executar a manutenção periódica; a inicialização do consumer não deve usar `-n`.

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

## Organização do histórico

A implementação deve ser reconciliada na branch `codex/workspace-tools-consolidated` antes da integração:

- `b60937a`/`aadfe88` devem terminar representando naturalmente o download coletivo selecionado, sem uma sequência de commits de correção;
- a ação global existente deve ser ressignificada para analisados no commit de Workspace/download mais adequado da série em preparação;
- a infraestrutura compartilhada do worker pode ficar em um único commit coeso se não houver um commit anterior que a comporte naturalmente;
- não reescrever `main` nem force-push de `main` para obter estética de histórico.

Nenhuma implementação é autorizada por esta spec além da própria documentação.
