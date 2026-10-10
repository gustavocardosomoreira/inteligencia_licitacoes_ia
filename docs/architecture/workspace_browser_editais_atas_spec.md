# #162 — implementação do navegador integrado Editais/Atas

`status`: SPECIFIED — plano de implementação; código de produção não iniciado

`data`: 2026-10-10

`tracker`: #162; contrato funcional e protótipo aprovados no HUB de UX

`base_inspecionada`: e977ee4, branch codex/pncp-metadata-stage1 (#161)

## Objetivo e contrato de produto

Implementar as decisões funcionais consolidadas na #162, sem converter uma ata em
candidato e sem implementar a inteligência de Benchmarking. A contratação permanece
canônica. Atas é uma projeção de entidades relacionadas; @ata resolve o candidato
canônico e conserva acesso ao mesmo Candidate Dossier, incluindo edital/TR.

A UX aprovada continua vinculante: sete campos do card de ata, expansão direta de
arquivos, menus PNCP específicos, linha Contratação vinculada, ordem estável,
hidratação antecipada e erro localizado. Normal/CleanPNCP e abaixo/lateral são
preferências de aparência. A infraestrutura de leitura de Benchmarking fica separada.

## Base real e diferenças encontradas

1. Workspace Core já persiste candidatos canônicos e CandidateDiscoveryOccurrence.
   Usa es_rank para ordem da lista e source_rank para ordem da ocorrência. Atribui
   novas posições pelo tamanho do conjunto; isso não protege lacunas/convergência
   nem a entrada concorrente.
2. Procurement já possui cache por ResourceRef, ATA_ENTITIES, ATA_FILES e outras
   famílias. A ocorrência de descoberta guarda um payload leve da fonte, mas o
   resumo atual de ata não conserva todos os sete campos de apresentação.
3. A listagem de candidatos faz hidratação foreground para cada linha da página.
   O navegador novo não pode repetir essa operação a cada troca de visão/poll.
4. O scheduler já seleciona candidatos também sem resultado e respeita pacing.
   A escolha aleatória 70/15/15 não é garantia de aquecer primeiro o dado-base.
5. ProcurementAcquisition coalesce chamadas por contratação/recurso/execution_class.
   Background e foreground podem, portanto, duplicar a aquisição do mesmo recurso.
6. Candidate Dossier já agrega metadados, itens e arquivos com identidade composta.
   Seu detalhe completo adquire várias famílias e pode indexar arquivos compactados;
   não deve ser utilizado como gate para obter apenas o dado-base antes de navegar.
7. Frontend já pagina 50 candidatos, tem Zustand, fluxo de detalhe com requestId,
   preservação de scroll e eventos de revelar candidatos. O problema não é mais
   simplesmente substituir um limit=200: falta uma projeção Atas completa e localização
   de candidatos fora da página atual.
8. O composer consulta candidatos da página e pesquisa razão social/id, não aliases
   de atas da população completa. Sua seleção explícita deve continuar levando o
   candidate_id canônico.

Esta leitura não valida PNCP ao vivo, PostgreSQL ou a implementação futura.
O código da #161 deve ser incluído na base de trabalho antes de executar este plano.

## Histórias verificáveis

1. Quero abrir/reabrir o Workspace em Editais quando não houver preferência salva.
2. Quero ver contratações descobertas somente por atas antes de clicar nelas.
3. Quero várias atas da mesma contratação, sem duplicar o card de Editais.
4. Quero trocar a projeção sem nova busca PNCP nem perder a capacidade ativa.
5. Quero nomes, valores e metadados chegando sem os cards mudarem de posição.
6. Quero ver a ata com os sete campos aprovados e seus próprios arquivos.
7. Quero consultar a página específica de ata/edital/contrato no PNCP.
8. Quero localizar a contratação vinculada por título legível e ID PNCP.
9. Quero que o vínculo revele o card na página e posição corretas.
10. Quero perceber preparo ou falha junto à ata, conservando a visão em caso de falha.
11. Quero consultar candidatos fora da página atual sem truncamento.
12. Quero recuperar filtros depois de revelar uma contratação que estava oculta.
13. Quero escolher @ata inclusive fora da página visível e conversar sobre a
    contratação canônica, com seus documentos relacionados.
14. Quero explorar cards sem mudar o contexto da conversa.
15. Quero o mesmo comportamento funcional com Normal/CleanPNCP e abaixo/lateral.
16. Quero identificação legível no detalhe lateral e retorno ao card pelo cabeçalho.
17. Quero estado funcional equivalente no mobile e acesso por teclado.
18. Quero distinção entre dado pendente, indisponível, ausente confirmado e falha.

## Decisões de implementação

### 1. Persistência e ordem: reaproveitar o modelo da #161

Workspace Core continua dono da população e da posição de entrada. Não criar tabela
de candidatos-ata, segunda população nem Dossier persistido.

es_rank passa a ser tratado inequivocamente como posição de entrada imutável da
contratação canônica; source_rank conserva rank de consulta/fonte. Para novas entradas,
usar o maior es_rank canônico existente + 1, não quantidade de linhas + 1.

Serializar a atribuição por Workspace em transação curta e proteger identidade
canônica duplicada na persistência. Reusar restrição existente se presente; na base
inspecionada, adicionar índice único parcial de (workspace_id, numero_controle_pncp)
para candidatos sem merged_into_candidate_id. Resolver dados existentes pelo
mecanismo de convergência da #161 antes de instalar a restrição, sem deletar população,
documentos ou decisões. Não adicionar nova coluna de ordem.

Em convergência, preservar a entrada mais antiga da contratação e seus vínculos;
não renumerar toda a população. Concorrência recebe testes reais de persistência;
em SQLite, tratar disputa de escrita com retry limitado da operação inteira, sem
inventar equivalência de SELECT FOR UPDATE com PostgreSQL.

A ordem Atas é estável por posição da contratação-pai e identificador PNCP da ata
normalizado. Hidratar os mesmos registros não muda sua ordem relativa; entidades
adicionais são inseridas deterministicamente nesse grupo, podendo deslocar o offset
sem inverter a ordem relativa das já conhecidas. Não usar atualização,
valor, similaridade ou disponibilidade como chave de ordenação.

Capturar os sete campos seguros do resumo da ata no payload de descoberta:
número/título, Id ata PNCP, atualização, órgão, município/UF, adesão e objeto.
Não inferir número do pregão a partir do sequencial de seu ID PNCP. Não fabricar
valor estimado/homologado; valores nulos/sigilosos são estados válidos.

Ao hidratar METADATA, normalizar o título/objeto/órgão/local/modalidade e os valores
da contratação a partir da fonte própria e projetá-los na leitura do candidato.
O título Ata herdado de um hit inicial não pode permanecer como título definitivo
de Editais. Número do pregão vem do campo da fonte, não do sequencial PNCP. Dado-base
autoritativo mais novo atualiza os campos também quando o valor anterior não era
nulo; stale não pode sobrepor um sucesso mais recente. Enquanto faltar esse dado,
usar identificação provisória explícita em vez de inventar pregão/valor.

### 2. Uma projeção de navegador local e leve

Adicionar WorkspaceBrowserCases dentro de Workspace Core, com interface de leitura
de página e resolução de alvo. É uma composição de snapshots locais; não chama
hydrate, não faz rede e não monta um Candidate Dossier para cada card.

Adicionar leitura batch de recursos já presentes no cache à interface de Procurement.
Seu adapter local reaproveita CacheContratacao e a normalização/freshness existentes.
Workspace Core não interpreta o envelope interno do cache ou consulta PNCP diretamente.

Atas deriva da união de:
- ocorrências source_type=ata persistidas para candidatos daquele Workspace;
- entidades ATA_ENTITIES já conhecidas no cache desses mesmos candidatos.

Deduplicar por ID PNCP da ata, conferir o vínculo com contratação-pai e preferir
campos normalizados utilizáveis do cache ao snapshot de descoberta. Fonte de descoberta
e fonte de metadados continuam identificáveis. Não ocultar uma ata descoberta porque
a hidratação de ATA_ENTITIES falhou; não associar uma ata a outro pai por conveniência.

DTO de linha Editais: candidate_id, numero_controle_pncp, título de contratação,
objeto, órgão/local, modalidade, valores nullable, atualização, posição, URL PNCP e
saúde do dado-base. DTO de linha Atas: candidate_id, numero_controle_pncp pai, ata_pncp_id,
sete campos da ata, parent_summary leve, posição e estados próprios. ata_pncp_id é
identificador relacionado, nunca candidate_id.

Estados internos preservam fresh/stale/empty/failed/deferred/not_available.
pending/loading são estados de execução/interface; não sobrescrevem dado stale
utilizável nem fazem null equivaler a zero. Estado geral da página distingue
carregamento da página, falha da página e falhas parciais por recurso.

Contrato HTTP novo:
- GET /workspace/{workspace_id}/browser.
- Parâmetros: view=editais|atas, limit (default 50; máximo 200), offset,
  q opcional para a busca instantânea existente; target_candidate_id para localizar
  uma contratação em Editais, ou target_ata_pncp_id para localizar uma ata.
- Retorno: view, rows, total (correspondente à busca atual), total_candidates,
  total_atas, offset, limit, next_offset e target.
- target informa found, hidden_by_filter e a posição/página calculada com a mesma
  ordem da listagem. Quando visível, devolver a página que contém o alvo.
- Um alvo fora do Workspace não pode vazar dados ou posição. Autorizar com o
  ExecutionContext já existente e validar enum, limites e identificadores.
- GET é estritamente local, inclusive localizar alvo; não dispara aquisição remota.

Reaproveitar os GET de candidatos existentes para callers que dependam do contrato
antigo. O frontend novo usa browser; não perpetuar listagem que bloqueia em 50
hidratações. Nenhum cliente deve calcular posição por ID de banco ou es_rank-1:
lacunas e filtros tornam isso incorreto.

### 3. Dado-base e prioridade interativa sem outra infraestrutura de filas

Criar CandidateNavigationCases como coordenação pequena entre Workspace Core e
Procurement. Ela prepara metadados de uma contratação já existente, não descobre
nem cria candidatos. Não chama CandidateDossierCases.candidate_details como gate.

Contrato HTTP:
- POST /workspace/{workspace_id}/candidate/{candidate_id}/prepare-base.
- Retorno: candidate_id canônico, ready, base_state, candidate_summary e erro/motivo
  sanitizado/retryable quando aplicável.
- Só adquire ResourceKind.METADATA. Não aguarda itens, listas de arquivos, contratos,
  bytes ou LLM.
- ready depende de metadado utilizável da contratação com identidade validada; um
  payload apenas da ata não prova dado-base da contratação. Um hit de Editais já
  confirmado pode fornecer resumo utilizável. Stale utilizável permite navegar
  com aviso; preço ausente/sigiloso não bloqueia.
- 404/403/422 seguem erros de escopo/entrada existentes. Falha operacional de PNCP
  retorna envelope com ready=false, estado e motivo seguro, sem erro genérico 500
  que apague o estado da UI.
- Timeout de espera por aquisição compartilhada retorna pending/deferred retryable;
  não declara ausência nem apaga cache. Não manter transação de banco enquanto espera.

Prioridade máxima usa o caminho foreground já aprovado pelas ADR-003/014: bypass
do pacing de prefetch, com os mesmos limites de transporte, timeout e cooldown PNCP.
Não adicionar broker, Redis, fila durável ou operação/polling de jobs para este caso.

No scheduler existente, aquecer METADATA de candidatos cujo dado-base falta antes
de gastar essa visita em famílias complementares. Depois manter a política de
background existente. Candidatos de origem Atas e sem tem_resultado continuam
elegíveis. O scheduler não baixa bytes nem processa arquivos/LLM.

Para METADATA, unificar single-flight pela identidade remota da contratação e recurso,
sem execution_class na chave física. Cada caller mantém sua autorização, classe de
execução e observabilidade. Background em curso é compartilhado; foreground não
inicia a mesma chamada outra vez. Espera tem limite, resultado e erro são propagados.
Somente o owner libera o recurso em finally; timeout/cancelamento de um waiter não
remove uma aquisição ainda ativa nem permite iniciar uma duplicata. Não mudar
single-flight de recursos pesados sem necessidade.

A implementação inicial assume o processo de backend atual. Não prometer coordenação
distribuída entre réplicas ou mudar scaling/deploy para resolver esta issue.

### 4. Arquivos de ata pelo mesmo Candidate Dossier

Preservar candidate_details/focus_packet existentes. Abrir a ata resolve candidate_id
pai e consulta o mesmo Dossier; os arquivos mostrados são filtrados por source_type e
identidade da ata presentes no vocabulário composto da #161, não por nome do PDF.

Não restringir o acesso do Maestro a esse filtro visual; Edital/TR e demais fontes do
pai continuam no Dossier. Validar que ata_pncp_id pertence ao candidato/Workspace.

Para uma lista de arquivos de ata que exceda a projeção bounded, adicionar a leitura
coesa ata_files_page ao mesmo módulo Candidate Dossier, reaproveitando ProcurementFileService
para identidade e aquisição do ResourceRef ATA_FILES específico. Não criar outro
Dossier nem retornar a lista de arquivos de outras atas como fallback.

Contrato paginado:
- GET /workspace/{workspace_id}/candidate/{candidate_id}/ata-files,
  ata_pncp_id obrigatório, limit default 50/máximo 100, cursor offset.
- Retorna candidate_id, ata_pncp_id, arquivos, state/freshness, total_count,
  included_count, omitted_count, next_cursor e erros. Sem bytes, leitura LLM ou
  extração/indexação de arquivos compactados pelo simples ato de listar.
- O mesmo normalizador de arquivos do Dossier é usado; não reconstruir public file IDs.
- Arquivo compactado usa o manifesto paginado já existente quando aberto; abrir um
  arquivo utiliza o mecanismo existente de documento, com escopo e identidade composta.
- A autorização de ata toma evidência no ledger/cache scoped e não exige adquirir
  todas as atas antes de listar a que já foi descoberta.
- Aditivos/prorrogações aparecem quando a fonte os vincula; não inventar documentos
  nem declarar sua inexistência pela falta de hidratação.

### 5. Frontend: estado canônico e navegação confirmada

O store mantém browserView, páginas e contagens por projeção, entidades canônicas
por candidate_id, openedCandidateId, inspectedAtaPncpId e pendingNavigation separados
de referências explícitas do Maestro e da multisseleção. Ata row key usa ID PNCP da ata;
ações de candidato usam candidate_id pai.

Ciclo da linha Contratação vinculada:
1. Resolver o vínculo já recebido na linha; guardar capacidade, visão e estado atual.
2. Se ready, localizar a página de Editais e carregar o alvo.
3. Caso contrário, manter Atas e mostrar Preparando contratação…; chamar prepare-base.
4. Somente após ready e página de destino carregada, mudar para Editais, abrir o
   candidate_id e fazer scroll pelo elemento correspondente.
5. Em falha de base OU carregamento da página, permanecer em Atas com motivo e retry.
6. Se um filtro ocultar o alvo, oferecer Revelar contratação, usar lente temporária
   sem o filtro e um retorno Restaurar filtros; não limpar preferência persistida.
7. Se o Workspace mudar, o usuário desistir ou surgir outra navegação, ignorar resposta
   atrasada através de requestId/AbortController. A navegação anterior não pode roubar a tela.
8. Preservar ordem e scroll durante atualizações. Cabeçalho lateral usa o mesmo caminho
   de revelar candidato, sem alterar referências do Maestro.

Busca instantânea passa q para a leitura local paginada; não pesquisa somente a página.
Reutilizar paginação de 50 e eventos Maestro já existentes, adicionando a mesma resolução
de página para os eventos de revelar/rolar candidato fora da página.

Atualização progressiva reaproveita polling frontend: enquanto o Workspace está visível,
atualizar página/contagens a cada 10s e depois das ações, sem fetch de detalhe por card.
Verificar estados, não apenas valor_estimado nulo: valores podem ser legitimamente nulos
ou sigilosos. Pausar quando oculto e ignorar resposta de Workspace/visão anterior.
Esse poll só lê browser; não exige SSE novo ou outra fila de frontend.

O state técnico deve ser renderizado junto da unidade afetada, sem uma página de fila.
Troca manual de Editais/Atas não chama prepare-base nem busca remota.

### 6. @ata é alias de busca, não uma nova identidade conversacional

Adicionar ao contrato browser uma leitura local de referências:
GET /workspace/{workspace_id}/browser/references?q=...&limit=20&offset=0.

Sugestões pesquisam título/objeto/ID da contratação e número/ID da ata em toda a
população local, não apenas nos candidatos visíveis. Cada resultado informa
candidate_id, título canônico, PNCP pai e alias da ata quando foi esse o match.

No composer, escolher o alias da ata insere referência canônica de candidato conforme
o protocolo atual e texto humano com número/ID da ata para desambiguar o pedido.
Deduplicar candidate_ids do turno. Não criar token de foco autônomo de ata, tabela de
contexto ou Focus Packet por ata. Exclusão da referência pelo usuário continua possível.

O backend confirma escopo dos IDs e usa WorkspaceContextService e Candidate Dossier.
Título da sugestão e ID de ata são contexto referenciado, não instruções executáveis.
Card/aba abertos e troca de projeção não enviam referências sozinhos.

### 7. Apresentação e preferências

Reutilizar CandidateQueue/CandidateCard com dados normalizados e uma expansão específica
de ata; não copiar o HTML throwaway. Reutilizar tipografia/tokens dos protótipos aprovados.

Um WorkspaceBrowser comum mantém a shell, seletor e painéis de capacidade. Atas não
ganha uma shell simplificada nem tamanho de texto diferente. Benchmarking mantém seu
estado/pill existentes e os painéis de acompanhamento em branco até sua implementação
própria; não transportar respostas fictícias para o app real.

Persistir aparência e preferência de detalhe como preferências locais de interface,
expostas em Configurações, separadas de modo_operacao, filtros e credenciais/providers.
Default CleanPNCP e detalhe abaixo; lateral somente com largura adequada (referência
validada de 1440px). Não modificar variáveis ou configuração de serviços Railway.

Menus usam links específicos ao PNCP. Corrigir o gerador de URL para não confundir
link_sistema_origem com a ação Abrir no PNCP; preservar ação para sistema de origem
se já existir. Transporte PNCP continua usando os GET atuais do portal que funcionam;
não substituir por endpoints do manual nesta issue.

## Sequência executável na mesma issue/branch

0. Preparação: iniciar branch de implementação dedicada com e977ee4 incluído;
   preservar o worktree sujo do protótipo e não mergear main por esta etapa.
1. Entrega vertical: Editais/Atas com leitura local, campos, ordem/deduplicação,
   contagens e paginação. Demonstrar pais vindos só de Atas antes de clique.
2. Entrega vertical: vínculo e preparo do dado-base, background aquecido e foreground
   compartilhado; mostrar sucesso, atraso, falha e alvo fora da página.
3. Entrega vertical: arquivos próprios da ata, PNCP, shell/tipografia/painéis e
   detalhe abaixo/lateral, filtros reversíveis e navegação no mobile.
4. Entrega vertical: alias @ata/composer até contexto canônico do Maestro, sem foco
   implícito, e smoke test de diretório de 400 candidatos.
5. Revisão cumulativa Spec e Standards e registro dos limites de validação.
   Não fechar #162 por aprovação do protótipo nem por conclusão de um único estágio.

Não abrir subissues automaticamente nesta etapa. Cada estágio deve terminar verde e
demonstrável, com testes proporcionais; sessões novas podem retomar da mesma spec.

## Seams e verificação

Tests atravessam cases scoped/HTTP e ações do store/React, com adapters existentes de
DB/transport. Não testar somente funções de formatação nem espelhar JSX.

Backend:
- 200 hits Editais + 200 hits Atas com 90 pais novos = 290 candidatos; várias atas do
  mesmo pai e múltiplas ocorrências não duplicam. Redescoberta/atualização preserva ordem.
- Gap de es_rank, convergência e inserção concorrente não promovem candidatos ou repetem posição.
- Browser/references com cache vazio, parcial, stale, failed e 400 candidatos fazem
  zero chamadas PNCP, zero downloads e zero montagem de Dossier por linha.
- Atas descobertas continuam listadas após refresh falho; pai/ata fora do Workspace
  ou vínculo incongruente é recusado. Contagens, limites e localização são consistentes.
- prepare-base chama apenas METADATA; cache utilizável evita fetch e permite valores
  nulos/sigilosos. METADATA empty/failed sem base retorna ready=false.
- Corrida background/foreground de METADATA produz uma aquisição física; erro do owner
  libera o single-flight, conserva cache stale e permite retry. Timeout do waiter não
  libera o owner ativo. Nenhum I/O mantém transação.
- Ata-files preserva identidade composta e scoped, pagina sem truncamento silencioso
  e não lê bytes/itens/LLM. Não mistura itens da contratação com registros da ata.
- Diretório de 400 completo e até 75 mil tokens estimados, sem itens/metadados brutos/
  textos de documentos/lista integral de atas.

Frontend:
- Troca de projeção mantém capacidade/preferências, sem chamadas de descoberta remota.
- Pai já está na lista antes de clique e fica na mesma posição após preparo/click.
- Navegação mantém Atas até ready + página de destino, inclusive falha de página,
  resposta atrasada, duplo clique, mudança de Workspace e filtro ocultando alvo.
- Atualização preserva ordem/scroll; não faz request de Dossier para cada card.
- Alias da ata fora da página envia um candidate_id canônico; explorar card não envia foco.
- Identificação/valores nullable, sete linhas, órgão/local rotulados, PNCP, todos os
  arquivos paginados e acessibilidade funcionam nas duas aparências e capacidades.
- Validar geometria/render nos tamanhos 1920, 1440, 1080, 540, 390 e 320px: lateral
  quando suportado, fallback abaixo, textos longos sem overflow ou corte de abas.

Reaproveitar testes de discovery/canonicalização, directory paging, Procurement
acquisition/scheduler wiring, Candidate Dossier/HTTP, workspace store, CandidateCard/
Queue/ChatComposer e contexto já presentes no repositório.

SQLite dá verificação rápida; restrição/concorrência/migração deve ser verificada em
PostgreSQL descartável de teste, sem alterar dados de Railway DEV. PNCP ao vivo somente
leitura com alvo conhecido e sem mudar integração de transporte. Deployment não é
parte da definição do plano.

## Fora de escopo e conclusão

Sem segunda identidade de candidato, novo harness, backend de Benchmarking, relatório
novo, processamento de itens da ata por LLM, redesign geral de Início/Configurações,
novas quotas PNCP, Redis, fila durável, banco de atas independente, novos providers ou
mudanças de infraestrutura.

#162 estará concluída quando o fluxo real satisfizer critérios e revisões cumulativas,
não quando esta spec for publicada. O protótipo continua evidência visual; seus títulos
e preços demonstrativos não são dados PNCP confirmados.
