# Auditoria contextual de UX — mensagens 1–100

`hub`: `codex://threads/01a0d019-4fd7-72a3-8b10-d183c3c1d6be`

`recorte`: mensagens 1–100 do índice cronológico

`função`: explicar o contexto e as mudanças de entendimento que a matriz temática não
consegue mostrar sozinha

Este texto foi reconstruído a partir do índice integral, dos rascunhos recuperáveis dos
subagentes Huygens e Pasteur e da conferência das mensagens citadas. Os subagentes
sofreram falhas de transporte; seus textos foram usados como análise auxiliar, não como
resultado automaticamente aceito.

## 1. O problema inicial era de autoridade, não apenas de clique

Nas mensagens 1–17, a pergunta visível era como acomodar três intenções no mesmo
gesto: abrir itens, selecionar uma contratação para o Maestro e expandir a descrição.
A leitura das issues aumentou o conflito: também existiam priorização, exclusão,
análise profunda, documentos, dossiê, seleção em lote, coortes, download e referência
no chat.

A primeira solução do assistente foi dar ao clique uma função dominante: selecionar o
candidato atual para a IA, aproximando a lista de padrões de e-mail, Linear ou
Copilot. Era uma solução coerente para reduzir ambiguidade, mas carregava uma premissa
errada: tratava a lista sobretudo como entrada para o Maestro.

Na mensagem 6, o usuário já havia identificado um sintoma da mesma premissa: a
tendência de converter gostar, desgostar e pedir análise em mais botões. A crítica não
era simplesmente estética. Um botão permanente para cada capacidade faria a
arquitetura interna da IA dominar o modo como o usuário compreende a contratação.

## 2. A primeira inflexão: a contratação continua pertencendo ao usuário

Na mensagem 18, o usuário rejeita explicitamente virar um “selecionador de
contratações” para o LLM. A contratação precisa poder ser aberta, lida, compreendida e
descartada pelos próprios itens. O Maestro é um caminho complementar e deve estar
informado do contexto sem transformar toda navegação em comando.

Essa correção muda a pergunta de UX:

```text
antes: como o clique seleciona contexto para a IA?
depois: como a IA acompanha uma exploração que continua sob controle do usuário?
```

O `@candidato` removível surgiu como resposta promissora porque dá contexto ao Maestro
de maneira visível e reversível. Nesse momento ainda se admitia que o clique pudesse
produzir esse foco como efeito secundário; a separação definitiva entre explorar e
focar só amadureceria nas mensagens 87–93.

## 3. A/B/C serviram para separar três intenções que estavam misturadas

Entre as mensagens 19–42, os mockups A/B/C não eram três temas visuais arbitrários.
Cada um testava um modelo mental:

- **A:** a lista PNCP continua sendo a superfície principal; clicar abre os itens e o
  Maestro pode acompanhar o contexto;
- **B:** `Ctrl+clique` cria uma seleção de trabalho e um painel mostra o conjunto;
- **C:** uma visão de alta densidade, próxima de e-mail, privilegia triagem rápida.

Na mensagem 43, o usuário aprova A1–A4 porque reconhece a experiência pretendida:
abrir a contratação para entender seus itens. Também aprova B, desde que o painel só
apareça quando houver mais de uma contratação selecionada. A seleção múltipla passa a
representar intenção especial, diferente de abrir um card.

A visão de e-mail no desktop é rejeitada sem uma justificativa conceitual detalhada
naquele momento. O usuário reafirma a visualização próxima do PNCP e prefere que o
compacto apenas reduza detalhes e espaço vertical. Relacionar essa rejeição ao princípio
mais amplo de controle humano é uma interpretação retrospectiva plausível, não o motivo
declarado na mensagem 43. O mobile foi fortemente aprovado; entender essa aprovação
como preferência por uma superfície focal por vez em espaço restrito também é uma
hipótese explicativa da auditoria.

Nesse mesmo ponto, o percentual genérico de similaridade é rejeitado. Similaridade
não é um metadado prévio da contratação: depende de análise, item/base comparada e
capacidade. Benchmarking tampouco compartilha automaticamente o conceito. O protótipo
expôs aqui um risco recorrente: números visualmente convincentes podem fingir uma
certeza que o sistema ainda não produziu.

## 4. Exploração, foco e seleção tornaram-se estados diferentes

Nas mensagens 45–60, a conversa testa as consequências práticas. A seta chegou a ser
interpretada como controle de expandir, mas o usuário corrige: abrir/recolher continua
sendo clique no card; a seta poderia ter outra função ou desaparecer.

O cruzamento com issues e ADRs torna explícita a tensão com a issue #141, que ligava
abertura/seleção ao foco persistente. Entre as mensagens 87–94, a preocupação concreta
de abrir arquivos sem mudar uma análise em curso leva à solução `@ somente`. É
necessário distinguir foco persistente/global do Maestro de uma referência explícita
por `@` dentro da interação. O que foi abandonado foi o acoplamento silencioso entre
exploração e foco; fornecer contexto explícito ao Maestro continuou desejável.

A partir daí passam a existir, conceitualmente:

- contratação aberta para exploração;
- foco/contexto conversacional do Maestro;
- conjunto multisselecionado;
- disposição do usuário, como favorito ou exclusão;
- análise e evidência produzidas pelo sistema.

Esses estados podem se relacionar, mas não devem se sobrescrever silenciosamente.
Recolher a contratação, por exemplo, não precisava apagar automaticamente o contexto
conversacional. Nas primeiras 100 mensagens ficou decidido que abrir uma contratação e
formar uma multisseleção são intenções diferentes. O destino posterior da seleção —
Maestro, coorte ou ação coletiva — continuava aberto; a separação canônica entre esses
conceitos foi consolidada depois.

## 5. O compacto começou a convergir para uma variação de densidade

O compacto começou como alternativa próxima de e-mail e depois foi redesenhado como
uma versão mais densa da mesma fila PNCP. Nas mensagens 55–66, ganha força a hipótese
de que normal e compacto deveriam compartilhar objetos, gestos e estados, mudando
principalmente espaço e quantidade de texto. Ela ainda não era conclusão fechada: na
mensagem 61 o usuário diz que compacto *poderia* ser apenas zoom menor, e bem depois
ainda trataria Normal/Compacto como alternância explícita.

O usuário aprova o traço para dado ausente, mas rejeita uma coleção de marcadores de
“carregado/carregando”. Isso não elimina a necessidade semântica de distinguir estados
de hidratação; estabelece que essa distinção não pode poluir permanentemente cada
card.

Também surge o compositor inferior: uma linha sempre acessível para iniciar interação
com o Maestro. Clicar nela abriria o histórico, pois escrever sem ver o contexto da
conversa não faria sentido. Ela responde diretamente à crítica inicial de transformar
capacidades em botões: oferece presença ambiente da IA e reduz o custo de conversar
sem fazer o chat ocupar permanentemente a interface.

## 6. Documentos mudaram “detalhes” de ação genérica para navegação do candidato

Nas mensagens 61–66, o usuário percebe que esconder edital, atas e contratos em `⋯`
ou num bloco genérico de arquivos prejudicaria uma das tarefas mais naturais do
produto: ler a fonte.

As abas `Itens`, `Documentos`, `Atas` e `Contratos` surgem para representar formas
diferentes de explorar a mesma contratação. A decisão reduz a carga do menu de ações
e dá aos documentos uma posição previsível. O conteúdo visual do modo normal deveria
preservar a linguagem existente; densidades menores poderiam variar a apresentação,
mas não a arquitetura da informação.

## 7. Estatística começou a se separar das conclusões do Maestro

Nas mensagens 43, 61 e 66, a estatística começa a se separar do Maestro. O usuário
imagina um quadro heurístico com média, mediana, mínimo e máximo sobre os dados
encontrados, talvez alternável com conclusões posteriores da IA.

Retrospectivamente, essa separação prepara a distinção entre duas afirmações:

```text
“estes números existem nos dados disponíveis”
“estes números pertencem a uma população comparável”
```

Até a mensagem 100, porém, a base estatística nem sequer estava definida com a
maturidade que apareceria nas mensagens 170–200. A utilidade do painel estava clara,
mas metodologia, população, posição e relação com múltiplos itens continuavam abertas.
A auditoria não promove essa exploração a desenho estatístico fechado.

## 8. Mudanças de interação precisavam de uma base visual comparável

Nas mensagens 67–81, o primeiro protótipo combina estados e interações, mas o usuário
o rejeita por alterar tamanhos, espaçamentos, ícones e proporções do produto existente.
Ao criar uma identidade visual paralela, o protótipo dificultava comparar a UX
proposta com o app real e isolar o efeito das novas interações. A conclusão histórica
segura é metodológica: mudanças de interação precisam ser avaliadas sobre uma base
visual comparável. A relação entre familiaridade visual e confiança é uma interpretação
posterior.

A regra resultante foi preservar a linguagem atual como base do experimento. O
protótipo deveria responder perguntas de interação, não redesenhar silenciosamente o
produto inteiro. Essa lição depois conduziria à observação direta do PNCP e ao Clean
PNCP.

## 9. Menos botões significou separar ação frequente, estado e capacidade

Nas mensagens 81–93, o painel existente acumulava avaliação semântica, viabilidade,
decisão, priorizar, excluir, análise profunda, detalhes e arquivos. O usuário questiona
o foco automático especialmente num cenário concreto: abrir arquivos de outra
contratação enquanto uma análise profunda está em curso não deveria trocar o assunto
do Maestro.

A conversa reduz a superfície para:

- `Favorito`, expresso por estrela, como disposição simples e reversível;
- acesso a detalhes/arquivos;
- `⋯` reservado a ações realmente secundárias;
- contexto do Maestro pelo seletor `@`.

O botão permanente `Fixar no Maestro` perde a razão de existir. O `@` também resolve
descoberta por uma identidade reconhecível — título, ID PNCP, objeto, órgão ou outros
metadados — sem expor o identificador interno do candidato.

A estrela resolveu a disposição positiva `Favorito`, mas a descoberta e o lugar da
ação de excluir continuaram sem fechamento. Colocá-la no `⋯` foi uma proposta do
assistente, não uma decisão do usuário.

## 10. Clean PNCP começa como linguagem visual, não como decisão de comportamento

Nas mensagens 94–100, o usuário traz o PNCP real como referência: linhas sem moldura
pesada, hover, chevron discreto e ações integradas à linha. O assistente propõe usar o
chevron como acesso ao detalhe, mas essa hipótese ainda aguardava validação do usuário
dentro do recorte; a aceitação prática apareceria na mensagem 101.

Nesse recorte, Normal e Clean PNCP ainda estavam em comparação. A decisão posterior de
eliminar Normal e a reversão ainda mais posterior para oferecer ambas em Configurações
não pertencem às primeiras 100 mensagens. A conclusão legítima aqui é mais modesta:
Clean PNCP tornou-se a principal hipótese visual em avaliação; sua aprovação explícita
viria na mensagem 101.

## Estado ao final da mensagem 100

### Decisões fortes naquele momento

- O Workspace deve funcionar mesmo sem o usuário entregar a navegação ao Maestro.
- O card é primordialmente uma unidade de exploração da contratação.
- Abrir, focar para conversa, multisselecionar, favoritar e analisar são intenções
  distintas.
- Multisseleção é uma ação especial e seu painel só se justifica com múltiplos itens.
- Documentos precisam de acesso previsível pelas abas do candidato.
- `Favorito` é uma disposição mais compreensível do que `Priorizar`.
- Similaridade não deve aparecer como score genérico prévio no card.
- O `@` é a direção preferida para contexto explícito do Maestro.
- A linguagem visual precisa preservar familiaridade com o app/PNCP.

### Direções provisórias

- se o detalhe deve abrir abaixo ou lateralmente;
- o papel e a posição da lateral estatística;
- se compacto será modo, densidade ou efeito de zoom;
- como uma seleção múltipla será enviada ao Maestro;
- qual será o conteúdo real do menu `⋯`;
- como comunicar estados de hidratação sem encher os cards de badges;
- como o compositor inferior conviverá com o chat completo.
- o destino da terceira intenção original do clique: expandir separadamente a
  descrição truncada. A abertura de itens e depois as descrições em duas ou três linhas
  dominaram o protótipo, mas as primeiras 100 mensagens não encerram explicitamente
  essa intenção.

### Ideias rejeitadas ou superadas nesse recorte

- clique como simples seleção automática para o Maestro;
- desktop principal em formato de e-mail;
- painel permanente de multisseleção com apenas um ou nenhum selecionado;
- seta obrigatoriamente responsável por expandir/recolher itens;
- percentual universal de similaridade no card;
- documentos importantes escondidos apenas no menu de opções;
- painel carregado de decisões e botões permanentes;
- protótipo com sistema visual independente do produto existente.

## O contexto que a matriz temática escondia

1. **Controle humano é o princípio organizador.** A redução de botões, o `@`, as abas
   e a separação de estados podem ser entendidas como consequências desse princípio,
   não apenas preferências isoladas.
2. **“O usuário não é contra ações; é contra ações sem intenção clara” é uma síntese
   da auditoria.** Clique, Ctrl+clique, estrela, abas e `@` foram bem recebidos quando
   correspondiam a propósitos distinguíveis.
3. **A IA deve estar próxima sem dominar a arquitetura de informação.** O compositor
   acessível e o Maestro informado são desejáveis; transformar toda exploração em
   foco ou análise não é.
4. **A proximidade visual com o app/PNCP permitiu comparar as interações.** A hipótese
   de que ela também reduz reaprendizado e aumenta confiança é uma interpretação de UX,
   não uma motivação declarada nas primeiras 100 mensagens.
5. **O protótipo foi instrumento de raciocínio.** Rejeições visuais revelaram
   problemas de produto: protagonismo excessivo da IA, mistura de estados, métricas
   sem base e documentos escondidos.
6. **Mobile não foi tratado apenas como redução do desktop.** A aprovação da prancha
   mobile mostrou que alternar superfícies focais pode fazer sentido onde múltiplos
   painéis simultâneos não fazem.
7. **Uma consequência percebida posteriormente alcança a página Início.** Se o usuário
   pode explorar, perguntar ou pesquisar de maneiras diferentes, a entrada do produto
   precisa explicar essas possibilidades sem obrigá-lo a entender a arquitetura da IA.
   Essa formulação pertence principalmente às mensagens 209–224, não às primeiras 100.

## Princípios que emergem do recorte sem retroprojeção

- A contratação é primeiro um objeto que o usuário explora.
- A IA deve permanecer disponível sem sequestrar essa exploração.
- Abrir, referenciar no Maestro, multisselecionar, favoritar e analisar são intenções
  diferentes e precisam de sinais diferentes.
- Ações frequentes e fontes primárias precisam estar acessíveis sem uma parede de
  botões.
- Contexto enviado à IA deve ser visível e reversível; `@` tornou-se a solução
  preferida dentro do recorte.
- Documentos fazem parte da exploração normal da contratação.
- Números e similaridade não podem aparentar mais certeza do que a evidência produzida.
- Desktop e mobile podem organizar a mesma experiência de formas diferentes.
- O visual precisa permanecer próximo o bastante do app/PNCP para que as novas
  interações possam ser compreendidas e comparadas.
