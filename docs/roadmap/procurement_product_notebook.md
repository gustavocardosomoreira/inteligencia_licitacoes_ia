# Caderno de produto e prática de licitações

## 2026-12-12 — ferramenta única para preços e avaliações

- **DECIDIDO** — `precos_salvar` reúne registro factual, comparabilidade e
  conversão. A entrada distingue registrar um preço novo, avaliar um preço
  existente e corrigir um erro factual. O registro novo pode conter avaliações
  já fundamentadas, vinculadas pelo backend ao preço criado. A reavaliação recebe
  a referência existente e os julgamentos completos dos alvos informados. A
  correção factual recebe o fato completo e as avaliações afetadas da revisão
  ativa. A chamada é atômica.
- **DECIDIDO** — a reavaliação pode responder a feedback sem reenviar os fatos
  da fonte. Preço e avaliação conservam suas identidades e o julgamento segue
  vinculado ao referencial confirmado usado na comparação.
- **PRÁTICA** — registrar um preço exige compreender descrição, unidade,
  quantidade e período. O primeiro número de uma tabela pode depender de notas
  e definições nas páginas seguintes. O estudo de 19 PDFs registra exemplos e
  limites em `docs/research/2026-12-12-price-tool-pdf-study.md`.

## 2026-12-11 — avaliação de comparabilidade e conversão

- **DECIDIDO** — para uma observação e um alvo, o Maestro avalia a
  comparabilidade e confere a conversão aplicável na mesma decisão. Ao rever a
  avaliação, também decide se a conversão continua válida, precisa de novos
  operandos fundamentados ou deixou de se aplicar. O preço de origem é um fato
  independente. A aritmética cabe ao aplicativo.
- **DECIDIDO** — reunir avaliação e conversão aplicável em uma chamada da
  ferramenta, com gravação atômica. A correção de uma observação inclui o
  conjunto atualizado para cada alvo afetado na revisão vigente.
- **DECIDIDO** — na prévia, mostrar quais referências estão aptas e quais
  aguardam resolução. O cálculo definitivo segue a seleção principal validada.

## 2026-12-11 — catálogo legado do Maestro e acesso a documentos do PNCP

- **DECIDIDO** — remover o catálogo legado de ferramentas da branch
  `codex/maestro-tools`. A auditoria estática de `b2d23993` identificou o
  catálogo novo nos pontos de entrada de produção e o uso do legado em testes.
  O usuário confirmou que não há pesquisas antigas em andamento e aceitou
  encerrar o suporte à retomada pelo catálogo antigo. A limpeza preserva os
  leitores de histórico, os registros salvos e os serviços compartilhados pelos
  fluxos atuais.
- **DECIDIDO** — os documentos publicados no PNCP, inclusive PDFs, são fontes
  públicas. O acesso a essas fontes dispensa permissões por documento. O acesso
  aos achados salvos segue o escopo do Workspace.

## 2026-12-25 — participação de itens no referencial

- **DECIDIDO / #203 e #204 (2026-12-25)** — a grade preserva identidade e ordem dos itens. Um ícone alterna a visibilidade de desativados, ocultos por padrão e novamente após confirmação. Desativados revelados podem ser editados. Mudanças materiais de participação sempre aparecem no diff.
- **DECIDIDO / #203 e #204 (2026-12-25)** — durante toda a vida do Workspace, o usuário pode usar Ativar ou Desativar no menu e efetivar a proposta pela confirmação normal da revisão. Em item vinculado a base oficial, Ativar concede autorização excepcional na revisão confirmada, Desativar a revoga e uma reativação posterior exige nova manifestação explícita. Pesquisa de Preços estruturada exige pelo menos um ativo. Benchmarking aceita zero.
- **DECIDIDO / #203 e #204 (2026-12-25)** — o Maestro consulta os alvos ativos da revisão pertinente e preserva os itens ocultos ao propor alterações. A participação de itens existentes é administrada pelo usuário. Evidências e avaliações permanecem consultáveis na revisão histórica sem reativar itens, modificar a revisão do turno ou autorizar nova pesquisa.

## 2026-12-11 — comparabilidade após mudança de referencial

- **DECIDIDO** — após confirmar uma edição do referencial pela interface, o
  Maestro recebe a mudança no próximo turno. Se a confirmação acontece pela
  conversa, ele recebe o resultado da ação no mesmo turno. A conferência das
  avaliações acontece quando o usuário retoma a pesquisa de preços ou pede o
  relatório. Perguntas sobre outros assuntos seguem normalmente.
- **DECIDIDO** — na conferência, o Maestro compara o referencial anterior com
  o atual, incluindo as condições gerais da contratação. Ele convalida as
  avaliações cujo fundamento continua válido e relê a evidência para reavaliar
  as afetadas. Se a evidência for inconclusiva, registra a incerteza. Pede uma
  decisão ao usuário quando houver ambiguidade sobre o que contratar. Registra
  o resultado na revisão atual e resume a conferência no fim do turno.
- **DECIDIDO** — a tabela mostra os itens da revisão ativa. As avaliações
  pendentes aparecem em um aviso agregado no painel da pesquisa. A amostra
  considera as avaliações registradas para a revisão vigente e a origem de uma
  avaliação convalidada pode ser consultada no detalhe.
- **PENDENTE** — implementar a confirmação de revisão pelos fluxos de edição
  e a conferência pelo Maestro.

## 2026-12-11 — integração do relatório e do redesenho

- O relatório Art. 23 mantém a geração determinística da main, com metodologia
  qualitativa por alvo e histórico dos bytes originais dos PDFs emitidos.
- A prévia e as exportações permitem marcar e desmarcar observações principais
  e complementares por alvo. Apenas as principais vêm marcadas por padrão.
  A seleção manual é exclusiva do relatório, recalcula a estatística e não
  altera as avaliações do Maestro nem sua amostra de pesquisa. Observações
  fora da amostra permanecem visíveis para auditoria, sem possibilidade de
  seleção. Os critérios objetivos de elegibilidade e fontes distintas continuam
  aplicáveis, inclusive às complementares selecionadas.
- A obrigação de registrar síntese terminal da pesquisa e os mecanismos de
  retenção da resposta vinculados a ela foram retirados.

## 2026-12-09 — decisões após a revisão das ferramentas do Maestro

- **DECIDIDO** — o Maestro interpreta o pedido de expansão PNCP e usa o HITL
  nativo quando propõe uma expansão material que depende de decisão. A ferramenta
  consulta e incorpora conforme os argumentos. Orientações de prompt ficam na #192.
- **DECIDIDO** — valores introduzidos na Início descrevem a necessidade. A coleta
  registra preços de documentos vinculados a contratações. O Maestro lê os campos
  básicos antes de gravar, explica inferências fundamentadas e usa nulos
  excepcionalmente. `precos_observacao_salvar` recebe o registro completo na
  criação ou correção; corrigir ou complementar exige referência existente e
  mantém o ID. Observações incompletas permanecem como evidência e não entram no
  cálculo enquanto faltarem dados indispensáveis.
- **DECIDIDO** — `precos_observacao_excluir_registro_indevido` é exclusão unitária
  de registro errado ou duplicado, mediante referência exata e justificativa.
  Avaliações, transformações e vínculos de achados vigentes afetados são tratados;
  incomparabilidade, incompletude ou uso fora da amostra não justificam apagar um fato válido.
- **DECIDIDO** — comparabilidade qualitativa por alvo e seleção explícita da
  amostra (principal, complementar ou fora). A escala padrão é Muito alta, Alta,
  Média, Baixa e Incerta; escalas próprias da pesquisa/referencial são identificáveis.
  Corrigir uma avaliação substitui explicitamente seu conteúdo por alvo na mesma
  revisão, sem reaproveitar avaliação ou transformação incompatível após a correção
  factual. Mudanças do referencial continuam versionadas.
- **DECIDIDO** — conversões fundamentadas são salvas com valor original,
  valor convertido, fórmula, operandos, evidência e justificativa. A elegibilidade
  estatística segue a amostra e seus critérios objetivos, sem aceite específico.
  O HITL nativo geral permanece.
- **DECIDIDO** — guardar no Workspace os PDFs efetivamente emitidos por ID e data,
  com consulta e download dos bytes originais, sem regeneração. Isso substitui
  os dois congelamentos de amostra (por avaliação e por candidato). Prévia e
  relatório de trabalho usam os dados vigentes. Snapshots de fontes, cobertura
  de perguntas/Benchmarking e pacotes imutáveis de evals continuam preservados.
- **DECIDIDO** — retirar o método percentual e o suporte ativo à pontuação do
  cálculo, consulta, relatório, UI e catálogo. Conservá-lo apenas como **IDEIA**
  de alternativa futura documentada, com seus critérios originais.
  A [ADR-012](../adr/ADR-012-auditable-price-evidence-and-directional-objectives.md)
  guarda a referência ao desenho original.
- **DECIDIDO** — a #192 permanece fora do escopo pós-revisão, salvo ajustes
  mecânicos. A admissão de achados de Benchmarking (#100), `aprendizado_propor`
  (#126) e ferramentas web futuras permanecem indisponíveis.

Estas decisões substituem as regras anteriores de percentual, aprovação de
conversão e congelamento descritas nas entradas históricas deste caderno.

## 2026-11-18 — ações do Workspace e atalhos do Maestro

- **DECIDIDO / implementação autorizada pelo usuário** — retirar do menu `⋯` as
  ações duplicadas `Mostrar filtros` e `Relatório Art. 23`, pois os dois fluxos já
  possuem controles visíveis na barra. Renomear `Atualizar fila` para `Recarregar
  dados do workspace`, refletindo que a operação recarrega o Workspace, volta o
  navegador para Editais e repõe conversas, primeira página e decisões.
- **PRÁTICA / diagnóstico histórico de 2026-11-18** — `Análise profunda` é uma intenção adaptativa
  enviada como turno comum ao Maestro, não uma forma informal de Benchmarking.
  No Workspace de Pesquisa de Preços, o turno recebe o prompt de Art. 23. No modo
  Benchmarking atual, recebe o skill placeholder que declara a capacidade ainda
  não implementada; portanto o atalho pode produzir apenas recusa/explicação ou
  comportamento inconsistente e não comprova Benchmarking funcional.
- **PENDENTE / direção futura do usuário** — tornar funcionais e validar com casos
  reais o download coletivo de anexos ZIP e o Relatório Art. 23. A presença dos
  controles e endpoints atuais não constitui aceite funcional dessas entregas.

## 2026-11-15 — contrato de avaliação da Pesquisa de Preços

- **DECIDIDO** — o evaluator é independente do estado vivo do app: usa pacotes de
  avaliação imutáveis, com schema próprio e estável, preservados mesmo após exclusão do
  Workspace/conversa/dados originais. O oráculo não reutiliza ORM/services do app para
  decidir correção.
- **DECIDIDO** — replay determinístico é extensão de regressão/TDD e avalia somente
  invariantes objetivos (integridade, reprodutibilidade, matemática, base/unidade,
  deduplicação, proveniência, fidelidade de projeção e regressões conhecidas). Não mede
  qualidade semântica da pesquisa nem comparabilidade.
- **DECIDIDO** — mudanças de comportamento do Maestro exigem nova execução focalizada do
  agente; pesquisa live completa fica reservada a marcos relevantes/validação E2E.
- **DECIDIDO** — avaliação semântica usa 12 perguntas fixas condicionadas ao Research
  Referential, admite `not_evaluable` e nunca tenta provar recall sobre o universo
  desconhecido de fontes. ChatGPT Web é referência histórica/capability baseline, não
  verdade absoluta.
- **DECIDIDO** — armazenamento inicial por fixtures/pacotes imutáveis versionados; outro
  banco só será considerado se houver necessidade concreta de escala/consulta.

Contrato normativo:
[`price_research_evaluation_contract.md`](../architecture/price_research_evaluation_contract.md).

## 2026-11-12 — critério de causa-raiz e revisão da extração

- **DECIDIDO / orientação do usuário** — avaliar o fluxo completo e questionar
  suas premissas antes de aceitar correções locais como solução da causa-raiz.
  Simplificação, fronteiras de responsabilidade e capacidades ainda ausentes
  devem ser consideradas quando explicarem a falha; um erro desaparecer não
  comprova que o desenho produz uma Pesquisa de Preços correta.
- **PRÁTICA / evidência de código** — a inferência interna de extração seleciona
  até 15 mil caracteres da fonte, priorizando trechos com preços. Esse orçamento
  não é o histórico completo do Maestro. A ausência de RAG não prova, por si só,
  insuficiência de contexto para essa chamada.
- **HIPÓTESE** — a seleção pode separar preço e unidade/cabeçalho/condições da
  fonte. Nesse caso, aceitar `unidade: null` corrige a perda do lote de itens,
  mas não recupera a informação necessária para a pesquisa.
- **PRÁTICA / diagnóstico concluído** — a comparação do caso real mostrou fonte
  curta e texto de preço/cabeçalho preservado; excesso de contexto ou falta de
  RAG não explicavam aquela falha. A resposta interna que produziu `unidade: null`
  não estava persistida, portanto o motivo semântico específico não foi inventado.
- **DECIDIDO / proposta do usuário aprovada** — ferramentas de acesso às fontes e de
  registro podem ter contratos mais simples, enquanto o próprio Maestro decide
  entre interpretar uma leitura delimitada e delegar investigação a um subagente
  nativo do AGY. A ADR-005 foi atualizada para essa responsabilidade.
- **DECIDIDO / implementação autorizada** — substituir a extração LLM obrigatória
  no catálogo por admissão explícita de observações interpretadas
  pelo Maestro/filho, reutilizando os casos existentes. Unificar a comparação
  canônica por observação/item alvo e oferecer consulta compacta para retomada.
  Detalhes, limites e aceite na
  [proposta por ferramenta](../architecture/price_research_tools_redesign_proposal.md).
- **DECIDIDO / lacuna de contrato endereçada na implementação** — comparabilidade
  passa a carregar `reference_target_key`; `item_key` continua identificando o
  item da fonte. Avaliações históricas sem alvo não são distribuídas ou reescritas
  automaticamente entre itens.

## 2026-11-11 — diagnóstico da Pesquisa de Preços: atualizar AGY primeiro

- **DECIDIDO / instrução do usuário** — executar primeiro a atualização do AGY,
  mantendo a investigação de carga de contexto como etapa separada. Alterações
  locais ou em branch própria estão autorizadas; a complexidade personalizada
  permanece uma hipótese a investigar, não uma causa estabelecida.
- **PRÁTICA / evidência local de diagnóstico** — no replay capturado da água,
  AGY 0.1.23 estima a base fixa (instruções e schemas) em cerca de 75 mil tokens.
  Com teto de 50 mil, a compactação termina em erro explícito de limite; com
  100 mil e a mesma carga, cinco ferramentas e a resposta sintética concluem.
  Histórico compactável não elimina essa base fixa. Isso não comprova uma
  Pesquisa de Preços real concluída nem autoriza descartar candidatos/contexto.
- **PENDENTE** — decidir a adequação do orçamento/carga após avaliar o resultado
  da atualização isolada. Não confundir o controle local de 100 mil com uma
  configuração já aplicada ao app ou ao Railway.

Evidência e limites: [atualização do SDK](../research/2026-11-11-agy-sdk-upgrade.md).

## 2026-11-10 — continuidade visual da entrada e revisão (aprovada)

- **DECIDIDO / direção visual, implementação autorizada pelo usuário** — somente o
  título “Objeto” da revisão passa de 13 para 14 px. Termos de busca permanecem
  recolhidos por padrão. O aviso genérico de alterações não deve distrair de
  edições normais; necessidades de atualização devem aparecer no contexto afetado.
- **DECIDIDO / proposta do usuário, implementação autorizada nesta rodada** —
  apresentar entrada e revisão como estados do mesmo formulário. Após interpretar,
  mudar o título para confirmação, transformar o campo de necessidade no objeto
  revisável e revelar os itens com expansão animada. Anexos conservam sua posição
  abaixo do objeto; seletor Pesquisa de Preços/Benchmarking e ação principal
  conservam sua organização no rodapé, com economicidade de atas entre eles em
  Preços e a ação passando a confirmar a pesquisa. Retirar o campo permanente de
  instruções e abrir instruções à IA por botão junto ao objeto. Usuário deseja
  usar MUI Data Grid para a tabela editável. A proposta contempla pergunta/objetivo
  de Benchmarking, avisos pertinentes, Workspaces recentes e mudanças de anexos/modo
  após interpretar. Substitui a apresentação anterior em duas telas; os momentos
  de preparação e confirmação permanecem distintos na mesma superfície.
- **DECIDIDO / refinamento aprovado pelo usuário** — o objeto organizado
  pela LLM substitui visualmente o texto de entrada, sem exigir uma segunda área
  com o original. A necessidade de atualizar termos deve ser tratada junto à seção
  recolhida “Termos de busca”, com ação “Atualizar termos” e possibilidade de edição
  manual. Pergunta/objetivo de Benchmarking aparece entre objeto/documentos e os
  termos. Dúvidas pertinentes aparecem antes dos itens/termos. Workspaces recentes
  permanecem abaixo. Atualização por IA modifica somente termos; quantidade/unidade
  isoladas não exigem revisão dos termos.
- **DECIDIDO / #205 (2026-12-26)** — o adiamento da tabela opcional em
  Benchmarking foi superado neste escopo. O referencial compartilha os itens
  entre capacidades e permite iniciar Benchmarking sem itens ou intenção.
- **PRÁTICA / inspeção da baseline anterior a esta entrega** — a confirmação guarda o texto
  original como fonte textual consultável pelo Maestro. O aviso visual usa qualquer
  edição (`dirty`), mas a proteção atual de termos considera alteração do objeto
  com termos inalterados e sem revisão explícita. A reinterpretação atual publica
  uma proposta inteira; uma ação restrita a termos precisa preservar os demais
  campos. Esta descrição registra a baseline anterior à #205, que passou a
  aceitar itens opcionais em Benchmarking.

### Fidelidade documental e referencial compartilhado — #205

- **PRÁTICA fornecida pelo usuário** — TR, Edital e Projeto Básico geralmente
  possuem uma definição formal do objeto. Sua redação aplicável prevalece sobre
  sínteses da IA. Preserve também o objeto explícito em texto livre. Use síntese
  apenas quando não houver definição expressa na parte lida.
- **DECIDIDO** — divergências e cobertura parcial são avisos para revisão.
  Tabelas importadas mantêm linhas e edições humanas, com avisos documentais
  pertinentes ao objeto. Termos podem ser atualizados isoladamente e consideram
  as descrições completas dos itens pertinentes.
- **DECIDIDO** — ambos os modos compartilham itens, participação, proveniência e
  autorização excepcional de bases oficiais. Benchmarking aceita unidade e
  quantidade ausentes, zero itens ativos e intenção nula. Relações com mais de
  15 itens oferecem importação facultativa nesse modo. Pesquisa de Preços mantém
  sua exigência de tabela para relações extensas e de unidade nos itens ativos.
  A alternância preserva o referencial confirmado ou em revisão.

## 2026-11-05 — fidelidade dos itens e consulta às fontes referenciais

- **DECIDIDO** — conservar os dois campos existentes: descrição é identificação
  curta; especificação é continuação técnica; juntos descrevem o item completo.
  Não adicionar nome curto, Contexto do item ou Complementos da descrição.
- **PRÁTICA** — em Pesquisa de Preços, a descrição técnica geralmente já está pronta
  numa relação de itens. Respeitar redação/características e remissões explícitas;
  não ampliar cada item com todos os parágrafos do TR. Nomes iguais não fundem itens.
- **DECIDIDO** — repetição natural da fonte é preferível a uma reescrita para caber
  nos campos. Evitar duplicação artificial, requisitos inventados e cortes de características.
- **DECIDIDO** — preservar originais e texto referencial no Workspace e permitir
  leitura pelo Maestro com origem, escopo e cobertura; guardar arquivo não comprova
  acesso agêntico ou leitura integral. Reutilizar o leitor atual, sem absorver RAG/NotebookLM.
- **DECIDIDO** — exibir lacunas em Pontos para conferir na revisão existente, sem
  tela adicional; usuário edita ambos os campos ou pede ajuste à IA na mesma jornada.
- **DECIDIDO** — corrigir a divergência Nginx/backend de upload, mantendo 25 MiB por
  arquivo, 100 MiB/20 arquivos por sessão e os limites documentais atuais.
- **DECIDIDO** — alterações localizadas nos prompts da preparação e, quando preciso,
  nas instruções do Maestro para conhecer/ler referenciais. Configuração de modelos,
  providers e ativação/desativação de thinking/effort NÃO fazem parte desta spec.
- **DECIDIDO** — testes mecânicos verificam contratos; simulações aprovadas não
  substituem avaliar propostas reais dos documentos. Não afirmar fidelidade de LLM
  apenas porque um fake publica um JSON válido.
- **DECIDIDO / CONCLUÍDO em 2026-11-10** — a entrega da [#183](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/183) foi implementada, validada, aprovada pelo usuário e integrada à `main` no merge `6292e07`.
  A spec histórica de origem permanece em [Início: fidelidade e fontes referenciais](../architecture/home_item_fidelity_reference_documents_spec.md); o contrato final consolidado está em [home_item_table_preparation_183_spec.md](../architecture/home_item_table_preparation_183_spec.md).
  A issue foi encerrada; não há pendência de implementação da #183. Não houve deploy nesta conclusão.

**2026-11-02 — DECIDIDO / arquivos no painel da contratação:** Documentos exibe
somente arquivos da contratação principal; anexos de atas e contratos aparecem
junto à respectiva entidade. Atas usam uma linha com número/ano e vigência;
contratos, uma linha com número, fornecedor e valor global. Um arquivo tem link
Abrir arquivo; vários usam um único Arquivos (N), expansível. Associação por tipo
de origem e ID PNCP completo, preservando aquisição/hidratação e ZIP do dossiê.
Referência: `05288790000176-1-000237/2024`, conferida na API pública: três atas,
seis contratos e um arquivo principal; uma ata sem arquivo e contrato com dois.

**2026-11-02 — DECIDIDO / escala do seletor Editais–Atas:** o texto e os contadores
devem usar 13 px, harmonizados às abas internas. Nesta branch, isso aumenta texto
de 12 px e contador de 9 px. O usuário confirmou que aumentar era a intenção.

**2026-11-02 — HISTÓRICO / escala do seletor Editais–Atas:** o pedido inicial era harmonizar
texto/contadores com as abas internas, sem redesenho. Nesta branch o seletor
estava em 12 px (contador 9 px) e as abas internas em 13 px. A dúvida foi
esclarecida: a harmonização deveria aumentar o seletor.

**2026-11-02 — PRÁTICA / disponibilidade PNCP:** o usuário relatou que o portal
pode ficar indisponível por horas e depois voltar a mostrar a mesma contratação.
O caso `27142694000158-1-000257/2026`, no Workspace de ar condicionado split
18.000 BTU, ficou salvo com itens vazios como sucesso em 2026-11-01; em 2026-11-02
a primeira página da API retornou 50 itens. Os consoles das páginas falha/sucesso
continham os mesmos avisos CSS; o HTTP antigo não foi recuperado do histórico.

**2026-11-02 — DECIDIDO / aquisição PNCP:** indisponibilidade, erro HTTP e resposta
inválida não significam ausência de itens, arquivos, atas ou contratos. Preservar
dados já adquiridos e permitir recuperação depois da queda, sem recriar o Workspace.
O prazo curto do cache vazio é validade da evidência de ausência, não estimativa
de duração da queda. Contrato técnico: `docs/architecture/pncp_observability.md`.

**2026-11-01 — DECIDIDO / UX #172:** exceção explícita à independência visual:
CleanPNCP deve usar o tema das abas de detalhes do Normal (fundo, texto/contadores
13 px e divisória simples) e a fonte do contexto lateral. O painel lateral
CleanPNCP deve ter bordas superior e inferior. Nenhuma autorização para igualar
cards, seleção ou outras características entre modos.

**2026-10-31 — DECIDIDO / UX #172:** as aparências Normal e CleanPNCP são independentes.
Mudanças visuais em uma só devem alcançar a outra por pedido explícito. No Normal,
o usuário aprovou nomes/contadores das quatro abas com 13 px e o tema do cabeçalho de
Itens; card e detalhe abaixo devem parecer uma superfície só. Abertura do detalhe
não é seleção visual: remover fundo/borda azuis e badge; a seleção verde fica no Ctrl.
O fundo entre cards deve ter a mesma cor das margens em qualquer estado da seleção.
Fonte: orientação e screenshots do usuário nesta conversa; plano mestre de UX.

**DECIDIDO (integração UX #172, 2026-10-15)** — implementar todas as superfícies e
estados aprovados do protótipo, com suas animações, mesmo quando faltarem funções de
backend dos painéis. Na Início, o percurso real habilita somente texto e usa atalho
após OK para confirmação final/criação do Workspace. Painéis de itens/estatísticas de
Preços e perguntas/acompanhamento de Benchmarking podem ficar vazios ou com placeholder
honesto; isso não autoriza inventar resultados nem absorver o backend dessas funções.
Preços/Benchmarking são capacidades do mesmo Workspace e preservam seleções na troca.
Comentários de código devem apontar a função pendente, referência do protótipo e quando
remover o stub. O plano mestre contém o recorte e o gate: terminar auditoria/planejamento
e parar para o usuário trocar a conversa principal para Luna antes de iniciar o goal.

**DECIDIDO (limite definitivo #174, 2026-10-12)** — o usuário restringiu esta issue
à configuração/reuso do comportamento agêntico/documental existente na conversa
temporária da Início. Não modificar código do Maestro/leitor comum nem implementar
melhorias de formatos/faixas/orçamento de contexto aqui. Se hoje o Maestro lê só
parte do documento, a Início conserva essa limitação com aviso/lacunas, sem prometer
leitura integral. Melhorias pertencem às issues documentais/agênticas do app.
Supersede a ampliação anterior da #174 para completar uma capacidade comum.

**SUPERSEDIDO (correção anterior #174, 2026-10-12 — ferramentas documentais comuns)** — o usuário
determinou que a conversa preparatória reutilize as capacidades documentais do
Maestro via AGY, não uma implementação somente da Home. Completar leitura de faixas,
contexto/continuação e formatos no módulo compartilhado, conectando ambos os agentes.
Missão, história e origem/escopo das fontes são diferentes; não duplicar leitor ou
forçar IDs PNCP/candidato para uploads. #70/ADR-008 e #148/#94 são antecedentes;
#62/#63 planejam RAG/NotebookLM, mas não estão implementadas/ativadas e seus textos
antigos de auto-preferência não superam ADR-008. A #174 não absorve essas estratégias.

**DECIDIDO / CONSOLIDADO (engenharia Início 2026-10-12)** — a #174 tem spec executável
home_intake_backend_spec.md e três fatias TDD na mesma issue: preparar/interpretar,
iterar/validar, confirmar/descobrir. O recorte de preparação foi supersedido como plano.
Sessão preparatória é volátil, com histórico SDK/temporários, sem DB de rascunhos.
Somente após confirmar, recibo idempotente/estado compacto da descoberta pertencem
ao Workspace e persistem sem depender da conversa apagada. São dados de um Workspace
já criado, não infraestrutura de retomada da preparação. ready-for-agent não declara
código, testes, merge ou deploy concluídos.

**DECIDIDO (Q1/Q2, Início 2026-10-12)** — o usuário aprovou unidade obrigatória
e quantidade opcional para confirmar itens de Preços, sem inventar quantidade 1 ou
calcular total enquanto ela estiver ausente. A conversa preparatória será descartada
somente após criação bem-sucedida, preservando base/JSON/fontes finais; em falha, manter
a preparação para retry. Essas decisões encerram as duas perguntas de produto da #174.

**DECIDIDO (fork Início 2026-10-12 — escopo e tracker)** — o usuário aprovou a
interface de teste/percurso e criar issue de backend própria integrada à mãe #172.
A #174 registra essa entrega em planejamento. Usar grill-with-docs apenas quando
houver escolhas reais de produto; resolver boas práticas de implementação sem pedir
aprovação artificial. Campos ausentes e política de descarte foram depois fechados
por Q1/Q2 acima; não continuam pendentes. Nenhum código do app começou nesta preparação.

**DECIDIDO (Início 2026-10-12 — agente preparatório e estado mínimo)** — interpretar
a entrada com agente AGY próprio, separado do Maestro, com histórico e ferramentas
para ler/cross-check de múltiplos arquivos e iterar com o usuário. Não limitar a
extração a uma chamada LLM. A proposta em JSON estruturado é um único estado atual;
persisti-la é uma opção barata, não uma obrigação de guardar vários rascunhos.
Não criar infraestrutura própria de arquivos/checkpoints para retomar preparação
após reinício. Histórico/armazenamento interno do SDK e temporários necessários à
leitura são diferentes desse requisito. Q2 posteriormente fixou descarte da conversa
após criação bem-sucedida, preservando base/fontes; a alternativa de retenção oculta
não é a direção atual.

**DECIDIDO (Início 2026-10-12 — confirmação não é versionamento preparatório)** —
independentemente de quantas iterações houver, a rev-01 nasce apenas na confirmação
final e criação do Workspace. O mecanismo existente de Research Referential só é
reutilizado nessa passagem. Rev-01 → rev-02 é uma mudança posterior de objeto já
confirmado; há estrutura de dados, mas a tela/fluxo UX não foi definida aqui e não
faz parte desta entrega. Não confundir a conversa preparatória com essa revisão.

**DECIDIDO (UX 2026-10-12 — ordem de integração)** — começar pelo backend da nova
Início; somente depois integrar Configurações, o frontend da Início e o Workspace.
Supersede a direção anterior de Configurações primeiro e encerra a alternativa de
integrar todo o Workspace sobre a Início antiga sem preparar seus dados referenciais.
A #172 acompanha a integração visual; a preparação do backend precisa reutilizar o
referencial revisionado da #104/#98, sem absorver #100, #128/#129 ou #130.

**IDEIA (UX 2026-10-12 — separar a nova Início da integração visual)** — o usuário
considera preservar temporariamente a Início atual e integrar primeiro Configurações
e o Workspace, incluindo transições/animações, para não bloquear essa entrega nos
contratos de interpretação pré-Workspace. Depois implementar a preparação de texto/
múltiplos arquivos e sua revisão, e então integrar a nova Início. A alternativa é
implementar esse backend primeiro e só depois integrar todas as telas. A ordem
foi resolvida pela decisão acima: backend da Início primeiro. Esta entrada conserva
o histórico das alternativas, não uma ordem ainda aberta.

**IDEIA SUPERSEDIDA (UX 2026-10-12 — interpretação da entrada)** — a proposta de
chamada LLM isolada de tarefa foi substituída pelo agente preparatório AGY com
histórico e ferramentas, conforme decisão acima. Mantém-se a separação da persona
do Maestro; infraestrutura existente não prova que essa jornada já esteja implementada.

**PRÁTICA (inspeção 2026-10-12 — compatibilidade temporária)** — a Home atual fornece
texto/objeto e fonte de busca, não uma lista confirmada dos itens a pesquisar. Itens
PNCP das contratações encontradas continuam disponíveis, mas são dados diferentes
dos itens de referência do usuário. Dois testes isolados comprovaram criação e
projeção local de Editais/Atas; isso não comprova compatibilidade com o Workspace
aprovado inteiro. O painel de pesquisas por item depende de uma fonte real para
essa lista. Não inferir ou preencher essa lista silenciosamente para completar o layout.

**DECIDIDO (UX 2026-10-12 — continuidade antes da #172)** — antes de integrar
as telas, auditar a completude do ux_master_plan contra protótipos finais,
inventário de motion, documentos e trackers atuais. #162 foi integrada em main
no PR #173; registros que a tratam como não iniciada/em execução são históricos.
O plano mestre e o inventário, antes apenas locais, foram preservados no worktree
codex/ux-integration-172 junto das auditorias de continuidade.

**PRÁTICA (UX 2026-10-12 — base de implementação)** — o código atual já possui
preferências locais Normal/CleanPNCP e detalhe abaixo/lateral entregues na #162.
A Home ainda cria a partir de texto e aguarda a descoberta PNCP antes do retorno;
o fluxo aprovado de interpretar texto/múltiplos arquivos, revisar e confirmar
antes do Workspace exige fechar esses contratos reais, além das transições visuais.

**PENDENTE (UX 2026-10-12 — execução da #172)** — direção atual solicitada:
backend da Início → Configurações → frontend da Início → Workspace compartilhado.
Conferir semântica/copy das duas
configurações existentes, referências visuais locais mais recentes, preservação de
rascunhos/leitura na navegação e dependências de painéis reais. Não transformar
protótipos fictícios de estatística/Benchmarking em dados do app. O relatório
ux_master_plan_audit_2026-10-12.md discrimina o que foi corrigido e o que falta
especificar; ainda não declara a integração inteira ready-for-agent.

**DECIDIDO (UX final da Home, reconciliado em 2026-10-12)** — o modo fica no
rodapé do compositor; falha de um arquivo mantém Criar Workspace desabilitado
até corrigir ou remover esse arquivo, conservando o restante da entrada.
A decisão final supersede os registros antigos sobre confirmar apesar de um
anexo ainda falho. Recentes pertence à Entrada/primeiro uso; revisões e estados
transitórios/erro seguem a composição final do protótipo.

**DECIDIDO (2026-10-10 — divisão de entregas entre issues)** — #161 está fechada
com implementação e977ee4; seu encerramento registra limites de validação. #162 está
em execução autorizada e absorve apenas os contratos planejados de browser local,
busca textual/paginação/contagens, apresentação de estados e referências @ata.
#134 conserva facetas e composição de filtros; #107 conserva verificação de zero
versus ausência e superfícies residuais; #141 passa a @ explícito, sem foco automático
pelo card nem botões adicionais, e conserva cobertura residual de composer/histórico.
#130 conserva expansão remota além do orçamento inicial. Cobertura prevista não fecha
outras issues: após #162, marcar somente o que os commits/testes efetivamente entregarem.
#169 é pai de #170/#171, já fechadas (ecbb11d/efd0a07): reconciliar essa linha antes
da Etapa 2 da #162, reutilizando wake–drain–idle e prioridade foreground. Cold start,
SSE e política geral de tráfego passivo continuam na #168. #127 permanece fechado
no mapa textual #98; arquivos da ata usam seu Dossier existente. Os registros antigos
de #162 não iniciada/needs-triage são supersedidos por este checkpoint e pela spec
workspace_browser_editais_atas_spec.md; não comprovam integração ou deploy.

`tipo`: memória de trabalho durável / second brain do projeto

`atualizado_em`: `2026-10-12`

Este caderno preserva conhecimentos práticos trazidos pelo usuário, ideias de produto e perguntas ainda abertas. Ele evita que decisões de licitações se percam entre conversas, sem misturar níveis de autoridade:

- **DECIDIDO** — confirmado pelo usuário e registrado em ADR, spec ou glossário;
- **PRÁTICA** — conhecimento de campo informado pelo usuário; orienta o produto, mas pode precisar de fonte normativa quando virar regra automática;
- **HIPÓTESE** — interpretação ou desenho ainda a validar;
- **IDEIA** — oportunidade de produto ainda não priorizada;
- **PENDENTE** — decisão que depende do usuário, pesquisa ou protótipo.

Agentes devem ler este arquivo antes de discutir domínio, Pesquisa de Preços, Benchmarking, CATMAT/CATSER, estatística ou comportamento do Maestro. Ao aprender algo novo, devem acrescentá-lo com data e status, preservar a formulação anterior quando houver evolução e ligar a ADR/spec/issue que eventualmente o tornar canônico.

Este arquivo não substitui:

- [`CONTEXT.md`](../../CONTEXT.md), que é apenas o glossário canônico;
- [`docs/adr/`](../adr/), que registra decisões arquiteturais difíceis de reverter;
- specs em [`docs/architecture/`](../architecture/), que definem comportamento implementável;
- notas datadas em [`docs/research/`](../research/), que registram investigação e fontes.

## 1. Modelo mental consolidado

### Workspace e capacidades

- **DECIDIDO** — Pesquisa de Preços e Benchmarking são capacidades diferentes dentro do mesmo Workspace. Trocar a capacidade ativa não cria por si só uma nova revisão do Research Referential e não converte evidências entre capacidades. Referência: ADR-014.
- **DECIDIDO** — não existe um `ResearchEngine` universal. Procurement fornece fatos de fonte; cada capacidade de pesquisa possui seus próprios achados/evidências; Workspace Core possui o Research Referential e a futura curadoria de memória.
- **DECIDIDO** — conversa é interface e histórico de interação, não dona do caso. Excluir uma conversa não exclui candidatos, referencial, evidências, decisões, relatórios, achados ou memória confirmada.

### Investigação adaptativa e filhos

- **DECIDIDO** — “análise profunda” é a intenção de investigar cuidadosamente uma pergunta sobre candidato, não um nível rígido de processamento nem a obrigação de criar sempre um subagente. Maestro escolhe o caminho mínimo suficiente e pode aprofundar ou ampliar conforme evidência, incerteza e contexto.
- **DECIDIDO** — a unidade durável de trabalho é a `Investigation`, centrada numa pergunta ou subproblema. Candidato é um vínculo importante, não a identidade exclusiva: uma investigação pode tratar um candidato ou comparar a mesma questão em vários.
- **DECIDIDO** — Maestro é o único interlocutor principal e dono da topologia. Usuário pode pedir por chat, `@candidato` ou ação no card com pergunta obrigatória; Maestro também pode iniciar autonomamente. Filho conversa de volta com Maestro e pode pedir outra perspectiva, mas não cria filhos aninhados inicialmente.
- **DECIDIDO** — leitura focal de documento, trajetória focada em candidato, retomada do mesmo filho, nova trajetória independente e fan-out entre candidatos são estratégias intercambiáveis. A topologia não será congelada como “um agente permanente por candidato”.
- **DECIDIDO** — retomar a conversa original do filho é preferível enquanto seu contexto for válido, pois o histórico é mais rico que um resumo. Quando necessário, um checkpoint semântico preserva missão, progresso, decisões, restrições, caminhos tentados, perguntas abertas, fontes importantes e próximos passos; não preserva Chain-of-Thought privado.
- **DECIDIDO** — duas trajetórias podem analisar o mesmo candidato quando houver motivo explícito, como verificação independente, especialização, contexto poluído/obsoleto ou paralelismo útil. Maestro reconcilia as conclusões; o sistema não mistura respostas automaticamente.
- **DECIDIDO** — conversa, trajetória e checkpoint mantêm continuidade operacional, mas não são verdade do caso. Filho propõe achados; Maestro integra; verificação determinística e o módulo da capacidade decidem o que entra no Research Ledger.
- **DECIDIDO** — Research Artifact é uma síntese legível da investigação — pergunta, escopo, fontes, conclusões, evidências, limitações e questões abertas — projetada sobre a Investigation e o Research Ledger, não outro banco de conhecimento.
- **DECIDIDO** — finding sintético pode agregar várias fontes e deve indicar quais sustentam cada proposição. Marcadores podem abrir hover/preview e navegar para arquivo, página, trecho ou locator de OCR/texto quando disponível, preservando a identidade e a verificação próprias do app.
- **DECIDIDO** — hipóteses úteis e linhas ainda nebulosas permanecem como estado vivo/fog da Investigation; não precisam ser descartadas nem promovidas prematuramente a Finding.
- **DECIDIDO** — um harness futuro de long research só pode substituir a implementação atrás de `AgentProtocol` ou operar subordinado ao Maestro com saída normalizada. O usuário recebe uma síntese coerente, nunca respostas gigantes concorrentes, e nenhum harness reduz auditabilidade ou qualidade da evidência.
- **DECIDIDO** — estratégias de investigação precisam ser comparáveis por metadados seguros e neutros: estratégia/versão, escopo, transições relevantes, steering, conclusão/falha, tempo/custo quando disponível e rendimento de evidência admitida. Essa telemetria serve a evals, não é evidência do caso nem raciocínio privado.
- **DECIDIDO** — a engenharia da #94 preserva três donos distintos: `Investigation` guarda missão/continuidade no Workspace; `WorkspaceConversation` + `WorkspaceTurn`/atividade guardam conversa e execução; cada capability continua dona de sua evidência. `Investigation` sobrevive à exclusão de conversa e referencia trajetórias/checkpoints sem duplicar transcript nem Research Ledger.
- **DECIDIDO** — retomar a trajetória física do filho é uma otimização do adapter, não um requisito estrutural. Quando o harness não oferece retomada endereçável, a continuidade usa uma trajetória sucessora explicitamente ligada, inicializada por checkpoint semântico + estado confiável do Workspace. Isso evita depender de detalhes privados do AGY 0.1.8.
- **DECIDIDO** — steering durante turno ativo não abre segundo turno nem segunda lease. A mensagem é persistida em fila ordenada do turno do Maestro e aplicada na primeira fronteira segura; mensagem que chega tarde demais é promovida ao próximo turno em vez de rejeitada/perdida. HITL bloqueador continua sendo mecanismo distinto.
- **DECIDIDO** — RAG, NotebookLM e outros harnesses de long research permanecem estratégias futuras avaliáveis. Nenhum deles é pré-requisito nem default arquitetural; devem provar ganho por evals sem enfraquecer evidência, provenance ou o contrato de saída do app.
- **PENDENTE** — a primeira semântica de evidência/coverage de Benchmarking continua pertencendo à capability futura; #94 não criará ledger fictício para preencher esse espaço. Referência: `docs/architecture/deep_analysis_investigation_engineering_spec.md`.

### Turno do Maestro, atividade ao vivo e steering

- **DECIDIDO (Configurações, esclarecimento do usuário em 2026-10-15)** — `Exibir raciocínio` significa mostrar, durante a geração, o conteúdo `THOUGHT` disponibilizado pelo modelo/provedor; não é um resumo produzido pelo app. O toggle existente controla essa visibilidade: desligado, oculta o texto de pensamento, mas a atividade separada de ferramentas/progresso pode continuar visível. A copy deve explicar esse efeito diretamente. Referências alinhadas: ADR-016 e `CONTEXT.md`.
- **DECIDIDO** — ao abrir ou reabrir um Workspace, o ponto de entrada continua sendo o navegador de contratações familiar ao PNCP: cards com identificação PNCP, órgão, objeto, valores e demais metadados, expansão da lista de itens, acesso a detalhes, fontes e documentos. Chat, análise profunda, artefatos e novos painéis complementam essa superfície; não a substituem.
- **DECIDIDO** — o Maestro pode filtrar temporariamente o navegador, destacar uma contratação e deslocar a tela até ela para tornar sua atuação espacialmente compreensível. Esses efeitos devem permanecer visíveis, explicáveis e reversíveis; não alteram disposição do candidato, elegibilidade de evidência, ordem canônica de descoberta ou presença no Workspace.
- **DECIDIDO** — durante um turno ativo, a interface mantém separados três elementos: mensagens que dirigem o trabalho, uma atividade incremental legível e a resposta final. A atividade incremental projeta resumos seguros de progresso, ações de ferramentas e atribuição a filhos; não é resposta final, evidência canônica nem Chain-of-Thought privado. A resposta final aparece como mensagem própria quando o turno alcança um estado terminal.
- **DECIDIDO** — o usuário pode orientar o Maestro enquanto o turno está ativo. Uma mensagem pode ser aplicada imediatamente ao trabalho em curso ou permanecer enfileirada para a próxima fronteira segura, preservando ordem, contexto e o trabalho útil já produzido. O padrão `immediate`/`queued` observado no AGY é precedente de interação, não um tipo de conhecimento do domínio.
- **DECIDIDO** — mesmo quando o painel somente leitura de um filho está aberto, o compositor continua endereçado ao Maestro. O Maestro pode incorporar a orientação, encaminhá-la ao filho adequado, replanejar ou iniciar outra trajetória.
- **DECIDIDO** — o chat é o fio de diálogo e controle do Maestro, mas sua função não determina que ele ocupe sempre a maior área visual. Workspace, Candidate Dossier, documento, mapa, evidência ou relatório podem ser a superfície focal sem criar outra conversa ou outro dono da pesquisa.
- **DECIDIDO** — adotar em alto nível uma shell adaptativa inspirada no ChatGPT Work: em desktop, o artefato ou Workspace ocupa a área principal e o chat pode permanecer lateral/inferior, expansível até se tornar a vista principal; em mobile, alternar entre vistas completas com estado e progresso persistentes em vez de comprimir duas colunas. A composição exata continua pendente de protótipo. Referências de interação: [ChatGPT Work](https://learn.chatgpt.com/docs/get-started-with-work), [visualização de artefatos](https://learn.chatgpt.com/docs/artifacts-viewer) e ADR-016.
- **DECIDIDO** — a #94 será validada também por narrativas E2E de uso real em licitações, cobrindo pergunta simples de candidato, análise profunda de um candidato, pergunta transversal a vários candidatos, steering durante turno ativo, dúvida ad hoc surgida no processo e retomada dias depois/depois de apagar conversa. Essas narrativas são trava de produto contra uma implementação agent-centric que obrigue o usuário a pensar em harness, trajetória ou checkpoint. Referência: `docs/architecture/deep_analysis_investigation_e2e_scenarios.md`.
- **PENDENTE** — validar em protótipo os rótulos, o default e a apresentação responsiva de envio imediato versus enfileirado. Recomendação atual: envio normal entra na fila durante trabalho ativo; “interromper e enviar agora” fica como ação secundária explícita. Tracker: #94.
- **PENDENTE** — prototipar os estados chat focal, chat acoplado e conteúdo focal em desktop e mobile antes de fixar a composição visual da #94; a conversa e o estado de turno devem permanecer os mesmos ao trocar de apresentação.

### Continuidade arquitetural da #94

- **DECIDIDO** — `docs/architecture/deep_analysis_investigation.md` é o documento-pai obrigatório da #94. A regra central recuperada do grill é: **a Investigation é question-centric; a profundidade pode ser candidate-centric**. Uma implementação que parta apenas da engineering spec/tickets e não carregue ativamente esse documento está fora do processo decidido.
- **DECIDIDO** — o continuum adaptativo inclui leitura focal, filho focado, filho longo/retomável, varredura ampla em batches, fan-out limitado quando a decomposição compensa e síntese/verificação. Trabalho amplo não implica um agente por candidato.
- **DECIDIDO** — ReSum, DeerFlow, Hermes e Step-DeepResearch são precedentes concretos com graus diferentes de reuso; AGY continua o único orquestrador inicial. Reuso de código preserva avisos/licença; reuso conceitual é creditado; uma adaptação materialmente diferente recebe identidade própria em vez de manter indevidamente o nome do método original.
- **DECIDIDO** — um filho pode registrar um Finding por operação restrita/auditada da capability quando os invariantes de evidência/proveniência são satisfeitos, sem ratificação ritual do Maestro. Isso não dá autoridade genérica de escrita ao filho nem permite contornar o Research Ledger dono.
- **DECIDIDO** — Findings preservam proveniência externa e investigativa, podem ser contestados/superados sem reescrever o histórico e não desaparecem ao arquivar a Investigation. Hipóteses provisórias permanecem ligadas à Investigation e não vazam por padrão para conversas não relacionadas.

### Research Referential, Dossier e conhecimento

- **DECIDIDO** — o Research Referential representa o entendimento confirmado da necessidade: objeto, requisitos, objetivo, preocupações, hipóteses e perguntas abertas. Uma mudança material confirmada cria uma revisão sucessora imutável.
- **DECIDIDO** — o Candidate Dossier é a projeção focalizada de um candidato por uso. Ele combina fatos PNCP, itens, arquivos, evidências, decisões, estado de pesquisa e conhecimento confirmado, mas não possui banco próprio. Referência: #127 e `candidate_dossier_spec.md`.
- **DECIDIDO** — Research Findings permanecem no Research Ledger da capacidade. Learning Proposals são sugestões não bloqueadoras. Apenas aceitação explícita promove uma proposta para Experiential Memory. Research Decision Requests são HITL bloqueador ligado ao estado da pesquisa. Referência: ADR-015 e #126.
- **PRÁTICA** — dúvidas relevantes surgem durante a análise de um processo e não podem ser todas previstas no Research Referential inicial. Exemplos concretos: verificar, naquele momento, se a exigência de garantia contratual é adequada ao risco de uma gestão integrada de aterro sanitário desativado; localizar fonte pública para o preço de um item específico, como tratamento de chorume.
- **DECIDIDO** — o Maestro aceita uma investigação ad hoc a qualquer momento do Workspace, preserva o contexto do processo e encaminha a pergunta para a capacidade/fonte adequada sem exigir planejamento prévio.
- **DECIDIDO** — a investigação ad hoc pode produzir tipos diferentes de estado: resposta conversacional transitória; Research Finding com fonte quando a conclusão for útil ao caso; PriceObservation quando surgir evidência de preço; Learning Proposal quando houver uma lição reutilizável; proposta de nova revisão do Research Referential somente quando a descoberta mudar materialmente o entendimento confirmado da necessidade.
- **DECIDIDO** — cada investigação preserva pergunta, contexto que a originou, fontes consultadas, progresso, resposta/conclusão, limitações, vínculos com candidato/item/documento e eventual efeito sobre o estado da pesquisa. Isso cria rastreabilidade sem transformar toda dúvida em uma revisão do referencial.

## 2. Pesquisa de Preços — conhecimento do domínio

### Evidência e amostra

- **DECIDIDO** — um `PriceObservation` é um preço factual por item ou lote, com fonte, unidade, quantidade, base de preço, citação e verificação. Comparabilidade é uma avaliação separada e vinculada à revisão do Research Referential. Referência: ADR-012.
- **DECIDIDO** — alvo operacional padrão de cinco observações diretamente comparáveis de fontes distintas; se o usuário pedir explicitamente outra quantidade de referências, ela substitui a meta padrão para o alvo correspondente. O mínimo utilizável permanece três; quando a meta ativa não for alcançada, a limitação deve ser explícita. A meta não funciona como cutoff rígido de busca.
- **DECIDIDO (histórico; supersedido em 2026-12-09 quanto à seleção)** — observações parciais permanecem visíveis, mas não entram automaticamente na estatística primária.
- **DECIDIDO** — `PriceEvidenceService` é dono da evidência, comparabilidade revisionada, relações/transformações da #166 e da montagem canônica da população comparável. Essa montagem ocorre por um único caminho reutilizado pelo relatório ao vivo; média, mediana, quartis, dispersão e saneamento pertencem exclusivamente ao módulo estatístico determinístico. Historicamente esse caminho também servia ao congelamento, supersedido em 2026-12-09.
- **DECIDIDO** — o conjunto amplo de evidências pode conter preço unitário e global, mas a população entregue ao módulo estatístico já deve estar tipada como preço unitário comparável. Se uma medida global chegar nessa população, é erro interno; não deve ser silenciosamente filtrada. Interfaces escalares `List[float]` sem proveniência não fazem parte do contrato final da #131.
- **PRÁTICA** — preferir preços homologados. Preços estimados oficialmente publicados podem suplementar a pesquisa somente depois de busca adicional por homologados e devem permanecer identificados em distribuição separada.
- **IDEIA** — uma pesquisa futura restrita a atas de registro de preços pode ser útil, mas deverá ser política explícita de seleção de fonte; não pode alterar silenciosamente a validade de evidências existentes.

### Como comparar

- **PRÁTICA** — a comparação deve percorrer critérios de forma estruturada e explicável, confrontando descrição, especificação, unidade, quantidade, escopo, condições e diferenças materiais; não basta similaridade textual ou código de catálogo.
- **DECIDIDO** — o produto registra justificativa estruturada e evidência, não Chain-of-Thought privado do modelo.
- **PRÁTICA** — um mesmo candidato pode fornecer zero, uma ou várias observações úteis; o total global da contratação não representa automaticamente um preço comparável.
- **PRÁTICA** — valor unitário e valor global respondem perguntas diferentes. Só podem compartilhar uma visualização quando a base, unidade, quantidade e composição estão explicitamente reconciliadas.
- **DECIDIDO** — nas tabelas do relatório, **Preço coletado** significa o valor exatamente observado na fonte/PDF e **Preço comparável** significa o valor unitário na base de comparação. Para `same_basis` eles podem coincidir; para `derived_from_global` e `converted_basis` permanecem lado a lado, com fórmula/razão e proveniência da transformação.
- **DECIDIDO** — a relação entre o preço observado e a base procurada é revisionada e possui quatro estados: `same_basis`, `derived_from_global`, `converted_basis` e `unclear`. Essa relação é ortogonal à comparabilidade qualitativa. Historicamente era ortogonal ao score 0–100 apresentado como percentual, supersedido em 2026-12-09. Referência: ADR-012 e #166.
- **DECIDIDO** — `derived_from_global` é restrito a valor global cujo próprio documento sustenta os divisores necessários (quantidade, período ou composição). A LLM decide se a decomposição é semanticamente válida e identifica os operandos; o backend executa a conta determinística. Não se inventa estrutura ausente com base apenas em costume ou conhecimento paramétrico.
- **DECIDIDO (histórico; supersedido em 2026-12-09 quanto ao aceite)** — `converted_basis` muda a base comercial observada, como caixa com 100 unidades -> unidade. O sistema pode propor/calcular e exibir automaticamente o original, o convertido e o motivo; aceitação explícita era exigida antes de o valor convertido entrar na população estatística primária.
- **DECIDIDO** — o relatório de preços é um artefato de trabalho flexível e organiza três grupos metodológicos: preços na mesma base, preços calculados a partir do valor global e preços convertidos para a base de comparação. A escala qualitativa ativa aparece por linha. Historicamente o score 0–100 aparecia como percentual dentro desses grupos e `direct`/`partial` eram estados internos, regra supersedida em 2026-12-09.
- **DECIDIDO** — valores transformados aparecem como sugestão marcada com `*`. No app/visualizador, a nota associada mostra fórmula/motivo e miniaturas das evidências que sustentam os operandos; se vários operandos vierem do mesmo trecho, uma miniatura basta. O preço original continua ligado à sua evidência original. No Excel, as notas são textuais e ficam após as tabelas, com contratação/documento, página/locator e trechos verificados; não é necessária uma aba só de evidências.
- **DECIDIDO** — no Excel de trabalho, o valor transformado sugerido pode ser projetado como fórmula editável. O registro persistido continua guardando o resultado calculado deterministicamente e sua proveniência.
- **DECIDIDO** — média, mediana, quartis, dispersão e preço de referência são calculados somente sobre valores unitários comparáveis. Valor global nunca entra diretamente na série estatística; quando a fonte só oferece global, é necessário `derived_from_global`. Depois de definido o preço unitário de referência, o valor total da pesquisa é calculado separadamente como preço unitário adotado × quantidade requerida. A #131 é dona do módulo estatístico determinístico que consolidará essa regra.
- **DECIDIDO** — evidence quotes usados em Price Observations/transformações passam por um módulo próprio e substituível de verificação. A implementação atual é deliberadamente um placeholder permissivo que retorna `true`; match normalizado serve apenas para localizar a página quando for trivial. A #167 medirá por evals se alucinações/OCR justificam verificação real e, se justificarem, decidirá entre exato, fuzzy e/ou recuperação por LLM leve configurável.
- **DECIDIDO (histórico; supersedido em 2026-12-09)** — a aceitação de `converted_basis` valia para a transformação exata naquela revisão do Research Referential, mas #166 não criaria um fluxo pesado de aprovação: o comportamento existente de sugestão/aceitação governava a entrada na estatística primária.
- **DECIDIDO** — como `NormalizationProposal` e `DerivedComparableObservation` nunca entraram em uso, #166 os substitui integralmente por `PriceBasisTransformation`, sem camada de compatibilidade ou migração de dados históricos.
- **PENDENTE** — o mockup visual completo da tabela/relatório com todos os cálculos fica fora da #166; deve ser tratado na etapa de visualização após o contrato de transformação e o módulo estatístico estarem estabilizados.
- **PRÁTICA** — este fluxo de Pesquisa de Preços não precisa de um mecanismo genérico para preços de tabelas oficiais de custos de obras/serviços de engenharia; esse caso permanece fora do recorte atual.

### Objetivo da pesquisa

- **DECIDIDO** — objetivos `neutral`, `upper-oriented`, `lower-oriented`, `bounded` e `exploratory` orientam busca e metodologia, mas não alteram validade, não escondem evidência contrária e não transformam o alvo em resposta.
- **PRÁTICA** — intervalos inferior/superior podem representar restrição de planejamento ou investigação, não uma autorização para descartar preços fora da faixa.

### Tipos de objeto e comportamento

- **PRÁTICA** — bens simples e padronizados favorecem comparação item a item, unidade normalizada e sinais de catálogo mais fortes.
- **PRÁTICA** — serviços exigem atenção a escopo, local, duração, composição de equipe, nível de serviço e obrigações acessórias.
- **PRÁTICA** — Serviço DEMO possui itens independentes; comparar item a item e evitar que o total agregado esconda composições diferentes.
- **PRÁTICA** — contratação integrada/agregada e serviço de engenharia complexo devem ser entendidos como um todo; um código ou item isolado raramente representa o objeto.
- **PRÁTICA** — obra/serviço simples referenciado por sistemas como SINAPI/EMOP pode exigir uma trilha metodológica diferente da pesquisa PNCP comum.
- **PRÁTICA** — objeto aparentemente direcionado a marca/modelo é um sinal investigativo, não motivo para encerrar a busca. A pesquisa deve registrar taxa de encontro e evidências das especificações que formam o cluster.

## 3. Mapa estatístico vivo

- **IDEIA** — criar um mapa horizontal de pontos, inspirado apenas no experimento do AI Studio, com cada preço navegável até contratação, item e evidência.
- **IDEIA** — renderizar o valor ou intervalo de referência como linha/banda de cor própria, nunca como ponto da distribuição.
- **IDEIA** — permitir alternância visual entre valor unitário e valor global como fatos de fonte, deixando claro que a população estatística da Pesquisa de Preços usa valor unitário.
- **PRÁTICA** — o Manual de Orientação de Pesquisa de Preços do STJ (4ª edição) exemplifica o saneamento comparando cada preço com a média dos demais: excessivamente elevado quando supera 125% dessa média e, após retirar os elevados, inexequível quando fica abaixo de 75% da média dos demais. O manual declara o método exemplificativo e admite outros critérios fundamentados. Fonte: `docs/research/2026-09-10-price-statistics-catmat-catser-primary-sources.md`.
- **PRÁTICA** — o STJ usa o coeficiente de variação como exemplo para escolher estimador: CV <= 25% indica média; CV > 25% indica mediana. Isso é diferente da regra de saneamento acima.
- **IDEIA** — comparar visualmente média, mediana, quartis, CV e métodos saneados versionados. `Média ± 1 desvio-padrão` pode existir como overlay descritivo de dispersão, sem ser chamado de método do STJ nem de faixa automática de aceitabilidade.
- **IDEIA** — atualizar o mapa à medida que páginas PNCP, itens, preços, evidências e avaliações chegam. Um ponto pode evoluir de “descoberto” para “fundamentado” e “comparável”, preservando identidade e histórico visual.
- **DECIDIDO** — o mapa deve separar claramente preço bruto/exploratório de `PriceObservation` auditável e de observação elegível para a estatística primária.
- **DECIDIDO** — relatórios de trabalho consomem o resultado estatístico completo e sua população exata; `ReportService` não recompõe seleção nem recalcula a partir de retalhos/fallbacks legados. O PDF não possui corte arbitrário de 15 evidências antes da formação dos grupos metodológicos. Historicamente a mesma projeção servia ao congelamento, supersedido em 2026-12-09.
- **DECIDIDO (histórico; supersedido em 2026-12-09 quanto ao congelamento)** — no relatório de preços, `frozen_report_id` referenciava somente congelamento de Price Evidence com projeção estatística completa. O freeze antigo baseado apenas em candidatos e o payload escalar `valores_para_estatistica` não faziam parte do contrato da #131.
- **DECIDIDO** — outlier estatístico é alerta para investigação; não é exclusão, não decide comparabilidade e não apaga o ponto.
- **DECIDIDO** — o mapa é uma projeção reconstruível sobre Procurement e Price Research, distinta do ledger de preços e do histórico de PDFs emitidos (antes, relatório final congelado; supersedido em 2026-12-09).
- **PENDENTE** — decidir a população visual inicial, overlays permitidos e semântica das animações do mapa. As relações de base e transformações seguem ADR-012/#166; o módulo estatístico compartilhado permanece na #131. Tracker: #128.

## 4. CATMAT/CATSER

- **DECIDIDO** — CATMAT/CATSER é sinal positivo item a item dentro de Pesquisa de Preços ou Benchmarking; não é terceiro modo, gate negativo ou prova de comparabilidade. Referência: ADR-013.
- **PRÁTICA** — a descrição livre publicada no item pode carregar a especificação efetivamente comprada e pode divergir do rótulo ou da qualidade do código catalogado. Portanto, código e descrição devem ser avaliados separadamente.
- **HIPÓTESE** — o app pode gerar um `Catalog Referential` a partir dos itens do Research Referential: um conjunto versionado de códigos e descrições plausíveis, potencialmente um-para-muitos, usado para descoberta e investigação.
- **HIPÓTESE** — para cada item encontrado, o Maestro pode confrontar quatro sinais: código PNCP, descrição oficial do catálogo, descrição livre do item e requisito do Research Referential.
- **IDEIA** — códigos exatos/coerentes podem elevar prioridade; códigos relacionados podem ampliar keywords; conflito código × descrição pode destacar um ponto investigativo; ausência ou divergência nunca reduz recall.
- **IDEIA** — o mapa pode usar cor/forma/facet para sinal exato, relacionado, genérico, conflitante, ausente ou desconhecido, com lente reversível e contagem visível do que saiu da vista.
- **PENDENTE** — confirmar fonte oficial, busca/hierarquia, governança do referencial de catálogo e escopo do índice. Tracker: #129.
- **PRÁTICA** — a API oficial do Compras.gov permite consultar itens CATMAT por descrição/código e itens CATSER pela estrutura/código, com retorno de nomes/descrições e paginação; o PNCP também publica `catalogoCodigoItem`, dados do catálogo e categoria no item da contratação.
- **IDEIA** — a API oficial do Compras.gov possui módulo de Pesquisa de Preço por código CATMAT/CATSER. Isso pode funcionar como via adicional de descoberta para perguntas pontuais e para ampliar a pesquisa, preservando que o escopo dessa base é Compras.gov/SIASG e não todo o PNCP.

## 5. Escala e cobertura PNCP

- **DECIDIDO — oportunidade por recurso, sem inferir bloqueio sistêmico (2026-11-02):** a revisão cumulativa reproduziu documentos saudáveis suprimidos após duas falhas em outros recursos. A regra introduzida em `919a1f2` foi rejeitada pelo usuário: falhas de Itens/Atas/Contratos não autorizam pular a primeira tentativa de Documentos nem de recursos de entidades conhecidas. O Dossier reaproveita resultados já obtidos na mesma montagem por recurso/entidade, inclusive falhas e dados stale, para evitar repetições internas. Uma nova requisição continua podendo retentar. Não há classificação sistêmica que bloqueie oportunidades, cooldown novo ou mudança de retry/TTL. Contrato: ADR-003 e spec modular.

- **DECIDIDO — prioridade e recuperação do card aberto (2026-11-02):** aproveitar oportunidades de aquisição do candidato visível tem alto valor; o custo das chamadas PNCP não justifica suprimir futuras tentativas úteis. O coordenador guarda uma preferência efêmera por Workspace/candidato, sem fila paralela. Na primeira unidade prioritária que falhar, cede a preferência especial pelo resto da rodada e mantém a seleção normal avançando. Abrir/trocar mantém a leitura foreground imediata; voltar à janela retenta somente o card aberto com erros e sem leitura já em andamento. Esses eventos não acordam/rearmam todos os adiados. Sem timer periódico: permanecer imóvel no card não garante detectar o retorno do PNCP após idle. Contrato normativo: ADR-003, emenda de 2026-11-02.

- **DECIDIDO — hidratação serverless (#169/#170/#171, 2026-09-28; refinado em 2026-11-10):** o scheduler segue `wake -> drain -> idle`: startup, abertura do Workspace e candidato elegível commitado acordam um único coordenador; Workspace ativo tem prioridade, a ordenação 70/15/15 é determinística e falhas esgotadas ficam adiadas somente até um wake natural posterior. O payload atual da busca de Editais já é dado-base suficiente para a lista e navegação; quando a ocorrência persistida contém esse schema rico e METADATA nunca foi tentado, a primeira chamada de METADATA é dispensada. Pais descobertos só por Ata, ocorrências antigas/incompletas e METADATA stale/failed mantêm a hidratação/retry anterior. Itens, documentos, atas e contratos continuam recursos independentes. Em idle não existe timer/poll próprio; Railway decide scale-to-zero. Foreground de usuário/frontend/Maestro registra prioridade na aquisição Procurement compartilhada: I/O background já admitido termina, nenhum recurso background seguinte começa enquanto houver foreground ativo, e o drain retoma depois. O backend publica acknowledgement de wake (`started`/`already_running`/`idle`) e lifecycle (`draining`/`idle_complete`/`idle_deferred`) por contrato limitado, sem criar heartbeat ou polling automático.
- **DECIDIDO** — 200 é o orçamento operacional inicial do app, não o tamanho da amostra auditável e não deve ser apresentado como mercado completo.
- **DECIDIDO** — o default permanece 200 por enquanto.
- **DECIDIDO** — o Workspace acumula a união deduplicada dos candidatos obtidos pela busca inicial, novas queries, paginação e outras vias autorizadas. Query é proveniência de descoberta, não identidade do Workspace.
- **DECIDIDO** — ampliar candidatos ou keywords para a mesma necessidade não cria revisão do Research Referential. Uma pergunta analítica diferente pode abrir outra Investigation; somente mudança material confirmada da necessidade cria revisão sucessora.
- **DECIDIDO** — sínteses transversais ficam vinculadas à população exata de candidatos que sustentou sua cobertura. Se o Workspace crescer, a síntese anterior permanece auditável no escopo antigo e uma atualização incremental preserva ambas em vez de reescrever a primeira.
- **DECIDIDO** — crescimento não é propagado cegamente a toda Investigation histórica. Novos candidatos entram como escopo pendente quando a expansão serve àquela linha de investigação; nos demais casos, a população anterior permanece até expansão explícita.
- **DECIDIDO** — após expansão, avaliar candidatos novos primeiro e reler antigos apenas por nova pergunta, evidência/freshness alterada ou revisão do referencial. Separar cobertura de aquisição, suporte decisivo e comparabilidade definida pela capability.
- **IDEIA** — permitir expansão paginada por cursor/lotes, mantendo orçamentos independentes para descoberta, hidratação, documento e IA.
- **IDEIA** — mostrar sempre a maturidade da cobertura, por exemplo: descobertos, persistidos, itens hidratados, sinais de preço, observações fundamentadas, avaliadas e elegíveis.
- **IDEIA** — o Maestro recebe agregados, clusters, anomalias e candidatos focados; milhares de linhas não entram no prompt.
- **PENDENTE** — decidir retenção compacta versus cursor retomável, gatilhos de expansão, custo e parada por ganho marginal. Tracker: #130.

## 6. Oportunidades de produto ainda não priorizadas

- **IDEIA — trilha de maturidade do ponto:** tornar visível por que um ponto está apenas descoberto, fundamentado, comparado, incluído ou excluído da amostra.
- **IDEIA — comparação de sensibilidade:** alternar método/população e mostrar quais pontos e qual referência mudam, sem reescrever o ledger.
- **IDEIA — investigação de anomalias:** clique em outlier abre diferenças de unidade, quantidade, região, data, escopo, regime, marca e base homologada/estimada.
- **IDEIA — facets temporal e geográfico:** visualizar dispersão por período, UF/região, órgão e modalidade, sempre evitando sugerir causalidade sem evidência.
- **IDEIA — qualidade de dados:** painel de códigos genéricos/conflitantes, unidades ausentes, quantidades incompatíveis, valores zero e fontes sem homologação.
- **IDEIA — provenance-first:** explicar a query/keyword/código que trouxe cada resultado e permitir navegar até PNCP, documento, página ou trecho verificado.
- **IDEIA — pesquisa contrafactual:** mostrar resultados válidos que contrariam o objetivo upper/lower/bounded, reduzindo viés de seleção.
- **IDEIA — vistas salvas:** preservar configuração de filtros e método como visão do usuário, sem congelá-la como relatório ou alterar evidência.
- **IDEIA — orçamento observável:** estimar páginas, hidratações, documentos, tempo e uso de IA antes de uma expansão grande.
- **IDEIA — proposta de segmentação:** o Maestro pode sugerir que a nuvem contém mercados distintos; a sugestão vira investigação/Research Finding, não segmentação automática confiável.
- **IDEIA — investigação ad hoc no Workspace:** permitir ao usuário interromper o fluxo com uma dúvida concreta, pesquisar imediatamente fontes normativas, editais, PNCP, documentos ou preços, e depois voltar ao trabalho anterior sem perder o resultado nem exigir que a pergunta tivesse sido planejada no início.
- **IDEIA — trilha pergunta → evidência → efeito:** mostrar se uma dúvida ad hoc apenas foi respondida, virou Finding, gerou PriceObservation, abriu uma decisão HITL, sugeriu mudança do Research Referential ou originou Learning Proposal.

## 7. Trackers relacionados

- [#94](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/94) — Investigation/Deep Analysis adaptativa, continuidade investigativa e steering do Maestro; implementação na trilha #147, #152, #148, #149, #153, #150 e #151;
- [#126](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/126) — Learning Proposals e promoção de memória;
- [#128](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/128) — mapa estatístico vivo;
- [#129](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/129) — CATMAT/CATSER e interação com Maestro;
- [#130](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/130) — descoberta progressiva além de 200.
- [#131](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/131) — valores unitários e globais no módulo estatístico;
- [#166](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/166) — transformação auditável da base de preço; contrato concluído e consumido pela #131;
- [#167](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/167) — evals e eventual verificação real de `evidence_quote`; substitui o placeholder permissivo somente se os evals justificarem;
- [#132](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/132) — encerrada como absorvida pelo modelo geral de Investigation da #94; os casos concretos permanecem neste caderno.
- [#133](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/133) — edição auditável de mensagens anteriores;
- [#134](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/134) — busca instantânea em metadados enriquecidos;
- [#135](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/135) — lixeira de Workspaces com retenção;

Concluídas e mantidas aqui por rastreabilidade: [#99](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/99) (evidência auditável de Pesquisa de Preços), [#127](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/127) (Candidate Dossier) e [#136](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/136) (observabilidade PNCP).

## 8. Registro de evolução

- **2026-12-25 — DECIDIDO / #204 (D8)** — decisão visual posterior aprovada pelo usuário: Itens do referencial, Critérios de análise e Perguntas de investigação são acordeões na mesma janela compartilhada. Omitir seções vazias sem eliminar ações de inclusão permitidas. Itens e Perguntas iniciam expandidos; Critérios pode iniciar recolhido (abrir quando solicitado ou em edição). Preservar ordem Arquivos referenciais → Itens → Critérios → Perguntas e diff inline do Stitch. Esta decisão substitui exclusivamente a orientação anterior de exibir critérios sem acordeão. Não altera a independência dos critérios de análise (#189), nem autoriza persistência de propostas ou recuperação legada.

- **2026-12-25 — DECIDIDO / #203 e #204-D** — o rascunho da edição formal do referencial existe exclusivamente em memória no frontend, isolado por Workspace, enquanto a aplicação está aberta. Manual e Maestro usam o mesmo editor; cancelar descarta localmente e recarregar/fechar encerra a edição. Em falha ou conflito, conservar a proposta durante a sessão aberta. Não há CRUD, autosave remoto ou armazenamento persistente de rascunhos. A confirmação explícita envia proposta completa, revisão-base e comando idempotente; somente revisões confirmadas e seus recibos são persistidos. Preservar histórico, fontes e evidências conforme ADR-010; dados legados pendentes não são descartados silenciosamente. Esta decisão substitui a persistência de rascunhos intermediária de D1–D3, sem alterar critérios de análise (#189) ou os aceites visuais de #204.

- **2026-11-10 — CONCLUÍDO / #183** — fluxo final aprovado integrado à `main` no merge `6292e07`; issue encerrada. A conclusão inclui importação determinística CSV/XLSX, limite de 15 itens para interpretação simples, tabela fora das fontes referenciais do Maestro, revisão no mesmo formulário e atualização contextual dos termos. Registros anteriores marcados como substituídos permanecem somente como histórico de decisão.

- **2026-11-10 — DECIDIDO / #183** — com planilha, não solicitar `lacunas` à LLM:
  somente avisos de tabela/leitura gerados pelo código alimentam Pontos para conferir.
  Sem planilha, permanecem as lacunas da interpretação. Aceitar a coluna opcional
  `Pesquisar` com Sim/Não (ausente/vazia = Sim), mantendo itens Não na revisão e
  permitindo mudar sua participação sem apagá-los. Escolhas sobrevivem à reinterpretação.
  Não classificar sistemas oficiais de custos por LLM na planilha nem inferir
  `base_oficial` a partir dessa escolha. Substitui a orientação anterior de pedir
  lacunas à LLM mesmo com tabela e a regra de ignorar também essa coluna opcional.

- **2026-11-10 — DECIDIDO / #183** — a planilha é insumo de importação dos itens,
  não documento referencial do Maestro. Retirar de “Arquivos considerados” na revisão
  e do índice/leitura de fontes referenciais. Conservar proveniência interna e os
  itens confirmados, que constituem a base de trabalho. A apresentação visual
  daquela data foi substituída pela decisão de integrar o controle ao campo de texto.

- **2026-11-10 — DECIDIDO / #183** — o controle da tabela aceita seleção ou
  arrastar/soltar de um único CSV/XLSX, com envio e validação de colunas imediatos,
  sem esperar a ação principal e sem acionar a LLM. Vários arquivos são rejeitados;
  a tabela válida anterior só é substituída após validar a nova.

- **2026-11-10 — DECIDIDO / #183** — substituir a faixa de tabela da tela inicial
  por um controle dentro do campo “Objeto ou necessidade”, no canto inferior direito.
  A planilha permanece opcional com até 15 itens e necessária acima desse limite.
  Nome e estado ficam junto do controle; erro específico aparece abaixo do campo.
  O formato abre por mouse, teclado ou toque no ícone de ajuda. Arrastar CSV/XLSX
  funciona somente no alvo ao redor do botão, mesmo ao trocar uma tabela; PDF
  solto ali recebe orientação para usar “Anexar”. O campo de texto continua
  redimensionável. Substitui a decisão de faixa azul/amarela abaixo.

- **2026-11-10 — DECIDIDO / #183 (substituído pela decisão acima)** — manter entrada e revisão em duas telas,
  sem rótulos de etapa. Dar importância visual à importação por faixa azul suave,
  ícone de planilha, benefício curto e regra explícita “Obrigatória para mais de
  15 itens”. Formato recolhível; quando exigida, a mesma faixa fica amarela e
  pede a tabela para continuar. Mockup aprovado na conversa da implementação.

- **2026-11-09 — DECIDIDO / #183** — reconstruir seletivamente sobre badf72f,
  preservando a branch anterior como evidência. Conservar upload/Nginx e fontes
  referenciais; descartar a estratégia de lotes, auditorias semânticas automáticas
  e acumulação de lacunas. Implementação em codex/issue-183-redesign.
- **2026-11-09 — DECIDIDO / #183** — até 15 itens aparentes segue interpretação
  simples; 16+ exige tabela do usuário. Tabela fornecida prevalece em qualquer tamanho
  e é importada sem retranscrição/conferência semântica da LLM, com
  Item | Descrição | Unidade | Quantidade e descrição única.
  CSV/XLSX, primeira aba, colunas extras permitidas, cabeçalhos sem distinção de caixa
  e espaços nas extremidades. Numeração hierárquica e duplicada preservada.
  Especificações legadas permanecem legíveis; referências CATMAT/CATSER não entram nas
  novas descrições e não constituem base oficial. Detalhes e aprovações individuais:
  [P01–P17 e N01–N25](../architecture/home_item_fidelity_183_prompt_review.md).

- **2026-11-04 — DECIDIDO / #172** — manter `Abertura do chat` em Configurações como preferência persistida; retirar os seletores temporários de layout do Workspace (menu e cabeçalho do chat). A adaptação mobile continua automática. O usuário confirmou o aceite das transições entre telas; ainda não validou expansão do Workspace, revisão sucessora do Research Referential, troca Preços/Benchmarking nem início direto em Benchmarking. A lista de itens no painel de Preços deve mostrar a base confirmada ativa da Home, incluindo unidade/quantidade/especificação e itens fora da pesquisa; inspecionar não filtra candidatos nem fabrica preços por item. Estatísticas auditáveis por item e o conteúdo de Benchmarking conservam seus trackers de domínio.

- **2026-10-09 — DECIDIDO / #161** — a identidade canônica do candidato é a contratação. Edital e ata são ocorrências de descoberta com origem, entidade, query e posição preservadas; uma ata encontrada resolve sua contratação-pai e não cria um segundo candidato. O orçamento inicial de descoberta é independente por fonte (até 200 editais e até 200 atas antes da deduplicação canônica). O enriquecimento mantém metadados, itens e arquivos da contratação, entidades/arquivos/partes/contratos das atas e entidades/arquivos dos contratos, com estados explícitos de disponibilidade. Candidatos históricos identificados como ata são migrados de forma aditiva: canonicalização em lugar quando não há conflito ou alias preservado quando já existe a contratação, sem apagar análises e decisões. A UX de Atas permanece na etapa seguinte; esta evolução fecha primeiro o contrato de dados e proveniência.
- **2026-09-19** — refinada a ADR-012: separadas `same_basis`, derivação fundamentada a partir de valor global e conversão da base comercial. A transformação pode ser mostrada sem aprovação; `converted_basis` exige aceitação antes de integrar a estatística primária. Criada a #166 como contrato bloqueador da conclusão da #131. Fechado também o desenho mínimo de auditoria: `PriceBasisTransformation` substitui os modelos antigos nunca usados; transformações aparecem como sugestão com nota/fórmula e evidências por operando; Excel pode projetar a conta como fórmula editável; o mockup visual completo fica para a etapa posterior de visualização.
- **2026-09-19** — revisão da #166 consolidou comparabilidade em percentual 0–100 e a regra de estatística somente sobre valor unitário, com total final calculado depois como preço unitário adotado × quantidade. Miniaturas pertencem ao visualizador do app; Excel usa notas/referências textuais após as tabelas. Em 2026-09-20 a verificação de `evidence_quote` foi simplificada para um módulo substituível com placeholder permissivo; a #167 decidirá por evals se exato, fuzzy ou LLM leve são necessários. Na conclusão da #131, `PriceEvidenceService` fica com uma única montagem canônica da população comparável e o módulo estatístico fica exclusivamente com a aritmética determinística; relatório ao vivo e congelado consomem esse mesmo contrato.
- **2026-09-12** — dois protótipos lógicos validaram a #94: pesquisa transversal começa por batch e aprofunda incertezas seletivamente; crescimento por nova query/paginação preserva o Research Referential, deduplica candidatos, vincula cada síntese a uma população imutável e atualiza cobertura incrementalmente sem reabrir toda Investigation histórica.
- **2026-09-12** — concluído o planejamento arquitetural e de UX de alto nível da #94: Investigation durável, profundidade adaptativa, trajetórias retomáveis/substituíveis, checkpoint semântico, Research Artifact como projeção, admissão auditável, Maestro como único integrador e shell Workspace-first adaptativa. Detalhes de engenharia e protótipo permaneceram explicitamente abertos.
- **2026-09-12** — concluído o planejamento de engenharia de médio nível da #94: ownership/persistência de Investigation, vínculo com conversas/turnos/trajectories, successor por checkpoint quando retomada física não existe, steering ordenado sem segunda lease, admissão por capability, deleção de conversa, falhas/retry e matriz de evals. O layout final e o ledger de Benchmarking permanecem intencionalmente abertos.
- **2026-09-12** — confirmado que o navegador PNCP-like de contratações permanece como entrada padrão de todo Workspace e como superfície principal de navegação; filtros, destaques e scroll comandados pelo Maestro são projeções reversíveis, não decisões sobre candidatos.
- **2026-09-12** — consolidada a UX de turno ativo: atividade segura em tempo real separada da resposta final, compositor ainda disponível e steering `immediate`/`queued` sempre endereçado ao Maestro, com detalhes de controle visual ainda sujeitos a protótipo.
- **2026-09-12** — comparação com ChatGPT Work mostrou que o chat pode permanecer como fio de controle enquanto Workspace, fontes e artefatos ocupam a superfície focal; registrada uma shell adaptativa como hipótese a prototipar, não como layout já decidido.
- **2026-09-10** — criado o caderno; consolidados Pesquisa de Preços, mapa estatístico, CATMAT/CATSER, escala PNCP, memória e oportunidades levantadas na conversa atual e em ADRs/notas recentes.
- **2026-09-10** — adicionada a necessidade de investigações ad hoc surgidas durante a análise, incluindo dúvidas normativas e busca pontual de fontes de preço; registrado que nem toda nova pergunta exige revisão do Research Referential.
- **2026-09-10** — auditado o backlog histórico `planned_features.md`; itens atuais foram ligados a trackers, quatro lacunas receberam #133–#136 e a migração RouterLLM → LiteLLM Proxy foi classificada como superada pela ADR-009.

- **2026-12-25 — DECIDIDO / #203 e #204-D** — não incorporar um migrador ou fluxo de recuperação de dados antigos à interface de edição do referencial. Inventariar os dados existentes do Railway DEV antes de qualquer regularização; se houver necessidade comprovada, fazer tratamento pontual e auditável fora do produto, preservando o conteúdo original e sem transformar edição não confirmada em revisão confirmada automaticamente. Descartar a rotina temporária após uso. Manter as migrações de esquema versionadas, a integridade das revisões históricas e a proteção contra sobrescrita de projeções divergentes.

### 2026-12-25 — DECIDIDO: refinamento desktop da janela compartilhada (#203/#204)

- Consulta, edição, diff e histórico são estados da mesma composição Stitch (760 px, cabeçalho compacto, chips de arquivos, DataGrid e ações próximas aos itens); não há formulário separado para a necessidade nem rodapé global de confirmação.
- O título da janela representa a necessidade integral da revisão selecionada e inicia a edição; o título curto do Workspace (`display_title`) continua independente. Não exibir identificadores de revisão no modo normal, nem aviso permanente do rascunho. Preservar a proteção de saída, confirmação explícita e conflitos.
- Histórico acessível pelo ícone do cabeçalho, com sequência e data quando disponíveis; consulta histórica somente leitura e ação discreta para retornar à vigente.
- Chips idênticos para fontes; remover da seleção não apaga arquivos. Menu compacto por item para movimentação, inclusão na pesquisa e remoção. Critérios e perguntas permanecem disponíveis durante a edição formal, sem misturar seus comandos.
- A decisão posterior substitui a orientação anterior de fundo transparente no diff: trechos alterados usam fundos suaves arredondados estilo GitHub, vermelho `#ffd7d5` e verde `#ccf2d4`, mantendo texto anterior riscado `#a94442`, texto novo `#166534`, conteúdo comum uma única vez e nenhuma célula integralmente colorida.
- Desktop primeiro; a revisão mobile e sua aprovação visual são uma etapa separada.
