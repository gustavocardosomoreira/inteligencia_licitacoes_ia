# Handoff — planejamento paralelo do protótipo UX

Status: fechamento do fork paralelo de prototipação UX para retorno ao HUB de planejamento de alto nível (`01a0d019-4fd7-72a3-8b10-d183c3c1d6be`). Este documento é deliberadamente separado de `docs/handoffs/wave2-final-handoff.md` e não substitui o handoff da Wave2.

## Escopo e artefatos

- Protótipo fonte: `.scratch/ux-prototype/`
- Arquivos principais: `.scratch/ux-prototype/index.html`, `.scratch/ux-prototype/styles.css`, `.scratch/ux-prototype/app.js`
- Raiz de empacotamento para Railway DEV: `.scratch/ux-prototype-deploy-root/frontend/`
- Cópia publicada do protótipo dentro do pacote: `.scratch/ux-prototype-deploy-root/frontend/public/ux-prototype/`
- URL DEV: `https://frontend-dev-5151.up.railway.app/ux-prototype/`
- Railway permitido: projeto `supportive-delight` (`7c3d5110-4b24-46f5-b80f-dcefd175b915`), ambiente DEV `f2d6e1e7-fc8a-46a8-b0a2-4ab6b316a369`, frontend `fa18b42a-addf-4e80-a680-7fded595f652`.
- Produção não faz parte deste trabalho.

## Decisões consolidadas de layout

O protótipo tem uma única composição funcional de detalhe, com aparência de cartão `Normal` ou `CleanPNCP`. Os antigos modos experimentais `NormalLateral` e `CleanPNCP Lateral` foram encerrados; a colocação lateral é uma preferência do detalhe, e não uma variante independente.

O detalhe pode ficar `Abaixo` ou `Lateral quando houver espaço`. A preferência lateral só é efetivada em desktop com viewport de pelo menos `1280px` (`SIDE_DETAIL_MIN_WIDTH`). Abaixo disso, a preferência continua registrada, mas o detalhe efetivo volta para baixo.

O modo mobile automático entra em `window.innerWidth <= 560`. O usuário do protótipo também pode forçar mobile/desktop pelos controles ou pela query string.

Os painéis de contexto laterais usam um limiar de dock de `900px` (`SIDE_PANEL_DOCK_MIN_WIDTH`). A decisão não depende apenas da viewport: ela compara a largura útil da viewport com a pegada real do conteúdo. Sem detalhe lateral aberto, a pegada é a largura alvo do workspace. Com detalhe lateral aberto, a pegada passa a ser `workspace + gap + detalhe`. Assim, abrir a lista lateral de itens/documentos pode fazer Pesquisa de Preços e Estatísticas mudarem de docked para overlay/drawer de forma previsível.

Quando há espaço para dock, a largura dos painéis laterais é calculada dinamicamente entre 180 e 280px e o workspace preserva sua largura máxima. Quando não há espaço, os painéis passam para overlay/drawer. A reserva esquerda/direita é calculada a partir das posições reais do `workArea`, evitando que a aresta do cartão selecionado ou o detalhe fiquem escondidos sob as barras finas.

## Painel esquerdo — Pesquisa de Preços

No desktop, a barra fina esquerda abre/fecha Pesquisa de Preços. Em modo docked, ela participa da divisão de espaço. Em modo overlay, abre sobre o conteúdo e pode ser fechada por clique fora. O pin mantém o estado de fixação visual previsto no protótipo.

No mobile, as ferramentas de workspace deixam de depender do gesto lateral. O acesso normal é um botão no topo que abre um drawer. O gesto de borda permanece apenas como atalho opcional, porque o navegador não consegue detectar de forma confiável se o aparelho usa navegação por gestos ou botões do sistema.

## Painel direito — Seleção / Estatísticas

No desktop, a barra fina direita alterna a visibilidade do painel. O painel contém duas abas contextuais: `Seleção` e `Estatísticas`. Com duas ou mais contratações selecionadas, a aba Seleção torna-se a aba ativa; caso contrário, Estatísticas é a padrão.

O painel fino deve mover-se junto com o painel expandido e respeitar a mesma lógica responsiva do painel esquerdo. Em overlay, clique fora fecha a camada. O resumo de Estatísticas permanece resumível, pois esse mesmo conceito é necessário no mobile.

## Cartões e seleção

Os cartões possuem dois estilos visuais: `Normal` e `CleanPNCP`. A mudança de estilo não cria um layout funcional diferente; ambos usam a mesma lógica de detalhe e painéis laterais.

Clique no corpo do cartão abre/fecha o detalhe. `Ctrl+clique`/`Cmd+clique` alterna seleção no desktop. No mobile, pressionar o cartão por aproximadamente 520 ms alterna seleção, com vibração curta quando disponível.

O cartão selecionado recebe tratamento visual suficiente para continuar identificável mesmo quando a barra fina esquerda está presente. O detalhe aberto recebe um accent/gradiente contextual para reforçar a associação com o cartão de origem. Esse mesmo recurso foi aprovado tanto no detalhe lateral quanto no detalhe inferior.

## Detalhe da contratação

O detalhe tem quatro abas: `Itens`, `Documentos`, `Atas` e `Contratos`.

### Itens

- Mobile: texto de itens em 11px.
- Desktop, detalhe inferior e lateral: referência adotada de 13px para melhorar leitura e densidade.
- No lateral, a tabela deve caber no painel sem invadir a barra fina direita; o layout usa largura disponível do painel e não deve depender de uma largura fixa que provoque overflow sob a spine.

### Documentos

O comportamento desejado para o app real é exibir o nome do arquivo exatamente como recebido do PNCP, em mobile, desktop inferior e desktop lateral. O protótipo usa dados estáticos ilustrativos, portanto nomes reais do PNCP continuam como requisito de integração de dados, não como validação de backend.

No mobile, a ação textual é apenas `Abrir`, centralizada. A mesma forma curta foi adotada para Atas e Contratos; não usar `Abrir Ata` ou `Abrir Contrato`.

### Atas e Contratos

Mantêm a mesma linguagem visual de documentos e a ação curta `Abrir`. O conteúdo do protótipo é ilustrativo; navegação real, download e visualização de documento permanecem para integração no app.

## Ações do cartão

- `Detalhes & Arquivos`: abre/fecha o detalhe do cartão. No mobile também recolhe o menu de ações do cartão depois do clique.
- `Favoritar`: alterna apenas o estado visual local do protótipo. Não persiste no backend.
- `Mais opções` (`…`): no mobile abre/fecha as ações compactas daquele cartão. No desktop não há menu funcional adicional no protótipo.
- Links de título com `href="#"`: são demonstrativos e não navegam.
- `Baixar anexos` na barra de seleção: é demonstrativo; não executa download real.

## Maestro

No mobile, o Maestro usa o botão inferior já existente como launcher permanente, preso à viewport. Ele não deve rolar junto com a lista nem aparecer apenas no fim do documento.

Ao tocar no launcher no mobile, abre um bottom sheet/pull-up. Ele fecha por `X`, toque no scrim ou arrasto para baixo acima do limiar de 72px. Esse comportamento substitui a ideia de uma janela solta no mobile.

No desktop, o mesmo launcher abre o painel flutuante previsto no protótipo.

O chip de foco do Maestro é apenas estado visual local. O protótipo não executa conversa real, chamadas de modelo, contexto persistente ou integração com backend do Maestro.

## Drawer mobile de ferramentas do workspace

O botão no topo é a entrada normal. O drawer inclui utilidades do workspace e cópias funcionais dos blocos de Pesquisa de Preços e Estatísticas/Seleção para fins de avaliação visual.

Fecha por `X`, scrim e gesto de fechamento. O gesto de abertura pela borda esquerda continua opcional e não deve ser considerado a única forma de acesso.

## Query strings úteis para reprodução

- `?cards=normal` — cartões Normal.
- `?cards=clean` — cartões CleanPNCP.
- `?detail=side` — preferência por detalhe lateral; só se efetiva em >=1280px.
- `?viewport=mobile` — força o protótipo mobile.
- `?rail=visible` — inicia painel direito visível.
- `?research=visible` — inicia Pesquisa de Preços aberta.
- `?stats=visible` — inicia Estatísticas expandida.
- `?state=normal-documents` — abre primeiro cartão em Documentos.
- `?state=clean-open` — abre primeiro cartão com detalhe abaixo.
- `?state=clean-side-open` — abre primeiro cartão com preferência lateral.
- `?open=first` — abre o primeiro cartão.
- `?demo=multi` — seleciona três cartões para testar o estado de Seleção.

Os aliases antigos `?variant=lateral-normal` e `?variant=lateral-clean` foram removidos no fechamento deste fork. Use `cards=` + `detail=side`.

## O que o protótipo não implementa

Este protótipo é uma ferramenta de decisão UX. Não há persistência de favoritos/seleção, busca real, filtros reais, download real, abertura real de PNCP, autenticação, chamadas de API, Maestro real, analytics, estado sincronizado entre sessões ou comportamento completo de teclado/acessibilidade de produção.

O conteúdo estático de cards, documentos, atas, contratos, métricas e Pesquisa de Preços representa a forma da interface. Na incorporação ao app, a fonte de dados deve ser o modelo real já existente, sem transformar os placeholders do protótipo em regra de domínio.

## Validação e regressões preservadas

Foram mantidos somente scripts de regressão com utilidade clara:

- `.scratch/maestro-live-repro.cjs`: verifica que o launcher mobile continua preso à viewport durante scroll.
- `.scratch/ux-prototype/side-panel-mode-check.cjs`: cobre transições de modo dos painéis laterais.
- `.scratch/ux-prototype/verify-unified-panels.cjs`: verifica composição unificada dos painéis.
- `.scratch/ux-prototype/wide-lateral-copy-check.cjs`: verifica o detalhe lateral largo.

Evidência recente do Maestro em DEV, viewport 390x844: antes e depois de `scrollY=206`, `getBoundingClientRect().top` permaneceu em 784, drift 0, PASS.

### Fechamento validado em Railway DEV

O pacote final foi publicado somente no Railway DEV no deployment `bce30eec-e19f-4642-a228-b39d23b696db`, com status `SUCCESS`. A publicação preservou a raiz esperada do serviço (`/frontend/railway.toml`) e não envolveu produção.

Após a publicação, as quatro regressões preservadas terminaram com código 0. `maestro-live-repro.cjs` confirmou novamente o launcher fixo em 390x844, com `scrollY` de 0 para 206, `top=784` antes/depois e `drift=0`.

`wide-lateral-copy-check.cjs` foi atualizado no fechamento para eliminar os aliases aposentados e usar somente `cards=` + `detail=side` + `open=first`. O script agora também falha explicitamente se a colocação do detalhe, abertura do detalhe ou overflow horizontal divergirem do contrato, aceita `PROTOTYPE_URL` para testar o ambiente publicado e cobre 1920x1080, 1536x864, 1279x900 e 390x844. No DEV final, 1920/1536 mantiveram detalhe lateral, 1279 fez fallback para baixo, 390 ativou o layout mobile, e todos os casos reportaram overflow horizontal zero.

## Limpeza feita no fechamento

Foram removidos o perfil temporário de Chromium `_chrome-title-check`, snapshots/screenshots acumulados de inspeções visuais, scripts de diagnóstico de uso único e as raízes de deploy redundantes `.scratch/ux-prototype-railway-root/` e `.scratch/ux-prototype-railway/`. A raiz `.scratch/ux-prototype-deploy-root/` permanece como única raiz de empacotamento do protótipo para Railway DEV.

Não executar `git clean`/`git reset` neste repositório: há alterações paralelas e arquivos não rastreados de outros trabalhos.

## Pendências para o HUB de UX / integração futura

1. Retomar decisões de alto nível a partir deste comportamento aprovado, sem reabrir `NormalLateral`/`CleanPNCP Lateral` como variantes separadas.
2. Ao incorporar no app real, mapear os dados reais do PNCP para Documentos/Atas/Contratos e preservar o filename recebido do PNCP.
3. Transformar ações demonstrativas em fluxos reais apenas quando o desenho de navegação estiver fechado: filtros, downloads, favoritos, abertura de documentos e Maestro.
4. Preservar a regra responsiva baseada na pegada combinada do conteúdo, porque ela resolve o conflito entre detalhe lateral e painéis auxiliares sem breakpoints específicos por variante.
5. Validar acessibilidade e teclado no app real; o protótipo cobre a decisão visual/interacional, não a implementação final de produção.
