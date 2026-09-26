# Auditoria visual do protótipo — Full HD e breakpoint do detalhe

> Artefato descartável de diagnóstico. Não é especificação normativa nem teste de backend.

## Escopo

O protótipo foi exercitado como futuro frontend, sem validar integrações ou efeitos funcionais. Os cliques serviram apenas para revelar estados visuais.

- Full HD em 100%: viewport CSS `1920 × 1080`, `deviceScaleFactor: 1`.
- Full HD em 125%: viewport CSS `1536 × 864`, `deviceScaleFactor: 1.25` (imagem física equivalente a `1920 × 1080`).
- Breakpoint do detalhe lateral: `1281 × 900`, `1280 × 900` e `1279 × 900`, todos em DPR 1.
- Visualizações: cards `Normal` e `CleanPNCP`.
- Preferências de detalhe: `Abaixo` e `Lateral quando houver espaço`.
- Total: 20 combinações, 420 estados/screenshot.

## Fluxos visuais inventariados

1. Cabeçalho global: marca, status, título do workspace, Início e Configurações.
2. Barra contextual: Todos + contador, busca, Filtros, Pesquisa de Preços, Relatório e reticências.
3. Lista de contratações em cards Normal.
4. Lista de contratações em estilo CleanPNCP.
5. Hover do card e foco do campo de busca.
6. Favorito, reticências e seta/detalhes no card.
7. Expansão do card com detalhe abaixo.
8. Detalhe lateral.
9. Abas Itens, Documentos, Atas e Contratos.
10. Painel esquerdo recolhido/aberto, item inspecionado, hover e fixação quando disponível.
11. Painel direito recolhido/aberto, estatística resumida/completa e fixação quando disponível.
12. Painéis esquerdo e direito simultâneos.
13. Multisseleção por Ctrl+clique, seleção visual e barra contextual.
14. Launcher e janela do Maestro.
15. Scroll para ocultar a segunda linha e retorno ao topo.

O modo mobile não faz parte desta rodada: os dois perfis continuam sendo desktop. Ele exige uma matriz própria de celulares reais depois que o desktop estiver estável.

## Resultado por área

| Área | 100% | 125% | Resultado |
|---|---:|---:|---|
| Cabeçalho | 44 px | 44 px | Estável |
| Barra contextual | 42 px | 42 px | Estável |
| Título do workspace | 16 px | 16 px | Estável, sem salto |
| Trilho esquerdo recolhido | x=5, 20 px | x=5, 20 px | Estável |
| Trilho direito recolhido | margem 14 px, 20 px | margem 14 px, 20 px | Estável |
| Lista Abaixo | 1480 px | 1160 px | Reflow coerente |
| Painel lateral aberto | 280 px | 280 px | Coerente; proporcionalmente mais pesado em 125% |
| Detalhe lateral: distância lista→detalhe | 5 px | 5 px | Estável após correção |
| Detalhe lateral: largura da lista | 1263,8 px | 915 px | Passa a usar o gutter esquerdo disponível |
| Detalhe lateral + Estatísticas | overlay | overlay | Evita comprimir lista + detalhe quando o footprint principal já ocupa o viewport |
| Breakpoint da preferência lateral | 1280 px = lateral | 1279 px = abaixo | Preferência preservada; só muda a colocação efetiva |
| Overflow horizontal da página | nenhum | nenhum | Passa tecnicamente, mas não detecta a regressão lateral |
| Maestro | 620 × 440 px | 620 × 440 px | Estável em CSS; maior fisicamente em 125% como esperado |

## Problemas encontrados

### P0 — detalhe lateral quebra em 125% — RESOLVIDO

Antes da correção, em 100% lista e detalhe ficavam separados por 5 px, mas em 125% surgia um vazio de 165 px, tanto no Normal quanto no CleanPNCP. A lista também caía de 1055,8 px para 579 px, embora a viewport CSS diminuísse somente 20%.

A causa era a compensação baseada em `100vw - 1480px`, que não representava o gutter real do container central em 1536 px:

- `styles.css:4316`: `--lateral-copy-shell-gutter:max(0px,calc((100vw - 1480px) / 2));`
- Em 1536 px essa fórmula produz 28 px, mas o início real da área central é 188 px.
- A diferença de 160 px soma-se ao gap desejado de 5 px e produz os 165 px medidos.

A correção removeu essa compensação presumida. O protótipo agora mede o retângulo real da `.work-area` e o retângulo real do detalhe lateral, e deriva apenas a reserva horizontal necessária para manter o gap de 5 px. A geometria é recalculada ao mudar estado relevante, ao redimensionar a janela e pelo `ResizeObserver` já existente da área de trabalho.

Na rodada seguinte, o shell centralizado também foi ajustado somente enquanto um detalhe lateral está efetivamente aberto. Nesse estado, a `.workspace-shell` deixa temporariamente o `max-width` centralizado e usa a largura do viewport com 12 px de inset. Ao fechar o detalhe, a geometria normal é restaurada.

Reteste completo da mesma matriz:

- 20 combinações executadas, sem etapa visual com falha.
- Zero overflow horizontal em todos os estados auditados.
- Normal/CleanPNCP lateral em 100%: lista 1263,8 px; gap 5 px.
- Normal/CleanPNCP lateral em 125%: lista 915 px; gap 5 px.
- Na regra atual, Estatísticas usa overlay em 1920/1536 px quando o detalhe lateral está aberto, evitando a compressão adicional que produzia 988,8/640 px de lista; em 2400 px há espaço e a composição volta a ser docked.
- Em 1280 px a colocação efetiva continua lateral; em 1279 px muda para abaixo sem alterar a preferência do usuário.

Evidências:

- [Normal lateral — 100%](artifacts/prototype-normal-lateral-fullhd-100-01-base.png)
- [Normal lateral — 125%](artifacts/prototype-normal-lateral-fullhd-125-01-base.png)
- [CleanPNCP lateral — 100%](artifacts/prototype-clean-lateral-fullhd-100-01-base.png)
- [CleanPNCP lateral — 125%](artifacts/prototype-clean-lateral-fullhd-125-01-base.png)

### P1 — multisseleção não revela o painel de seleção

Dois Ctrl+cliques selecionam os cards e mostram `2 selecionadas` na barra superior, mas o painel lateral de seleção continua com largura zero porque o painel direito permanece recolhido. Isso conflita com o fluxo planejado de mostrar o painel quando houver mais de uma contratação selecionada.

- `app.js:436` atualiza `has-selection`, mas não revela o painel direito.
- A falha ocorre nos dois temas e nos dois fatores de escala.

Evidências:

- [Normal — multisseleção em 125%](artifacts/prototype-normal-below-fullhd-125-07-multisselecao.png)
- [CleanPNCP — multisseleção em 125%](artifacts/prototype-clean-below-fullhd-125-07-multisselecao.png)

### P1 — composição de Estatísticas com detalhe lateral — REGRA RESPONSIVA IMPLEMENTADA

A decisão `docked`/`overlay` agora usa o footprint principal antes de reservar espaço para os painéis contextuais. Sem detalhe lateral aberto, a referência é a largura-alvo do workspace central. Com detalhe lateral aberto, a referência passa a ser `workspace central + gap + detalhe`. Essa largura-alvo vem do mesmo CSS que define o `max-width` do workspace, evitando uma segunda tabela de breakpoints no JavaScript.

- Em 1920/1980 px, o detalhe lateral aberto faz os painéis contextuais usarem `drawer`/overlay; abrir Estatísticas não comprime novamente lista + detalhe.
- Em 1536 px, o comportamento também é overlay.
- Em 2400 px, o footprint volta a caber e o modo retorna a `panel`/docked; nesse estado o detalhe se desloca para a esquerda do painel de Estatísticas.
- Ao fechar o detalhe em 1980 px, o modo volta a `panel` e o workspace recupera o `max-width` de 1560 px.
- A barra fina direita segue a borda esquerda do painel quando ele está aberto tanto em `drawer` quanto em `panel`.

A decisão não depende dos retângulos já comprimidos pelos painéis docked. Assim, abrir ou fechar um painel contextual não realimenta o próprio breakpoint e não cria oscilação de layout.

### P1 — breakpoint da preferência lateral — VALIDADO NO PROTÓTIPO

O teste inicial em torno de 990 px mostrou que duas colunas ainda ficavam comprimidas demais: em 990 px a lista media aproximadamente 329 px ao lado de um detalhe de 560 px. O protótipo passou a reutilizar o breakpoint existente de 1280 px.

- 1281 px: lateral.
- 1280 px: lateral.
- 1279 px: abaixo.

A preferência `Lateral quando houver espaço` permanece selecionada ao cruzar o breakpoint; somente a colocação efetiva muda. Ao voltar a 1280 px ou mais, o detalhe aberto volta automaticamente para a lateral.

### P1 — hover estatístico do painel esquerdo é recortado

O item muda de cor no hover, mas o cartão flutuante com Mediana/Faixa/Amostra não aparece fora da caixa. O painel usa `overflow: hidden auto` e corta o elemento posicionado além da aresta direita.

- Superfícies com overflow: `styles.css:2797–2810`.
- O problema ocorre em Normal e CleanPNCP, em 100% e 125%.

Evidências:

- [Normal — hover em 125%](artifacts/prototype-normal-below-fullhd-125-02b-pesquisa-hover.png)
- [CleanPNCP — hover em 125%](artifacts/prototype-clean-below-fullhd-125-02b-pesquisa-hover.png)

### P1 — foco do Maestro está desenhado, mas não é alcançável

Existe `setFocus(card)` e existe o chip `@`, porém nenhum fluxo chama `setFocus(card)`; só existe a limpeza com `setFocus(null)`. Assim, o estado visual aprovado anteriormente não pode ser alcançado pelo protótipo atual.

- Definição: `app.js:228`.
- Única chamada: `app.js:575`, apenas para limpar.

### P2 — favorito troca de ícone para texto grande

O estado inicial mostra apenas `☆`, mas ao favoritar o script troca o conteúdo para `★ Favorito`. Em ambos os temas isso rompe o alinhamento da linha de ações e ocupa espaço excessivo, sobretudo junto da multisseleção.

### P2 — um card ainda usa o título composto antigo

Ainda existe `Pregão 90110/2026 — Prefeitura de Belo Horizonte`, enquanto os demais usam o título PNCP (`Edital nº ...` / `Aviso ...`). É dado fake inconsistente com a decisão já tomada e distorce a avaliação de quebra de linha.

## O que passou

- Não houve overflow horizontal em nenhuma das 420 capturas do reteste.
- Cabeçalho, título e barra contextual mantiveram tamanho e posição entre 100% e 125%.
- Os modos Abaixo, em Normal e CleanPNCP, preservaram hierarquia e reflow.
- Itens, Documentos, Atas e Contratos permaneceram legíveis nas duas escalas.
- Trilhos finos preservaram largura, margens e altura útil.
- Painéis esquerdo/direito isolados e simultâneos funcionam visualmente no modo Abaixo.
- A linha contextual sai da tela no scroll e reaparece no topo; o cabeçalho com título permanece.
- O Maestro mantém dimensões e centralização coerentes.

## Artefatos

- `run-audit.cjs`: runner Playwright local, exclusivamente visual e com dados fake.
- `results.json`: geometria e resultado de cada estado.
- `artifacts/*.png`: 160 screenshots.

## Próximo passo recomendado

A geometria lateral, o breakpoint do detalhe e a decisão responsiva dos painéis contextuais passam nos checks específicos. Vale abrir a matriz específica de mobile quando o desktop estiver estabilizado. Os demais P1/P2 acima permanecem fora desta correção e devem ser tratados separadamente.
