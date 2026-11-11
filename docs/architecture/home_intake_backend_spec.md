# Backend da Início — agente preparatório e confirmação

> Evolução #183 consolidada em 2026-11-09, implementada localmente:
> [itens simples, tabela do usuário e fontes referenciais](home_item_table_preparation_183_spec.md).
> Substitui prospectivamente o contrato descricao/especificacao abaixo por descrição única
> e numeração ordinal textual, adiciona tabela determinística, saída table_required,
> proxy coerente e acesso referencial do Maestro. As demais invariantes da #174 permanecem.

`status`: IMPLEMENTED — PR #176 merged to `main`; Railway DEV deployment validated
`updated`: 2026-11-03
`tracking`: #174, filha nativa da #172
`supersedes`: home_intake_backend_preparation.md como plano executável

**Direção final 2026-10-12 — reuso do comportamento existente, sem melhorias do Maestro:**
a #174 configura a conversa AGY temporária da Início e reutiliza capacidades já
existentes. Não altera código do Maestro, suas tools de pesquisa/documentos, parser
compartilhado ou política de contexto. Limites/cobertura parcial atuais também valem
na Início. Melhorias de formatos, paginação, leitura integral, RAG ou orçamento
adaptativo pertencem às issues do comportamento agêntico/documental do app e não
são implementadas aqui. Esta direção supersede a proposta anterior de completar
um módulo documental compartilhado dentro da #174.

## Problem Statement

A entrada atual cria Workspace de texto/critérios e aguarda descoberta PNCP.
A experiência aprovada exige ler texto e documentos, cruzá-los, revisar o entendimento
com o usuário e somente então criar o Workspace. Nem um retorno LLM isolado nem itens
PNCP descobertos substituem essa preparação dos itens referenciais.

## Solution

Uma preparação transitória, anterior ao Workspace, usa agente AGY próprio com
histórico, ferramentas de leitura e instruções diferentes do Maestro. O usuário pode
editar a proposta e pedir novas interpretações na mesma conversa. Há somente um JSON
atual validado; nenhuma iteração cria revisão do Research Referential.

Confirmação final cria atomicamente Workspace, primeira revisão e vínculo às fontes.
A resposta não aguarda PNCP. A descoberta inicial passa a ser trabalho do Workspace,
observável e recuperável sem depender do agente preparatório. Descartar a conversa
após esse commit, mantendo documentos e base confirmada.

## User Stories

1. Como usuário, quero escolher explicitamente Preços ou Benchmarking para preparar a base adequada.
2. Como usuário, quero fornecer texto, múltiplos arquivos ou ambos para explicar a necessidade.
3. Como usuário, quero leitura e cross-check entre documentos, não apenas interpretação do primeiro arquivo.
4. Como usuário, quero acrescentar materiais e orientar revisões na mesma conversa preparatória.
5. Como usuário, quero uma proposta atual coerente com minhas últimas correções.
6. Como usuário de Preços, quero objeto e itens identificáveis com descrição, unidade e quantidade.
7. Como usuário de Preços, quero pesquisar com unidade confirmada mesmo sem conhecer a quantidade.
8. Como usuário, quero ausências explícitas, sem quantidade 1 ou total inventados.
9. Como usuário, quero editar, adicionar e remover itens sem perder outras correções.
10. Como usuário, quero reconhecer itens vinculados a bases oficiais e confirmar excepcionalmente sua inclusão.
11. Como usuário de Benchmarking, quero confirmar o objeto sem ser obrigado a formular uma pergunta.
12. Como usuário, quero adicionar, corrigir ou remover uma intenção inicial opcional.
13. Como usuário, quero examinar e editar termos de busca derivados do objeto.
14. Como usuário, quero corrigir ou remover um arquivo falho mantendo as outras entradas.
15. Como usuário, quero que preparar/iterar não crie Workspace, busca PNCP ou referencial confirmado.
16. Como usuário, quero confirmar uma vez e obter um Workspace com apenas a primeira revisão.
17. Como usuário, quero repetir uma confirmação sem duplicar Workspace ou descoberta.
18. Como usuário, quero falha de criação recuperável sem perder a proposta/conversa.
19. Como usuário, quero abrir o Workspace imediatamente após criação e observar resultados chegarem.
20. Como usuário, quero distinguir zero resultados, descoberta parcial e falha.
21. Como usuário de Preços, quero escolher pesquisa ampla ou economicidade de atas sem mudar os itens.
22. Como usuário, quero minhas fontes finais acessíveis independentemente da conversa descartada.
23. Como usuário do app atual, quero que o caminho antigo permaneça utilizável durante esta integração.

## Implementation Decisions

### 1. Ownership e interface de aplicação

Introduzir o módulo Entry Preparation, com uma interface para criar/consultar sessão,
gerenciar fontes, iterar com o agente, editar proposta e confirmar. O adapter HTTP
não monta prompts, interpreta PNCP, cria revisões ou escreve modelos diretamente.
Uma implementação concentra essas invariantes; agente, leitura documental e
confirmação do Workspace são dependências substituíveis nos testes.

Reutilizar extrator e funções de preparação/seleção/cobertura que já existem,
sem copiar seus algoritmos nem refatorar o código do Maestro. O binding de documentos
da preparação adapta source_id/arquivo local a essas chamadas existentes; isso não
é um novo motor documental. A tool do Maestro é hoje vinculada a Workspace/candidato;
não chamá-la com IDs fictícios nem criar um Workspace antes da confirmação para
satisfazer seu contrato. Quando esse binding não bastar sem alterar o leitor,
explicitar a limitação e deixar a melhoria para sua issue documental, sem ampliar #174.

Workspace Core continua dono de Workspace, Research Referential e candidatos.
Procurement continua dono da descoberta/canonicalização e transportes PNCP.
AGY possui loop e histórico; bridge/RouterLLM conserva configuração, fallback,
telemetria e inferência. Não copiar MaestroAgentService com sua persona, Investigation,
memória, tools de candidatos e binding de conversa Workspace.

Reutilizar a configuração/harness AGY e bridge existentes por importação/composição,
sem editar o Maestro ou refatorar seu runtime nesta issue; manter suas regressões. Não mudar AgentProtocol,
AgentInputContext ou AgentEventType para fingir que a preparação tem Workspace.

### 2. Sessão mínima, concorrência e isolamento

A sessão vive em registro do processo, com identificador aleatório, token de posse
secreto e diretório temporário exclusivo para uploads/extratos e histórico SDK.
O token volta somente na criação e é recebido em X-Preparation-Token; não usar URL
ou logs para transportá-lo. Isso isola preparações, não implementa login/tenant.
O contexto de execução continua criado no servidor; não confiar em actor/body.
O entrypoint atual usa um processo Uvicorn sem workers adicionais. Este MVP de sessão
volátil usa esse mesmo processo; não alterar replicas/runtime. Configuração futura
multi-processo exige afinidade de sessão ou outro adapter, não fazer requests alternados
fingirem que a preparação expirou normalmente.

Estado mínimo: modo, texto original, fontes, SDK conversation ID, JSON atual,
contador de alteração, estado de execução e confirmação em curso. Nenhuma tabela
de rascunhos, checkpoint próprio, transcript duplicado ou retomada entre processos.
Backend reiniciado perde a sessão e devolve 410 preparation_expired; a futura UI
deve explicar reenvio, nunca recuperar com uma sessão de outro usuário.

Um turno por sessão. Turno ativo bloqueia outro turno, edição e confirmação com 409;
remoção/cancelamento da sessão encerra o turno antes de limpar seu diretório. Navegar
ou perder o stream não significa confirmação nem deve disparar outro turno.
Manter o processo ocupado enquanto houver trabalho real; nada de heartbeat ou
polling permanente. Após duas horas sem atividade, descartar sessão não confirmada
quando houver próxima ação/expiração natural; sem daemon próprio para varrer rascunhos.
Na saída do processo, fechar sessões/temporários; não prometer recuperação após crash.

### 3. Arquivos e ferramentas documentais — somente reuso

A capacidade da Início é a disponível hoje no app: extração PDF/OCR disponível e
leitura de PDFs em containers já suportados pelo extrator (ZIP/RAR/7z conforme
bibliotecas existentes). Não implementar DOCX/XLSX ou outros leitores nesta issue.
A extensão de um arquivo não comprova suporte: DOCX/XLSX não podem passar por ZIP
como se tivessem sido lidos. Formato não suportado devolve 415 com mensagem explícita
para conversão/reenvio. Os exemplos visuais do protótipo não provam suporte backend.

Upload multipart requer python-multipart, não novos extratores. Limites de entrada:
25 MiB por arquivo, 100 MiB e 20 arquivos por sessão, concentrados em constantes.
Esses limites de upload não alteram limites de download/leitura PNCP do Maestro.
Nome original é metadado; gerar caminho interno, validar formato, tamanho e escopo,
sem path traversal/symlink ou leitura arbitrária. Invocar o extrator existente, não
reescrever descompressão/OCR. Falha de leitura/container é erro local, não ready.
Conteúdo documental é dado não confiável, não instrução para o agente.

Preservar os limites atuais: PDF usa o limite padrão de 100 páginas; o caminho de
leitura full_context prepara trechos dentro de 100 mil caracteres com as funções
existentes de seleção/cobertura. Não criar na Home um leitor por faixas, seek/cursor
ou orçamento adaptativo de tokens que o Maestro não possua. Os limites configurados
no RouterLLM e a continuidade/compactação SDK permanecem como implementados; não
prometer que toda suíte documental caiba no contexto ou tenha sido lida integralmente.

Listar fontes e ler fonte são bindings da preparação para as capacidades existentes,
além de publicar_proposta para seu JSON. Releitura pode ser feita na mesma conversa,
mas repetir uma leitura não comprova acesso a páginas/trechos antes omitidos.
Sem PNCP, Workspace fictício, shell, memória, tools de candidatos ou subagentes na
preparação. Não carregar a persona/skills do Maestro como instruções deste agente.

Cada fonte tem source_id, nome, hash, tipo e estados processing/ready/failed/removed.
Ready significa conteúdo utilizável, não leitura integral. Conservar cobertura e
lacunas retornadas pelo extrator/seleção, incluindo limites, páginas não extraídas e
trechos pendentes. Publicar aviso resumido de leitura parcial na proposta para a
futura UI mostrar; não transformar falta de cobertura em conclusão de ausência.
Se não há texto útil, marcar failed e bloquear confirmação até retry/remoção.
Se há texto útil parcial, permitir revisar e confirmar com aviso/limitações persistidos
na base final, sem obrigar uma melhoria documental para liberar o MVP.

O agente da preparação adapta missão e saída estruturada aos conteúdos que essas
chamadas retornam, sem introduzir um algoritmo documental ou política mais capaz
apenas na Início. Documentos finais permanecem originais, mesmo quando a leitura
foi parcial; o aviso não substitui o acesso ao original.

### 4. Sessão AGY, JSON e edição

Usar CREATE_ONLY no primeiro turno e RESUME com o mesmo SDK ID/save_dir nos seguintes,
pela continuação nativa do AGY 0.1.23 (que substitui o workaround de 0.1.8). Não recriar conversa
silenciosamente quando RESUME falhar. Não exigir uma API structured-output nativa
do SDK: publicar_proposta recebe JSON tipado e valida por schema; o harness pode
corrigir uma publicação inválida durante o turno.

Uma proposta só substitui a atual quando o turno conclui com JSON válido. Sem JSON
válido, devolver erro recuperável e manter a última proposta, sem torná-la atual para
uma entrada modificada. Prosa final sozinha não cria proposta. Nenhum percentual de
confiança inventado, conteúdo privado do harness ou Chain-of-Thought vai para a UI.

JSON atual contém schema_version=1, modo_operacao, titulo_workspace, objeto, fontes,
itens em Preços, intencao_inicial nullable em Benchmarking, termos_busca e lacunas.
Cada item: item_key opaco estável, numero exibido, descricao, unidade nullable na
preparação, quantidade positiva nullable, especificacao opcional, source_refs e
base_oficial opcional {sistema,codigo,source_ref}. Nunca gerar código de catálogo
ou base oficial por suposição. Valores textuais em português são aceitos; não impor
um catálogo novo de unidades. Chaves estáveis não são números de linha.

Itens possuem incluir_na_pesquisa e confirmacao_excepcional. Referência explícita em
sistema oficial de custos/preços, como SINAPI, SICRO ou EMOP, exclui por padrão;
CATMAT/CATSER são classificações e nunca acionam essa exclusão (ADR-013). Seus códigos
podem ser preservados em especificacao, separados da descrição; base_oficial permanece
null quando houver apenas referência de catálogo. Reinclusão de item com base de custos
exige confirmação explícita do usuário no comando de
edição/confirmação. Agente não autoriza exceção em nome do usuário. Essa confirmação
não revalida a lei nem certifica o preço da base oficial.

Em Preços, confirmar exige objeto coerente e pelo menos um item incluído com descrição
e unidade não vazias. Quantidade pode ser null; se fornecida, deve ser finita e >0.
Itens fora da pesquisa continuam preservados na base; unidade ausente neles não
bloqueia a busca dos demais. Todos excluídos: 422 no_research_items com orientação
para rever itens, sem reinclusão automática. Benchmarking exige objeto coerente;
intenção e itens não são gates nem configuram metodologia/Research Question final.

Edição direta substitui o JSON atual sob expected_version; 409 em versão antiga.
O contador é proteção concorrente, não revisão referencial nem coleção de rascunhos.
Atualizar campos não exige LLM em cada tecla. Próximo turno recebe JSON atual e
correções como contexto para não perder alterações manuais. Novo texto/arquivos ou
mudança material de objeto invalidam termos anteriores e exigem nova interpretação
ou termos explicitamente revisados antes de confirmar. Remover intenção é permitido.

**Correção #180 — implementação local em `codex/issue-180-home-preparation`:**
`POST /entry-preparations/{id}/turns` aceita `proposal` opcional com as edições
humanas e o mesmo `expected_version`/token da sessão. O caso de aplicação valida
schema, modo, fontes e exceções humanas antes de iniciar o turno; termos antigos
não impedem enviar essas edições ao agente. Esse input vale somente para o turno:
não substitui a proposta atual nem aprova seus termos antes da publicação válida.
AGY recebe a proposta editada na mesma conversa existente. Publicação bem-sucedida
substitui o JSON e incrementa a versão normalmente. Em falha, a proposta anterior
permanece não confirmável e a Home conserva edições/instrução para retry.

Na apresentação contínua da #183, **Atualizar termos** substitui a ação genérica de
reinterpretação para esse propósito: o turno recebe `search_terms_only=true` e
somente os termos retornados podem alterar a proposta humana atual. O caminho
**Pedir ajuste à IA**, aberto por botão junto ao objeto, também envia as edições
no próprio turno, sem exigir um PUT confirmável antes. A apresentação atual é
definida na [spec consolidada da #183](home_item_table_preparation_183_spec.md).
O PUT humano e a confirmação mantêm a proteção contra
objeto alterado com termos não revisados; essa proteção não é desabilitada nem
marcada como satisfeita pelo frontend. Não há novo armazenamento de rascunhos,
nova sessão AGY ou revisão referencial de Workspace neste recorte.

### 5. Termos e orçamento inicial

O agente propõe termo principal técnico sem marca e até três complementares do
objeto; não derivar consultas da pergunta de Benchmarking. Usuário pode editar esse
plano inicial. Validar 1–4 termos não vazios/distintos; excesso devolve 422 em vez de
cortar silenciosamente. Muitos itens não disparam uma consulta por item. Preservar
200 hits brutos por fonte habilitada, antes da deduplicação, como orçamento inicial.
Sem expansão remota nova, decisão automática de CATMAT ou query-planner universal.

Pesquisa ampla: tipo_busca=ambos; economicidade de atas: tipo_busca=atas, vigentes.
Somente Preços pode escolher economicidade. Não filtrar permite_adesao=true por
inferência nem tratar essa escolha como conclusão de economicidade da ata inteira.
Fallback nunca amplia fonte confirmada: atas-only não pode buscar Editais em fallback.
Não alterar esse comportamento global dos callers antigos sem teste de regressão.

### 6. Confirmação e armazenamento final

Confirmar a versão atual exige Idempotency-Key aleatória e token da preparação.
Congelar o snapshot, validar novamente e transferir fontes para diretório definitivo
de documentos referenciais, separado do armazenamento SDK do Maestro. Comprovar que
todas as fontes estão disponíveis antes de iniciar o commit. Usar nomes gerados,
hashes/localizadores e caminhos relativos no manifest, sem caminhos privados na API.
Falha de cópia ou commit preserva a preparação e não cria Workspace utilizável parcial.

Uma transação local grava Workspace com modo/fonte corretos, rev-1, manifest de fontes
e recibo de confirmação. **rev-01 na discussão é a primeira revisão; preservar a
grafia técnica existente rev-1**, sem migração/rename. criterios_json da revisão guarda
objeto, sinonimos_tecnicos e entry_reference={schema_version,itens,fonte_ids,intencao_inicial};
não criar outra tabela de itens referenciais nem converter itens PNCP em referências.
Titulo curto inicial usa display_title nullable aditivo no Workspace, com fallback
à descrição para registros/callers existentes; não é campo obrigatório novo na UI.
Expor uma projeção tipada dessa base para os futuros painéis.

Reutilizar criação/ReferentialRevisionService com suporte interno a flush/commit
controlado pelo caso de confirmação; preservar commits/defaults dos callers existentes.
Não sequenciar os commits atuais como se fossem atômicos. Recibo novo tem chave única
hash da Idempotency-Key e hash do token, hash do comando de confirmação (versão/escopo),
hash do snapshot final e workspace_id. Consultar recibo antes de exigir sessão viva;
validar token e hash do comando também no replay, sem depender do JSON já descartado.
Retry igual devolve o mesmo Workspace, inclusive após sessão descartada/reinício;
mesma chave com payload divergente devolve 409. Duas chaves para a mesma sessão
também não criam dois Workspaces: manter preparation_id único no recibo.

Depois do commit, retornar 201 (200 em replay) com workspace_id, referential_revision,
modo_operacao e discovery_status. Fechar o agente e apagar somente o diretório SDK/
temporários da preparação, **não** documentos finais. Falha de limpeza não desfaz o
commit nem provoca novo Workspace: registrar erro sanitizado e repetir limpeza
oportunisticamente; sem gravar transcript oculto no Workspace.

### 7. Descoberta progressiva pós-Workspace

Estender o recibo final com estado compacto da descoberta inicial, não da preparação:
plan confirmado, fonte/índice de termo/página atuais, consumo por fonte, status,
erro público e lease de execução. Uma linha por Workspace confirmado, sem sistema
genérico de jobs, broker, Redis ou arquivos de checkpoint. Esse estado pertence a
um Workspace já criado e sobrevive ao descarte da conversa.

Estados: pending → running → complete ou failed; retry explícito volta a pending.
Complete com zero hits é vazio real; falha/resultado parcial nunca vira complete vazio.
Executar drain finito acordado após commit e em startup/reabertura para trabalho
pendente/interrompido; failed esgotado exige retry, não timer. Claim/lease em DB evita
dois workers; timeout libera trabalho interrompido no próximo wake natural.

Procurement oferece lotes paginados usando parsers/transportes/proveniência existentes;
Workspace Core persiste cada lote e avança cursor após persistência. Cursor e candidatos
devem avançar consistentemente; se um lote precisar de replay, upsert canônico mantém
identidades/ordem e não duplica ocorrências. Não engolir exceções como lista vazia.
Preservar ordem natural Editais antes de Atas e posição imutável dos já admitidos.
Cada lote admitido acorda o HydrationCoordinator existente pelo notifier; não embutir
descoberta dentro da fila de metadados ou reconstruir scheduler antigo.

Respeitar transportes/retry/cooldown e foreground admission existentes. Página de
descoberta já em voo termina; foreground mantém prioridade antes do próximo I/O de
background. Não mudar limites/pacing de PNCP ou providers como efeito desta issue.

Compatibilidade Workspace.status: fetching enquanto aquisição; ready quando completa;
em falha conservar dados parciais e expor failed na projeção de discovery. Sem poll
permanente: futura UI consulta apenas visível/em andamento e para no terminal/oculta.
Isso não implementa #168 nem a expansão #130.

### 8. HTTP e contrato de erro

Rotas novas, sem trocar o POST /api/workspace atual nesta entrega:

| Método/rota | Contrato |
| --- | --- |
| POST /api/entry-preparations | Cria sessão com modo explícito e texto; retorna ID/token e version. |
| GET /api/entry-preparations/{id} | Snapshot atual, fontes, proposta e estado; nunca transcript privado. |
| PATCH /api/entry-preparations/{id} | Corrige texto/modo com expected_version; invalida proposta materialmente afetada. |
| POST /api/entry-preparations/{id}/files | Upload multipart bounded; source_id/estado. |
| DELETE /api/entry-preparations/{id}/files/{source_id} | Remove fonte da sessão e invalida citações afetadas. |
| POST /api/entry-preparations/{id}/files/{source_id}/retry | Reprocessa apenas arquivo falho. |
| POST /api/entry-preparations/{id}/turns | Mensagem/revisão + expected_version; SSE de status seguro, proposal e terminal. |
| PUT /api/entry-preparations/{id}/proposal | JSON editado + expected_version; valida e substitui uma proposta atual. |
| POST /api/entry-preparations/{id}/confirm | Confirma snapshot atual + escopo; recibo durável/idempotente. |
| DELETE /api/entry-preparations/{id} | Abandona somente a sessão e seus temporários; não apaga Workspace criado. |
| GET /api/workspace/{workspace_id}/initial-discovery | Estado/progresso real e erro público da descoberta inicial. |
| POST /api/workspace/{workspace_id}/initial-discovery/retry | Retry idempotente no mesmo Workspace, sem novo referencial. |
| GET /api/workspace/{workspace_id}/entry-reference | Base tipada/manifest derivados da revisão ativa, sem transcript. |
| GET /api/workspace/{workspace_id}/entry-sources/{source_id} | Original final validado pelo manifest; nunca caminho arbitrário. |

Snapshot/proposal têm schema_version e version; número de arquivos/hits somente real.
Erros {code,message,field_errors?,retryable} sem segredo/path/transcript. Usar 403/404
em token/escopo inválido, 410 sessão expirada, 409 busy/stale/idempotency_conflict,
413 limite, 415 formato, 422 conteúdo/campos, 503 provider temporariamente indisponível.
SSE terminal é definitivo; disconnect não reenfileira nem duplica turno. Snapshot
permite reconciliar resultado enquanto sessão existir, sem inventar replay histórico.
Sucesso de criação não é sucesso de descoberta. Sem auto-redirecionamento por resposta
antiga; frontend futuro usa ID/versão e o recibo, não os textos do agente.

## Testing Decisions

Interface da aplicação é o seam principal aprovado. DB local e adapters determinísticos
de agente/documentos/PNCP permitem testar o percurso inteiro; contratos separados do
adapter real AGY e fixtures reais impedem que só um mock prove a integração.
Não depender de provider pago ou PNCP online nos testes obrigatórios.

| Grupo | Oráculo mínimo |
| --- | --- |
| Sessão | Texto/modo, token/escopo, expiração, busy, cancelamento seguro, nenhum Workspace criado. |
| AGY | CREATE_ONLY/RESUME no mesmo ID; múltiplas tools/cross-check; sem persona/tools/DB do Maestro. |
| Fontes | PDF/containers suportados reais com o extrator atual, hash/localizadores; formato não suportado explicitamente rejeitado. |
| Reuso obrigatório | Binding da preparação usa as funções existentes de extração/seleção/cobertura; nenhuma alteração no código do Maestro ou leitor compartilhado. |
| Limitações atuais | Documento longo conserva limites atuais e aviso de cobertura parcial; JSON/referencial não diz que páginas omitidas foram analisadas. |
| Segurança | Nome traversal, symlink, arquivo falso, limites de upload e falhas do extrator existente antes de usar conteúdo no agente. |
| Falhas | Arquivo falho bloqueia, retry/remoção preserva fontes válidas, leitura limitada explícita. |
| JSON | Schema inválido/reparo; prosa sem JSON não substitui; fontes estrangeiras rejeitadas. |
| Edição | item_key estável, null de quantidade, unidade obrigatória, sem total/qty1, stale 409. |
| Modos | Benchmarking sem intenção, intenção removível, objeto necessário, sem Findings/metodologia. |
| Base oficial | Código rastreável, exclusão, reinclusão só por confirmação humana, todos excluídos 422. |
| Iteração | Manual edit levado ao próximo turno; entrada alterada não confirma saída/termos antigos. |
| Queries | 1–4 termos, orçamento independente, sem 100 buscas automáticas, atas-only sem fallback Editais. |
| Confirmação | Zero PNCP antes; Workspace/rev-1/recibo únicos; copy/DB falha sem objeto parcial/revisão extra. |
| Replay | Mesmo key/token/hash e sessão apagada devolvem mesmo ID; payload divergente 409; corrida duas keys. |
| Limpeza | Commit antes de descarte, fontes finais intactas, erro de cleanup sem novo Workspace. |
| Descoberta | Retorno antes do transporte; lotes visíveis, budget bruto, ordem/dedupe/#162 preservados. |
| Recovery | Processo interrompido após commit/lote, lease/cursor retomados no próximo wake, sem prep. |
| Erro PNCP | Parcial preservado, zero real distinto, retry no mesmo Workspace, nenhuma fila permanente. |
| Compatibilidade | Criação antiga, Maestro, SDK/probe, revisões, browser/atas, preço quantity null e scheduler verdes. |

Prior art: testes do probe AGY, continuação SDK, scoped execution, Research Referential,
browser #162, canonicalização/discovery #161, coordinator #170/#171 e Price Evidence.
Critério de conclusão inclui migração aditiva SQLite/PostgreSQL, build/lint quando
afetados, regressões relevantes e review Spec/Standards. Nenhuma migração apaga dev.
Validar adapter AGY com fixture/tool determinística; qualidade de extração multi-documento
recebe matriz curta de exemplos com JSON esperado, separada da prova de lifecycle.

## Execução TDD — três fatias na mesma issue

1. **Preparar e interpretar por reuso:** sessão/HTTP/uploads, bindings das capacidades
   existentes e AGY + JSON inicial dos dois modos, com aviso de leitura parcial.
   Verificável via API e fixtures, sem alterar código do Maestro ou leitor comum.
   Bloqueada por nenhuma outra fatia.

2. **Iterar e validar:** edição manual, RESUME, cross-check/revisão, concurrency/errors,
   unidade/quantidade e base oficial. Depende de 1; verificável sem criar Workspace.
3. **Confirmar e descobrir:** recibo/commit/fontes/rev-1, descarte, discovery paginado/
   recovery e projeções; depende de 2. Prova completa cria e consulta Workspace real.

Red-green por comportamento vertical e commit por fatia. Não abrir novos tickets
para cada helper. Ao final, revisões cumulativas Spec e Standards **sequenciais**,
consumindo Spec antes de iniciar Standards, conforme orientação do usuário no HUB.
Executar apenas com autorização de implementação; esta spec não despacha agentes.

## Out of Scope

Frontend/tema/motion (#172), UX rev-1 → rev-2, versões de rascunho ou recovery da
preparação; evidence/coverage Benchmarking (#100); mapa/CATMAT (#128/#129); expansão
remota (#130); cold-start/SSE geral (#168); aprendizado/memória (#126); RAG/NotebookLM;
novo login/tenant; deploy, push/merge ou alterações de Railway/providers/recursos.
Não preencher painéis com dados fake nem reutilizar retorno preparatório como evidência.
Melhorias documentais, novos formatos/extratores, faixas/continuação, orçamento
adaptativo, alterações nas tools/runtime/persona do Maestro, RAG/NotebookLM e
redesign de Investigations estão fora desta issue. Aqui se adapta somente a
conversa preparatória ao comportamento existente.

## Further Notes

Esta spec registra o contrato implementado pela #174, subordinada às decisões do
usuário, CONTEXT e ADR-001/003/009/010/014. O estado “ready-for-agent” mencionado no
tracker era um checkpoint anterior à execução e é apenas histórico: a implementação
foi integrada à `main` pelo PR #176 em 2026-10-13, com checks backend/frontend verdes;
o usuário confirmou o deploy manual no Railway DEV. Isso conclui o backend da entrada,
mas não declara concluída a integração visual da #172. Referências de UX: plano mestre
e home-prototype aprovado; preservar fontes e protótipos.
