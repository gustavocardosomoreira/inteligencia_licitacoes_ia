## Status — plano de implementação

**Atualizado em 2026-10-10. Funcionalidade/UX aprovada; execução iniciada em branch dedicada; entregas e revisão cumulativa pendentes.**

Esta issue agora contém o contrato funcional e o plano de engenharia derivados da leitura da base `e977ee4` (#161). Os requisitos funcionais abaixo permanecem vinculantes. A seção de implementação define módulos, contratos HTTP, persistência, prioridade, navegação, arquivos, contexto e testes.

Execução autorizada na branch codex/workspace-browser-162, que inclui #161 (e977ee4) e a referência aprovada 34804be (origem c0135d4). Preservar o worktree do protótipo. Implementar quatro entregas com TDD e um commit por etapa, depois revisão cumulativa Spec/Standards; merge/push/deploy não fazem parte desta autorização. Reconciliar o scheduler já entregue por #170/#171 antes da Etapa 2.

Spec local correspondente: `docs/architecture/workspace_browser_editais_atas_spec.md`. O plano completo está também inline nesta issue para não depender de arquivo ainda não publicado em branch remota.

## Objetivo e identidade canônica — DECIDIDO

Integrar Editais e Atas como duas projeções do mesmo conjunto adquirido no Workspace.

- **Contratação é o candidato canônico**, inclusive quando descoberta somente pela busca de Atas.
- Uma ata possui identificador PNCP como entidade relacionada à contratação. Esse identificador permite busca/navegação, mas não cria candidato, Candidate Dossier, identidade de pesquisa ou diretório paralelo.
- Editais mostra uma vez cada contratação canônica, independentemente da origem de descoberta.
- Atas mostra uma linha/card por ata vinculada à contratação-pai; várias atas podem apontar à mesma contratação.
- A aquisição inicial permanece independente da visão: `ambos`, `editais` ou `atas` identifica fontes de descoberta, não tipo do candidato.
- Não há terceira visão principal para Contratos.

## Composição e interação das duas visões — DECIDIDO

### Estrutura compartilhada

- Seletor principal **Editais | Atas**, com os mesmos cabeçalho LICITA.IA, hierarquia, tipografia, espaçamentos e regras responsivas do Workspace aprovado.
- Aparência Normal e CleanPNCP são preferências da mesma experiência, previstas em Configurações.
- Detalhe abaixo e detalhe lateral quando houver espaço são preferências de apresentação da mesma experiência, previstas em Configurações. O protótipo demonstra lateral a partir de 1440px, com adaptação para abaixo/mobile; a integração deve preservar o comportamento responsivo validado.
- O clique no corpo do card explora/expande seu conteúdo. Não modifica silenciosamente o foco do Maestro.
- A seta do card oferece acesso ao detalhe; não se torna um novo significado concorrente para o clique no corpo.
- O menu **⋯ → Abrir no PNCP ↗** abre a página específica da contratação em Editais ou da ata em Atas, não a página genérica de busca.
- A aparência muda a apresentação, não os dados, a capacidade ou a identidade canônica.

### Editais — visão padrão

`Editais` é o rótulo visual familiar do PNCP. A unidade persistida continua sendo contratação.

- Entrada/reabertura sem preferência começa em Editais; a última visão pode ser restaurada como preferência de apresentação.
- Manter dados, título do Workspace e composição dos cards aprovados. Não substituir a amostra de Editais ou a shell ao demonstrar Atas.
- Preservar navegação a Itens, Documentos, Atas e Contratos.
- Na lista de atas abaixo da contratação, não repetir o ID da ata. Preservar identificação legível e informações úteis como vigência.
- Ações de entidades relacionadas: **Abrir ata** e **Abrir contrato**, direcionadas às páginas correspondentes no PNCP.
- A proposta anterior de botão Detalhes/modal administrativo da ata foi substituída pelo acesso ao PNCP.

### Atas — conteúdo enxuto aprovado

O card apresenta estes sete campos/linhas lógicas, com quebra responsiva do texto:

1. Título/número da ata.
2. Id ata PNCP.
3. Última atualização.
4. Órgão.
5. Local.
6. Permite adesão.
7. Objeto.

A informação administrativa completa permanece acessível na página específica do PNCP pelo menu ⋯. Não inserir o bloco extenso de órgão/unidade gerenciadora, sub-rogação e demais metadados antes do conteúdo.

Ao expandir a ata, mostrar **diretamente seus arquivos**: ata assinada e documentos posteriores/aditivos/prorrogações quando existirem. Não exigir abas internas Órgãos/Entidades, Contratos ou Histórico para o uso aprovado.

**Não há lista estruturada de itens da ata demonstrada pelo PNCP nesta jornada.** Não copiar os itens da contratação para uma suposta aba Itens da ata: seu conteúdo registrado deve ser consultado no documento e, se usado em análise, confirmado por evidência documental. Arquivos ausentes/não carregados não são prova de inexistência.

### Painéis e capacidade

- Pesquisa de Preços conserva os painéis esquerdo e direito do Workspace aprovado, tanto em Editais quanto em Atas.
- Benchmarking conserva seus próprios painéis/conteúdo, também ao trocar Editais por Atas; não recebe a lista de pesquisas de preços nem estatística de preços.
- Trocar Editais/Atas conserva a capacidade ativa, as preferências de aparência/detalhe e o estado útil da pesquisa.
- O índice de perguntas e a leitura contextual de Benchmarking foram refinados em decisão separada, registrada em `docs/architecture/benchmarking_question_mvp.md`. Sua implementação real continua adiada. **Implementar o backend de Benchmarking não é requisito para fechar #162.**

### Identificação no detalhe lateral

- Cabeçalho branco, legível, sem a barra vertical/gradiente de faixa.
- Título e campos em tamanho normal do Workspace; **Órgão:** e **Local:** explicitamente rotulados, em linhas próprias.
- Em Editais, mostrar no mínimo os valores estimado e homologado totais já disponíveis no card.
- Em Atas, mostrar apenas dados efetivamente conhecidos da ata/card; não atribuir à ata os totais da contratação como preço registrado.
- Nomes longos quebram dentro da largura do painel; a altura do cabeçalho e a posição das abas acompanham o conteúdo.
- Clicar nesse cabeçalho traz o card correspondente de volta à vista, sem trocar o foco do Maestro.
- No CleanPNCP, o card aberto é reconhecível pela marca lateral e pelo gradiente entre tons de azul. No Normal, combinar fundo azul em gradiente e contorno azul. Não repetir a marca vertical no cabeçalho do detalhe.

## Ordem e presença das contratações descobertas por atas — DECIDIDO

A presença da contratação-pai em Editais **não depende de clicar na ata nem de terminar a hidratação**.

- Ao resolver a identidade da contratação-pai descoberta por uma ata, ela passa a integrar o conjunto canônico e já deve ser representável em Editais, com estado de carregamento quando necessário.
- Cada contratação recebe posição estável quando entra no Workspace.
- Se a ata aponta a contratação já existente, manter a posição e acrescentar vínculo/proveniência; não duplicar.
- Uma contratação realmente nova descoberta por Atas entra no fim, na ordem de descoberta.
- Se Editais encontrar essa contratação depois, os registros convergem preservando a posição original.
- Se as fontes entregarem resultados intercalados, preservar essa ordem de entrada; não reservar antecipadamente blocos por fonte.
- Hidratar, atualizar, clicar, selecionar ou navegar não move o card para o topo. Não oferecer ordenação manual nesta entrega.
- Exemplo: se as 200 contratações entrarem primeiro e as 200 ocorrências de Atas revelarem 90 contratações adicionais, Editais terá 290 candidatos e os adicionais ocuparão as posições 201–290. As atas continuam entidades relacionadas; 200 + 200 hits não significa 400 candidatos.

Se a contratação-pai ainda não puder ser resolvida, comunicar a pendência sem inventar identidade/card de contratação a partir de uma associação não confirmada.

## Contratação vinculada e hidratação — DECIDIDO

Junto aos arquivos da ata, apresentar a linha clicável **Contratação vinculada: [título ou ID PNCP] →**.

- O clique muda para Editais na mesma capacidade e revela/abre o card da contratação-pai na posição em que já estava.
- Navegação não cria, duplica, reordena ou promove o candidato e não aciona nova busca de descoberta no PNCP.
- Se a contratação estiver fora da página/janela local carregada, a UI deve conseguir localizá-la e revelar a posição correta sem truncamento.
- Se filtros estiverem ocultando o card, comunicar essa situação e permitir revelá-lo de forma reversível, preservando os filtros para retorno; não apagá-los silenciosamente.
- O scheduler deve antecipar automaticamente a hidratação das contratações-pai das atas adquiridas, mesmo antes de navegação do usuário.
- Quando o dado-base necessário da primeira chamada já existir, navegar imediatamente; a hidratação restante pode continuar progressivamente.
- Se faltar o dado-base, o clique eleva a tarefa à **prioridade máxima**, reaproveitando trabalho já pendente/em execução, e mostra **Preparando contratação…** junto ao vínculo.
- Permanecer em Atas até obter o dado-base. A espera termina pelo resultado necessário, não por atraso artificial obrigatório.
- Se realmente falhar, **não trocar de visão**. Mostrar motivo compreensível junto ao vínculo e permitir aguardar/tentar novamente, conservando o estado.
- Não é necessário mostrar posição numa fila técnica para essa interação. A decisão geral sobre uma UX de filas permanece aberta e não é adicionada como requisito.
- O seletor de disponibilidade e o atraso de 900ms do protótipo são exclusivamente simulações, não requisitos de runtime.

## Maestro, Candidate Dossier e contexto — DECIDIDO

- Busca/`@` pode localizar a contratação por uma ata, inclusive pelo Id ata PNCP e por `@ata`.
- A seleção conversacional continua sendo a **contratação canônica**; não cria contexto/candidato autônomo por ata.
- A origem ata pode conservar informação suficiente para orientar qual arquivo/entidade relacionada o usuário estava referenciando.
- O Maestro mantém acesso ao Candidate Dossier da contratação, inclusive Edital e TR, além dos arquivos da ata. Não restringir seu acesso apenas ao documento da ata.
- O Focus Packet permanece uma projeção limitada desse mesmo Dossier; acesso ao conjunto não significa injetar todos os documentos ou todas as atas integralmente no prompt.
- A `workspaceDirectory` permanece completa e contratação-cêntrica.
- Card aberto, ata em exploração, multisseleção e foco explícito do Maestro são estados distintos. Navegar entre as projeções não altera disposição, elegibilidade, coorte, amostra ou `candidatePopulationSnapshot`.

## Capacidade, contagens e orçamento preservados

- Toda a população persistida deve ser alcançável. Paginação, janela virtual ou consulta ao banco local são permitidas; truncamento silencioso não.
- Contadores distinguem hits/ocorrências de descoberta, contratações canônicas e atas disponíveis. Não chamar atas de editais.
- As quotas de 200 por fonte pertencem à aquisição; expansão além desse escopo continua na #130.
- Preservar ADR-011: diretório completo, compacto e contratação-cêntrico, sem lista integral de atas no prompt.
- Manter o smoke test previsto para 400 candidatos, até 75 mil tokens estimados, sem itens, metadata JSON ou texto de documentos. As estimativas anteriores eram aproximadamente 33,7 mil para 200 e 67,4 mil para 400; são referências de fixture, não promessa sobre qualquer payload.
- Se o teto não puder ser mantido, compactar a projeção; não retirar candidatos silenciosamente sem nova decisão arquitetural.

## Critérios de aceite da entrega real — ainda não concluídos

- [ ] Editais é o default sem preferência, com um card por contratação canônica, inclusive as descobertas somente por Atas.
- [ ] Atas contém apenas entidades relacionadas ata e suporta várias para uma contratação.
- [ ] Descoberta nas duas fontes converge sem duplicação e preserva a posição de entrada.
- [ ] Contratações descobertas por Atas aparecem antes de clique e durante hidratação; dado novo não reordena os cards.
- [ ] Linha Contratação vinculada revela o card já existente, na mesma capacidade, inclusive fora da página/janela atual.
- [ ] Falta de dado-base prioriza hidratação; sucesso navega; falha permanece em Atas com motivo.
- [ ] Arquivos da ata permanecem separados dos arquivos/itens da contratação, sem inferir conteúdo registrado.
- [ ] Os sete campos do card Atas, expansão direta de arquivos e links específicos ao PNCP seguem a UX aprovada.
- [ ] Aparências, cabeçalhos, painéis próprios de cada capacidade e detalhes abaixo/lateral permanecem coerentes nas duas projeções.
- [ ] Cabeçalho lateral identifica órgão/local/valores quando disponíveis e permite voltar ao card.
- [ ] `@ata` resolve o candidato canônico, com acesso a Edital/TR/ata pelo mesmo Dossier e Focus Packet limitado.
- [ ] Trocar a visão não chama busca remota de descoberta nem altera disposição, elegibilidade, coorte, amostra ou snapshot.
- [ ] `loading`, `partial`, `empty`, `failed` e dados ainda não hidratados são distinguíveis sem confundir ausência com inexistência.
- [ ] Contagens são reais e toda a população é alcançável; orçamento de diretório verificado.
- [ ] Desktop/mobile, teclado e leitor de tela mantêm estado funcional e retornos claros.

## Protótipo de referência e fronteiras

Arquivos locais na branch de prototipação `codex/ux-prototype-current`:

- `.scratch/ux-prototype/index.html` — Editais / Pesquisa de Preços.
- `.scratch/ux-prototype/atas-prototype.html` — Atas / Pesquisa de Preços.
- `.scratch/ux-prototype/benchmark-workspace-final-prototype.html` — Editais / Benchmarking e `?view=atas` para Atas / Benchmarking.
- Scripts/estilos compartilhados: `atas-view.js`, `app.js`, `styles.css`.

Os arquivos experimentais separados da #162 foram incorporados e removidos. O protótipo demonstra amostra reduzida e estados simulados; não comprova coleta, persistência, scheduler, evidência ou comportamento do Maestro.

O polimento de shell/painéis já aprovado é referência visual a preservar, não autorização para redesenho geral nesta issue. Os detalhes internos de UX de perguntas/respostas de Benchmarking pertencem à decisão separada de Benchmarking.

Continuam fora de escopo: terceira visão principal de Contratos; candidato/Dossier por ata; busca remota ao alternar projeções; filtros mínimos da #134; expansão da #130; implementação da inteligência de Benchmarking; redesenho geral da shell.

Referências: #161, #127, ADR-011, ADR-014, ADR-016, `CONTEXT.md`, `docs/roadmap/procurement_product_notebook.md`, `docs/architecture/benchmarking_question_mvp.md`.



## Plano de implementação

`status`: IMPLEMENTING — execução autorizada e iniciada; entregas e revisão cumulativa pendentes

`data`: 2026-10-10

`tracker`: #162; contrato funcional e protótipo aprovados no HUB de UX

`base_inspecionada`: e977ee4, branch codex/pncp-metadata-stage1 (#161)

`base_de_execução`: codex/workspace-browser-162 inclui #161 e a referência de UX 34804be. Antes de alterar hidratação na Etapa 2, integrar/reconciliar o scheduler entregue em ecbb11d (#170) e efd0a07 (#171), preservando as duas linhas de trabalho.

### Distribuição de escopo — DECIDIDO em 2026-10-10

Esta distribuição registra o plano; não marca entregas futuras como concluídas.

| Issue | Entrega existente ou planejada | Escopo que continua próprio |
| --- | --- | --- |
| #161 — fechada | Implementação em e977ee4: identidade canônica, proveniência, quotas/paginação independentes por fonte e integração de recursos relacionados ao Dossier. | Não reabrir a implementação concluída para incorporar a nova UX. Limites de validação permanecem registrados no encerramento. |
| #162 — em execução | Ordem/persistência robusta, browser local Editais/Atas, busca textual na população inteira, contagens/paginação/localização, arquivos específicos da ata, navegação/preparo e alias @ata. | Entregar e revisar os quatro estágios antes de declarar conclusão. |
| #134 — aberta | Consome o browser/busca/contagens planejados na #162 e a aquisição entregue na #161. | Facetas específicas, combinações, chips/resumo e restauração dos filtros; integração da seleção de fontes na criação quando aplicável. |
| #107 — aberta | Consome estados e valores preservados pela #161 e a apresentação contextual planejada na #162. | Conferir o problema original zero versus ausência e as superfícies não cobertas; fechamento só após cobertura comprovada. |
| #141 — aberta | Referências explícitas reconhecíveis e alias @ata passam pelo contrato planejado da #162. | Cobertura integral de seletor/composer/histórico, múltiplas referências, remoção, teclado/toque e isolamento. Seleção do card não cria foco persistente. |
| #130 — aberta | Reutiliza aquisição inicial #161 e navegação da população já persistida #162. | Expansão remota além do orçamento inicial, gatilhos, cursores, custos e cobertura. Paginação local não a conclui. |
| #169 / #170 / #171 — fechadas | Coordenador wake–drain–idle e prioridade foreground já entregues; #169 é pai de #170/#171. | A #162 integra/reutiliza esses contratos; não reconstrói o scheduler anterior. |
| #168 — planning | Companion frontend do backend já entregue em #169–#171. | Cold start, política geral de requests/retries/SSE e inventário de tráfego passivo; não são absorvidos integralmente pela #162. |
| #127 — fechada; mapa #98 | Dossier existente continua sendo a montagem focal única. | #162 adiciona a leitura scoped/paginada de arquivos da ata no módulo existente; não cria Dossier por ata nem implementa Benchmarking. |

Ao concluir #162, atualizar os critérios efetivamente atendidos das issues relacionadas com commits e validações, retirar tarefas duplicadas e preservar o escopo residual. Uma previsão de cobertura não basta para fechar outra issue.

### Objetivo e contrato de produto

Implementar as decisões funcionais consolidadas na #162, sem converter uma ata em
candidato e sem implementar a inteligência de Benchmarking. A contratação permanece
canônica. Atas é uma projeção de entidades relacionadas; @ata resolve o candidato
canônico e conserva acesso ao mesmo Candidate Dossier, incluindo edital/TR.

A UX aprovada continua vinculante: sete campos do card de ata, expansão direta de
arquivos, menus PNCP específicos, linha Contratação vinculada, ordem estável,
hidratação antecipada e erro localizado. Normal/CleanPNCP e abaixo/lateral são
preferências de aparência. A infraestrutura de leitura de Benchmarking fica separada.

### Base real e diferenças encontradas

1. Workspace Core já persiste candidatos canônicos e CandidateDiscoveryOccurrence.
   Usa es_rank para ordem da lista e source_rank para ordem da ocorrência. Atribui
   novas posições pelo tamanho do conjunto; isso não protege lacunas/convergência
   nem a entrada concorrente.
2. Procurement já possui cache por ResourceRef, ATA_ENTITIES, ATA_FILES e outras
   famílias. A ocorrência de descoberta guarda um payload leve da fonte, mas o
   resumo atual de ata não conserva todos os sete campos de apresentação.
3. A listagem de candidatos faz hidratação foreground para cada linha da página.
   O navegador novo não pode repetir essa operação a cada troca de visão/poll.
4. A inspeção de e977ee4 encontrou o scheduler anterior, com seleção aleatória 70/15/15.
   Essa descrição é histórica: #169/#170/#171 já entregaram wake–drain–idle,
   seleção determinística e prioridade foreground em outra branch. A execução deve
   incorporar/reconciliar essa base, não reconstruir a política anterior.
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
O código da #161 está incluído no worktree dedicado. A integração dos commits de
#170/#171 é pré-requisito interno da Etapa 2; o fechamento dessas issues não prova
que seus commits já estejam presentes em todo checkout ou deployment.

### Histórias verificáveis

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

### Decisões de implementação

#### 1. Persistência e ordem: reaproveitar o modelo da #161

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

#### 2. Uma projeção de navegador local e leve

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

#### 3. Dado-base e prioridade interativa sem outra infraestrutura de filas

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

No coordenador entregue por #170/#171, aquecer METADATA de candidatos cujo dado-base
falta antes de gastar essa visita em famílias complementares. Preservar wake–drain–idle,
admissão foreground, deferimento por sessão e seleção determinística; não reintroduzir
o daemon periódico nem outra infraestrutura de prioridade. Candidatos de origem Atas e sem tem_resultado continuam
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

#### 4. Arquivos de ata pelo mesmo Candidate Dossier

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

#### 5. Frontend: estado canônico e navegação confirmada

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

Atualização progressiva faz leituras locais de página/contagens depois das ações e,
quando necessário, em intervalo de até 10s somente enquanto houver hidratação ativa
(draining) e o Workspace estiver visível. Consumir a projeção pública do coordenador
existente na resposta/contrato já disponível, sem nova aquisição ou wake causado por
leitura. Encerrar a atualização automática em idle_complete/idle_deferred, pausar
quando oculto e ignorar respostas de Workspace/visão anterior. Não manter polling
permanente apenas porque um valor é nulo ou sigiloso, nem criar heartbeat de status
que acorde o backend. A política geral de cold start/retries/SSE e demais polls do
aplicativo permanece na #168; esta regra limita os requests novos da #162.

O state técnico deve ser renderizado junto da unidade afetada, sem uma página de fila.
Troca manual de Editais/Atas não chama prepare-base nem busca remota.

#### 6. @ata é alias de busca, não uma nova identidade conversacional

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

#### 7. Apresentação e preferências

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

### Sequência executável na mesma issue/branch

0. Preparação: usar a branch dedicada com e977ee4 e referência de UX incluídos;
   preservar o worktree sujo do protótipo. Reconciliar/incluir ecbb11d/efd0a07 antes
   da Etapa 2. Não mergear main por esta etapa.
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

### Seams e verificação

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
- Atualização automática do browser para em idle_complete/idle_deferred e quando
  oculto; a leitura não acorda o coordenador nem reacende um ciclo de polling.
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

### Fora de escopo e conclusão

Sem segunda identidade de candidato, novo harness, backend de Benchmarking, relatório
novo, processamento de itens da ata por LLM, redesign geral de Início/Configurações,
novas quotas PNCP, Redis, fila durável, banco de atas independente, novos providers ou
mudanças de infraestrutura.

#162 estará concluída quando o fluxo real satisfizer critérios e revisões cumulativas,
não quando esta spec for publicada. O protótipo continua evidência visual; seus títulos
e preços demonstrativos não são dados PNCP confirmados.
