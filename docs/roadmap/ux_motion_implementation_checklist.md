# Checklist de implementação de motion UX

**Escopo de execução supersedido em 2026-10-15:** todas as superfícies e estados
visuais aprovados entram agora, com painéis vazios/placeholder onde faltar backend.
Dependências de domínio abaixo não bloqueiam geometria/controles/motion. O limite
inicial de anexos desabilitados foi supersedido pela integração funcional da branch
filha em 2026-10-17. Seguir a sequência atual do [plano mestre](ux_master_plan.md) e a matriz
do [parecer de prontidão](ux_integration_readiness_audit_2026-10-15.md). Distinguir
implementação, teste de browser e aceite visual do usuário.

`status`: superfícies integradas; T08 aprovado pelo usuário em 2026-11-04; demais aceites e validações reais permanecem individualizados
`atualizado_em`: 2026-11-04
`tracker`: #172; IDs e escopo do [inventário de motion](ux_motion_inventory.md)
`fonte_de_status`: checkpoints atuais do [plano mestre](ux_master_plan.md) e instrução atual do usuário

**Atualização de 2026-11-04:** branch `codex/issue-172-ux-finalization` rebaseada
na main `4ca282e`, com #180 e #178/#181. O painel de Preços passou a exibir os
itens da projeção confirmada ativa e seus detalhes, com loading/erro/retry e
proteção contra resposta atrasada. A preferência do local do chat fica apenas
em Configurações; controles de override no Workspace foram removidos. Passaram
407 testes frontend, 9 E2Es isolados (Configurações e painel de itens), build e lint. A evidência histórica a seguir não substitui
o aceite atual: somente as transições entre telas foram aprovadas neste relato.

**Limites de conclusão auditados em 2026-11-04:** T10 tem implementação faltante,
não só aceite pendente: a primeira configuração da capacidade ainda troca
diretamente, sem confirmar/registrar itens ou objeto/contexto. Expansão remota
(#130) e revisão sucessora sem jornada UX não são funções disponíveis aguardando
teste. T17 cobre recursos de leitura existentes, sem exigir um viewer novo.
Detalhes no [parecer de pendências](ux_completion_audit_2026-11-04.md).

**Correções após teste do usuário — 2026-10-17:** painéis só abrem por ativação;
duração de abertura/fechamento dobrada para 360 ms, respeitando movimento reduzido.
A troca de Workspace desmonta os painéis anteriores durante a espera. A barra mobile
usa uma linha de 48 px e libera sua altura inteira ao recolher. Testes de browser
confirmam hover/foco sem abertura, clique com abertura e retirada imediata do painel
durante a carga seguinte. Os 13 E2Es existentes de motion e 16 novos E2Es de
geometria/rolagem passaram em conjunto; 370 testes frontend também passaram.

**Tema compartilhado — 2026-10-17:** corrigidos cabeçalho Início/Configurações e
fundo/grade da Home conforme protótipos. A navegação mantém as transições existentes,
foco e a indicação acessível da tela atual. O harness Chromium isolado confere as
telas em seis larguras e o Workspace continua sem overflow nos modos/projeções
verificados. Esta correção de fidelidade não significa aceite visual de motion.

**Revalidação após correção visual do Workspace — 2026-10-17:** passaram 350 testes
frontend e os 13 E2Es de `workspace-detail-motion.spec.js`, com todas as APIs
interceptadas. Entrada/saída do detalhe, menu, painel, aviso geral, troca de
capacidade, navegação, abas, hidratação da contratação-pai, seleção e favoritos
continuam verificados após a mudança de composição. O detalhe mantém fechamento
compacto, foco, proteção contra resposta atrasada e movimento reduzido. A abertura
de Atas preserva os estados reais de arquivos e navegação para o pai. Build/lint
passaram; o build mantém aviso de bundle grande e o lint avisos preexistentes.
Este registro comprova implementação/verificação, sem marcar aprovação visual.

**Continuação Home + estatísticas — 2026-10-17:** controles de arquivo em mobile agora têm
alvos de pelo menos 44 px; o painel de estatísticas de Preços ganhou o mini-mapa simples de
distribuição do protótipo e sua amostra acompanha a lista de Editais realmente renderizada,
inclusive ao ativar/desativar **Recém-adicionados**. Passaram 364/364 testes frontend, build e
lint (somente avisos preexistentes). Aceite visual continua pendente.

Este documento acompanhará, tela por tela, as transições entre telas e os efeitos
de interação/progresso previstos para a integração UX. Não é autorização para inventar
efeitos nem para marcar como concluído algo que apenas já existia antes da #172.

**Regra de progresso:** transições entre duas telas só podem ser verificadas depois que
ambas estiverem integradas. Até lá, marcar como bloqueadas/pendentes, não como falhas.
Efeitos dentro de uma tela podem ser verificados quando essa tela for integrada. Todo
motion precisa preservar estado final utilizável, respeitar `prefers-reduced-motion` e
ser demonstrado ao usuário para aprovação antes de ser considerado concluído.

## Chaves de estado

- [ ] Pendente de implementação/demonstração/verificação na superfície disponível
- [x] Integrado com comportamento real, verificado e aprovado visualmente pelo usuário na #172
- [~] Parcial; registrar exatamente o que foi integrado e o que falta
- [—] Bloqueado/ainda não verificável por dependência de tela, estado ou contrato
- [N/A] Não aplicável ao produto atual; explicar por quê

## Evidência de partida e ordem de execução

- **Configurações:** baseline visual em `91d74ae`; a integração local inclui transições
  de seleção/pressão, feedback para teste/salvamento, disclosures e entrada do diálogo
  de provider. `ConfigPage.test.jsx` passou (9 testes) e Playwright passou **5/5** casos
  E2E com APIs simuladas: desktop/RouterLLM, carregamento/erro, mobile 390/320 px e
  reduced motion. Build/lint passaram. O default/override do chat tem testes focados; a
  suíte usa runtime Maestro fake. Ainda falta smoke do Maestro real dentro de Workspace
  e aceite visual.
- **Início:** integração local consome as APIs da #174 para preparar, iterar, salvar a
  proposta e confirmar; uploads continuam desabilitados conforme decisão. E2E Chromium
  usou backend #174 real local, SQLite temporário e agentes/waker determinísticos, sem
  provider/PNCP real; ambos os modos criaram e abriram Workspace. Cobriu também a edição
  manual da pergunta Benchmarking e do item de Preços, além de revisar os dois modos em
  1440, 1080, 760, 540, 390 e 320 px sem overflow horizontal. Um 422 causado pelo campo
  técnico `version` dentro do snapshot da proposta foi reproduzido, corrigido e ganhou
  teste de regressão. O servidor existente em `127.0.0.1:8000` foi preservado, sem rota
  #174; não houve uso de Postgres, AGY real, PNCP real ou upload.
- **Workspace:** shell compartilhada Preços/Benchmarking, seletores Editais/Atas,
  painéis, detalhes, favoritos, multisseleção e Maestro real estão integrados localmente.
  A suíte frontend completa passou **326/326**. E2Es Chromium cobrem detalhe, menu Ações,
  trilho, aviso global, troca de capacidade, Ata-pai, responsividade, teclado e multisseleção.
  Controles móveis da seleção foram medidos em viewports 390/320 px.
  Conteúdo de Benchmarking continua intencionalmente vazio onde depende da #100.
  Smoke abrangente no app/backend real, variações de largura e aceite visual continuam
  pendentes.
- **Verificação cumulativa final (2026-10-16):** revisões Spec e Standards concluídas e
  findings concretos corrigidos. A suíte backend completa executou **1.154 passes e
  10 skips**; cada rodada completa teve uma única falha flakey em
  `test_router_retry_policy.py`, arquivo fora do diff #172. O caso serial instável foi
  repetido 10 vezes e alternou entre 6 passes/4 falhas no harness LiteLLM/HTTP local do
  Windows. Dezoito regressões diretamente ligadas às correções finais passaram, além de
  `compileall`, diff-check, build, lint (avisos preexistentes) e Alembic head. A
  integração está pronta para validação visual; o aceite do usuário permanece pendente.
- Spinners, hover/foco/seleção anteriores à #172 não contam como implementação nova.
  Tempos, easing/curvas, intensidade e saída continuam pendentes de aprovação visual;
  os 700 ms do demo de economicidade não são espera obrigatória de backend.

Cada linha abaixo exige evidência por superfície/variante antes de receber `[x]`.
Registrar no próprio item: preview/captura ou reprodução, commit/PR, operação real
verificada, aprovação/rejeição do usuário e pendências. Há evidência técnica parcial
(testes e browser smoke determinístico) para linhas marcadas `[~]`, mas ainda não há
aceite visual do usuário. Uma troca pode ter estado estático aprovado sem exigir
animação perceptível.

## Transições entre telas/estados

| Estado | ID | Origem → destino | Onde aparece | Dependências | Evidência / pendência |
|---|---|---|---|---|---|
| [~] | T01 | Entrada → Interpretando | Início, composer e status | Frontend Início; consumo do backend #174 entregue | Estado e spinner/texto ligados à API #174 real local com agente determinístico; E2E concluído nos dois modos. Aceite visual pendente. |
| [~] | T02 | Interpretando → revisão de Preços ou Benchmarking | Início, revisão do entendimento | Frontend Início e resposta estruturada #174 | Transição E2E nos dois modos contra a API local; conteúdo vem da proposta e preserva pergunta/item sem inventar fontes. Aceite visual pendente. |
| [~] | T03 | Arquivo processando → falha parcial → corrigido/removido | Início, anexos | Frontend Início e estados reais por arquivo | Upload real #174 integrado por botão e drag-and-drop no mesmo pipeline. Estados queued/uploading/ready/failed, cobertura parcial, retry e remoção preservam entradas válidas; criar fica bloqueado enquanto houver fonte não pronta. Aceite visual pendente. |
| [~] | T04 | Revisão → editar entrada/objeto → reinterpretar | Início, revisão/composer | Frontend Início; interpretação #174 | Edição manual/iteração validada; falha de iteração é coberta por teste e preserva a proposta/entrada conforme o caso. E2E funcional nos dois modos; aceite visual pendente. |
| [~] | T05 | Confirmar revisão → criando → Workspace | Início → navegador do Workspace | Ambas as superfícies integradas; criação #174 entregue | Confirmação 201 via API #174 real local cria e abre Workspace nos dois modos; SQLite temporário e descoberta fake; PostgreSQL/PNCP reais não exercitados. |
| [~] | T06 | Criando → falha → tentar novamente | Início, faixa sobre revisão ativa dos dois modos | Frontend Início; erro/retry reais de criação | Estado de erro recuperável preserva proposta e oferece retry; falta verificar com backend #174 ativo. |
| [~] | T07 | Abrir recente → carregando → retomada | Início, Recentes → Workspace | Início e Workspace integrados; restauração real | Lista/ação de abrir recente integradas e navegação ligada ao store; exercício E2E e continuidade visual pendentes. |
| [x] | T08 | Início ↔ Configurações ↔ Workspace; Configurações ↔ roteamento | Shell, cabeçalho e retorno | Rotas/superfícies integradas | View Transition API com fallback e reduced-motion; usuário confirmou em 2026-11-04 que testou as transições entre telas. Smoke da sessão Maestro permanece em T16; este aceite não aprova todos os efeitos internos. |
| [~] | T09 | Editais ↔ Atas | Workspace, seletor de projeção e navegador | Shell/navegador #172 integrados | Seletor/projeção integrados na shell compartilhada; falta validação visual completa de contexto/contagens/preferências. |
| [~] | T10 | Pesquisa de Preços ↔ Benchmarking | Workspace, seletor de capacidade | Workspace integrado; confirmação da primeira base conforme contrato | E2E confirma troca direta animada na mesma shell e preservação do detalhe. **Falta implementar** confirmação e registro da primeira base por capacidade, sem repetir ao retornar; a troca direta não cumpre esse trecho do contrato. Conteúdo sem backend #100 continua identificado/vazio. Aceite visual/funcional final também pendente. |
| [~] | T11 | Ata → preparando contratação-pai → Editais | Workspace, card de Ata e destino | Workspace visual integrado; comportamento #162 existente | Navegação preserva Atas até preparação do pai; estado integrado, mas falta verificar motion no app real. |
| [~] | T12 | Preparando contratação-pai → falha → retry | Workspace, Atas e aviso geral | Falha/retry #162; A03 | Evento da falha emite aviso global temporário; motivo e retry persistem na visão Atas. Falta validação visual E2E. |
| [~] | T13 | Card fechado ↔ detalhe aberto; trocar card | Workspace, navegador/detalhe abaixo ou lateral | Workspace integrado; layouts responsivos reais | E2E Chromium confirma animação CSS de entrada (`detailReveal`) e saída no Workspace. Fechamento preserva conteúdo/foco durante 180 ms (imediato com movimento reduzido), coberto por testes unitários. Aceite desktop/mobile final pendente. |
| [~] | T14 | Itens ↔ Documentos ↔ Atas ↔ Contratos | Workspace, abas do detalhe da contratação | Detalhe #172 integrado; conteúdo #162 existente | Abas e detalhe estão integrados com estado acessível; validar visualmente a preservação do cabeçalho e dos arquivos da Ata. |
| [~] | T15 | Painéis recolhidos ↔ pesquisas/estatísticas/multisseleção abertos | Workspace, controles finos e painéis contextuais | Shell integrada; #100 nos painéis de Benchmarking | Trilho lateral mantém conteúdo durante saída CSS e respeita movimento reduzido. Em Preços, a lista lê os itens da revisão confirmada ativa, permite inspecionar unidade/quantidade/especificação e explicita itens fora da pesquisa sem filtrar candidatos. O painel estatístico resume os Editais realmente renderizados, inclusive Recém-adicionados, com mini-mapa heurístico. Testes desktop/mobile/teclado passaram; aceite do novo conteúdo e efeitos internos pendente. Benchmarking conserva dependência #100. |
| [~] | T16 | Pill Maestro ↔ conversa aberta/recolhida | Workspace, lateral desktop; abaixo/bottom sheet mobile | Maestro real integrado | Transição e preservação de chat/runtime/draft/referências/scroll integradas. Em 2026-11-04 o layout passa a seguir apenas Configurações, com adaptação mobile; removidos os controles temporários do Workspace. Testes passaram; smoke com sessão real e aceite dos efeitos internos permanecem pendentes. |
| [—] | T17 | Documento/fonte/evidência/artefato/relatório ↔ retorno | Superfícies disponíveis de leitura no Workspace | Workspace integrado; recurso de destino existente | Preservar origem/posição de leitura; links PNCP externos seguem navegação normal. Não criar recursos para demonstrar motion. |
| [~] | T18 | Primeiros candidatos → parcial → atualizada/vazia/falha | Workspace, lista de candidatos | Workspace integrado; descoberta/hidratação reais (#174/#162 entregues) | Lista/estado de candidatos e transições de detalhe integrados; smoke isolado passou. Validar com backend/dados ativos e verificar ausência, vazio e falha sem saltos. |
| [~] | T19 | Referência/item/pergunta em leitura ↔ editor → salvar/cancelar | Início, revisão de itens/objeto; Workspace, editores previstos | Frontend Home; #100 para perguntas do painel | Edição da entrada/objeto/itens da revisão Home integrada; editor de pergunta do Workspace depende de comportamento futuro. |
| [~] | T20 | Termos/filtros/menu/opções recolhidos ↔ abertos | Início, termos; Workspace, filtros/opções; Configurações, controles existentes aplicáveis | Superfícies integradas | Home, shell Workspace e disclosures de Configurações integrados; menu Ações do Workspace abre/fecha com transição, Escape, foco restaurado e movimento reduzido (unit/E2E). Outros menus/filtros e aceite visual de cada variante pendentes. |

## Animações e feedback dentro das telas

| Estado | ID | Ação/estado | Tela/local | Dependências | Evidência / pendência |
|---|---|---|---|---|---|
| [~] | A01 | Atividade sem medida: interpretar/criar/carregar/executar | Início, status/botões; Workspace, unidades em atividade; Configurações, ações assíncronas existentes | Operação real e respectiva superfície integrada | Home ligou spinner/status à API #174 local com agente determinístico; criação e abertura passaram nos dois modos. Outras operações e aceite visual pendem. |
| [~] | A02 | Arquivos carregando → pronto/falhou; remover/retry | Início, anexos do composer | Frontend Início; processamento real #174 | Estados reais por arquivo integrados, com upload por seletor ou drag-and-drop, coverage, falha parcial, retry e remoção no mesmo pipeline. Em mobile, Anexar/retry/remover têm alvos mínimos de 44 px. A confirmação permanece bloqueada enquanto houver fonte não pronta; aceite visual dos estados pendente. |
| [~] | A03 | Status geral breve de falha/recuperação/conclusão | Aviso flutuante do app; em especial falha Ata → contratação-pai | Aviso integrado às superfícies e estados reais; T12 | E2E confirma entrada, saída ao dispensar e remoção; testes unitários cobrem expiração/pausa e `prefers-reduced-motion`. Motivo/retry continuam na origem. Duração/saída visual e aceite pendentes. |
| [~] | A04 | Ativar economicidade de ata ↔ pesquisa ampla | Início, revisão final de Pesquisa de Preços | Frontend Início; opção ligada à ação real | Pasta/folhas/difusão da referência prototipada foram integradas; smoke determinístico observou as animações. Aceite e validação com backend real pendentes. |
| [~] | A05 | Hover/foco/pressionado/selecionado/desabilitado | Configurações, seletores; botões/toggles/opções de Início e Workspace | Superfícies integradas | Configurações recebeu feedback de seleção/press; estados de Home/Workspace integrados. E2E cobre foco por teclado em ações principais; auditoria transversal de teclado/toque e aceite visual pendentes. |
| [~] | A06 | Favorito, seleção individual/múltipla e contador | Workspace, cards/lista e painel coletivo | Workspace integrado; seleção/favorito reais | Estado por Workspace, Ctrl/Cmd e toque longo, sem abrir detalhe nem enviar ao Maestro; painel com contador, remoção/limpeza e ações futuras explicitamente desabilitadas. Testes unitários/E2E cobrem projeção Ata canônica, troca de capacidade e alvos móveis ≥44 px em 390/320; aceite visual pendente. |
| [~] | A07 | Adicionar/editar/salvar/remover; item fora da pesquisa | Início, tabela de revisão; Workspace, tabelas existentes | Home integrada; estados de revisão | Início integra adicionar/editar/remover item e confirmação oficial; tabela real do Workspace permanece dependente dos dados/contrato disponíveis. |
| [~] | A08 | Hidratação/atualização e entrada de candidatos | Workspace, unidade afetada e cards | Workspace integrado; dados reais #162/#174 | Transições de seleção/detalhe preservam contexto; hidratação/pai usa status recuperável e aviso. Validar com dados/backend real e conferir ausência/inexistência. |
| [~] | A09 | Envio, atividade segura, resposta progressiva, pausa/cancelamento/decisão | Maestro real, conversa/composer/atividade | Shell integrada; runtime expor cada estado | Janela real integrada preservando runtime, draft, referências e scroll; não simula estados inexistentes. Cobertura/preview de todos os estados da stream pendentes. |
| [~] | A10 | Seleção/preview, salvar, validar/testar modelo, falhar | Configurações, controles e feedback junto à ação | Ações reais existentes | Configurações mantém atividade/resultado/erro ligados às ações; testes determinísticos cobrem estados ocupados/resultados. Preview e aceite visual pendentes. |
| [~] | A11 | Abrir/fechar menus, tooltip CATMAT, modal e drawers | Configurações; Início/Workspace; drawers do Maestro | Controles integrados | Diálogo de custos oficiais na Home anima entrada/saída; cancelamento/Escape preservam a exclusão e o E2E confirma. `ReportModal` e detalhe do candidato mantêm conteúdo durante saída de 180 ms e fecham imediatamente com movimento reduzido; testes unitários cobrem ciclo/foco e E2E confirma a animação CSS do detalhe. Menu Ações e trilho lateral também animam saída, respeitando movimento reduzido; têm testes unitários/E2E. Outros menus/painéis, tooltip/teclado/toque, auditoria visual e aceite pendem. |
| [~] | A12 | Abrir documento, baixar anexos, gerar artefato/relatório, atualizar estatística | Workspace, documentos/downloads e saídas/estatísticas disponíveis | Workspace integrado; recurso/backend com estado real; #100 nos painéis de Benchmarking; #128/#131 para motion semântico do mapa | A estatística de Preços atualiza a partir da lista de Editais efetivamente renderizada, inclusive a lente Recém-adicionados, e mostra um mini-mapa estático da distribuição sem transformar a heurística em comparação. Demais operações só aparecem quando disponíveis. Recursos futuros continuam bloqueados. Aceite visual pendente. |

## Acessibilidade e validação transversal

| Estado | Critério | Telas abrangidas | Evidência / pendência |
|---|---|---|---|
| [~] | Movimento reduzido e estado estático | Todas; primeiro Configurações | Regra global de `prefers-reduced-motion` em `index.css`, complementada por estilos locais; teste de navegação confirma que View Transitions não rodam sob redução, e browser cobre Configurações a 320 px. Aviso e diálogos têm caminhos imediatos. Falta exercitar estados estáticos/progresso de todas as superfícies Workspace e validar visualmente os efeitos. |
| [~] | Teclado, toque e leitores de tela | Todas, incluindo menus, tooltip, modais/drawers e avisos | Seleção por teclado e toque longo com cancelamento; controles do painel têm alvos ≥44 px em 390/320. Falta auditoria completa de foco/ordem, leitores de tela, menus/tooltips e demais superfícies. |
| [ ] | Progresso real e sem atraso artificial | Todas as operações assíncronas | Percentual só com numerador/denominador confiáveis; senão atividade indeterminada + texto específico. Movimento contínuo só durante atividade; não inventar fases da LLM. |
| [ ] | Foco, scroll, leitura e estado preservados | Navegação, revisão, listas/detalhes, Configurações e Maestro | Exercitar retorno, retry, salvar/cancelar e troca de capacidade; conservar rascunhos, fontes, preferências, seleção e leitura antiga sem saltos. |
| [ ] | Falha, cancelamento e respostas atrasadas | Operações/estados realmente expostos | Falha isolada e recuperação acessível; navegação nova/cancelamento impedem resposta antiga de puxar usuário de volta; estado recuperável sobrevive ao aviso temporário. |
| [ ] | Desktop, meia largura, mobile e variantes | Configurações e Workspace; Início responsiva | Normal/CleanPNCP, detalhe abaixo/lateral e fallback; Maestro real lateral/mobile. Resize adapta sem animações repetidas ou atraso. |
| [ ] | Coerência de linguagem e parâmetros | Todas | Reusar componentes/tokens por tipo de estado. Timings, easing/curvas, intensidade, duração/saída do aviso: PENDENTES de demonstração e aprovação, sem valores presumidos. |
| [ ] | Aprovação visual individual do usuário | Cada T/A aplicável, por superfície e variante | Anexar preview/reprodução e decisão explícita (aprovar/revisar/rejeitar). Referência aprovada, baseline ou teste funcional isolado não encerram o item. |
| [ ] | Evidência da integração atual | Cada linha e validação transversal final | Registrar commit/PR + comportamento real + verificação acessível/responsiva + aceite visual antes de `[x]`; não creditar efeitos pré-#172 ou #162/#174 como novos. |
