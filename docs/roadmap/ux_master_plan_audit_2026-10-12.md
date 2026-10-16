# Auditoria do plano mestre antes da integração UX #172

`status`: auditoria documental e inspeção de código concluídas; implementação do app não iniciada
`data`: 2026-10-12
`base`: main após PR #173, b82e9dd5b286204bfd22b6540e3b2cf8aca63d8e
`branch_local`: codex/ux-integration-172
`tracker`: [#172](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/172)

## Objetivo e conclusão

O usuário pediu conferir se falta algo no plano mestre antes de prosseguir com a
integração. A comparação cobre o plano completo de 820 linhas, inventário T01–T20/
A01–A12, decisões do caderno, auditorias históricas, protótipos finais, interfaces
reais de main e trackers relevantes. Não é uma nova reconstrução da conversa 0.2,
nem uma avaliação visual do aplicativo publicado.

As telas principais estão representadas. O plano ainda não era um roteiro de
integração completo: havia contradições internas, andamento desatualizado e
dependências funcionais sem gate. As correções inequívocas foram incorporadas ao
plano mestre. Os pontos que exigem especificação ou decisão continuam explícitos.

## Fontes e limites da comparação

- [Plano mestre](ux_master_plan.md) e [inventário de motion](ux_motion_inventory.md).
- [Caderno de produto](procurement_product_notebook.md), incluindo a versão local
  do HUB, que contém decisões posteriores à sua versão publicada.
- Auditorias de setembro: [compatibilização](ux_compatibility_audit_2026-09-26.md),
  [mensagens 1–100](ux_messages_1_100_audit.md) e [índice](ux_conversation_audit_index_2026-09-26.md).
- [Handoff atual](../handoffs/wave2-final-handoff.md), CONTEXT.md e ADRs de
  referencial, diretório/foco, capacidades, memória e interação do Maestro.
- [Spec Editais/Atas](../architecture/workspace_browser_editais_atas_spec.md) e
  [Benchmarking aprovado](../architecture/benchmarking_question_mvp.md).
- Protótipos em .scratch/ux-prototype: Início e seus estados, Configurações,
  Workspace Preços, Atas e Workspace Benchmarking final.
- App.jsx, HomePage.jsx, ConfigPage.jsx, WorkspacePage.jsx, CandidateQueue.jsx,
  AgentChatWindow.jsx, workspaceStore.js e casos de criação do Workspace.
- #172 e estado atual de #100/#111/#112/#126/#128/#129/#133/#135/#141/#146/#168.

Não houve novo deploy, leitura de credenciais ou alteração de runtime. A comparação
de botões/tokens com uma instância publicada e a aprovação de animações executáveis
continuam pendentes. As auditorias de setembro são evidência histórica; o tracker
atual supersede suas avaliações de issues que já foram atualizadas.

## Dez apontamentos de integração

### U01 — Plano e fontes só existiam localmente — continuidade

O main de base não continha ux_master_plan.md, ux_motion_inventory.md nem as três
auditorias citadas por eles. O checkout do HUB continha esses arquivos não rastreados.
Uma branch nova criada de main, portanto, não recuperaria essas decisões.

**Tratamento:** preservar cópias integrais no worktree de integração, sem mover nem
apagar os originais. Essas cópias e as correções da auditoria devem ser versionadas
antes de delegar implementação. Os HTML/CSS/JS dos protótipos já estão em main.

### U02 — Andamento e sequência estavam desatualizados — corrigido

O plano e o handoff mandavam concluir #162, reconciliar scheduler e aguardar revisão.
#162 e #161/#170/#171 já foram integradas pelo PR #173, com CI verde.

**Tratamento:** registrar a integração comprovada e conservar #107/#130/#134/#141/
#168 abertos em seus escopos residuais. A direção solicitada agora é Configurações
→ Início → Workspace. A numeração de etapas de prototipação não deve ser confundida
com as fatias de implementação da #172. A issue ainda tinha a ordem anterior na
leitura desta auditoria; alinhar o tracker ao fechar o plano de execução.

### U03 — O master misturava versões da Home — corrigido

A descrição inicial punha o modo acima do texto/arquivos, mas a versão escolhida
o coloca no rodapé do compositor. Outro trecho permitia avançar com base mínima
apesar de um arquivo ainda falho, contrariando a decisão final de desabilitar
Criar Workspace até corrigir ou remover esse arquivo.

**Tratamento:** o layout final e a regra final de arquivo prevalecem. Usar Objeto
primeiro nas revisões, Termos de busca recolhidos, uma pergunta opcional em
Benchmarking e as ações finais aprovadas de Preços. Recentes aparece na Entrada/
primeiro uso; não adicioná-lo às revisões ou aos estados transitórios/erro.
Texto original, arquivos válidos e edições não se perdem na falha.

### U04 — A referência visual precisa ser a última versão — preparação necessária

Há alterações locais não publicadas em config-prototype.css/html e
home-prototype.html: tipografia maior e inclusão de hovers; a Home também retira
o link da baseline. Começar somente dos arquivos de main faria reaparecer tamanhos
antigos em Configurações. Os protótipos também conservam regras antigas de CSS e
renderizadores exploratórios que não representam a composição efetivamente ativa.

**Tratamento:** comparar a renderização final, incluindo estilos computados, e
registrar a referência usada em cada fatia. Não copiar todas as classes e
renderizadores do experimento para o app. Usar o cabeçalho comum aprovado;
conferir tipografia, paddings, bordas, botões e estados na mesma largura/zoom.
Preservar arquivos históricos e originais durante essa preparação.

### U05 — A Home depende de contratos funcionais ausentes — gate antes de implementar

Hoje HomePage cria diretamente a partir de prompt/objeto. A interface de criação
recebe descrição, critérios e fonte; não recebe os novos arquivos/rascunho
interpretado nem a capacidade inicial como parte desse pedido. WorkspaceLifecycleCases
confirma o referencial e executa descoberta PNCP antes de retornar a criação.

Isso não implementa a jornada aprovada de interpretar texto/múltiplos arquivos
antes do Workspace, revisar itens/objeto e abrir sem esperar toda a descoberta.

**Tratamento:** especificar o caminho mínimo de preparação, interpretação e
confirmação sobre os módulos existentes. Mapear entrada original, arquivos e
seus erros, interpretação em rascunho, itens/objeto corrigidos, termos editados,
modo inicial, intenção opcional, base oficial/código e escopo de atas.
Definir como a criação retorna e a descoberta inicial continua de forma observável.
JavaScript controla as transições da tela; não pode fabricar esses resultados.
Expansão remota além do orçamento inicial continua na #130.

### U06 — Configurações aprovada visualmente ainda tinha pendências semânticas

Exibir raciocínio continua dizendo etapas internas tanto no protótipo quanto no
app. O plano registra a necessidade de reconciliar o texto com atividade/resumos
seguros e com o conteúdo realmente exibido. Isso é separado do esforço do modelo
da #111 e da cronologia de spans da #112.

Abertura do chat também precisa ser conciliada com o pill real. O código atual tem
fallback floating; o protótipo seleciona lateral. O código da #162 já implementou
preferências locais de aparência (fallback clean) e detalhe (fallback abaixo).

**Tratamento:** reutilizar a persistência existente; não introduzir preferências
paralelas nem alterar defaults por inferência do demo. Conferir o efeito real,
nome/copy, desktop/mobile e feedback de salvar/erro junto de cada controle.
Preservar cadastro/edição, ordem/fallback, testes e telemetria reais de providers.

### U07 — Navegação estava listada, mas faltava contrato de continuidade

App.jsx monta apenas a página ativa; o prompt da Home vive em useState local.
Ir a Configurações e voltar pode desmontar a Home e perder essa entrada. A ausência
de rotas também deixa URL, reload e voltar/avançar do navegador sem contrato explícito.

**Tratamento proposto:** manter uma shell React, com navegação interna e estado da
tarefa onde possa sobreviver à troca de página. Definir retorno/foco/scroll,
rascunho de Entrada/Revisão, Workspace/conversa ativos, referências do compositor,
leitura de documento e trabalho em curso. Navegar não cancela uma tarefa por acidente
nem permite que uma resposta antiga redirecione o usuário depois.

Links podem continuar sendo o gesto visível de navegação. URL/histórico do navegador
e preservação do estado devem ser tratados no app, em vez de links entre os HTMLs
do protótipo. Não está escolhida uma biblioteca de roteamento. Preservação em
refresh/reabertura e ciclo de vida de uploads precisam de contrato na fatia da Home.
**Clarificação posterior do usuário (2026-10-12):** conservar estado durante a sessão
não exige recuperação durável da preparação após reinício. A Início usa agente AGY
próprio com histórico e um JSON atual; não criar coleção de rascunhos ou arquivos de
retomada. Fontes da base final são vinculadas na confirmação, que cria somente rev-01.

### U08 — Painel direito tem papéis diferentes — explicitar antes de compor o Workspace

A documentação fala em painel direito para estatística/seleção, detalhe lateral
e chat do Maestro. Remover genericamente o painel direito em Benchmarking poderia
remover o detalhe ou o chat, além de estatísticas de preços.

**Tratamento proposto:** uma WorkspacePage compartilhada, um navegador Editais/Atas,
um detalhe com duas posições responsivas e o Maestro real. Variam a capacidade e
os slots de conteúdo: itens/pesquisas à esquerda e estatística utilitária em Preços;
perguntas futuras à esquerda em Benchmarking, sem herdar estatística de preços.
Detalhe lateral e chat desktop mantêm seus próprios estados. O estado do card
explorado, multisseleção e referências @ continua distinto.

O índice de Benchmarking só abre a leitura quando o usuário escolhe uma pergunta;
começa fechado na primeira entrada, restaura a última leitura deixada aberta e não
troca de pergunta quando chega uma atualização. Isso já está no plano aprovado,
mas ainda precisava ficar ligado ao desenho de integração compartilhado.

### U09 — Features futuras precisam de visibilidade na trilha sem virar controles fictícios

O plano tinha referências espalhadas às dependências. A integração precisa conferir:

| Frente | O que reaproveitar/reservar | O que continua dependente de outro contrato |
| --- | --- | --- |
| Benchmarking #100 | Navegador comum, documentos e Maestro; futura leitura por pergunta com fontes | Evidência/coverage e publicação real de respostas; painéis de acompanhamento ficam em branco até existir backend |
| Estatística #128/#129 | Composição aprovada e dados de Price Research onde houver projeção real adequada | Mapa exploratório por catálogo e população multiitens; não usar totais da contratação como preços unitários nem os números fake do demo |
| Referencial/curadoria #126 | Referencial revisionado e decisões HITL existentes | Propostas/aprendizados e sua aprovação; não restaurar os dashboards B–G rejeitados |
| Filtros/expansão #134/#130 | Busca local e projeções entregues na #162 | Facetas e expansão adicional; manter a distinção entre fonte de descoberta e visualização |
| Referências #141 | Endpoint local, @ata e contexto canônico entregues na #162 | Conferência residual de seletor/composer/histórico, remoção, múltiplas referências e teclado/toque |
| Seleção #86 | Seleção temporária, painel para duas ou mais e estrela Favorito | Mapear ações coletivas ao backend real; seleção não vira coorte/evidência/foco silenciosamente |
| Provider/atividade #111/#112 | Controles e atividade atuais | Esforço do modelo e novos spans; não criar opções inoperantes em Configurações |
| Gestão #133/#135 | Navegação/gestão que já funciona | Edição de mensagem e lixeira/restauração; não adicionar ações inventadas aos menus |
| Mobile/lifecycle #146/#168 | Candidatos como superfície principal, overlays inferiores, estados reais de hidratação | Cold start, retries e recuperação geral de SSE; motion não resolve idempotência nem autoriza polling permanente |
| ETP #5–#7 | Ideias preservadas nos documentos | Reespecificação e implementação próprias; não acrescentar novas telas à #172 |

Este mapa é dependência/escopo, não autorização de implementar cada feature na #172.
O backend completo de Benchmarking e a metodologia do mapa continuam fora dessa issue.

### U10 — Aprovação precisa comparar o mesmo estado com dados reais

O inventário de 20 transições e 12 grupos está presente e não foi perdido. Faltava
ligá-lo a cada fatia demonstrável e à evidência de funcionamento real.

**Tratamento:** registrar IDs T/A aplicáveis, referência, captura local, opinião do
usuário, commit e validação. Configurações começa com T08/A05/A10/A11; o restante
ganha seus IDs ao fechar a fatia. Comparar as mesmas larguras/zoom e estados de
carregamento/erro/conclusão, incluindo meia largura, mobile e margens aprovadas.
Conferir teclado, toque, foco, anúncio de status e movimento reduzido.

Pasta/folhas/difusão, rodinha com texto e status descendente continuam referências.
Não fixar duração nova sem demonstração nem colocar atraso fictício para concluir
efeito. A tarja geral não substitui erro persistente/retry em Atas. Aprovação visual,
funcionamento com backend e disponibilidade no ambiente publicado são evidências
diferentes.

## Encaminhamento após a auditoria

**Sequência supersedida no mesmo dia:** a lista abaixo conserva a recomendação
inicial. O usuário depois decidiu começar pelo backend da Início, antes de
Configurações. Seguir a ordem atual do ux_master_plan e a preparação em
home_intake_backend_preparation.md; esta auditoria não a revoga.

1. Versionar o plano/inventário/fontes e registrar a base integrada.
2. Fechar a fatia de Configurações sobre o código real e a referência local mais
   recente, incluindo as duas pendências semânticas e seus controles reais.
3. Preparar o contrato mínimo da Home antes de integrar interpretação/revisão.
4. Integrar o Workspace compartilhado reutilizando a #162 e o Maestro real.
5. Ligar conteúdos estatísticos/Benchmarking apenas aos respectivos contratos reais.
6. Demonstrar e aprovar os efeitos durante cada fatia; validar a jornada ao final.

O documento organiza preparação. Não declara #172 pronta para execução integral,
não modifica o app e não escolhe silenciosamente defaults, router ou modelos.

## Referências técnicas para a proposta de navegação

Remover uma página da árvore React descarta seu estado local; estado que precisa
sobreviver à troca de página deve viver em um lugar que continue existindo. Fonte:
[React — Preserving and Resetting State](https://react.dev/learn/preserving-and-resetting-state).

A navegação de uma aplicação numa única página pode atualizar URL e histórico sem
carregar outro documento, tratando voltar/avançar. Fonte:
[MDN — Working with the History API](https://developer.mozilla.org/en-US/docs/Web/API/History_API/Working_with_the_History_API).
