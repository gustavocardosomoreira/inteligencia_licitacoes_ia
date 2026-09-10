# Pesquisa de arquitetura visual para Configurações

Data: 2026-09-10  
Escopo: página de Configurações do app desktop + mobile, com crescimento futuro e com RouterLLM como subsistema configurável.  
Método: somente fontes primárias/oficiais da TypeUI e Apple.

## Conclusão executiva

A melhor direção não é transformar Configurações em um painel operacional melhor organizado. É separar claramente três níveis de informação:

1. **Configurações raiz:** mostra apenas as áreas configuráveis e um resumo suficiente para a pessoa saber “como está” sem precisar investigar.
2. **Configuração do subsistema:** ao abrir RouterLLM, permite rapidamente habilitar/desabilitar providers, mudar prioridade, testar o Router e entender se existe algum problema.
3. **Detalhe operacional:** circuit breaker, telemetria, última chamada, retries, cooldown, erros e demais dados técnicos aparecem por demanda, próximos do provider ou ação a que pertencem.

Isso segue a ideia de **progressive disclosure** presente nos fundamentos TypeUI e a orientação da Apple de manter Settings como uma interface estável de opções, usando feedback de status de forma passiva e contextual. A raiz deve parecer uma página de preferências; a tela interna de RouterLLM pode parecer uma ferramenta técnica compacta.

Recomendação visual: usar **Calm + Clean como referência predominante da raiz**, com a disciplina de densidade do **Atlas** no gerenciamento do RouterLLM. **Essential** é útil para controles táteis e estados, mas deve ser usado com parcimônia para não produzir “card soup”. **Methodical** é tecnicamente competente, porém sua linguagem explícita de “instrument panel” aproxima a página do “modo avançado” que se quer evitar.

## O que as fontes oficiais sugerem

### TypeUI: design skill define aparência; UI prompt define estrutura

TypeUI documenta que **design skills controlam a direção visual**, enquanto **UI prompts controlam a estrutura** da interface. As variations servem justamente para comparar alternativas de composição, hierarquia e densidade antes de escolher uma direção.

Fontes:

- [TypeUI — UI Prompts](https://www.typeui.sh/docs/creative/ui-prompts)
- [TypeUI — Variations](https://www.typeui.sh/docs/creative/variations)
- [TypeUI — catálogo de UI Prompts](https://www.typeui.sh/prompts)
- [TypeUI — Application Shell prompts](https://www.typeui.sh/prompts/shells)
- [TypeUI — Design Skills](https://www.typeui.sh/design-skills)

O catálogo Application atual oferece shells, sidebars, navbars, tables, widgets, modals, drawers e dropdowns. Não há uma categoria pública específica de “Settings”. Para este caso, a melhor utilização do TypeUI é combinar uma direção visual com padrões estruturais de Application Shell / Sidebar / Drawer e gerar **variações deliberadamente diferentes**, em vez de pedir apenas “uma página de settings bonita”.

### TypeUI Fundamentals: reduzir complexidade sem remover capacidade

A skill `typeui-fundamentals` disponível no projeto é publicada com autoria `typeui.sh` e reforça princípios particularmente relevantes aqui:

- esconder complexidade por **progressive disclosure**, preservando as funções avançadas;
- mostrar primeiro a decisão ou informação essencial e deixar o detalhe sob demanda;
- limitar escolhas simultâneas e agrupar itens por proximidade e função;
- adequar densidade ao grau de expertise;
- não usar cor como único canal semântico;
- projetar mobile-first e fazer o conteúdo determinar os breakpoints;
- garantir reflow sem scroll horizontal em telas estreitas;
- garantir alvos de toque de aproximadamente 44 × 44 px em touch;
- manter controles importantes disponíveis também sem hover;
- afastar ações destrutivas de ações primárias;
- preservar `prefers-reduced-motion`.

Esses princípios apontam para uma raiz de Configurações simples e previsível, com a complexidade técnica concentrada no nível interno do RouterLLM.

### Apple HIG: Settings é hierarquia estável, não dashboard

A Apple orienta que settings gerais e pouco frequentes fiquem em uma área própria e estável. Para interfaces com múltiplas áreas, a navegação deve manter claro qual pane está ativo. Listas são um padrão apropriado para organizar opções e hierarquias; a própria documentação cita o Settings do iOS como exemplo de hierarquia de listas.

Para status, a HIG recomenda feedback proporcional à importância. **Status persistente pode ser integrado passivamente à interface e próximo do item que descreve**; alertas interruptivos ficam reservados para situações que realmente exigem ação imediata. A HIG de acessibilidade também recomenda combinar cor com forma, ícone ou texto.

Fontes:

- [Apple HIG — Settings](https://developer.apple.com/design/human-interface-guidelines/settings)
- [Apple HIG — Lists and tables](https://developer.apple.com/design/human-interface-guidelines/lists-and-tables)
- [Apple HIG — Sidebars](https://developer.apple.com/design/human-interface-guidelines/sidebars)
- [Apple HIG — Split views](https://developer.apple.com/design/human-interface-guidelines/split-views)
- [Apple HIG — Feedback](https://developer.apple.com/design/human-interface-guidelines/feedback)
- [Apple HIG — Accessibility](https://developer.apple.com/design/human-interface-guidelines/accessibility)
- [Apple HIG — Color](https://developer.apple.com/design/human-interface-guidelines/color)
- [Apple Developer — Adding a settings interface to your app](https://developer.apple.com/documentation/foundation/adding-a-settings-interface-to-your-app)

Não é recomendável copiar literalmente o visual do Settings do iOS/macOS em um app web. O valor transferível está na arquitetura: categorias estáveis, linhas escaneáveis, hierarquia curta, navegação previsível, detalhe sob demanda e status discretamente acoplado ao item.

## Comparação dos cinco design skills TypeUI

Todos os cinco nomes solicitados estão disponíveis oficialmente no TypeUI em 2026.

| Skill | Características oficiais relevantes | Fit para Configurações raiz | Fit para RouterLLM | Risco principal |
|---|---|---:|---:|---|
| **Calm** | Greige, bordas planas, teal profundo, controles arredondados, precisão editorial, estrutura carregando o visual em vez de efeitos | **Muito alto** | Alto | Espaçamento/cartões de 24 px podem ficar grandes demais se copiados literalmente |
| **Clean** | Minimalista, whitespace-first, cor com função, foco em redução de carga cognitiva, estados e acessibilidade explícitos | **Muito alto** | Alto | Pode ficar genérico ou excessivamente vazio se “minimalismo” virar ocultação |
| **Essential** | Superfícies cinza claras, azul vivo, cards arredondados, profundidade suave, ações óbvias e fácil escaneamento | Alto | Médio-alto | Muitos cards e sombras podem recriar a sensação de dashboard |
| **Atlas** | Sistema técnico claro, superfícies brancas, indigo, shells quadrados, hairlines, Inter compacto | Médio | **Muito alto** | Na raiz, pode comunicar “console/admin tool” antes de “preferências” |
| **Methodical** | Sistema analítico/editorial, aparência de instrumento/lab notebook, chrome compacto e estados semânticos | Baixo-médio | Alto em detalhe avançado | É o mais próximo do “modo avançado” que o redesign quer evitar |

Fontes oficiais:

- [TypeUI — Atlas](https://www.typeui.sh/design-skills/atlas)
- [TypeUI — Calm](https://www.typeui.sh/design-skills/calm)
- [TypeUI — Essential](https://www.typeui.sh/design-skills/essential)
- [TypeUI — Clean](https://www.typeui.sh/design-skills/clean)
- [TypeUI — Methodical](https://www.typeui.sh/design-skills/methodical)
- [TypeUI — Changelog](https://www.typeui.sh/changelog) — confirma as adições recentes de Atlas, Calm, Essential e Methodical ao registry.

### Direção visual recomendada

Não escolheria um skill único e copiaria tudo. A arquitetura deve vir primeiro.

Para a **raiz de Configurações**, Calm é a melhor referência de atmosfera e Clean é a melhor referência de disciplina: superfície quieta, pouco contraste decorativo, tipografia direta, poucas bordas, pouco ou nenhum shadow stacking e cor reservada para ação/estado.

Para o **RouterLLM aberto**, Atlas oferece uma referência melhor: linhas compactas, hairlines, tipografia de produto e hierarquia técnica clara sem precisar virar uma grade de métricas. O Router pode ser visualmente mais denso do que a raiz porque a pessoa já escolheu entrar naquele subsistema.

Methodical pode inspirar detalhes de legibilidade técnica, mas não o caráter geral. Essential pode inspirar target size, controles e feedback, mas o uso repetitivo de cards elevados deve ser evitado.

## Arquitetura de informação recomendada

### Nível 1 — Configurações

A raiz deve responder duas perguntas em poucos segundos:

- “Onde altero esta preferência?”
- “Existe algo importante que exige minha atenção?”

Estrutura inicial sugerida:

**Agente**  
Uma linha por configuração importante ou um pequeno grupo. Exemplo: “Exibir raciocínio — Ativado”. Futuras opções do agente entram aqui sem alterar a arquitetura.

**RouterLLM**  
Uma única linha/entrada de subsistema, com resumo curto:

> RouterLLM · 3 providers · 2 ativos · ✓ Operacional

Essa linha pode permitir uma ação contextual mínima, mas a configuração de providers deve ocorrer no drill-down. Não mostrar na raiz tokens, custo, latência, última chamada, circuit breaker por provider, cooldown, retries, gráficos ou teste do Router.

**Outras áreas futuras**  
Novos domínios entram como pares da seção Agente/RouterLLM, evitando uma página que cresce verticalmente na mesma proporção da complexidade interna de cada subsistema.

### Nível 2 — RouterLLM

Ao abrir RouterLLM, o usuário deve conseguir fazer as tarefas frequentes sem abrir um “modo avançado”:

- ver rapidamente quais providers estão ativos;
- habilitar/desabilitar um provider;
- mudar a ordem de prioridade;
- identificar qual provider precisa de atenção;
- testar o Router;
- adicionar provider.

Layout de provider sugerido:

> `≡  1   OpenRouter / modelo-x       ✓ Saudável      [Ativo]   >`

A linha inteira é uma unidade escaneável. O número/drag handle comunica prioridade; nome e modelo comunicam identidade; status usa ícone + texto; toggle realiza a ação frequente; disclosure abre detalhes.

Em mobile, a ordem de prioridade pode manter setas/reorder affordance com target de toque adequado, sem depender de drag-and-drop.

### Nível 3 — Detalhe do provider

Aqui entram as informações operacionais e as ações de menor frequência:

- circuit breaker e falhas na janela;
- rate limit e motivo;
- cooldown;
- última chamada e latência;
- telemetria por período;
- retries / backoff / timeout;
- tier/papel;
- editar provider;
- excluir provider.

A ação destrutiva deve ficar no fim do detalhe, visualmente separada das ações comuns.

## Densidade

### Raiz

Usar **densidade baixa a média**, mas não “cards gigantes”. O espaço deve ajudar agrupamento e escaneamento, não inflar cada configuração.

Recomendação:

- 1 cabeçalho simples;
- grupos visuais com títulos curtos;
- linhas de 48–60 px em desktop quando houver controle;
- alvos interativos ≥ 44 px no mobile;
- texto auxiliar só quando remove ambiguidade;
- sem quatro cards de KPI no topo;
- sem “hero” de status;
- sem duplicar informação entre resumo e detalhe.

### RouterLLM

Usar **densidade média a alta** para a lista de providers. A densidade aqui é funcional: permite comparar prioridade, habilitação e saúde sem rolar excessivamente.

Detalhes operacionais podem ser mais densos ainda, mas devem estar recolhidos por padrão.

### Regra prática

Se uma informação não ajuda a decidir **onde entrar**, **o que está ativado** ou **se algo precisa de atenção**, ela não pertence à raiz.

## Navegação desktop + mobile

### Desktop

Para poucas categorias iniciais, uma lista de grupos com drill-down é suficiente. Quando o número de áreas crescer, migrar para uma navegação **master-detail** com categorias persistentes à esquerda e conteúdo à direita é natural e coerente com Apple HIG Sidebars/Split Views.

A sidebar não deve listar providers individualmente. Ela representa áreas de configuração: Geral/Agente/RouterLLM/etc. Os providers pertencem ao conteúdo do RouterLLM.

### Mobile

Não manter uma sidebar comprimida. A HIG da Apple recomenda evitar sidebars em iPhone por consumo de espaço; a adaptação natural é uma lista raiz e navegação por push/full-page para a área escolhida.

Portanto, o mesmo modelo mental deve sobreviver em ambas as plataformas:

`Configurações → RouterLLM → Provider`

No desktop os níveis podem coexistir visualmente em panes; no mobile aparecem sequencialmente.

Isso é melhor do que tentar espremer a composição desktop atual em 390 px.

## Sinalização de saúde sem virar dashboard

### Princípio

Saúde deve ser **feedback passivo, local e resumido**. A pessoa percebe o estado sem precisar “ler telemetria”. A HIG de Feedback da Apple é diretamente compatível com essa abordagem.

### Na raiz de Configurações

Mostrar no máximo uma sinalização agregada por subsistema:

| Estado | Ícone + texto sugerido | Texto secundário opcional |
|---|---|---|
| Tudo utilizável | `✓ Operacional` | `2 providers ativos` |
| Existe degradação | `! Atenção` | `1 de 2 ativos com problema` |
| Sem rota utilizável | `× Indisponível` | `Nenhum provider disponível` |
| Router sem providers ativos | `○ Desativado` | `Nenhum provider ativo` |
| Telemetria não pôde ser lida | `? Status indisponível` | `Configuração continua disponível` |

Cor pode reforçar o significado, mas **ícone/forma + texto devem carregar a semântica**. Não usar apenas ponto verde/amarelo/vermelho.

Não exibir “circuit open/closed” na raiz. Isso é diagnóstico do provider. O resumo da raiz deve responder “preciso olhar isso?”, não “qual estado interno produziu isso?”.

### Dentro do RouterLLM

Cada provider pode mostrar um estado curto:

- `✓ Saudável`
- `! Recuperando` para half-open
- `× Circuito aberto`
- `⏱ Limitado` para rate limit
- `○ Desativado`
- `? Sem telemetria`

Se o vocabulário técnico “half-open/open/closed” for importante para suporte, mantê-lo no detalhe expandido, junto dos dados de falha/cooldown.

### Agregação

A UI não deve inventar nova política de roteamento. O resumo é apenas uma tradução apresentacional dos estados já expostos pelo backend. Se não houver dados suficientes para afirmar saúde, mostrar “Status indisponível” em vez de inferir sucesso.

## Loading, sucesso e erro

Aplicar feedback no menor escopo possível:

- **loading inicial:** skeleton das linhas/grupos; evitar spinner bloqueando a página inteira;
- **toggle/reorder:** feedback local no controle/linha afetada;
- **salvar:** confirmação curta e não interruptiva com texto + ícone;
- **erro de telemetria:** status indisponível no Router, mantendo configurações editáveis;
- **erro de configuração:** mensagem próxima da área que falhou;
- **teste do Router:** resultado junto do botão/área de teste, sem virar cartão de KPI permanente;
- **ações destrutivas:** confirmação explícita e isolada do fluxo comum.

Isso também evita que erros de observabilidade pareçam indisponibilidade de configuração.

## Responsividade e acessibilidade

Critérios mínimos para qualquer protótipo:

- funcionar sem scroll horizontal em 320–390 px;
- adaptar pela largura real do conteúdo, não apenas por nomes de dispositivos;
- alvos de toque ≥ 44 × 44 px;
- keyboard navigation completa no desktop;
- focus-visible claramente perceptível;
- não depender de hover para ações essenciais;
- status sempre com mais de um canal semântico (cor + ícone/texto/forma);
- testar zoom de 200%;
- preservar `prefers-reduced-motion`;
- reorder deve ter alternativa acessível a drag-and-drop;
- nomes/modelos longos não podem empurrar toggle/status para fora da viewport.

## Três direções de protótipo estruturalmente diferentes

### Direção A — “Settings hierárquico” — recomendada

**Estrutura:** raiz com grupos/linhas; RouterLLM é uma entrada; clique abre uma tela dedicada. Desktop pode usar largura central moderada; mobile usa push navigation natural.

Exemplo raiz:

```text
Configurações

Agente
  Exibir raciocínio                         [ligado]

Modelos e roteamento
  RouterLLM                   ✓ Operacional     >
  3 providers · 2 ativos
```

Exemplo Router:

```text
< Configurações     RouterLLM        [+ Provider]

✓ Operacional · 2 providers ativos        [Testar]

Prioridade
≡  1  OpenRouter / modelo A    ✓ Saudável      [on]  >
≡  2  Gemini / modelo B        ! Atenção        [on]  >
≡  3  Modelo C                 ○ Desativado     [off] >
```

**Vantagens:** maior familiaridade; escala muito bem; separa preferências de observabilidade; excelente adaptação mobile; permite que RouterLLM seja substituído futuramente por outro backend sem redesenhar toda Configurações.

**Risco:** acrescenta uma navegação a mais. Para mitigar, manter as ações rápidas de toggle/reorder logo na primeira tela do Router.

**Estilo sugerido:** Calm/Clean na raiz, Atlas moderado no Router.

### Direção B — “Master-detail adaptativo”

**Estrutura desktop:** coluna esquerda fixa com categorias de Configurações; painel direito mostra uma categoria por vez. **Mobile:** a coluna vira a tela raiz; a categoria escolhida ocupa a tela seguinte.

```text
┌ Configurações ─────┬───────────────────────────────┐
│ Geral              │ Agente                        │
│ Agente             │                               │
│ RouterLLM   ✓      │ Exibir raciocínio     [on]    │
│ Futuro...          │ ...                           │
└────────────────────┴───────────────────────────────┘
```

Ao selecionar RouterLLM, o painel direito vira sua lista compacta de providers.

**Vantagens:** melhor para muitas categorias; mapa mental sempre visível no desktop; navegação rápida entre áreas; casa diretamente com HIG Sidebars/Split Views.

**Risco:** prematuro enquanto existem pouquíssimas categorias; em telas intermediárias pode gastar espaço. Deve colapsar cedo e nunca tentar preservar duas colunas no mobile.

**Estilo sugerido:** Clean ou Calm com hairlines/compact typography inspirados em Atlas.

### Direção C — “Página única com disclosure controlado”

**Estrutura:** todas as áreas aparecem em uma única página como linhas/grupos recolhidos. Só uma área complexa fica expandida por vez. RouterLLM abre inline, revelando sua lista de providers; detalhes de provider abrem em drawer no desktop e full-screen sheet/página no mobile.

```text
Configurações

Agente                         1 preferência       v
  Exibir raciocínio                               [on]

RouterLLM        ✓ Operacional · 2 ativos         >

Outras áreas futuras...                            >
```

**Vantagens:** sensação de contexto contínuo; menos troca de tela; bom enquanto o número de áreas ainda é pequeno; permite testar rapidamente a hipótese “simplicidade sem navegação adicional”.

**Risco:** com crescimento, a página volta a ficar longa; expandir Router inline pode recriar o peso visual atual. Exigir regra de “um grupo complexo aberto por vez” e mover detalhes profundos para drawer/subpage.

**Estilo sugerido:** Calm predominante; evitar Essential com muitos cards elevados.

## Escolha recomendada para os protótipos

Prototiparia as três, mas trataria **Direção A — Settings hierárquico** como baseline a vencer.

Ela resolve o problema conceitual principal: RouterLLM é um **subsistema de backend que possui configuração**, portanto merece uma entrada na arquitetura de Configurações e uma superfície interna própria. Essa decisão também torna a página resiliente caso o RouterLLM atual seja futuramente substituído por LiteLLM Server ou outro roteador; a raiz continua sendo “Modelos e roteamento”, enquanto a implementação interna pode mudar.

O que deve ser comparado nos protótipos é estrutura, não decoração. TypeUI Variations recomenda justamente comparar composição, densidade e hierarquia antes de refinar uma direção.

## Brief sugerido para a próxima rodada de protótipos

Pedir três versões com **o mesmo conteúdo e estados**, variando apenas a estrutura conforme A/B/C. Usar a linguagem visual do app atual como base e testar inspirações Calm/Clean/Atlas sem importar um design system inteiro antes da escolha estrutural.

Estados mínimos a mostrar em cada protótipo:

- desktop largo;
- desktop/intermediário estreito;
- mobile 390 px;
- mobile 320 px;
- Router totalmente saudável;
- um provider com circuit breaker aberto;
- half-open/rate limit;
- telemetria indisponível;
- todos os providers desabilitados;
- loading inicial;
- erro de ação;
- lista com 6+ providers e nomes/modelos longos;
- focus keyboard;
- reduced motion;
- zoom 200%.

Critérios de comparação:

1. Em até alguns segundos, a pessoa encontra “CoT/raciocínio” e “RouterLLM”.
2. Sem abrir RouterLLM, entende se há algo que merece atenção.
3. Ao abrir RouterLLM, consegue ativar/desativar e reordenar sem abrir detalhe técnico.
4. Telemetria e circuit breaker não dominam visualmente a configuração.
5. Nenhum estado saudável produz aparência de dashboard.
6. A arquitetura aceita novas áreas de configuração sem alongar descontroladamente a raiz.
7. A navegação conserva o mesmo modelo mental no desktop e mobile.

## Referências oficiais

### TypeUI

- [Design Skills](https://www.typeui.sh/design-skills)
- [Atlas](https://www.typeui.sh/design-skills/atlas)
- [Calm](https://www.typeui.sh/design-skills/calm)
- [Essential](https://www.typeui.sh/design-skills/essential)
- [Clean](https://www.typeui.sh/design-skills/clean)
- [Methodical](https://www.typeui.sh/design-skills/methodical)
- [UI Prompts — documentação](https://www.typeui.sh/docs/creative/ui-prompts)
- [Variations — documentação](https://www.typeui.sh/docs/creative/variations)
- [UI Prompts — catálogo](https://www.typeui.sh/prompts)
- [Application Shells](https://www.typeui.sh/prompts/shells)
- [Widgets](https://www.typeui.sh/prompts/widgets)
- [Dropdowns](https://www.typeui.sh/prompts/dropdowns)
- [Changelog](https://www.typeui.sh/changelog)

### Apple

- [Human Interface Guidelines — Settings](https://developer.apple.com/design/human-interface-guidelines/settings)
- [Human Interface Guidelines — Lists and tables](https://developer.apple.com/design/human-interface-guidelines/lists-and-tables)
- [Human Interface Guidelines — Sidebars](https://developer.apple.com/design/human-interface-guidelines/sidebars)
- [Human Interface Guidelines — Split views](https://developer.apple.com/design/human-interface-guidelines/split-views)
- [Human Interface Guidelines — Feedback](https://developer.apple.com/design/human-interface-guidelines/feedback)
- [Human Interface Guidelines — Accessibility](https://developer.apple.com/design/human-interface-guidelines/accessibility)
- [Human Interface Guidelines — Color](https://developer.apple.com/design/human-interface-guidelines/color)
- [Adding a settings interface to your app](https://developer.apple.com/documentation/foundation/adding-a-settings-interface-to-your-app)
