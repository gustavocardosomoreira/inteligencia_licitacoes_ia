# Checklist de implementação de motion UX

**Escopo de execução supersedido em 2026-10-15:** todas as superfícies e estados
visuais aprovados entram agora, com painéis vazios/placeholder onde faltar backend.
Dependências de domínio abaixo não bloqueiam geometria/controles/motion. Anexos da
Início ficam desabilitados no percurso real; seus estados visuais serão verificados em
harness isolado. Seguir a sequência atual do [plano mestre](ux_master_plan.md) e a matriz
do [parecer de prontidão](ux_integration_readiness_audit_2026-10-15.md). Distinguir
implementação, teste de browser e aceite visual do usuário.

`status`: inventário preenchido; nenhuma transição/animação #172 verificada como concluída
`atualizado_em`: 2026-10-15
`tracker`: #172; IDs e escopo do [inventário de motion](ux_motion_inventory.md)
`fonte_de_status`: checkpoints atuais do [plano mestre](ux_master_plan.md) e instrução atual do usuário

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

- **Configurações:** baseline visual local em `91d74ae`; correção posterior do texto de
  `Exibir raciocínio` conferida no app. Isso não comprova motion. A preferência de
  abertura foi corrigida nas alterações locais: o default salvo alimenta o chat e a
  escolha de sessão persiste entre navegações; 73 testes focados passaram em seis
  arquivos, incluindo o bottom sheet mobile. O Maestro real dentro de um Workspace
  ainda não foi exercitado; a suíte usa runtime fake. Nesta rodada, A05/A10/A11 e a
  parte de Configurações de T20 receberam implementação local: seleção/press dos
  controles, estado real de teste e salvamento, entrada de feedback/resultados,
  abertura/fechamento de disclosures e entrada do modal de provider. `ConfigPage.test.jsx`
  passou (9 testes), o build passou e o lint terminou sem erros (com avisos). O suporte
  a movimento reduzido mantém os efeitos praticamente estáticos. Falta preview/aceite
  visual do usuário; portanto os itens estão parciais, não concluídos.
- **Início:** frontend integrado ainda futuro. Backend #174 entregue pelo PR #176
  (`4a8fb21a22708b138c680ec09096c6d05bfbf987`), sem comprovar suas transições visuais.
- **Workspace:** integração visual compartilhada ainda futura. #162/PR #173 já entregou
  comportamento de Editais/Atas, hidratação e contratação-pai; não é bloqueio funcional
  aberto nem evidência de motion novo da #172. Painéis funcionais de Benchmarking
  permanecem em branco, condicionados à #100; navegação comum e Maestro existente
  não dependem da entrega desses painéis.
- Spinners, hover/foco/seleção e demais efeitos anteriores à #172 não contam como
  implementação nova. A01/A03/A04 têm referência/padrão aprovado, não execução aprovada.
  Tempos, easing/curvas, intensidade e saída continuam pendentes de aprovação visual;
  os 700 ms do demo de economicidade não são espera obrigatória de backend.

Cada linha abaixo exige evidência por superfície/variante antes de receber `[x]`.
Registrar no próprio item: preview/captura ou reprodução, commit/PR, operação real
verificada, aprovação/rejeição do usuário e pendências. Nenhum preview ou aceite de
execução #172 foi comprovado para estas linhas. Uma troca pode ter estado estático
aprovado sem exigir animação perceptível.

## Transições entre telas/estados

| Estado | ID | Origem → destino | Onde aparece | Dependências | Evidência / pendência |
|---|---|---|---|---|---|
| [—] | T01 | Entrada → Interpretando | Início, composer e status | Frontend Início; consumo do backend #174 entregue | Pendente integrar feedback imediato; manter texto/arquivos reconhecíveis. |
| [—] | T02 | Interpretando → revisão de Preços ou Benchmarking | Início, revisão do entendimento | Frontend Início e resposta estruturada #174 | Mostrar somente entendimento/fontes recebidos; revisão de Benchmarking não libera painéis #100. |
| [—] | T03 | Arquivo processando → falha parcial → corrigido/removido | Início, anexos | Frontend Início e estados reais por arquivo | Preservar entradas válidas; criar fica bloqueado enquanto arquivo falho permanecer. |
| [—] | T04 | Revisão → editar entrada/objeto → reinterpretar | Início, revisão/composer | Frontend Início; interpretação #174 | Conservar correções; tornar mudanças materiais e regeneração de termos perceptíveis. |
| [—] | T05 | Confirmar revisão → criando → Workspace | Início → navegador do Workspace | Ambas as superfícies integradas; criação #174 entregue | Manter confirmação durante chamada; abrir no sucesso sem esperar aquisição integral. |
| [—] | T06 | Criando → falha → tentar novamente | Início, faixa sobre revisão ativa dos dois modos | Frontend Início; erro/retry reais de criação | Preservar base, fontes, conversa e correções para retry; descarte somente no sucesso. |
| [—] | T07 | Abrir recente → carregando → retomada | Início, Recentes → Workspace | Início e Workspace integrados; restauração real | Restaurar dados/preferências; distinguir carregamento de vazio real. |
| [—] | T08 | Início ↔ Configurações ↔ Workspace; Configurações ↔ roteamento | Shell, cabeçalho e retorno | Início/Workspace futuros; smoke check do Maestro real | A preferência do chat foi corrigida localmente e tem teste focado; fluxo real de Workspace, continuidade/foco/scroll e motion ainda não foram verificados. |
| [—] | T09 | Editais ↔ Atas | Workspace, seletor de projeção e navegador | Shell/navegador #172 integrados | Contrato #162 entregue; validar nova apresentação, contexto, contagens e preferências. |
| [—] | T10 | Pesquisa de Preços ↔ Benchmarking | Workspace, seletor de capacidade | Workspace integrado; confirmação da primeira base conforme contrato | Restaurar estado próprio no mesmo Workspace; navegação comum separada dos painéis funcionais bloqueados por #100. |
| [—] | T11 | Ata → preparando contratação-pai → Editais | Workspace, card de Ata e destino | Workspace visual integrado; comportamento #162 existente | Ficar em Atas até base/página utilizáveis; revelar card na posição existente. #162 não comprova motion #172. |
| [—] | T12 | Preparando contratação-pai → falha → retry | Workspace, Atas e aviso geral | Workspace integrado; falha/retry #162; A03 | Aviso descendente pendente; motivo/retry continuam acessíveis após sumir. |
| [—] | T13 | Card fechado ↔ detalhe aberto; trocar card | Workspace, navegador/detalhe abaixo ou lateral | Workspace integrado; layouts responsivos reais | Seleção/contexto estáveis; não mover foco ao Maestro. Base #162 não é motion novo. |
| [—] | T14 | Itens ↔ Documentos ↔ Atas ↔ Contratos | Workspace, abas do detalhe da contratação | Detalhe #172 integrado; conteúdo #162 existente | Preservar cabeçalho/contratação; Ata expandida mantém seus arquivos. |
| [—] | T15 | Painéis recolhidos ↔ pesquisas/estatísticas/multisseleção abertos | Workspace, controles finos e painéis contextuais | Workspace integrado; dados/seleção reais; #100 nos painéis de Benchmarking | Demonstrar espaço/origem e seleção coletiva; Benchmarking fica em branco até contrato disponível. |
| [—] | T16 | Pill Maestro ↔ conversa aberta/recolhida | Workspace, lateral desktop; abaixo/bottom sheet mobile | Shell real integrada; smoke check com Workspace ativo | Default/session override tem cobertura automatizada; conversa/composer/leitura/retorno, comportamento real desktop/mobile e motion continuam por validar. Stub do protótipo não comprova execução. |
| [—] | T17 | Documento/fonte/evidência/artefato/relatório ↔ retorno | Superfícies disponíveis de leitura no Workspace | Workspace integrado; recurso de destino existente | Preservar origem/posição de leitura; links PNCP externos seguem navegação normal. Não criar recursos para demonstrar motion. |
| [—] | T18 | Primeiros candidatos → parcial → atualizada/vazia/falha | Workspace, lista de candidatos | Workspace integrado; descoberta/hidratação reais (#174/#162 entregues) | Identidade, ordem e scroll estáveis; distinguir ausência, vazio e falha; comportamento anterior não conclui #172. |
| [—] | T19 | Referência/item/pergunta em leitura ↔ editor → salvar/cancelar | Início, revisão de itens/objeto; Workspace, editores previstos | Respectiva superfície integrada; persistência/validação reais; #100 para perguntas no painel | Um formulário por ação, perto do contexto; linha só após confirmação válida. Revisão posterior rev-01 → rev-02 fora da entrega da Início. |
| [~] | T20 | Termos/filtros/menu/opções recolhidos ↔ abertos | Início, termos; Workspace, filtros/opções; Configurações, controles existentes aplicáveis | Integração de cada superfície/controle | Configurações: disclosure de telemetria e detalhes do provider animam abertura/fechamento; teste valida estado expandido/recolhido e `inert`/`aria-hidden`. Preview/aceite visual pendente; Início/Workspace permanecem pendentes. |

## Animações e feedback dentro das telas

| Estado | ID | Ação/estado | Tela/local | Dependências | Evidência / pendência |
|---|---|---|---|---|---|
| [—] | A01 | Atividade sem medida: interpretar/criar/carregar/executar | Início, status/botões; Workspace, unidades em atividade; Configurações, ações assíncronas existentes | Operação real e respectiva superfície integrada | Rodinha + texto é referência aprovada. Spinners antigos não contam; execução #172 pendente em cada local. |
| [—] | A02 | Arquivos carregando → pronto/falhou; remover/retry | Início, anexos do composer | Frontend Início; processamento real #174 | Proposta/execução pendentes; spinner apenas durante processamento, X ao pronto, falha corrigível; preservar alturas. |
| [—] | A03 | Status geral breve de falha/recuperação/conclusão | Aviso flutuante do app; em especial falha Ata → contratação-pai | Aviso integrado às superfícies e estados reais; T12 | Padrão descendente aprovado como referência; localização, duração e saída pendentes. Não roubar foco; erro/retry persistem em Atas. |
| [—] | A04 | Ativar economicidade de ata ↔ pesquisa ampla | Início, revisão final de Pesquisa de Preços | Frontend Início; opção ligada à ação real | Pasta/folhas/difusão aprovadas no protótipo (`data-economicity-activate`, keyframes `economicity-sheet-one/two`, `economicity-diffusion`); integração/aceite pendentes. |
| [~] | A05 | Hover/foco/pressionado/selecionado/desabilitado | Configurações, seletores; depois botões/toggles/opções de Início e Workspace | Config local disponível; demais superfícies futuras; estados reais | Configurações: transições discretas para seleção de rádio e pressão/elevação de botões; switch preserva a animação de thumb existente, com curva suavizada. Hover/foco já existentes não são creditados como novos. Preview/aceite visual pendente; Início/Workspace pendentes. |
| [—] | A06 | Favorito, seleção individual/múltipla e contador | Workspace, cards/lista e painel coletivo | Workspace integrado; seleção/favorito reais | Feedback pontual pendente; contador/painel seguem seleção real; explorar/selecionar/referenciar no Maestro permanecem distintos. |
| [—] | A07 | Adicionar/editar/salvar/remover; item fora da pesquisa | Início, tabela de revisão; Workspace, tabelas existentes | Respectiva tabela integrada e mutação/validação reais | Destaque breve pendente de demonstração; preservar posição/legibilidade e confirmações já aprovadas. |
| [—] | A08 | Hidratação/atualização e entrada de candidatos | Workspace, unidade afetada e cards | Workspace integrado; dados reais #162/#174 | Sem efeito contínuo em todos os cards; preservar alturas/ordem/scroll e nullable/ausência versus inexistência. Entregas anteriores não são motion #172. |
| [—] | A09 | Envio, atividade segura, resposta progressiva, pausa/cancelamento/decisão | Maestro real, conversa/composer/atividade | Shell integrada; runtime expor cada estado; gate de abertura | Preservar interação dinâmica existente e leitura antiga; atividade pública distinta da resposta final. Nenhum estado simulado nem aceite #172 comprovado. |
| [~] | A10 | Seleção/preview, salvar, validar/testar modelo, falhar | Configurações, controles e feedback junto à ação | Baseline local; ações reais existentes | Configurações: teste real do Router sinaliza `aria-busy` + ícone girando enquanto aguarda; salvar provider mostra atividade; resultados/erros entram com feedback breve. Teste determinístico cobre estado ocupado e resultado. Preview/aceite visual pendente. |
| [~] | A11 | Abrir/fechar menus, tooltip CATMAT, modal e drawers | Controles existentes de Configurações; Início/Workspace, menus/modais; Workspace, CATMAT e drawers | Respectivo controle integrado; shell responsiva no Workspace | Configurações: disclosures de telemetria/detalhes expandem e recolhem com estado acessível; diálogo de provider tem entrada curta. O diálogo desmonta de imediato ao fechar, sem motion de saída. Preview/aceite visual e demais superfícies pendentes. |
| [—] | A12 | Abrir documento, baixar anexos, gerar artefato/relatório, atualizar estatística | Workspace, documentos/downloads e saídas/estatísticas disponíveis | Workspace integrado; recurso/backend com estado real; #100 nos painéis de Benchmarking; #128/#131 para motion semântico do mapa | Somente operações disponíveis; conservar resultado anterior útil. Recursos futuros continuam bloqueados, sem inventar progresso ou transformações do mapa. |

## Acessibilidade e validação transversal

| Estado | Critério | Telas abrangidas | Evidência / pendência |
|---|---|---|---|
| [ ] | Movimento reduzido e estado estático | Todas; primeiro Configurações | Verificar `prefers-reduced-motion`; significado e estado final utilizáveis sem movimento, inclusive spinner/aviso e economicidade. |
| [ ] | Teclado, toque e leitores de tela | Todas, incluindo menus, tooltip, modais/drawers e avisos | Operar sem hover; foco visível, ordem/retorno coerentes; anúncio de status sem capturar foco; texto/ícone além da cor. |
| [ ] | Progresso real e sem atraso artificial | Todas as operações assíncronas | Percentual só com numerador/denominador confiáveis; senão atividade indeterminada + texto específico. Movimento contínuo só durante atividade; não inventar fases da LLM. |
| [ ] | Foco, scroll, leitura e estado preservados | Navegação, revisão, listas/detalhes, Configurações e Maestro | Exercitar retorno, retry, salvar/cancelar e troca de capacidade; conservar rascunhos, fontes, preferências, seleção e leitura antiga sem saltos. |
| [ ] | Falha, cancelamento e respostas atrasadas | Operações/estados realmente expostos | Falha isolada e recuperação acessível; navegação nova/cancelamento impedem resposta antiga de puxar usuário de volta; estado recuperável sobrevive ao aviso temporário. |
| [ ] | Desktop, meia largura, mobile e variantes | Configurações e Workspace; Início responsiva | Normal/CleanPNCP, detalhe abaixo/lateral e fallback; Maestro real lateral/mobile. Resize adapta sem animações repetidas ou atraso. |
| [ ] | Coerência de linguagem e parâmetros | Todas | Reusar componentes/tokens por tipo de estado. Timings, easing/curvas, intensidade, duração/saída do aviso: PENDENTES de demonstração e aprovação, sem valores presumidos. |
| [ ] | Aprovação visual individual do usuário | Cada T/A aplicável, por superfície e variante | Anexar preview/reprodução e decisão explícita (aprovar/revisar/rejeitar). Referência aprovada, baseline ou teste funcional isolado não encerram o item. |
| [ ] | Evidência da integração atual | Cada linha e validação transversal final | Registrar commit/PR + comportamento real + verificação acessível/responsiva + aceite visual antes de `[x]`; não creditar efeitos pré-#172 ou #162/#174 como novos. |
