# Planejamento mestre de UX

`status`: HISTÓRICO — CONCLUÍDO no escopo UX entregue; planejamento ativo encerrado

`atualizado_em`: 2026-11-17

## Encerramento — 2026-11-17

O usuário confirmou o encerramento da auditoria, do planejamento de Início e
Configurações e da integração do Workspace. Este documento permanece no mesmo
caminho para preservar referências, como histórico da evolução da UX. Os
checkpoints abaixo, incluindo pendências de integração local e de aceite,
descrevem seus respectivos momentos e não constituem uma fila atual de trabalho.

Por determinação do usuário, em divergências com este plano prevalecem as
decisões materializadas nos commits entregues. Entre as entregas que atualizam
este histórico:

- `07d53d9`: consolidação de painéis documentais, navegação Ata → contratação,
  itens confirmados e abertura do chat conforme Configurações;
- `a72bfa6`: consolidação da Início, importação de itens e revisão contínua no
  mesmo formulário, superando a apresentação anterior em duas telas;
- `be90d09`: apresentação da base confirmada de Benchmarking.

A confirmação e o registro da primeira base ao trocar Pesquisa de Preços /
Benchmarking (antigo T10) ficam como funcionalidade futura: `07d53d9` adiou
explicitamente esse comportamento, e a implementação conferida realiza a troca
direta. A pendência não reabre o escopo UX entregue. Expansão remota (#130),
inteligência de Benchmarking (#100) e revisão sucessora do referencial seguem
suas trilhas próprias; este histórico não determina seu status atual.

Para retomar trabalho de produto, consultar o handoff atual e as specs pertinentes.
Este encerramento não acrescenta validações técnicas ou aceites individuais aos
registros históricos abaixo.

---

## Histórico preservado

**Fechamento da integração — 2026-11-04:** a branch
`codex/issue-172-ux-finalization` deriva da versão publicada de
`codex/home-intake-docs-statistics` e foi rebaseada sobre `origin/main` em
`4ca282e`, incorporando #180 (reinterpretação) e #178/#181 (ata → contratação).
O indicador visual aprovado do Normal/CleanPNCP foi preservado. O conflito do
handoff reuniu os registros das duas entregas e do indicador. As alterações
locais sem commit dos worktrees anteriores conservam sua própria trilha.

**Itens da Pesquisa de Preços:** o painel esquerdo agora lê
`GET /workspace/{id}/entry-reference`, a projeção já existente da revisão
confirmada ativa. Exibe descrição, unidade, quantidade quando informada,
especificação e a indicação explícita de item fora da pesquisa. Inspecionar um
item apenas abre seus detalhes; não filtra nem exclui contratações. A lista não
inventa preços/estatísticas por item. Workspaces sem entrada estruturada mostram
a indisponibilidade dos itens e os termos legados disponíveis, sem transformar
texto de query em um item. Falhas têm retry; troca de Workspace/revisão cancela
e descarta a resposta antiga. Dados de critérios ainda em edição não substituem
essa base confirmada.

**Abertura do chat — DECIDIDO em 2026-11-04:** manter a preferência persistida em
Configurações e remover os controles temporários de troca do layout no Workspace
(menu de ações e botão de fixar/desafixar do chat). O chat segue Configurações,
inclusive ao retornar ou trocar de Workspace; no mobile mantém sua adaptação
para bottom sheet. Esta decisão substitui os registros antigos de override de
sessão abaixo.

**Aceite informado pelo usuário em 2026-11-04:** as transições entre Início,
Workspace e Configurações foram testadas e aprovadas (T08). Isso não concede
automaticamente aceite a cada efeito interno. O usuário ainda não testou aumento
do Workspace, revisão posterior do Research Referential, troca Preços →
Benchmarking e início diretamente em Benchmarking. Smoke do Maestro com sessão
real, foco/scroll e avaliação dos tempos dos efeitos restantes podem ser feitos
no Railway DEV após publicar esta branch.

**Auditoria final de disponibilidade — 2026-11-04:** não são todos os percursos
apenas validação pendente. A expansão remota ainda depende da #130; a UX de
revisão sucessora do Research Referential não foi implementada e continua fora
do recorte da Início, aguardando definição de fluxo em trilha própria. A primeira
configuração ao trocar Preços/Benchmarking é uma **falta de implementação da #172
(T10)**: o seletor hoje troca a capacidade diretamente, sem confirmar e registrar
sua base inicial. A criação diretamente em Benchmarking já existe, mas precisa
do teste real do usuário; conteúdo analítico/evidências continua na #100. T17 não
exige novo leitor interno: fontes externas abrem em nova aba e o retorno deve
ser validado nas superfícies existentes. Ver
[parecer e encaminhamentos](ux_completion_audit_2026-11-04.md).

Validação desta rodada: 407 testes frontend e 9 E2Es (Configurações e painel de
itens em Normal/CleanPNCP, 1440/320 px, teclado e movimento reduzido) passaram;
build e lint passaram, com avisos preexistentes. Os testes de navegador usam
somente APIs interceptadas; não escrevem no banco do usuário.

**#180 — correção do percurso de revisão da Início (2026-11-03; integrada à main pela PR #182 em 2026-11-04):** após
editar o objeto, **Reinterpretar alterações** oferece uma ação explícita sem
exigir texto adicional. **Pedir ajuste** também envia a proposta editada no turno
AGY, sem o salvamento prévio que bloqueava os termos antigos. A proposta só é
substituída ao sucesso; falhas conservam edições/instrução e a proteção da
confirmação permanece. Branch `codex/issue-180-home-preparation`; ver checkpoint
e validações no handoff canônico. Isso corrige T04, sem marcar como aprovados
todos os efeitos da Início nem absorver a fidelidade documental da #177.

**Exceção explícita para CleanPNCP — 2026-11-01:** por novo pedido do usuário,
compartilhar somente o tema das quatro abas de detalhes do Normal (fundo, nomes e
contadores 13 px, divisória fina), a fonte do contexto lateral e acrescentar bordas
superior/inferior ao painel lateral CleanPNCP. As demais aparências continuam
independentes. Este pedido supera a exclusividade desses dois estilos nas notas
anteriores; aceite visual pendente.

**Correções locais do Normal — 2026-11-01:** contexto lateral usa a fonte Raleway
do app em vez do Arial padrão do botão. Divisória entre abas e cabeçalho dos itens
usa borda fina, não sombra: esta alternava entre um e dois pixels no Firefox com
escala 125%, conforme a posição da contratação. Altura das abas, sublinhado ativo,
Ctrl e CleanPNCP preservados; regressões incluem leitura dos pixels renderizados.
Aceite visual continua pendente.

**Aparências independentes — DECIDIDO em 2026-10-31:** Normal e CleanPNCP mantêm
regras visuais independentes; uma alteração não se propaga à outra sem solicitação
explícita. Nesta rodada apenas Normal recebe o tema do cabeçalho de Itens nas quatro
abas (nomes/contadores 13 px), união visual do card ao detalhe abaixo, retirada do
destaque azul/badge de detalhe aberto e remoção da sombra que escurecia o intervalo
entre cards. O verde da multisseleção Ctrl é preservado. Disposição lateral não é
fundida ao card. Verificação: 48 testes de componentes, 22 E2Es de aparência/rolagem,
build e comparação de estilos CleanPNCP antes/depois passaram; aceite visual pendente.

**Correção do tema de Início/Configurações — 2026-10-17:** o cabeçalho antigo dessas
duas telas foi substituído pela marca LICITA.IA e navegação plana compartilhada com
o Workspace. A Home recupera o fundo #eef2f5, largura/margens e grade de três
Workspaces recentes do protótipo (uma coluna até 760px). O fundo de Configurações
já correspondia ao seu protótipo e foi preservado. Verificação Chromium com APIs
interceptadas compara 320/390/540/760/1080/1440px; inclui navegação com Workspace
aberto e conferência de regressão do Workspace. Aceite visual segue pendente.
O isolamento inicial de uploads/estatísticas foi encerrado por autorização do usuário
em 2026-10-17: os sete commits da branch filha foram integrados à #172, preservando
também as correções locais de Workspace/PNCP que ainda não haviam sido publicadas.

**Nova rodada após validação do usuário — 2026-10-17:** abertura dos painéis exige
ativação por clique/teclado e a transição passa de 180 para 360 ms. Durante carregamento
de outro Workspace, a superfície anterior e seus painéis são desmontados; detalhes e
requisições antigas são invalidados. A barra de navegação mobile ocupa uma linha de
48 px; a busca expande ao receber foco e os filtros continuam no menu de ações.
O recolhimento libera toda a altura, inclusive a borda. O fundo Normal, nas margens
e entre cards, usa #eef2f5 como a Home. O problema de fidelidade do agente ao PDF
foi separado na [#177](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/177).
Validação final da rodada: 370 testes frontend, 29 E2Es interceptados e 34 testes
backend focados passaram. As quatro abas de detalhes permanecem legíveis desde
320 px; os utilitários têm linha própria no mobile. Tabela conserva deslocamento
horizontal e deixa passar o gesto vertical; o detalhe lateral encaminha wheel nos
limites para a lista. Resposta PNCP 204 é coleção vazia e uma nova abertura atualiza
falhas anteriores, preservando alertas de falhas reais. Aceite visual segue pendente.

**Continuação funcional da Início + estatísticas — 2026-10-17:** a branch
`codex/home-intake-docs-statistics` habilita o percurso real de documentos na Home sobre
o backend #174. Texto e arquivos continuam complementares; botão **Anexar** e
drag-and-drop convergem no mesmo pipeline de upload, com múltiplos arquivos, estado por
fonte, cobertura parcial, falha parcial preservando as demais entradas, retry, remoção e
reinterpretação quando as fontes mudam. A confirmação permanece bloqueada enquanto houver
fonte não pronta. Pesquisa de Preços passa a exibir estatísticas da lista visível de
Editais — amostra, média, mediana, mínimo e máximo — preferindo valor homologado e usando
estimado quando não houver homologado, excluindo sigilosos/sem valor. Essa leitura é
explicitamente heurística da lista visível, não comprovação de comparabilidade. Atas não
herdam valor da contratação vinculada para fabricar estatística. Benchmarking continua sem
inventar conteúdo de backend ainda inexistente. Os checkpoints abaixo que dizem que upload
estava desabilitado ou estatísticas estavam vazias são históricos do estado anterior.
O fechamento deste recorte adiciona alvos móveis de pelo menos 44 px para anexar/retry/remover,
o mini-mapa simples de distribuição aprovado e faz a estatística seguir exatamente os Editais
renderizados quando a lente **Recém-adicionados** é ativada. A suíte frontend passou 364/364,
build passou e lint terminou apenas com avisos preexistentes; aceite visual segue pendente.

**Correção de fidelidade do Workspace — 2026-10-17:** a primeira integração React
preservou funções, mas divergiu da composição aprovada. A correção substitui barras
redundantes por uma barra contextual compacta, coloca o título no cabeçalho, aplica
ações discretas aos cards Normal/CleanPNCP e reproduz painéis, detalhes e composição
móvel. O detalhe abaixo acompanha o card selecionado; o lateral mantém pelo menos
560px, contexto clicável e valores reais. Editais e Atas compartilham a linguagem
visual; Preços e Benchmarking permanecem no mesmo Workspace. Conteúdo sem backend
permanece explicitamente indisponível. O Maestro real foi preservado.
Ver [auditoria e evidências](workspace_visual_parity_audit_2026-10-17.md).
As verificações anteriores de backend abaixo são históricas da integração; esta
rodada alterou frontend e não repetiu nem ampliou sua validação de domínio.

`hub`: `codex://threads/01a0d019-4fd7-72a3-8b10-d183c3c1d6be`

**Direção de execução atual — DECIDIDO em 2026-10-15:** integrar todas as telas e
estados aprovados dos protótipos e seus efeitos/transições, mesmo quando uma superfície
ainda não tiver backend funcional. A implementação visual deixa de depender da entrega
de cada painel de domínio. Na Início, somente entrada textual estará habilitada no
percurso real; após o OK, haverá um atalho da entrada à confirmação final/criação do
Workspace. Os demais estados visuais também serão implementados. O agente preparatório
e os contratos existentes da #174 devem ser inspecionados e reutilizados conforme o
percurso, sem presumir que estejam ausentes.

No Workspace de Preços, construir os painéis aprovados; onde a lista estruturada de
itens/estatísticas ainda não puder ser alimentada, aceitar vazio ou indicação curta da
indisponibilidade. As consultas textuais reais podem ser exibidas como consultas,
sem representá-las como itens com preços. No Benchmarking, implementar as superfícies
laterais e a seção de pergunta acima dos candidatos, mantendo vazio/placeholder onde
faltarem funções. Trocar Preços/Benchmarking no mesmo Workspace, preservando seleções;
o usuário prefere a mesma URL e delega a solução de roteamento. Reproduzir menus,
filtros, indicadores de disponibilidade dos modelos, seleção de contratação, detalhes,
painéis, Editais/Atas e layouts Normal/CleanPNCP, desktop/mobile, com o Maestro real.

Todo controle/transição visível aprovado entra no inventário de execução; efeitos de
seleção da contratação são prioridade. Comentários próximos aos stubs devem identificar
a função pendente, arquivo/página de referência e instrução de remoção ao conectar o
backend. O usuário autorizou essas indicações técnicas no código. O recorte não exige
implementar estatística ou backend de Benchmarking para preencher os painéis.

**Auditoria e base — concluídas:** o
[parecer de prontidão](ux_integration_readiness_audit_2026-10-15.md) não encontrou
decisões de produto bloqueantes. O
[manifesto de fontes](ux_prototype_source_manifest_2026-10-15.md) confirma todos os
entrypoints e assets aprovados disponíveis. Os originais do HUB em `6ec8` são referência;
o manifesto distingue ajustes mais recentes e helpers exclusivos do protótipo.
O usuário autorizou execução completa e criou-se o goal de integração. A branch foi
reconciliada com `origin/main`/PR #176 (#174) no merge `a3dbbc4`, preservando a base
local. As fatias de Configurações, navegação, Workspace, Maestro, detalhes de candidatos,
Início e a notificação de falha de hidratação foram incorporadas em commits locais. A
suíte frontend completa passou 326/326; build passou e lint terminou com avisos preexistentes. Os E2Es
Chromium exercitou os dois modos da Início contra as APIs #174 reais locais, SQLite
descartável e agente/waker determinísticos, criando e abrindo Workspace sem provider ou
PNCP real; browser smoke cobriu responsividade e efeitos isolados. Ainda não é validação
com PostgreSQL/AGY reais, cobertura de todas as interações nem aceite visual. Um browser
E2E recente confirmou a saída animada e o cancelamento seguro do diálogo de custos oficiais
na revisão de Preços; testes unitários cobrem Escape, movimento reduzido imediato e o
bypass da View Transition sem impedir navegação. O `ReportModal` do Workspace tem saída
animada e caminho imediato sob movimento reduzido, cobertos por teste unitário; o E2E da
Home fixa `no-preference` para verificar a animação CSS e o cancelamento seguro. O detalhe
do candidato anima entrada e fechamento, preserva o conteúdo até o fim, retorna foco e não
espera quando movimento é reduzido; testes unitários cobrem Escape/botão e estado, e um E2E
Chromium isolado confirmou ambas as animações CSS no Workspace.
O menu Ações do Workspace também sai com animação em Escape/seleção/clique externo,
retorna foco ao acionador e respeita movimento reduzido; há E2E de CSS e foco.
O trilho lateral também preserva o conteúdo durante a saída e fecha imediatamente com
  movimento reduzido; três testes unitários e um E2E verificam o comportamento. O aviso global
  também tem E2E da entrada/saída, com estado de falha comunicado e remoção animada. A suíte
  inclui troca Preços ↔ Benchmarking sem remontar a fila nem perder o detalhe selecionado,
  multisseleção separada do detalhe e projeção da Ata no pai canônico. Controles de seleção/
  remoção foram medidos com alvos ≥44 px em 390 e 320 px; o aceite visual permanece pendente.
O build mantém o aviso de chunk acima de 500 kB.

Implementação foi dividida em fatias de ownership: Configurações, shell de Workspace,
cartões/detalhes, Maestro, avisos globais e Home estão commitados nesta branch. Os
protótipos e todos os artefatos `.scratch` foram preservados.

**Sequência de execução atual:**

Os gates anteriores de backend de painéis, smoke isolado ou aceite visual de uma tela
antes de trabalhar nas demais não paralisam este recorte. Smoke/regressões continuam
obrigatórios na verificação técnica; efeitos aguardando aceite visual serão entregues
em uma lista finita, sem o agente inventar aprovação ou esperar indefinidamente.

1. **Concluído:** reconciliar a branch de integração com #174 sem descartar arquivos;
   alinhar handoff e a ordem atual de UX. A migração veio da main, e os protótipos foram
   preservados.
2. **Implementado localmente:** navegação, estado compartilhado e shell de Workspace.
   Preços/Benchmarking usam o mesmo Workspace e mantêm seleção, detalhe e conversa;
   painéis ainda sem backend usam estados vazios/placeholder. Em Pesquisa de Preços, o
   painel estatístico já resume honestamente a lista visível de Editais.
3. **Implementado localmente:** Configurações e Início. A entrada real da Home aceita
   texto e documentos pelo botão Anexar ou drag-and-drop, usando o pipeline #174 com
   estados reais por arquivo, cobertura, falha parcial, retry e remoção. A Home usa o
   backend #174 para preparar, revisar/iterar e confirmar, sem inventar conteúdo.
   Confirmação final e abertura do
   Workspace foram exercitadas contra uma instância isolada compatível com #174, usando
   SQLite descartável e agente/waker determinísticos, sem provider ou PNCP reais.
4. **Implementado localmente:** Workspace compartilhado, Editais/Atas, Normal/CleanPNCP,
   detalhe abaixo/lateral, seleção, menus e Maestro real. Preços tem painel esquerdo e
   direito; Benchmarking tem painel esquerdo e pergunta acima dos candidatos, com
   conteúdo funcional futuro vazio/placeholder.
5. **Pronto para validação visual:** as regressões técnicas, revisão cumulativa e browser
   checks previstos para esta integração foram concluídos. O próximo gate é demonstrar os
   efeitos e coletar aceite visual do usuário. A matriz do parecer detalha também toolbar ao rolar,
   pin/clique externo, swipe/scrim, long-press com cancelamento ao rolar, retorno ao
   card, reader de Benchmarking e estados assíncronos. Não afirmar cobertura desses
   gestos só por a shell estar integrada.

**Gate técnico final — 2026-10-16:** depois das revisões cumulativas Spec e Standards,
os findings concretos foram corrigidos até `f26f776`/`e6b6049`. A suíte frontend
passou **326/326**, build e lint passaram, e 18 regressões backend diretamente ligadas às
correções finais passaram. A suíte backend completa executou **1.154 passes e 10 skips**;
um teste de retry do Router falhou em cada corrida completa, com sintomas diferentes no
mesmo harness HTTP local. O arquivo de teste e `RouterLLM` estão fora do diff #172; o
caso serial foi repetido 10 vezes e oscilou entre 6 passes e 4 falhas, caracterizando a
flake ambiental já isolada. `compileall`, Alembic head e diff-check passaram. Esse
ruído de harness não reabre a integração UX. O aceite visual do usuário continua sendo
o único gate desta etapa.

**Objetivo preparado:** integrar todas as superfícies/estados/controles e animações
aprovados ao app real, conforme matriz e critérios do parecer, preservando funções e
trabalho local; entrada real apenas textual, um Workspace entre capacidades e painéis
futuros honestamente vazios. A conclusão técnica exige testes apropriados, lint/build,
verificação real em browser e cobertura rastreável por cenário. Aceite visual só é
registrado quando o usuário o der. O texto completo do goal está na seção 7 do parecer;
está em execução neste goal; a conclusão técnica exige os testes e validação real em
browser descritos acima.

**Checkpoint anterior — 2026-10-16 (antes do E2E local #174):** as fatias de Configurações, shell Workspace, Maestro,
cartões/detalhes e avisos foram incorporadas em commits locais (`34bc70d`, `607c79f`,
`0d37b07`, `22f1021`, além dos commits de navegação/aviso listados no histórico). O commit
`848d222` integra a Home e o aviso acionado quando a hidratação da contratação-pai falha.
Home usa texto + APIs #174, possui revisão de Pesquisa de
Preços/Benchmarking, iteração, confirmação e abertura do Workspace; upload fica
explicitamente desabilitado. O switch Preços/Benchmarking preserva o mesmo Workspace;
painéis sem backend ficam vazios/identificados, não simulam resultados.

A suíte frontend completa passou **273/273** naquele checkpoint; `npm run build`, lint focalizado e
`git diff --check` passaram. Browser smoke com transporte/API determinísticos verificou
o fluxo Home até revisão, layout desktop/mobile de 390 px, animação da pasta, aviso
global e `prefers-reduced-motion`; Chromium isolado também cobriu transições de detalhe.
O backend ativo na porta 8000 não anunciava a rota `/api/entry-preparations` no
OpenAPI. Ele não foi reiniciado nem substituído. Essa limitação foi superada para a
validação local pela instância isolada registrada no handoff atual; PostgreSQL/AGY reais
e aceite visual continuam pendentes. Todos os protótipos e `.scratch` foram preservados.

**Checkpoint histórico — 2026-10-15:** motion local de Configurações implementado para
controles, teste/salvamento, feedback, disclosures e entrada do diálogo de provider.
`ConfigPage.test.jsx` passou (9 testes), o build passou e o lint terminou sem erros,
com avisos existentes. O preview/aceite visual ainda está pendente, portanto A05,
A10, A11 e T20 estão parciais no checklist, não concluídos. Os efeitos usam estados
reais; nada foi acrescentado às transições entre rotas. A preferência de abertura e o
smoke check com Workspace real continuam registrados abaixo.

**Checkpoint — 2026-10-14:** a #174 (backend da Início) foi concluída e
integrada à `main` pelo [PR #176](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/pull/176),
merge `4a8fb21a22708b138c680ec09096c6d05bfbf987`; os checks de backend e frontend
passaram e a issue foi fechada. O deploy manual no Railway DEV foi confirmado como
bem-sucedido, incluindo a execução das migrações. O workflow automático pós-merge do
GitHub teve uma tentativa separada que falhou por `RAILWAY_TOKEN` inválido/vazio; isso
não desfaz o deploy DEV confirmado. A dependência de backend da jornada Início está
resolvida para a integração visual. Os escopos residuais de #107, #130, #134, #141,
#168 e as demais fases da #172 permanecem abertos.

Antes de continuar a #172, o usuário pediu verificar a completude deste plano.
A [auditoria de integração](ux_master_plan_audit_2026-10-12.md) distingue correções
documentais, dependências funcionais e decisões ainda necessárias. O worktree local
usa a branch codex/ux-integration-172 sobre esse main. A baseline visual de
Configurações foi integrada no commit local 91d74ae; o texto de `Exibir raciocínio`
foi corrigido depois e conferido com a aplicação rodando. A verificação encontrou que
a preferência de abertura não chegava ao chat no Workspace; a correção local já foi
feita e passou em 73 testes focados (seis arquivos). A suíte usa um runtime Maestro
fake; ainda não foi feito smoke check com Workspace real. Nenhum Workspace foi criado
para isso, evitando disparar descoberta PNCP sem necessidade. Este plano,
o inventário de motion e as três auditorias
de continuidade de setembro foram preservados nessa branch: existiam apenas no
checkout local do HUB e não estavam versionados no main usado como base.

**Checkpoint histórico — 2026-10-10 (concluído):** a UX e a implementação de
Editais/Atas foram integradas à `main` pelo PR #173; a [#162](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/162)
está fechada. A entrega incluiu cards/arquivos, PNCP, contratação-pai, hidratação,
tratamento de falha, ordenação e contexto do Maestro. A spec
[`workspace_browser_editais_atas_spec.md`](../architecture/workspace_browser_editais_atas_spec.md)
e as issues relacionadas registram o que foi coberto e os escopos residuais; #162
não é uma etapa pendente da integração ampla. Refinamentos de Benchmarking continuam
separados e dependentes do backend da #100.

**Decisão de Benchmarking — 2026-10-08:** MVP de Benchmarking orientado a uma pergunta
aprovado; sua UX será implementada depois. Agora, os painéis de acompanhamento de
Benchmarking ficam em branco. O registro completo de passos, exemplos, prompts e evals
está em [`benchmarking_question_mvp.md`](../architecture/benchmarking_question_mvp.md).
Esta decisão tem precedência sobre as indicações anteriores de exibição imediata de
perguntas/Achados nesses painéis.

**Checkpoint histórico — 2026-10-10 (superado):** fases da integração registradas na issue
[#172](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/172).
Naquele checkpoint, somente a baseline de Configurações havia sido integrada. O estado
atual é o checkpoint de 2026-11-04 no topo: Início e Workspace também foram integrados;
seguem pendentes as validações reais individualizadas. A preferência de Configurações
determina o local do chat; controles de override do Workspace foram retirados por
decisão do usuário em 2026-11-04. A #172
acompanha integração e animações na mesma entrega por tela e incorpora os requisitos
aplicáveis da #139, que é substituída e fechada por transferência de escopo, sem afirmar
implementação concluída. #162 e backend de Benchmarking da #100 conservam seus escopos.
Inclui integrar o Maestro real (pill dinâmico, painel lateral no
desktop e drawer/bottom sheet no mobile), além das transições entre telas e da
notificação temporária de falha na navegação Ata → contratação-pai. Essa notificação
será transitória, enquanto o motivo e o retry continuam acessíveis na visão Atas.

**Motion integrado — DECIDIDO em 2026-10-10:** listar agora transições entre
estados/telas e animações dentro das telas; demonstrar e aprovar/reprovar cada efeito
com o usuário durante a implementação incremental. O inventário completo está em
[`ux_motion_inventory.md`](ux_motion_inventory.md), IDs T01–T20 e A01–A12, também
incorporado ao corpo da #172. O tracker executável por tela está em
[`ux_motion_implementation_checklist.md`](ux_motion_implementation_checklist.md).
A animação de pasta/folhas/difusão da economicidade e a
rodinha girando com texto são referências aprovadas. O aviso descendente é um padrão
geral de status do app, incluindo falha de hidratação da contratação-pai. Duração,
curva, intensidade e demais efeitos aguardam demonstração visual. A #162 e o backend
da Início (#174) estão concluídos. A baseline visual de Configurações já foi integrada
localmente; a preferência de abertura foi corrigida e passou em teste automatizado,
mas a validação do Maestro real segue pendente. Para Configurações, T08
(navegação/continuidade), A05 (estados de interação dos seletores) e A10 (feedback de
seleção, teste e falha) são aplicáveis,
mas nenhum efeito novo desses itens foi implementado no commit visual 91d74ae. Em
2026-10-15, uma rodada local adicionou transições para seleção/pressão de controles,
feedback de teste/salvamento, disclosures animados e entrada de resultados/diálogo;
o checklist registra o recorte. As regras básicas de hover/foco, animação do switch e
spinner do AGY que já existiam antes não contam como motion novo da #172. As animações
novas ainda precisam de preview e aceite visual. Isso não antecipa os contratos dos
painéis estatísticos ou do Benchmarking.

**Backend da Início — concluído em 2026-10-13 (#174):** a
[#174](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/174)
é filha da #172. Sua implementação foi integrada pelo PR #176 e validada em DEV.
As decisões de produto permanecem: unidade obrigatória, quantidade opcional sem total
quando ausente e descarte da conversa somente após criação bem-sucedida, preservando
base/fontes. A [spec técnica](../architecture/home_intake_backend_spec.md) documenta
o contrato entregue; a #172 cobre a jornada visual e suas transições. A #104, fechada
sob o mapa #98, entregou o mecanismo de revisões do
Research Referential, mas seu fechamento não comprova interpretação pré-Workspace,
upload ou confirmação de uma lista de itens. A #7 trata de perguntas proativas;
não é a implementação dessa entrada. O
[recorte de preparação](../architecture/home_intake_backend_preparation.md)
preserva o histórico de reuso, decisões e gates que foram fechados. Ele está
supersedido como plano executável pela spec técnica atual da #174.

**Agente da Início — DECIDIDO em 2026-10-12:** usar AGY SDK em conversa própria,
separada do Maestro, para ler/cruzar arquivos e iterar com o usuário até uma proposta
JSON estruturada aprovada. A interface de teste do percurso foi aprovada neste fork;
não pedir nova aprovação técnica. Manter apenas o JSON atual, sem várias revisões de rascunho
nem infraestrutura própria de retomada durável. A rev-01 é criada somente com a
confirmação final e o Workspace. A conversa será descartada após criação bem-sucedida,
preservando base/fontes e o trabalho para retry se houver falha. Revisão posterior rev-01 →
rev-02 não é a preparação da Início e sua tela/fluxo UX permanece fora desta entrega.

Este documento é o índice central do planejamento UX do produto. Ele registra a
sequência de trabalho, decisões transversais, pendências e as fontes que possuem o
detalhe. Não substitui `CONTEXT.md`, ADRs ou specs de comportamento.

## Fontes atuais

**Direção final de reuso documental — 2026-10-12:** a #174 somente reutiliza o
comportamento documental/agêntico existente, sem alterar código do Maestro ou
completar um leitor compartilhado. Limites atuais valem na Início com aviso/lacunas
de cobertura parcial; melhorias de formatos/faixas/contexto ficam em issues do
Maestro. Supersede a proposta de completá-las dentro da #174. #70/ADR-008 e
#148/#94 são antecedentes; #62/#63 continuam estratégias futuras.

- `docs/architecture/home_intake_backend_spec.md` — spec executável do backend #174,
  agente AGY preparatório, JSON atual, confirmação atômica e descoberta progressiva;
  três fatias TDD, sem implementar a UI ou a revisão posterior do referencial;

- `docs/roadmap/ux_master_plan_audit_2026-10-12.md` — auditoria de completude para a
  integração #172 sobre main após o PR #173, com evidência, correções e gates por tela;

- `docs/architecture/benchmarking_question_mvp.md` — direção de produto/UX aprovada
  em 2026-10-08: cinco passos, exemplo de resposta, trabalho futuro de prompts/evals e
  adiamento da UX de Benchmarking; ainda não é especificação de engenharia executável;

- `docs/roadmap/procurement_product_notebook.md` — memória de produto, prática e UX,
  com status explícito para cada conhecimento;
- handoff do fork paralelo de prototipação do Workspace — fonte de fechamento já
  incorporada ao planejamento e ao caderno de produto; o arquivo original não está
  materializado neste checkout e não é necessário para reconstruir as decisões;
- `docs/roadmap/ux_conversation_audit_index_2026-09-26.md` — índice cronológico da
  Passagem 0.1, com 283 mensagens recuperadas e lacunas explicitadas;
- `docs/roadmap/ux_compatibility_audit_2026-09-26.md` — matriz da Passagem 2,
  compatibilizando conversa, fontes canônicas e as 31 issues abertas;
- `docs/roadmap/ux_messages_1_100_audit.md` — auditoria narrativa das primeiras 100
  mensagens, preservando motivações, inflexões e incertezas que a matriz não mostra;
- `docs/adr/ADR-016-workspace-first-adaptive-maestro-interaction.md` — invariantes
  canônicos da interação Workspace/Maestro;
- `CONTEXT.md` — terminologia canônica;
- história completa do HUB acima — fonte primária para a auditoria de continuidade.

## Como as decisões de UX serão conduzidas

Este HUB planeja a experiência do usuário. Ele não deve usar uma discussão de página
para especificar silenciosamente novas features, metodologia de domínio ou detalhes de
implementação.

Cada decisão começa com um pequeno pacote de contexto:

1. cenário concreto do usuário;
2. comportamento atual e problema observado;
3. decisões anteriores que limitam as opções;
4. por que o ponto continua aberto;
5. opções e efeitos perceptíveis para o usuário;
6. uma decisão por vez, com registro de `DECIDIDO`, `HIPÓTESE`, `PENDENTE` ou
   `SUPERADO` e referência à origem.

Matrizes servem para cobertura e rastreabilidade. A discussão usa narrativa e cenários
para que uma decisão não apareça sem o raciocínio que a tornou necessária.

## Sequência revisada do planejamento UX

Esta numeração registra a sequência de planejamento/prototipação já realizada.
Não é a ordem de execução atual da #172. A integração local avançou por Configurações,
Início e Workspace compartilhado; resta validação runtime ponta a ponta, revisão visual
e eventuais correções. Conteúdo funcional de Benchmarking continua condicionado à #100,
enquanto sua shell vazia aprovada e a navegação comum estão integradas localmente.

### Preparação de integração #172 — auditoria de completude de 2026-10-12

O relatório de auditoria é a lista de pendências para preparar cada fatia. Ele não
reespecifica domínio nem reabre telas aprovadas. Antes de implementar cada tela:

- conferir o protótipo local final e o código real de main, incluindo diferenças
  não publicadas de tipografia/hover; preservar os originais;
- mapear cada controle a estado, dado e ação reais, e identificar as dependências
  funcionais ausentes antes de apresentá-lo como funcionando;
- registrar as transições T e animações A aplicáveis e demonstrar cada efeito;
- preservar rascunhos, leitura, foco e scroll ao navegar e tratar respostas atrasadas;
- registrar o que foi aprovado visualmente, integrado em código e comprovado em
  runtime como estados distintos.

Configurações possui controles reais de aparência e posição do detalhe entregues pela
#162, além de gerenciamento de modelos. O backend #174 fornece a preparação textual,
revisão e confirmação da Início; upload fica intencionalmente desabilitado no percurso
integrado. A shell e o navegador compartilhados entre capacidades/projeções estão
integrados; conteúdos funcionais de perguntas de Benchmarking e mapa exploratório têm
dependências próprias.

### 0. Continuidade e contexto — concluída

**Objetivo:** recuperar a conversa, compatibilizar fontes e preservar as mudanças de
entendimento.

**Entregas:** índice de 283 mensagens, matriz de compatibilidade, auditoria narrativa
das mensagens 1–100 e confirmação de que a reconstrução 0.2 não é necessária agora.

**Gate de saída:** decisões atuais, evoluções, pontos stale e pendências conseguem ser
rastreados sem adivinhação. Gate atendido.

### 1. Princípios da experiência e jornada MVP — concluída

**Objetivo:** definir a experiência transversal antes de desenhar páginas isoladas.

**Contexto de partida:** o usuário mantém controle da exploração; o Maestro permanece
disponível sem sequestrar a navegação; Pesquisa de Preços e Benchmarking são
capacidades do mesmo Workspace; não há etapa obrigatória `Panorama PNCP`. Ao iniciar
um novo trabalho, porém, o usuário deve escolher explicitamente uma de duas tarefas:
`Pesquisa de Preços`, para pesquisa de preços estruturada, ou `Benchmarking`, para
qualquer outra dúvida analítica. O Maestro permanece acessível pelo pill nas duas
tarefas; conversar com ele não constitui um terceiro modo. Depois da escolha, o
usuário ainda permanece na Início e fornece a matéria-prima da pesquisa por texto
livre, objeto descrito ou um ou vários arquivos. A LLM interpreta essa entrada e
devolve uma base de pesquisa para revisão humana; somente após confirmação/correção o
Workspace é aberto e a aquisição PNCP pode usar essa base.

**Princípios fechados:** tarefa escolhida explicitamente; interpretação da LLM sempre
revisável; confirmação humana antes da aquisição; automatismos visíveis; exploração
direta independente do Maestro; falha isolada por entrada/unidade de trabalho; estado
preservado entre capacidades e retomadas.

**Cenários de saída aprovados:**

1. **Pesquisa de Preços por texto/objeto:** o usuário escolhe a tarefa, descreve um ou
   vários objetos, revisa itens, marcações SINAPI/EMOP e queries, confirma a base
   e entra no Workspace enquanto os candidatos chegam progressivamente.
2. **Pesquisa de Preços por documentos:** um ou vários arquivos produzem uma lista
   corrigível `Item | Descrição | Unidade | Quantidade`. Em obra/serviço misto, itens
   com SINAPI/EMOP seguem a referência própria e itens sem código entram na pesquisa
   PNCP individual.
3. **Benchmarking:** texto e documentos produzem um objeto/contexto resumido e
   confirmável. Pergunta ou objetivo aparece como `Pergunta ou objetivo (opcional)` quando já existe,
   mas não é requisito: sem pergunta clara, o Workspace começa por uma exploração geral do
   objeto. Recortes e propostas de exploração ficam para o Workspace. A confirmação
   inicia a aquisição PNCP e a formação do diretório de candidatos, mas não inicia
   automaticamente uma Investigation/análise de Benchmarking.
4. **Troca e retomada:** alternar capacidades preserva seus estados e o diretório comum
   de candidatos. A primeira entrada na capacidade ainda não configurada confirma sua
   base dentro do Workspace; reabrir restaura o trabalho sem repetir perguntas.
5. **Progresso, ausência e falha parcial:** arquivos e itens/perguntas progridem de
   forma independente; entradas válidas e resultados encontrados permanecem usáveis.
   Ausência de resultado é um resultado revisável, enquanto falha técnica oferece nova
   tentativa sem bloquear as demais pesquisas.

**Gate de saída:** atendido em 2026-09-27. Os cenários acima cobrem controle humano,
entradas aceitas, automatismos, primeiros retornos úteis, exploração PNCP e caminhos
dentro do Workspace. CATMAT/CATSER, estatística e detalhes visuais continuam fora do
gate quando não alteram essa jornada.

**Esclarecimentos de fechamento (2026-09-27):** itens SINAPI/EMOP ficam marcados como
outra trilha de referência e fora da pesquisa PNCP comum, sem aquisição automática da
tabela oficial nesta jornada; editar somente uma query PNCP muda a estratégia de
descoberta/proveniência e não revisa por si só o Research Referential; uma expansão
material proposta autonomamente pelo Maestro continua exigindo a decisão do usuário
prevista na ADR-004. Falha parcial entre queries permanece como semântica transversal
de execução/retentativa e não cria uma nova decisão de jornada para esta etapa.

### 2. Página Início — função, estados e linguagem visual

**Objetivo:** transformar a jornada aprovada em experiência da página Início.

**Contexto necessário:** resultado da etapa 1 e comportamento atual da Home. A página
não deve reduzir o produto a “Levantamento de Mercado”; deve tornar a escolha
obrigatória entre Pesquisa de Preços e Benchmarking simples e semanticamente clara.

**Baseline preservada (2026-09-27):** a Home atual foi copiada como artefato estático
em `.scratch/ux-prototype/home-baseline.html`, com CSS e JS próprios. O protótipo
anterior do Workspace permanece intacto em `.scratch/ux-prototype/index.html`. A
baseline reproduz o fluxo atual `Objeto → Âmbito → Criar Workspace → Recentes`, mas
não executa mutações reais. Ela existe para comparação visual e comportamental; não é
uma proposta de destino.

#### 2.1 Invariantes herdadas da etapa 1 — DECIDIDO

- O novo trabalho começa com uma escolha explícita entre `Pesquisa de Preços` e
  `Benchmarking`; Maestro não é terceiro modo.
- Depois da escolha, o usuário fornece matéria-prima por texto e/ou um ou vários
  arquivos. Texto e upload são complementares, não caminhos concorrentes.
- A LLM interpreta a entrada antes de existir o Workspace definitivo e devolve uma
  base revisável. Nada inferido é tratado como decisão do usuário antes da confirmação.
- Em Pesquisa de Preços, a confirmação inclui ao menos
  `Item | Descrição | Unidade | Quantidade`; itens com código SINAPI/EMOP informado
  ficam marcados e fora da busca PNCP comum. Não há escolha de classificação do objeto
  para liberar a Pesquisa de Preços.
- Em Benchmarking, a confirmação inclui objeto/contexto e fontes de entrada. Pergunta
  ou objetivo é preservado como intenção inicial quando informado, mas não bloqueia a
  criação. Sem pergunta, o trabalho começa exploratoriamente pelo objeto completo; a
  Início só pede correção adicional se não conseguir formar um objeto coerente.
- Queries PNCP são secundárias: ficam recolhidas em detalhamento progressivo, mas
  podem ser inspecionadas/editadas. A base semântica é o elemento principal.
- Confirmar a base também autoriza a aquisição PNCP. Não existe um segundo botão
  `Pesquisar`; o Workspace abre e os candidatos começam a chegar progressivamente.
- `Editais + Atas` continua sendo o default de aquisição. A restrição aprovada na
  revisão de Preços é a ação de economicidade de atas; não acrescentar por inferência
  um seletor genérico de fontes nem outra etapa obrigatória.
- Orientação teto/piso/faixa não pertence à Início.
- Falha de um arquivo não apaga texto nem outros arquivos válidos; falha de criação do
  Workspace não pode fazer o usuário perder a base já confirmada.

#### 2.2 Arquitetura de interação — DECIDIDO / ETAPA FECHADA

A Home deve se comportar como uma única tarefa progressiva, e não como um wizard de
várias páginas. O usuário continua vendo a mesma superfície enquanto ela avança por
quatro estados:

1. **Novo trabalho** — escolha obrigatória da tarefa e entrada por texto/arquivos.
2. **Interpretando** — entradas permanecem visíveis; cada arquivo mostra seu próprio
   estado; o restante da página não desaparece atrás de um loading genérico.
3. **Revisar entendimento** — a página mostra a revisão aprovada com Objeto primeiro,
   permite correções e revela Termos de busca apenas sob demanda.
4. **Confirmando** — confirmação cria o Workspace e navega imediatamente para ele; se
   a criação falhar, a confirmação e todas as correções permanecem na Home para retry.

Isso evita duas regressões possíveis: criar o Workspace cedo demais e transformar a
confirmação humana num modal desconectado da entrada original.

#### 2.3 Hierarquia visual — DECIDIDO / ETAPA FECHADA

**Topo da página.** Substituir o hero centrado e promocional por uma introdução curta
orientada à tarefa, por exemplo `Comece uma nova pesquisa`. A explicação deve dizer o
que o usuário consegue fazer, sem expor arquitetura de agentes ou vender a IA.

**Escolha da tarefa.** A Entrada usa **Composer Primeiro** em largura cheia. A escolha
obrigatória aparece como um controle segmentado de duas opções no rodapé do mesmo
compositor, depois do texto e da lista de arquivos, na faixa de Criar Workspace.
Esta posição final supersede a proposta inicial de colocá-lo acima da entrada:

- `Pesquisa de Preços` — pesquisar e estruturar referências de preço para itens;
- `Benchmarking` — comparar contratações, cláusulas, práticas e outras dúvidas.

Nenhuma fica selecionada por padrão: a decisão precisa ser consciente. O compositor
permanece visível e pode receber texto/arquivos antes da escolha, mas `Criar Workspace
→` só é habilitado depois que uma tarefa for selecionada e houver entrada válida.

**Entrada única.** Um compositor aceita texto livre e múltiplos arquivos no mesmo
bloco. O upload não deve competir visualmente com o textarea; `Anexar`
fica como ação secundária clara e a área aceita drag-and-drop. Cada arquivo vira uma
linha/chip com nome, estado textual e remoção/retry quando aplicável.

**Ação primária do primeiro estado.** Usar `Criar Workspace →`. Embora o botão tenha
esse nome, ele não cria um Workspace definitivo nem inicia a busca antes da revisão:
ele inicia a interpretação da entrada; o Workspace só é aberto após a confirmação da
base revisada.

**Revisão semântica.** Depois da análise, o mesmo bloco ganha o título
específico da revisão aprovada, com Objeto primeiro. A expressão inicial
`Como entendemos sua pesquisa` é histórico de copy, não um título a acrescentar.
A entrada original permanece acessível acima ou por
`Editar entrada`, para preservar causalidade entre o que foi fornecido e o que foi
inferido.

**Ações finais da revisão.** Em Preços, preservar a composição final com
economicidade de ata e Confirmar pesquisa ampla, inclusive pasta/folhas/difusão.
Em Benchmarking, preservar Confirmar e abrir Workspace. Ambas confirmam a base;
não acrescentar outro botão obrigatório Pesquisar nem transportar variantes antigas.

#### 2.4 Conteúdo da revisão por tarefa — DECIDIDO / ETAPA FECHADA

**Pesquisa de Preços**

- lista/tabela editável de itens com descrição, unidade e quantidade;
- adicionar/remover item sem precisar voltar à entrada bruta;
- itens SINAPI/EMOP identificados como outra trilha quando detectados, sem sugerir que
  toda a contratação saiu da Pesquisa de Preços;
- não há estado de `classificação incerta` nessa capacidade. A unidade confirmada é o
  item. Correspondências compostas encontradas depois — por exemplo, um item de
  referência correspondendo à soma de dois itens candidatos — pertencem às regras
  auditáveis de homogeneização no Workspace, não à Home;
- `Termos de busca` recolhido, contendo os termos editáveis; a origem ampla é Editais
  e Atas, sem acrescentar um seletor genérico de fontes à tabela;
- alteração da base semântica regenera queries e informa essa consequência antes da
  confirmação.

**Benchmarking**

- resumo editável do objeto/contexto compreendido, com a mesma linguagem visual da
  Revisão de Pesquisa de Preços;
- arquivos considerados, com falhas locais preservadas;
- `Pergunta ou objetivo (opcional)` discreto somente quando a entrada já contém pergunta
  ou objetivo;
- sem pergunta, affordance `Adicionar pergunta ou objetivo (opcional)` pode expandir um
  único campo rotulado `O que você quer descobrir?`; sem interação, o Workspace começa
  pela visão geral do objeto;
- não existem telas normais separadas para `início exploratório` ou `decisão de
  escopo`; são condições da mesma revisão, e dúvida bloqueante só aparece quando a LLM
  não consegue formar um objeto coerente para pesquisar;
- nenhuma configuração antecipada de metodologia: a lente holística, por frentes ou
  híbrida, assim como propostas de exploração, evolui no Workspace com o Maestro;
- termos de busca recolhidos e derivados do objeto/contexto, não da pergunta.

**Fronteira estrutura × conversa.** A Home usa formulário somente para o estado que
precisa ser confirmado e auditável: objeto/contexto, documentos e termos sob
detalhamento. Perguntas, propostas de exploração, recortes analíticos e metodologia
permanecem conversacionais com o Maestro no Workspace. Se essa conversa vier a propor
uma mudança material do objeto, a interface apresenta uma revisão compacta da mudança;
ela não mantém antecipadamente vários formulários abertos na Início.

#### 2.5 Workspaces recentes — DECIDIDO / ETAPA FECHADA

Recentes aparece na Entrada/primeiro uso abaixo da criação de novo trabalho e funciona
como retomada. Não acrescentá-lo às revisões; o protótipo final também o omite nos
estados Interpretando e Falha parcial. A identidade do card/linha passa a ser a contratação
ou necessidade de pesquisa, não a fonte de descoberta.

- substituir `N editais` por `N contratações` quando a contagem representar candidatos
  canônicos;
- não fixar `Pesquisa de Preços` ou `Benchmarking` como identidade permanente do
  Workspace, pois as capacidades são intercambiáveis;
- priorizar título, última atividade e contagem canônica; informações de origem/fonte
  ficam secundárias;
- primeiro uso mostra um empty state discreto em vez de um grande card competindo com
  o fluxo principal;
- ações destrutivas/gestão futura (incluindo a lixeira da #135) não entram no clique
  principal do card; se expostas aqui, devem viver em overflow secundário.

**Naming do Workspace — decisão do MVP:** não exigir um campo `Nome do Workspace`
na Home. Gerar um título curto a partir da base confirmada e manter renomeação como
gestão posterior. Pedir um nome antes de o usuário chegar ao valor do produto cria
trabalho administrativo sem melhorar a pesquisa.

#### 2.6 Fonte de aquisição PNCP e economicidade de atas — DECIDIDO / ETAPA FECHADA

`Editais + Atas` fica implícito no caminho principal. Usuários que já sabem que querem
restringir a fonte podem fazê-lo por uma ação secundária da revisão de Pesquisa de
Preços. A ação de economicidade de atas pertence exclusivamente a esse modo e deve
ser apresentada como opção final, separada da confirmação da tabela, com linguagem
curta e explicação contextual. Ela restringe a pesquisa inicial a atas vigentes/similares;
não constitui um terceiro modo, não aparece na revisão de Benchmarking e não deve
parecer que o usuário está trocando o objeto ou abandonando a pesquisa ampla.

No caminho amplo, a aquisição continua cobrindo Editais e Atas. A decisão de
economicidade não cria uma tela adicional nem altera o conjunto de itens confirmado;
ela apenas muda a fonte da pesquisa de preços iniciada no Workspace, mantendo a
possibilidade de o usuário revisar o resultado depois.

Isso preserva a capacidade atual sem repetir na Home três botões que parecem três modos
de produto diferentes.

#### 2.7 Estados que o protótipo da Home deve cobrir

1. primeiro uso, sem Workspaces recentes;
2. usuário recorrente, com Workspaces recentes;
3. tarefa ainda não escolhida;
4. Pesquisa de Preços por texto;
5. Pesquisa de Preços por múltiplos arquivos;
6. revisão única de Benchmarking com pergunta ou objetivo já informado;
7. a mesma revisão sem pergunta, expondo `Adicionar pergunta ou objetivo (opcional)` sem gate;
8. arquivo individual lendo, pronto e com falha recuperável;
9. revisão com múltiplos itens e correções;
10. exceção de interpretação em que a LLM não consegue formar um objeto coerente e
    precisa de correção humana antes de pesquisar;
11. queries/fontes recolhidas e expandidas;
12. criação do Workspace em progresso e falha recuperável;
13. desktop amplo, meia largura e mobile;
14. navegação completa por teclado e tecnologia assistiva.

#### 2.8 Regras responsivas e de acessibilidade — DECIDIDO / ETAPA FECHADA

- controle segmentado de modo, botões de upload, remoção e retry possuem rótulos reais
  e foco visível;
- estados de arquivo e erro usam texto/ícone, nunca somente cor;
- drag-and-drop sempre possui alternativa por botão de arquivo;
- touch targets no mobile têm pelo menos 44 × 44 px;
- a tabela de Pesquisa de Preços pode manter suas colunas em uma área horizontalmente
  rolável no mobile quando necessário, mas cabeçalho e células devem permanecer
  alinhados; o formulário de adicionar item não pode criar um segundo scroll horizontal;
- mudanças assíncronas relevantes usam anúncio `aria-live` sem despejar progresso
  ruidoso continuamente;
- a ação primária permanece única em cada estado;
- queries e opções avançadas permanecem recolhidas por padrão, inclusive no mobile.

#### 2.9 Composição visual escolhida — DECIDIDO / ETAPA FECHADA

- A Entrada usa **Composer Primeiro**; a alternativa de duas janelas/radio cards foi
  rejeitada por confundir a escolha da tarefa com a abertura de dois produtos.
- Composer Primeiro vale apenas para a Entrada. `Interpretando`, revisões, dúvidas de
  Benchmarking e erros usam toda a largura útil; não haverá coluna lateral permanente
  de entrada original ou Workspaces recentes comprimindo o conteúdo principal.
- Recentes permanece abaixo da Entrada; as revisões e estados de interpretação/erro
  preservam a composição final sem essa seção adicional.
- A Home adota a linguagem visual do protótipo do Workspace (`LICITA.IA`, densidade,
  cores, bordas e hierarquia PNCP), sem obrigação de preservar o tema da Home antiga.
- A baseline antiga continua separada apenas para comparação histórica.

#### 2.9.1 Revisão independente do protótipo — incorporada em 2026-09-27

Uma revisão crítica independente encontrou sete lacunas válidas no primeiro corte do
protótipo e a inspeção posterior encontrou uma oitava contradição. O protótipo foi
atualizado antes de qualquer decisão visual final:

- o estado `Interpretando` agora preserva texto/arquivos na tela e mostra progresso
  por entrada, sem loading genérico;
- a exploração de alternativas e a escolha de lente saíram da Início e pertencem ao
  Workspace; a revisão só bloqueia excepcionalmente quando não há objeto coerente para
  pesquisar;
- Benchmarking sem pergunta clara não recebe uma intenção inventada e também não é
  bloqueado: confirma o objeto/contexto e começa como exploração geral no Workspace;
- a revisão de Pesquisa de Preços permite remover/adicionar itens e usa campos de
  descrição expansíveis em vez de `input` de uma linha;
- uma trilha SINAPI/EMOP pode ser identificada no próprio item sem sugerir que toda a
  pesquisa saiu do PNCP;
- editar a base semântica produz aviso contextual de que as queries serão regeneradas
  antes da confirmação;
- falha ao criar o Workspace preserva integralmente a revisão e oferece retry no mesmo
  estado;
- nenhuma tarefa é pré-selecionada; o compositor permanece visível, mas a análise só
  pode avançar após a escolha explícita.

Após feedback direto, as três variantes foram consolidadas numa composição única:
Entrada inspirada em Composer Primeiro e demais estados em largura cheia. As variantes
anteriores deixam de ser alternativas ativas e permanecem apenas na história do fork.

Validação visual local e no ambiente de protótipo confirmou os estados desktop e mobile
`Entrada`, `Interpretando`, `Revisão · Preços`, revisão de Benchmarking e `Falha ao
criar Workspace`. As variações exploratórias de Benchmarking foram evidência para
consolidar uma única revisão; não representam três telas do produto. As limitações
do Chrome headless no Windows não anulam a validação visual feita no protótipo; o
contrato mobile é o mesmo fluxo com densidade e composição responsivas.

#### 2.10 Contratos de fechamento da etapa 2 — DECIDIDO

Os contratos abaixo encerram a decisão de UX da página Início. Questões de implementação,
integração de dados e refinamento técnico não reabrem esta etapa:

- **Entrada:** uma superfície única, Composer Primeiro, escolha explícita entre
  Pesquisa de Preços e Benchmarking, texto e arquivos complementares, e ação
  `Criar Workspace →` para iniciar a interpretação.
- **Interpretando:** estado transitório da própria Entrada; preserva o que o usuário
  forneceu e mostra progresso/estado por arquivo. Não é uma página independente.
- **Revisão de Pesquisa de Preços:** tabela única e editável com Item, Descrição,
  Unidade e Quantidade; itens identificados em bases oficiais ficam fora da cesta
  ampla por padrão e podem ser reincluídos somente por uma ação explicitamente
  desincentivada; termos de busca ficam em detalhamento progressivo.
- **Economicidade de atas:** opção adicional somente dentro da revisão de Pesquisa de
  Preços, ao lado das ações finais. Benchmarking não oferece essa opção.
- **Revisão de Benchmarking:** mesma linguagem visual e estrutura da revisão de
  preços, adaptada para Objeto/contexto e uma única pergunta ou objetivo opcional.
  `Salvar` edita a pergunta; ela pode ser removida. Não há tela separada de “sem
  pergunta”: ausência de pergunta é continuação da revisão e inicia exploração geral.
  Se não houver objeto coerente, a própria revisão mostra o pedido de correção; não
  há uma tela normal autônoma de “Benchmarking incerto”.
- **Falha parcial:** falha localizada de arquivo permanece no fluxo da Entrada e
  impede avançar enquanto não for resolvida ou removida; texto e arquivos válidos são
  preservados.
- **Falha de criação do Workspace:** é um alerta/faixa compartilhado sobre a revisão
  ativa, tanto em Pesquisa de Preços quanto em Benchmarking. Não cria uma tela de
  erro paralela: a base revisada continua editável e oferece retry no mesmo estado.
- **Recentes:** fica abaixo da criação e reproduz a hierarquia validada do baseline:
  modo no topo, contagem de contratações, título em 13px, linha divisória, data e
  `Abrir →`. Não compete com a criação de novo trabalho.
- **Responsividade:** o comportamento aprovado cobre desktop amplo, meia largura e
  mobile; o mobile adapta a densidade sem alterar a jornada nem criar uma versão
  conceitualmente diferente.

**Gate de saída:** atendido. A página Início tem jornada, estados, textos principais,
contratos de recuperação e composição visual aprovados em alto nível. O protótipo
continua sendo evidência de UX e não autoriza promoção direta para o app real; a
integração será planejada apenas depois de Configurações.

### 3. Página Configurações — composição visual aprovada; integração e semântica residual

**Objetivo:** tornar Configurações compreensível e coerente com a experiência real.

**Baseline de protótipo iniciada em 2026-09-28:** a página real existente é a base da
etapa. O protótipo copia sua arquitetura de `Agente` e `Modelos e roteamento`, adota o
mesmo cabeçalho e a linguagem visual já aprovados para Início/Workspace e acrescenta
uma seção `Aparência` com as duas preferências já decididas. Essa baseline não resolve
por si só a semântica ainda pendente de `Exibir raciocínio` e `Abertura do chat`, nem
antecipa a futura configuração de esforço do modelo da #111.

**Fatos já decididos:** `Normal`/`CleanPNCP` e `Detalhe abaixo`/`Detalhe lateral quando
houver espaço` são preferências de aparência; a lateral possui fallback responsivo.

**Semântica decidida em 2026-10-15:** `Exibir raciocínio` é o opt-in para mostrar,
enquanto o modelo gera a resposta, o conteúdo `THOUGHT` que o provedor disponibiliza.
O toggle existente já controla essa visibilidade; desligado, oculta esse conteúdo, mas
mantém a atividade separada de ferramentas/progresso. O app não sintetiza um resumo do
raciocínio. A explicação do controle foi atualizada para dizer isso claramente.

**Outros assuntos a revisar:** validade das opções de `Abertura do chat`; distinção
da futura configuração de esforço do modelo da issue #111; escopo, padrão, prévia e
consequência de cada preferência.

**Gate visual:** atendido no protótipo aprovado. Aprovar aparência não resolveu
automaticamente as questões semânticas acima. A fatia inicial da #172 deverá
preservar a semântica opt-in de `Exibir raciocínio` e reconciliar Abertura do chat com
o pill real e o mobile. Preservar as preferências
existentes: aparência clean, detalhe abaixo e chat floating são os fallbacks atuais
do código, não novos defaults aprovados para serem trocados silenciosamente.

**Integração local — Configurações (commit 91d74ae; atualização 2026-10-15):** no app real, a seção
`Aparência` passou para o topo e reúne os seletores segmentados de Normal/CleanPNCP
e Detalhe abaixo/Lateral quando houver espaço; as duas opções de Abertura do chat
também passaram a controles segmentados, mantendo os mesmos valores e setters. Os
defaults existentes foram preservados. O restante da página mantém o shell real de
RouterLLM e estados de erro/carregamento. Em 2026-10-15, o usuário confirmou que
`Exibir raciocínio` controla a visibilidade do pensamento `THOUGHT` fornecido pelo
modelo durante a geração; a copy foi ajustada para explicar isso, sem alterar o toggle.
Validação local da baseline: 8 testes focados passaram, lint e build passaram (com warnings
preexistentes), e a página foi aberta com API/RouterLLM operacionais. A checagem visual
desktop/mobile já havia sido feita. A persistência foi confirmada no browser. A correção
local da integração naquele checkpoint usava o default salvo e um override de sessão.
O override foi removido por decisão de 2026-11-04; o padrão de Configurações governa
o chat. Os testes focados daquele checkpoint passaram (73/73 em seis arquivos), lint focalizado passou com
warnings existentes e `git diff --check` passou. A cobertura usa Maestro runtime fake;
o smoke check visual/funcional com Workspace real ainda não foi feito. Não foi criado
Workspace nem iniciada descoberta PNCP apenas para esse teste. Nenhum motion novo da
#172 havia sido implementado nessa tela naquele checkpoint. Esse estado foi supersedido
pelo checkpoint de 2026-10-16, que registra a implementação local subsequente; preview/
aceite e verificação com Maestro em Workspace real permanecem pendentes.

### 4. Pendências de UX do Workspace — uma por cenário

**Recorte de Benchmarking — DECIDIDO em 2026-10-08:** manter seus painéis de
acompanhamento em branco na integração com o app real até o backend estar pronto.
No protótipo local, a instrução posterior do HUB autorizou demonstrar perguntas,
estados e respostas fictícias sobre uma cópia integral da Workspace de Pesquisa de
Preços, removendo o painel direito. Essa consolidação visual não implementa o backend
nem antecipa sua disponibilidade. A implementação posterior seguirá
perguntas à esquerda e resposta com fontes no Research Artifact. O detalhamento está
no [plano aprovado](../architecture/benchmarking_question_mvp.md); a UX de inteligência
progressiva não bloqueia esta etapa e depende do trabalho futuro de Benchmarking.

**Consolidação local do protótipo — 2026-10-08:** telas mantidas em
`.scratch/ux-prototype/`: `home-prototype.html` com todos os estados aprovados,
`index.html` (Pesquisa de Preços), `atas-prototype.html`, `config-prototype.html`
e `benchmark-workspace-final-prototype.html`. O experimento
`benchmark-workspace-prototype.html` e a baseline da Home foram removidos por
instrução do usuário. Os estilos e scripts exclusivos do experimento também foram
retirados, preservando o código de Atas. Títulos de itens no painel de preços usam
13 px, metadados 11,5 px e apoio 12 px; o painel cresce até 320 px no desktop.
CATMAT passa ao hover/foco, com tooltip fora do contêiner para evitar corte.
Configurações mantém sua composição aprovada com tipografia maior. A navegação de
perguntas reutiliza o drawer mobile da Workspace. Nenhum deploy ou integração real
faz parte desta consolidação.

**Estado:** decisões de UX do Workspace foram fechadas nos protótipos e registradas nas
specs/issues correspondentes. A implementação Editais/Atas está na #162. A integração
do restante do Workspace real é acompanhada pela #172. A #162 já foi integrada no
PR #173; seu código é a base a reutilizar, não uma nova etapa pendente.

**Ordem interna sugerida:** composição Maestro/conteúdo; detalhe abaixo/lateral com
dados reais; painel esquerdo recolhível; multisseleção e ações coletivas; estados de
hidratação; abas do dossiê e acesso a fontes; conteúdo do `⋯`; mobile, teclado e
acessibilidade; posição do painel estatístico quando sua semântica estiver pronta.

Cada item será tratado por cenário. Por exemplo: “o usuário abre documentos de B
enquanto o Maestro analisa A” antes de decidir foco, detalhe e chat. Isso impede que
controles sejam escolhidos sem contexto.

**Gate de saída:** comportamento real de cada superfície, transições, persistência,
responsividade, estados e rotas acessíveis definidos. Pendências de metodologia como
CATMAT/CATSER e população estatística permanecem ligadas às suas decisões de domínio;
o plano de UX não as resolve por aparência.

### 5. Validação da jornada completa

**Objetivo:** verificar a continuidade entre Início, Configurações e Workspace.

**Cenários mínimos:** primeiro uso por texto; envio de TR; usuário recorrente;
descoberta progressiva e falha parcial; exploração sem Maestro; Pesquisa de Preços;
Benchmarking; troca de aparência; desktop amplo, meia largura, mobile, teclado e
tecnologia assistiva.

**Gate de saída:** nenhum estado exige conhecimento da arquitetura interna; nenhuma
preferência cria fluxo incompatível; automatismos são visíveis e reversíveis; a mesma
terminologia é usada nas três superfícies.

### 6. Alinhamento documental e implementação faseada — EM ACOMPANHAMENTO

**Objetivo:** preservar decisões UX aprovadas em documentos canônicos e acompanhar a
implementação por fatias verificáveis sobre a #172, reutilizando a #162 integrada.

**Inclui:** conferir o residual da #141 após sua atualização e entrega parcial na
#162; revisar o papel histórico de #5–#7; atualizar issues de
UI afetadas; preservar decisões no caderno, specs ou ADRs conforme a autoridade
correta.

**Gate de saída:** cada fase implementável aponta para decisão UX contextual e não
precisa reinterpretar a conversa. A #172 registra fases, integração, transições e
estados, incorporando a #139; #162 e #100 mantêm seus escopos próprios.

## Decisões confirmadas após o fechamento do protótipo

- **Benchmarking MVP e UX futura (2026-10-08):** aprovada a direção completa de investigar, responder com fontes e retomar uma pergunta, com prompts e evals ainda por fazer. Agora os painéis de Benchmarking ficam em branco; sua implementação visual será posterior. O [registro aprovado](../architecture/benchmarking_question_mvp.md) preserva os cinco passos e o exemplo fictício de garantia, substitui as hipóteses anteriores de dashboard para o MVP e define perguntas à esquerda, resposta legível, citações navegáveis, atualização sem deslocar a leitura e steering pelo pill.
- **Acompanhamento mínimo da investigação (2026-10-05; implantação adiada em 2026-10-08):** perguntas no painel e resposta quando o Maestro efetivamente a produzir permanecem como direção futura. Comentários públicos de execução não alimentam automaticamente uma resposta provisória nem medem avanço da pergunta técnica. A direção de apresentação foi refinada pelo plano de 2026-10-08; o ledger e o contrato de publicação de Benchmarking ainda precisam de implementação.
- `Normal` e `CleanPNCP` são duas aparências selecionáveis na página Configurações.
- `Detalhe abaixo` e `Detalhe lateral quando houver espaço` são duas aparências
  selecionáveis na página Configurações. A preferência lateral continua sujeita ao
  fallback responsivo quando não houver espaço útil.
- Ao iniciar um novo trabalho, o usuário escolhe explicitamente `Pesquisa de Preços`
  ou `Benchmarking`. Pesquisa de Preços é a tarefa estruturada de pesquisar preços;
  Benchmarking recebe qualquer outra dúvida analítica.
- O Maestro é o interlocutor transversal das duas tarefas e permanece acessível pelo
  pill. `Conversar com o Maestro` não é uma terceira opção de modo na entrada.
- A Início coleta a matéria-prima antes de criar/abrir o novo Workspace: o usuário
  pode descrever os objetos, colar texto ou enviar um ou vários arquivos, incluindo
  TR e documentos relacionados.
- A LLM prepara uma interpretação revisável e o usuário confirma ou corrige a base
  que orientará a pesquisa antes de a busca PNCP começar. Essa confirmação produz a
  primeira base confirmada do Workspace; a interpretação anterior é apenas rascunho.
- Em Pesquisa de Preços, quando texto ou documentos contiverem um ou vários itens, a
  confirmação apresenta a lista estruturada `Item | Descrição | Unidade | Quantidade`
  que terá preços pesquisados. O detalhamento dos controles de correção pertence à
  especificação da Início, mas a revisão humana não pode ser substituída por extração
  silenciosa da LLM.
- Nos dois modos, o usuário confirma obrigatoriamente a base semântica em linguagem
  humana. As queries geradas ficam numa seção secundária recolhida — por exemplo,
  `Como pesquisaremos no PNCP` — que pode ser aberta e editada sem exigir conhecimento
  técnico para seguir pelo fluxo principal. Alterar a base semântica regenera as
  queries e torna essa mudança perceptível antes da confirmação.
- Em Benchmarking, a confirmação reúne objeto/contexto compreendido e documentos
  considerados. Pergunta ou objetivo já informado aparece como conteúdo opcional;
  sua ausência não cria tela própria nem gate. Um affordance `Adicionar pergunta ou objetivo
  (opcional)` pode expandir um único campo; sem isso, o Workspace começa por uma visão
  geral do objeto sem inventar silenciosamente intenção detalhada.
- Confirmar a base é também autorizar a aquisição PNCP: não existe um segundo botão
  redundante para iniciar a pesquisa. Após a confirmação, o Workspace abre
  imediatamente, a pesquisa começa automaticamente e os candidatos aparecem de forma
  progressiva; a Início não permanece bloqueada aguardando a conclusão integral.
- Na UX de destino, todos os itens de Pesquisa de Preços ou perguntas de Benchmarking confirmados ficam
  visíveis no painel contextual do Workspace desde a entrada. A execução pode ser
  sequenciada internamente e mostrar progresso por unidade de trabalho; visibilidade
  do escopo não implica disparo simultâneo de todas as consultas.
- Há dois momentos iniciais de valor: primeiro, a interpretação estruturada e
  corrigível na Início; depois, os primeiros candidatos PNCP úteis no Workspace, sem
  esperar que toda a aquisição termine. O Maestro já permanece disponível pelo pill
  durante essa descoberta progressiva.
- A orientação direcional de Pesquisa de Preços não faz parte da confirmação mínima
  da Início. Cada pesquisa de item começa como `Neutra` e pode ser alterada
  opcionalmente no Workspace para orientação de teto/superior, piso/inferior ou faixa.
  A escolha pertence à pesquisa do item e orienta busca e metodologia; não filtra nem
  invalida evidências contrárias.
- Pesquisa de Preços e Benchmarking continuam intercambiáveis dentro do mesmo
  Workspace. A troca é explícita, preserva separadamente o estado de cada capacidade e
  não cria outro Workspace nem converte evidências entre capacidades. Na primeira
  entrada em Pesquisa de Preços dentro de um Workspace iniciado em Benchmarking, o
  usuário confirma os itens no próprio Workspace; na primeira entrada em Benchmarking,
  confirma o objeto/contexto e pode começar exploratoriamente sem pergunta. Retornar
  restaura o trabalho anterior, e os candidatos descobertos permanecem no diretório
  comum do Workspace.
- A exploração PNCP é a superfície principal comum aos dois modos, não um terceiro
  modo. Após a confirmação, a aquisição inicial pesquisa Editais e Atas, preserva a
  proveniência das queries e alimenta um diretório comum de contratações. O usuário
  continua podendo abrir itens, documentos e detalhes, usar filtros, selecionar e
  referenciar candidatos no Maestro sem depender de uma decisão prévia da LLM. Itens
  de Pesquisa de Preços e perguntas de Benchmarking podem focalizar ou explicar uma
  parcela desse diretório sem interromper as demais pesquisas em andamento.
- No Benchmarking, a leitura inicial pode detectar estrutura relevante, mas a Home não
  exige configurar metodologia, recorte ou proposta de exploração. O app parte do
  objeto completo e a lente de comparação permanece adaptativa no Workspace. Só há
  bloqueio excepcional na Início quando os materiais não permitem formar um objeto
  coerente — por exemplo, documentos de contratações independentes — e o usuário
  precisa corrigir semanticamente o que será pesquisado.
- Em Pesquisa de Preços, a tabela de itens continua sendo a unidade confirmada. Em
  obra/serviço com SINAPI/EMOP, itens que possuam esse código ficam fora da pesquisa
  PNCP comum e seguem sua referência própria; itens sem código entram normalmente na
  pesquisa de preço individual. SINAPI/EMOP é sinal metodológico por item, não modo e
  não motivo para descartar toda uma contratação mista. Não há classificação incerta
  do objeto como gate da Home nessa capacidade. Se uma observação candidata exigir
  combinar ou separar itens para corresponder ao item de referência, isso é tratado
  posteriormente pelas regras auditáveis de homogeneização de preços no Workspace.
- Em Benchmarking, a classificação define a lente multidimensional: contratação
  integrada e engenharia complexa são comparadas holisticamente por conjunto/frentes,
  composição, estrutura de preços, requisitos e dimensões ligadas à pergunta. A
  presença de itens SINAPI/EMOP não exclui a contratação do Benchmarking nem produz um
  percentual genérico de similaridade.
- No Workspace, a classificação permanece consultável e corrigível nos detalhes da
  pesquisa. Ela só volta à confirmação quando novos documentos ou uma mudança de modo
  alterarem materialmente a estratégia; reabrir o Workspace não repete a pergunta.
- Na Início, cada arquivo preserva seu estado e pode ser tentado novamente ou removido
  sem apagar texto e outros arquivos válidos. Enquanto um arquivo falho continuar
  anexado, Criar Workspace permanece desabilitado. Só avançar depois de corrigir ou
  remover esse arquivo. Essa decisão final supersede a direção antiga de continuar
  com entradas válidas apesar de um anexo ainda falho.
- No Workspace, cada item/pergunta usa estados simples como `Preparando`, `Pesquisando`,
  `Pronto` e `Precisa de atenção`. Uma falha técnica oferece nova tentativa somente
  naquela unidade; ausência de resultados é mostrada como resultado da estratégia e
  permite revisar a base ou as queries. Candidatos já encontrados permanecem visíveis
  e a lista continua utilizável durante o restante da aquisição.
- O progresso geral usa uma mensagem curta, como `Pesquisando novas contratações`, e
  o detalhe fica junto de cada unidade de trabalho. Não se usa uma contagem ambígua
  como `8/12 itens com preços` para representar pesquisa, hidratação ou comparabilidade.
- O fork de prototipação do Workspace está encerrado; seu código é evidência de UX,
  não uma autorização para implementação direta no app real.
- A jornada ainda deve evitar uma etapa obrigatória `Panorama PNCP`, mas a hipótese de
  criar primeiro um Workspace genérico e escolher a capacidade somente depois foi
  superada pela escolha explícita da tarefa na entrada. A jornada corrente, suas
  entradas, confirmação, automatismo inicial e primeiros retornos úteis estão descritos
  abaixo e encerram a etapa 1.

## Contratos de fechamento da etapa 2 — 2026-09-28

Este registro consolida os contratos que atravessam as telas de Início, sem transformar
estados transitórios ou erros de criação em novas telas de produto:

- A falha de criação do Workspace é o mesmo padrão de faixa/alerta sobre a revisão
  ativa nos modos Pesquisa de Preços e Benchmarking. O layout de revisão permanece
  sendo a base; o erro não apaga dados nem cria uma jornada paralela.
- Pesquisa de economicidade de atas é uma opção exclusiva de Pesquisa de Preços. O
  caminho amplo continua pesquisando Editais e Atas; a opção de atas vigentes/similares
  altera a fonte dessa pesquisa, não a capacidade escolhida nem a tabela de itens.
- O protótipo final da revisão de Pesquisa de Preços é a composição B, sem nome de
  variante na interface pública. As demais variações são apenas histórico de decisão.
- A revisão de Benchmarking é uma tela irmã da revisão de preços, com Objeto primeiro,
  uma pergunta/objetivo opcional e ação `Salvar`; não há tela normal separada para
  “sem pergunta”.

## Contexto preservado para a próxima revisão do plano

A recomendação de jornada MVP abaixo motivou a ordem `Início → Configurações →
integração do Workspace`, mas foi **parcialmente superada em 2026-09-26**. Ela
permanece registrada como contexto histórico da auditoria:

```text
Início
  → usuário descreve a necessidade ou envia um TR
  → Workspace é criado imediatamente
  → descoberta exploratória PNCP começa automaticamente em “ambos”
  → resultados aparecem progressivamente no navegador do Workspace
  → dentro do Workspace, o usuário inicia Pesquisa de Preços,
    Benchmarking ou simplesmente explora/pergunta ao Maestro
```

Permanece válida a intenção de evitar uma etapa obrigatória `Panorama PNCP` e um
Workspace sem valor perceptível. Foi superada a parte que evitava uma escolha inicial:
o usuário **deve** escolher Pesquisa de Preços ou Benchmarking antes de iniciar o novo
trabalho. Também foi superada a criação imediata do Workspace antes de interpretar a
entrada: a preparação e a confirmação da base acontecem primeiro na Início. Isto não
autoriza implementação da página Início nem fecha seus estados e textos.

A jornada corrente em construção é:

```text
Início
  → usuário escolhe Pesquisa de Preços ou Benchmarking
  → descreve objetos/cola texto e/ou envia um ou vários arquivos
  → LLM interpreta a entrada e prepara uma base de pesquisa em rascunho
  → usuário revisa, corrige quando necessário e confirma
  → Workspace é aberto imediatamente com a primeira base confirmada
  → confirmação inicia automaticamente a busca PNCP
  → itens/perguntas ficam visíveis e candidatos aparecem progressivamente
  → queries, progresso e resultados permanecem rastreáveis
```

Em Pesquisa de Preços, o rascunho confirmado contém os itens a pesquisar com
descrição, unidade e quantidade. Em Benchmarking, contém objeto/contexto, fontes de
entrada e pergunta ou objetivo quando já informado; a ausência de pergunta explícita inicia
exploração geral sem gate, enquanto recortes e propostas surgem no Workspace. Nos dois
casos, a base semântica é obrigatória e as queries PNCP ficam
sob detalhamento progressivo, visíveis e editáveis para quem quiser inspecioná-las. A
orientação teto/piso/faixa permanece fora da Início: começa neutra e pode ser ajustada
por pesquisa de item no Workspace.

Configurações possui quatro assuntos diferentes que precisam permanecer separados:

- **decidido:** `Normal` e `CleanPNCP` são duas aparências selecionáveis;
- **decidido:** `Detalhe abaixo` e `Detalhe lateral quando houver espaço` são duas
  preferências de composição, com fallback responsivo da lateral;
- **decidido:** `Exibir raciocínio` é opt-in para conteúdo de raciocínio disponibilizado
  pelo provedor durante a geração; não é um resumo produzido pelo app nem a configuração
  futura de esforço do modelo da issue #111;
- **decidido:** o toggle existente controla a visibilidade opt-in do conteúdo `THOUGHT`
  enviado pelo provedor durante a geração, quando disponível; a atividade de ferramentas
  e progresso é uma projeção separada, não um resumo do raciocínio;
- **decidido em 2026-11-04:** manter `Abertura do chat` em Configurações (`Painel
  lateral` ou `Janela central inferior`), com adaptação automática mobile; retirar
  controles de layout temporário do próprio Workspace.

Este contexto foi confrontado com a auditoria narrativa das primeiras 100 mensagens e
fundamentou a sequência revisada. As etapas de UX de Início e Configurações estão
fechadas; seus protótipos e o de Workspace são referências aprovadas para integração.
O registro antigo abaixo, que dizia Configurações como próxima etapa, é histórico e foi
superado pelos checkpoints até 2026-10-16: #162 e o backend da Início (#174) foram
concluídos; as três superfícies principais já foram integradas localmente na #172, com
validação E2E local determinística agora comprovada para Início → criação → Workspace.
Ainda faltam smoke do Maestro com sessão real, cobertura runtime de todas as interações
e variantes, e aceite visual do usuário; a validação não usou AGY real, PNCP ou dados
de produção.

## Protocolo da auditoria 0.1

### Passagem 1 — índice

`status`: concluída em 2026-09-26. O índice está em
`docs/roadmap/ux_conversation_audit_index_2026-09-26.md`.

Produzir um registro ordenado de cada turno relevante, contendo no mínimo:

- ordem/identificador e autor;
- resumo fiel da mensagem;
- decisões declaradas;
- ideias ou alternativas levantadas;
- perguntas e pendências adiadas;
- artefatos, imagens ou documentos citados;
- indício de que o ponto foi posteriormente alterado ou superado.

Nesta passagem não consolidar silenciosamente contradições e não reescrever a história
como se todas as ideias tivessem sido aprovadas.

### Passagem 2 — compatibilização

`status`: concluída em 2026-09-26. A matriz está em
`docs/roadmap/ux_compatibility_audit_2026-09-26.md`.

Classificar os pontos recuperados como `DECIDIDO`, `PRÁTICA`, `HIPÓTESE`, `IDEIA`,
`PENDENTE`, `STALE` ou `SUPERADO`, sempre preservando a origem. Comparar com o caderno,
handoff, `CONTEXT.md`, ADRs, specs e issues atuais. Divergências materiais voltam ao
usuário antes de atualização normativa.

### Bloqueadores que exigem parada

- páginas ausentes ou truncadas na história;
- anexos indispensáveis que não possam ser recuperados;
- duas decisões incompatíveis sem uma sucessão temporal clara;
- incerteza sobre qual documento possui autoridade;
- qualquer necessidade de reconstruir conteúdo por adivinhação.

## Estado atual

- Passagem 1 concluída: 283 mensagens foram indexadas cronologicamente, preservando
  decisões declaradas, ideias, rejeições, adiamentos, correções e relatos de
  prototipação.
- O resultado concluído do subagente foi recuperado e materializado no índice acima.
- Passagem 2 concluída contra caderno de produto, `CONTEXT.md`, ADRs, specs canônicas,
  handoff atual e as 31 issues abertas. A matriz preserva a origem e distingue evolução
  temporal de conflito real.
- A auditoria narrativa das mensagens 1–100 foi revisada para separar motivação
  declarada, interpretação retrospectiva, hipótese provisória e decisão posterior.
- O fork paralelo não constitui lacuna: seu handoff foi incorporado ao planejamento e
  ao caderno de produto, conforme confirmação do usuário. O único registro interrompido
  vazio restante não correspondeu a uma decisão material sem outra representação após
  o cruzamento das fontes.
- A etapa 0.2 não é necessária neste momento. Ela continua disponível apenas se uma
  lacuna material nova aparecer durante as próximas etapas.
- Evoluções já resolvidas incluem exploração por clique + `@` explícito, reversão de
  “somente CleanPNCP” para Normal/CleanPNCP, retirada do Compacto como modo próprio e
  consolidação de Contratações/Atas como projeções integradas.
- A avaliação de setembro que chamava #141 de stale foi superada pela atualização
  de 2026-10-10 e pela entrega de referências explícitas/@ata na #162. Conferir o
  residual de seletor/composer/histórico sem reimplementar foco automático. As issues
  #5–#7 preservam ideias de produto, mas suas specs
  antigas de Benchmarking/ETP também precisam de reespecificação contra a arquitetura
  atual.
- A principal pendência de domínio recuperada pela auditoria é CATMAT/CATSER: o HUB
  terminou favorecendo código escolhido pelo usuário para Pesquisa de Preços, enquanto
  #129/caderno ainda preservam hipótese de referencial automático/um-para-muitos.
- A etapa 1 (princípios da experiência e jornada MVP), a etapa 2 (Início) e a etapa 3
  (Configurações) foram concluídas no planejamento/prototipação.
- A #162 foi integrada no PR #173 e a #174 no PR #176. As superfícies aprovadas de
  Configurações, Início e Workspace foram integradas localmente na #172. O fluxo Home
  → revisão/iteração → confirmação → Workspace foi exercitado contra API real local,
  SQLite descartável e agente determinístico; perguntas/conteúdo de Benchmarking seguem
  dependentes da #100. O checkpoint local de 2026-10-16 inclui correções encontradas nas
  revisões funcionais: reset de Home após abertura bem-sucedida, rascunho explícito para
  edição de pergunta Benchmarking, descrição multiline, acessibilidade do WorkspaceRail,
  provenance de descoberta, preservação de prioridade/admission, orçamento por posição
  bruta e serialização das mutações da preparação. As revisões cumulativas Spec/Standards
  foram concluídas e os findings concretos foram corrigidos até HEAD `e6b6049`.
  Validação frontend 326/326, 20 E2Es Chromium, build, lint, compileall e Alembic head
  passaram. As duas corridas completas do backend executaram 1.154 passes/10 skips e
  tiveram uma única falha flakey cada em `test_router_retry_policy.py`, fora do diff
  #172; o caso serial oscilou entre 6 passes e 4 falhas em 10 repetições isoladas.
  Restam smoke do Maestro com sessão real, interações não percorridas e revisão/aceite
  visual do usuário; PostgreSQL, provider e PNCP reais não foram reexercitados nesta
  rodada local.
- A #162 especifica a falha da hidratação da contratação-pai como permanência na visão
  Atas com motivo compreensível e retry. A #172 complementa a apresentação visual no
  app com um toast/tarja temporária descendente; o estado recuperável não desaparece
  com o toast. A #139 foi substituída pela #172; a linguagem de motion e seu inventário
  agora são integrados a cada tela e aprovados pelo usuário interação por interação.
