# Benchmarking MVP — investigar, responder e retomar uma pergunta

`status`: direção de produto e UX aprovada; implementação adiada; especificação de engenharia e prompts pendentes

`decidido_em`: `2026-10-08`

`origem`: aprovação explícita no HUB de UX, após a comparação dos Research Ledgers

`trackers`: #100 (Benchmarking), #150 (Research Artifact existente), #126 (aprendizado futuro), #167 (verificação de citações)

## Objetivo e alcance

**DECIDIDO:** construir o MVP em torno de uma pergunta que o Maestro consegue
investigar, responder com fontes e retomar depois. Esse ciclo completo deve funcionar
antes de representar visualmente toda a inteligência do Workspace.

Este documento registra a direção aprovada e seus trabalhos futuros. Complementa
`maestro_workspace_intelligence.md` e o contrato de Investigation da #94; não é uma
especificação de engenharia pronta, não implementa o ledger de Benchmarking e não
seleciona outro harness ou uma nova metodologia de orquestração. A #100 ainda precisa
ser reespecificada em operações, persistência, admissão e cobertura executáveis.

Uma pergunta é a unidade inicial de entrega e avaliação do MVP, não um limite de uma
única pergunta por Workspace. A entrada sem pergunta continua válida: confirmar o
objeto permite adquirir candidatos, e a investigação pode ser formulada depois com
o Maestro. Não se cria uma etapa obrigatória adicional na Início.

## Os cinco passos aprovados

### 1. Usar a pergunta para orientar a comparação

Em **“Como os editais estruturam garantia?”**, o Maestro identifica aspectos úteis:
percentual, base de cálculo, modalidades aceitas, momento de apresentação e exceções.
Esses aspectos podem surgir e mudar durante a leitura; o usuário não precisa
preencher uma matriz antes de começar.

**PENDENTE:** escrever o prompt de planejamento dessa comparação, com exemplos de
pergunta simples e transversal, mantendo aspectos adaptativos e esforço proporcional.
Mudança material do referencial continua sujeita ao contrato de revisão existente.

### 2. Guardar evidências recuperáveis, incluindo divergências e lacunas

Cada registro precisa permitir voltar à contratação, ao documento e ao trecho
correspondente. **“Não encontrei a cláusula nos documentos examinados”** precisa
permanecer diferente de **“a contratação não exige garantia”**. Esse cuidado é mais
relevante para a resposta do que ter muitos estados coloridos.

**PENDENTE:** escrever o prompt e exemplos de registro de evidências, incluindo
afirmação explícita, divergência, ausência de informação, leitura incompleta e fonte
inacessível. Definir o contrato de admissão de Benchmarking e a recuperação da fonte.
A existência de uma citação, sozinha, não prova que ela sustenta a conclusão; o
verificador permissivo atual e a pendência #167 não equivalem a essa garantia.

### 3. Dar ao Maestro uma responsabilidade explícita de síntese

Ao reunir material suficiente, ele deve comparar: **o que se repete, o que diverge,
quais diferenças de contexto explicam a divergência e o que continua sem resposta**.
Armazenar evidências não produz essa comparação automaticamente. Prompts e ferramentas
precisam favorecer esse trabalho, e o modelo precisa conseguir executá-lo.

**PENDENTE:** escrever o prompt de síntese transversal, com exemplos que incluam
contrapontos e limites do corpus. Diferenciar explicação sustentada de hipótese
explicativa; frequência no corpus não deve virar uma generalização sobre todo o
mercado. O Maestro integra o material e decide se há necessidade de aprofundamento
dentro da orquestração existente.

### 4. Persistir conclusões e publicar respostas quando houver algo útil

Uma conclusão pode ser válida para os documentos examinados mesmo com a investigação
ainda aberta. O Maestro pode publicar uma resposta parcial, depois aprofundar e
produzir uma atualização, preservando fontes e escopo anteriores. Hipóteses ainda
frágeis continuam disponíveis para a investigação, sem obrigatoriamente virar
conteúdo destacado na interface.

**PENDENTE:** escrever o prompt que orienta persistência e publicação de uma resposta
útil, parcial ou atualizada, com fontes, escopo e limitações. Especificar a operação de
publicação e a preservação de versões. Resposta disponível não implica Investigation
encerrada. Texto intermediário de execução (`TEXT_RESPONSE`) não é promovido
automaticamente a resposta publicada ou avanço técnico da pergunta.

### 5. Avaliar a qualidade com perguntas reais

Começar com um conjunto pequeno: pergunta simples, comparação transversal, fontes
contraditórias, ausência de evidência e mudança de conclusão após novos documentos.
O usuário/praticante avalia se a resposta ajuda profissionalmente; os testes verificam
proveniência, persistência e retomada. Isso revela se o problema está no modelo, no
prompt, no acesso às fontes ou no registro.

**DECIDIDO:** haverá evals do Benchmarking MVP. **PENDENTE:** preparar corpus e casos,
critérios de qualidade e avaliação humana, além de testes dos contratos. Avaliar a
fidelidade às fontes, utilidade da comparação, tratamento de divergências e lacunas,
atualização após novas evidências e custo/esforço proporcional. Sucesso de ferramenta
ou término do turno não demonstra qualidade da resposta.

## Fronteira mínima de implementação futura

O mínimo proposto é um registro de evidências de Benchmarking, conclusões ligadas a
essas evidências e uma projeção delas no Research Artifact existente. Investigation
já cuida da continuidade. O modelo interpreta e compara; o código preserva vínculos,
versões e escopo, calcula contagens quando os dados permitem e verifica as condições
estruturais de admissão. O desenho exato dessas operações pertence à futura spec.

Preservar a direção da #100: evidência por dimensão pode sustentar, contradizer, ser
insuficiente ou não aplicável; força da evidência é separada da importância da
dimensão, e cobertura de Benchmarking não herda o alvo cinco/mínimo três de preços.

Uma taxonomia completa de maturidade dos Achados e a promoção para memória da #126
ficam para depois. Não precisam bloquear a primeira pergunta bem respondida.
Evidências, Findings, hipóteses da Investigation e Experiential Memory conservam seus
papéis; esta decisão não cria uma entidade adicional chamada “Inteligência”.

## UX aprovada para implementação posterior

**DECIDIDO — agora:** os painéis de Benchmarking ficam em branco. A UX abaixo está
registrada para uma etapa futura; não preencher esses painéis com perguntas, Achados,
respostas fictícias, árvores ou dashboards como parte da integração atual. O adiamento
refere-se ao conteúdo de acompanhamento da pesquisa de Benchmarking; não cancela o
navegador de candidatos, o acesso a documentos nem a conversa existente com o Maestro.
Este registro documental não afirma que o protótipo já foi alterado.

**DECIDIDO — direção futura:** perguntas à esquerda; uma resposta legível ao abrir a
pergunta; fontes acessíveis dentro dessa resposta.

**Refinamento de interação aprovado (2026-10-10; demonstrado somente no protótipo):**
na primeira entrada, nenhuma pergunta ocupa automaticamente a área acima dos
candidatos. Clicar numa pergunta do painel esquerdo abre sua leitura nessa área;
clicar noutra troca o conteúdo. Fechar a leitura devolve o espaço aos candidatos.
Ao retornar, restaurar a última leitura que o usuário deixou aberta. Seleção de
leitura não restringe a investigação às perguntas visíveis nem muda o foco do
Maestro. Atualizações e pedidos de decisão são sinalizados no índice, sem abrir ou
trocar a leitura automaticamente. Uma pergunta recém-criada pelo usuário poderá
abrir após confirmação de sua criação pelo Maestro. A integração real continua
adiada conforme o status deste documento; o protótipo lembra a leitura apenas na
sessão do navegador.

- O painel esquerdo mostrará o título de cada pergunta e uma indicação discreta
  quando estiver em andamento ou precisar do usuário. Pergunta em investigação e
  resposta disponível podem coexistir.
- Ao clicar, o usuário abrirá o Research Artifact numa área de leitura confortável,
  usando o painel de detalhes já previsto. Resposta curta primeiro, aprofundamento
  depois e evidência ao alcance, preservando a linguagem visual aprovada do app.
- Ao tocar/clicar numa citação, abrir a evidência com trecho e documento. No desktop,
  hover pode antecipar uma prévia; clique/toque e teclado devem oferecer o mesmo acesso.
- Durante o trabalho, a resposta publicada permanece estável enquanto o Maestro
  pesquisa. Quando produzir uma atualização, sinalizar conteúdo novo sem deslocar
  a leitura nem perder o contexto anterior.
- Se ainda não houver resposta, a futura UX mostrará pergunta e estado de execução.
  Não preencher esse espaço com conclusões artificiais ou inferidas do streaming.
- O pill continua sendo a forma de orientar a pesquisa: **“compare somente serviços
  continuados”**, **“explique essa exceção”**, **“investigue mais”**.
- Descobertas úteis ficam na própria resposta, com fontes e limitações. Uma segunda
  interface cheia de cartões de Achados não é requisito do MVP.

### Exemplo de resposta aprovado — inteiramente fictício

Os marcadores [1], [2] e [3] abaixo ilustram a interação com evidências; não representam
fontes reais nem conclusões verificadas sobre licitações.

> **Como os editais estruturam garantia?**
>
> Nos documentos examinados, encontramos duas formas principais de definir a base
> de cálculo. A diferença parece acompanhar o regime de execução. [1] [2]
>
> **Uma exceção relevante:** o edital X estabelece uma condição adicional para
> apresentação da garantia. [3]
>
> Ainda falta examinar o anexo contratual de duas contratações.

O exemplo comunica comparação, exceção e limitação sem exigir que o usuário leia uma
lista de registros internos. Uma explicação ainda hipotética deve ser identificável
como tal, e cada afirmação material precisa das evidências que realmente a sustentam.

## Trabalhos futuros e ordem

- [ ] Reespecificar #100 a partir deste ciclo completo de uma pergunta, com ledger,
  admissão, cobertura e publicação ligados à Investigation e ao Research Artifact.
- [ ] Passo 1: produzir prompt e exemplos de planejamento da comparação.
- [ ] Passo 2: produzir prompt e exemplos de registro de evidências/divergências/lacunas.
- [ ] Passo 3: produzir prompt e exemplos de síntese e aprofundamento adaptativo.
- [ ] Passo 4: produzir prompt e exemplos de persistência/publicação/atualização.
- [ ] Passo 5: preparar e executar evals com perguntas reais, avaliação profissional
  e testes de proveniência, persistência e retomada; iterar prompts/modelos conforme resultados.
- [ ] Implementar e validar o ciclo completo antes de ampliar a representação visual
  da inteligência do Workspace.
- [ ] Em etapa posterior, implementar a UX registrada acima. Até lá, manter os painéis
  de acompanhamento de Benchmarking em branco.

Os prompts acima são responsabilidades a cobrir; a decisão não exige quatro agentes,
quatro chamadas fixas ou um novo loop. Código, prompts e formato final serão definidos
na especificação de engenharia, aproveitando os contratos existentes.

## Continuidade e supersessão

Esta decisão substitui, para o MVP, as hipóteses de dashboard/padrões progressivos de
2026-09-29 e 2026-09-30 no caderno. Preserva a intenção de perguntas + resposta de
2026-10-05 como UX futura e resolve a direção de apresentação antes pendente, mas adia
explicitamente sua implementação e a publicação progressiva real.

Não muda a jornada aprovada de Início nem as regras de Pesquisa de Preços. O harness
continua assunto separado. A referência de pesquisa consultada na discussão foi
[How we built our multi-agent research system, Anthropic](https://www.anthropic.com/engineering/multi-agent-research-system):
investigação adaptativa, síntese pelo agente principal e avaliações pequenas desde o
início, sem decisão de copiar sua arquitetura inteira.
