# Arqueologia de conversas: regras da Pesquisa de Preços

Data: 2026-09-10  
Escopo: recuperação de decisões do usuário em conversas acessíveis no Codex/ChatGPT.  
Repositório: `inteligencia_licitacoes_ia`

## 1. Resultado executivo

A arqueologia confirmou, nas conversas acessíveis, as decisões arquiteturais que sustentam a Pesquisa de Preços: os modos são capacidades separadas; `PriceObservation`, comparabilidade, quórum e relatório pertencem a Price Research; o Workspace pode mudar de modo sem converter resultados; e a pré-triagem LLM legada foi abandonada, mantendo-se apenas `quick_viability` determinística e consultiva.

Não foi recuperada uma conversa acessível que contenha, em formulação detalhada do usuário, todas as heurísticas lembradas para construir buscas `neutral`, `upper`, `lower`, `bounded` e `exploratory`, nem a matriz completa de consultas por tipo de contratação. O repositório preserva parte substancial dessas decisões em ADRs, issues e prompts, mas isso não é evidência de que a conversa original tenha sido relida. O conteúdo abaixo separa expressamente conversa, comparação documental e inferência.

Também não foi encontrada, nas conversas lidas, a frase exata “CoT comparando por critérios” como decisão operacional detalhada. A ideia de comparação criterial é fortemente sustentada pela documentação atual e por mensagens conversacionais sobre comparabilidade, mas sua decomposição completa — requisito por requisito, essencial/acessório, superior/equivalente e escopo agregado — não foi recuperada como texto atribuível ao usuário.

## 2. Inventário das conversas realmente lidas

### 2.1 Tarefa Codex principal

| Título literal | ID | URL pública disponível | O que foi lido |
|---|---|---|---|
| `O agents.md tem instrução sobre comandos?` | `01a085a5-6d4f-71a1-b9a8-4d90ab7453f8` | Não exposta por `list_threads/read_thread` | Todas as páginas de turnos acessíveis, incluindo as mensagens antigas de planejamento do refactor e as mensagens sobre modos de pesquisa. |

Essa tarefa contém o histórico desta linha de trabalho, mas não contém a conversa antiga específica na qual o usuário teria detalhado cada heurística de busca. Ela contém decisões posteriores, já consolidadas, sobre a arquitetura e a separação dos modos.

### 2.2 Conversa compartilhada

| Título literal observado | ID/URL | Disponibilidade | O que foi lido |
|---|---|---|---|
| `Shared chat preview` | `https://chatgpt.com/s/cx_6aa22870ae148191bdf9902225ed66f4` | Acessível como preview compartilhado | Conteúdo visível integral do preview, inclusive mensagens de planejamento, arquitetura, modo de pesquisa e refactor. |

Essa conversa é a fonte mais rica entre as acessíveis, mas seu conteúdo é predominantemente a pesquisa de arquitetura e a preparação do refactor. Ela menciona Pesquisa de Preços, comparabilidade, amostra 5/3, transição entre capacidades e pré-triagem legada; não contém a matriz detalhada de keywords/objetivos procurada neste relatório.

### 2.3 ChatGPT e tarefas menores lidos

| Título literal | ID | URL pública disponível | Resultado da leitura |
|---|---|---|---|
| `Explicar coortes e amostras congeladas` | `6aa22e04-3934-83e9-86b6-445100b07ab3` | Não | Lido; tratou de estado de pesquisa, coortes e amostras, sem recuperar as heurísticas de busca. |
| `Saudação Inicial` | `6aa0ac52-0634-83e9-a0ce-85571745b940` | Não | Lido; sem conteúdo relevante. |
| `Dizer oi` | `6a9f13b9-4344-83e9-9850-7d7667d1054e` | Não | Lido; sem conteúdo relevante. |
| `Implementar Agente OpenRouter` | `6a9da5a8-6ea4-83e9-8842-121fef7b6a32` | Não | Lido; sem conteúdo relevante para as regras de Pesquisa de Preços. |
| `Criar watchdog automático` | `6a9c7713-151c-83e9-bb0a-9f7de1e8a95d` | Não | Lido; tratou de automação do ChatGPT/Codex, sem regras de preços. |
| `Orientação contato ocular` | `6a9c70f6-f0c8-83e9-9fb4-cd48bd85fa16` | Não | Lido; sem conteúdo relevante. |

### 2.4 Tarefas arquivadas lidas

Foi percorrida a página arquivada disponível (`list_archived_threads`, limite 50; `nextCursor: null`). Nenhuma conversa arquivada disponível continha as regras procuradas.

| Título literal | ID | URL pública disponível |
|---|---|---|
| `Wave 2 Railway tests — Luna` | `01a07d1d-b3a6-7e33-a6a3-f6c9d3709a9c` | Não |
| `Mudar pensamento para instantâneo` | `01a07866-bc91-7011-a350-278c6a00101b` | Não |
| `Encontrar produto seguro para limpar` | `01a0788d-a4e2-7ef1-b469-8823412bae7c` | Não |
| `Registrar pausa atual` | `01a0619d-2835-7792-9b32-ba8084bc2f60` | Não |
| `Responder à saudação` | `01a0608b-d1cc-71a2-822b-e5ce30a8b66d` | Não |
| `Iniciar conversa` | `01a06086-5dbe-7b00-9970-10d6afef3cf3` | Não |
| `Acknowledge greeting` | `01a06096-14f9-7e60-a2bd-9bc065a463cd` | Não |

As listas de threads expuseram ainda várias tarefas antigas de Wave 2 e refactor, mas os títulos/resumos não eram evidência suficiente de relevância e não foram tratados como fonte das regras de preço. A leitura detalhada foi feita para as tarefas acima e para a tarefa Codex principal.

## 3. Decisões recuperadas das conversas

### 3.1 Conversa compartilhada: separação de capacidades

As seguintes formulações aparecem no preview compartilhado e são atribuíveis à resposta produzida na conversa após perguntas do usuário:

- Pesquisa de Preços exige `PriceObservation`, avaliação de comparabilidade separada, prioridade para contratações homologadas e quórum 5/3.
- Benchmarking possui modelo próprio, com evidência por dimensão, estados `supported`, `contradicted`, `insufficient` e `not applicable`; não herda o quórum de preços.
- O Procurement compartilhado fornece busca, hidratação, documentos, cache e proveniência, mas não conhece `modo_operacao` nem decide a conclusão da pesquisa.
- Price Research possui observação de preço, comparabilidade, homologado-first, amostra 5/3, estatística e relatório congelado.
- O Workspace é o contêiner durável; o modo é uma capacidade/estado de pesquisa que pode mudar.
- Ao migrar de Benchmarking para Pesquisa de Preços, candidatos, documentos, Referencial, proveniência e fatos extraídos podem ser reutilizados; conclusões de Benchmarking não viram evidência de preço. Price Research cria suas próprias `PriceObservation`s.
- Casos puros — somente Pesquisa de Preços ou somente Benchmarking — continuam válidos.
- A troca de modo, sozinha, não cria nova revisão do Research Referential.
- A pré-triagem LLM/SLM legada, ranking e `evaluate_batch` devem ser removidos; `quick_viability` permanece determinística, consultiva e não terminal.

Essas são decisões de arquitetura e ownership, não a recuperação das palavras exatas usadas pelo usuário nas conversas mais antigas sobre consulta e comparação.

### 3.2 Tarefa principal: memória de pesquisa e decisões não intrusivas

Na tarefa principal, o usuário declarou que:

- a IA deveria gerar conhecimento durante a pesquisa;
- informações e conclusões úteis deveriam ser salvas sem interromper a pesquisa apenas para perguntar;
- perguntas seriam apropriadas quando houvesse dúvida sobre como avançar;
- não havia sido definida uma regra rígida para o momento de pedir confirmação;
- a memória da IA poderia ser texto livre, sem necessidade de JSON estruturado;
- ainda não havia sido decidido como uma informação se tornaria memória reutilizável.

Esse trecho é fonte direta para o princípio de captura silenciosa e promoção/confirmacão posterior, mas não define a política de busca de preços.

### 3.3 “CoT comparando por critérios”

A frase exata não apareceu nas mensagens efetivamente recuperadas. O que foi recuperado é o seguinte conjunto de decisões correlatas:

- a comparabilidade é separada do valor/preço e da decisão de inclusão estatística;
- preço maior ou menor não é dimensão de comparabilidade;
- evidência contrária não pode ser ocultada por causa do objetivo da pesquisa;
- em contratação integrada/agregada, o escopo total ou as frentes devem ser comparados como conjunto;
- em itens independentes, a comparação é item a item.

A decomposição “critério por critério” é uma inferência compatível com esses invariantes e com `comparar_candidato_spec.md`, não uma citação recuperada do usuário. O mesmo vale para a formulação “requisito por requisito”, “essencial versus acessório” e “superior versus equivalente”: elas podem descrever corretamente uma implementação de comparação, mas não foram encontradas como decisão textual atribuível nas conversas acessíveis.

## 4. Regras de busca por objetivo

### 4.1 O que foi realmente recuperado

Não foi recuperada a regra textual detalhada de como construir keywords, sinônimos e consultas para cada objetivo. A conversa principal apenas confirma que o usuário já havia discutido “buscar menos, mais, entre intervalos” e que essa discussão não estava disponível na leitura feita.

O seguinte é sustentado por mensagens conversacionais e pelos documentos atuais, mas deve ser classificado como estado documental atual, não como citação histórica recuperada:

| Objetivo | Regra atual documentada | O que não foi recuperado da conversa |
|---|---|---|
| `neutral` | Pesquisa central/neutra; evidências válidas são preservadas; objetivo pode orientar prioridade, metodologia e estatística enfatizada, sem alterar validade. | Critérios concretos para formular a consulta neutra. |
| `upper` / maior | Orientação para investigar o lado superior e enfatizar evidência/estimativa adequada, sem ocultar preços inferiores válidos. | Como escolher termos, limites e consultas para buscar o maior preço. |
| `lower` / menor | Orientação para investigar o lado inferior e enfatizar evidência/estimativa adequada, sem ocultar preços superiores válidos. | Como escolher termos, limites e consultas para buscar o menor preço. |
| `bounded` / faixa/intervalo | Limite/faixa orienta busca e apresentação, mas a estimativa continua grounded e a sensibilidade deve ser exposta. | Se o usuário havia definido limites inclusivos/exclusivos, sequência de consultas ou regra de parada específica. |
| `exploratory` | Ampliar descoberta para entender dispersão, disponibilidade, alternativas e estruturas de preço. | Como a expansão era operacionalmente graduada e quais sinais encerravam a exploração. |

O quórum atual também é documental: alvo de cinco observações diretamente comparáveis, mínimo operacional de três, expansão limitada quando abaixo de três e pergunta bloqueadora quando rotas razoáveis forem esgotadas. Não foi recuperada uma mensagem antiga que defina esse quórum com a mesma redação.

### 4.2 Keywords, sinônimos e parada

Nas conversas lidas não foram encontradas listas ou regras detalhadas de sinônimos, expansão ou quantidade variável de candidatos. O que está confirmado atualmente por documentação é:

- o termo principal e os sinônimos técnicos entram na descoberta em ordem, com deduplicação;
- CATMAT/CATSER é sinal positivo e lente reversível, não filtro negativo;
- códigos ausentes, genéricos, conflitantes ou diferentes não excluem candidatos;
- a pesquisa pode ampliar consultas de modo limitado quando a amostra ainda não alcançou o mínimo;
- a decisão de ampliar candidatos, tentar outros keywords, aceitar limitação ou desistir é dependente do estado e deve ser HITL bloqueante;
- a IA não deve interromper o usuário apenas para confirmar um aprendizado não bloqueador.

A distinção entre “proposta de aprendizado” e “decisão de pesquisa” foi decidida recentemente na tarefa principal: propostas podem aguardar em uma projeção não bloqueante; decisões que mudam o próximo passo da pesquisa precisam bloquear e pedir resposta.

## 5. Regras por tipo de contratação

A matriz abaixo combina o que foi recuperado em conversas com o que está registrado no repositório. A coluna de fonte deixa claro quando a linha não foi recuperada diretamente da conversa.

| Tipo | Regra de comparação sustentada | Aplicação dos objetivos | Fonte/limitação |
|---|---|---|---|
| Bem/Compra simples | Comparar item a item; CATMAT pode ser sinal forte quando o catálogo é confiável; preservar unidade, especificação e estrutura de preço. | `neutral`, `upper`, `lower`, `bounded` e `exploratory` orientam prioridade/metodologia, nunca validade nem supressão de evidência. | Conversa compartilhada + ADR-012/013; keywords exatos não recuperados. |
| Serviço | Comparar itens independentes item a item; diária, mensalidade, mobilização e outras estruturas não são automaticamente equivalentes. | A direção atua sobre comparáveis válidos e não autoriza misturar estruturas comerciais. | Conversa/documentos atuais; decomposição CoT não recuperada. |
| Serviço DEMO | Tratar itens independentes item a item, mesmo quando uma contratação agrupa vários serviços. | Objetivo deve ser aplicado na base item/lote apropriada, não cegamente ao total da contratação. | Repositório/CONTEXT e relatório anterior; não encontrado em conversa acessível. |
| Obra/Engenharia simples padronizada | SINAPI/EMOP e obras comuns padronizadas ficam fora do fluxo especializado atual. | Não há regra de busca específica recuperada para esse caso. | Repositório/CONTEXT e issue; não recuperado em conversa. |
| Engenharia/obra complexa | Quando mistura serviços, software, materiais ou frentes, não deve ser tratada como obra simples padronizada; comparar escopo composto. | `upper/lower/bounded` não tornam escopos diferentes comparáveis; `exploratory` pode investigar composições e alternativas. | Repositório/issue; conversa acessível apenas sustenta que Benchmarking e Price Research têm semânticas separadas. |
| Contratação integrada/agregada | Comparar o conjunto ou as frentes; item isolado só é reutilizável se não tiver sido fundido ou ampliado materialmente. | Objetivo orienta quais conjuntos/rotas explorar, mas não autoriza decomposição silenciosa de um escopo agregado. | Conversa compartilhada + documentos; matriz histórica exata não recuperada. |

Não foi possível sustentar, a partir das conversas acessíveis, uma matriz completa “objetivo × tipo” com consultas concretas, número de buscas, quantidade de candidatos ou gatilhos de parada. Qualquer matriz mais detalhada seria reconstrução especulativa.

## 6. Estrutura de conhecimento procedural e prompts

### Evidência recuperada

O usuário declarou que imaginava uma memória da IA como texto livre e que sabia que deveria existir conhecimento salvo da IA e conhecimento construído durante a pesquisa, mas não havia decidido como um tipo se tornaria o outro.

Na conversa acessível não foi encontrado o desenho completo de uma tabela, arquivo ou objeto por tipo de contratação. Também não foi encontrada uma especificação conversacional completa de prompts para Bem/Compra, Serviço, DEMO, integrada/agregada e obras.

### Comparação com o estado documental atual

O repositório preserva ou propõe:

- `PriceObservation` para fatos de preço e fonte;
- avaliações de comparabilidade e decisões de inclusão separadas;
- `Research Findings` no ledger da capacidade ativa;
- `Learning Proposal` como estágio não bloqueador ainda pendente de implementação completa;
- `Experiential Memory` como texto reutilizável do Workspace;
- escopo de memória compartilhado, de Pesquisa de Preços ou de Benchmarking;
- prompts de Pesquisa de Preços contendo homologado-first, objetivo 5/mínimo 3, expansão limitada e pergunta bloqueadora;
- documentação histórica de prompts e pré-triagem que não deve ser tratada como autoridade atual.

Isso é uma evolução posterior da ideia conversacional, não uma transcrição encontrada da estrutura originalmente imaginada.

## 7. Quatro prompts legados e prompts posteriores

Nas conversas acessíveis, a relação completa entre os quatro prompts antigos de pré-triagem e os prompts posteriores não foi recuperada como discussão detalhada. O que foi confirmado na conversa compartilhada é:

- existia uma fase legada de pré-triagem com LLM/SLM;
- ela usava avaliação, ranking e contratos como `triagem_resultado`, `semantic_similarity` e `blended_rank`;
- o roadmap e a decisão arquitetural posterior abandonaram essa pré-triagem automática;
- `quick_viability` determinística e consultiva permaneceu;
- Pesquisa de Preços ganhou regras próprias de observação, comparabilidade, homologado-first, quórum e relatório;
- não se deve transportar automaticamente prompts ou resultados da pré-triagem para Benchmarking ou para a nova Pesquisa de Preços.

A conclusão segura é que os prompts posteriores substituem o papel de decisão/ranking da pré-triagem, mas reutilizam conhecimento de domínio apenas quando ele foi reespecificado explicitamente. Não foi recuperado o mapeamento prompt-antigo → prompt-atual, nem se pode afirmar que cada uma das quatro categorias antigas tenha sido transferida integralmente.

## 8. O que foi transferido para ADR, prompt e código

### Transferido e verificável no repositório

- ADR-012: `PriceObservation`, comparabilidade separada, alvo 5/mínimo 3, objetivos direcionais sem supressão de evidência.
- ADR-013: CATMAT/CATSER como descoberta positiva, item a item, sem filtro negativo.
- ADR-014: monólito modular por capacidades, separação de Procurement, Workspace, Price Research e Benchmarking futuro.
- ADR-015: captura silenciosa, proposta não bloqueadora, promoção para Memória Experiencial e separação por escopo.
- Prompt atual de Pesquisa de Preços: homologado-first, expansão limitada, 5/3 e HITL bloqueante quando não há rota razoável.
- Código de `PriceObservation`, comparabilidade e estado de pesquisa; código de memória experiencial ainda é uma forma transitória, sem o lifecycle completo de Learning Proposal.
- Remoção dos consumidores de pré-triagem automática durante o refactor modular.

### Perdido ou não localizado na arqueologia

- fórmula operacional de montar a busca para cada objetivo;
- lista histórica de sinônimos e ordem de expansão;
- regra detalhada para buscar menos/mais/intervalo;
- definição exata do número de candidatos por objetivo e por tipo;
- texto original do método “CoT comparando por critérios”;
- decomposição completa de critérios essenciais/acessórios e superior/equivalente;
- estrutura original de prompts por tipo de contratação;
- mapeamento dos quatro prompts legados para os prompts posteriores.

## 9. Contradições e evolução

1. **Pré-triagem LLM:** documentação histórica e código antigo a tratavam como parte do fluxo; decisão posterior a aposentou. A decisão recente é a autoridade operacional.
2. **`maestro_instructions` versus memória experiencial:** referências antigas misturavam instruções e memória; a arquitetura recente separa instruções procedurais de Memória Experiencial.
3. **Quórum rígido versus política adaptativa:** materiais antigos falavam em regras fixas e, em alguns contextos, quinze avaliações; a formulação recente mantém 5/3 para Price Research, mas torna a pergunta ao usuário dependente do estado e não de um número universal de avaliações.
4. **Modo permanente versus capacidade mutável:** formulações anteriores tratavam o Workspace como pertencente a um modo; a decisão posterior faz `modo_operacao` mudar sem converter nem apagar resultados.
5. **CATMAT/CATSER:** propostas históricas de filtro/triagem são superadas pela decisão recente de usar catálogo apenas como sinal positivo e lente reversível.
6. **Memória versus PriceObservation:** a decisão mais recente distingue fato/preço reconstruível de aprendizado reutilizável; a redundância não é resolvida transformando observações em memória, mas evitando propostas para fatos já estruturados.

## 10. Lacunas restantes

Sem inventar regras ausentes, permanecem estas lacunas:

- localizar a conversa original com as heurísticas concretas de consulta;
- decidir a representação persistente de achados transversais ainda não promovidos;
- implementar o estado persistente de Learning Proposal e sua projeção de curadoria;
- definir, futuramente, uma política de curadoria específica para Price Research e outra para Benchmarking;
- recuperar ou reespecificar os prompts por tipo de contratação;
- definir a decomposição criterial auditável do comparador, mantendo-a separada de raciocínio interno não exposto;
- definir os limites operacionais de expansão e parada sem transformar heurísticas em regras silenciosas que bloqueiem ou suprimam evidência.

## 11. Fontes documentais consultadas apenas para comparação

Estas fontes não substituem as conversas e foram usadas somente para identificar o que foi preservado, perdido ou divergente:

- `docs/adr/ADR-012-auditable-price-evidence-and-directional-objectives.md`
- `docs/adr/ADR-013-catalog-assisted-discovery-is-positive-only.md`
- `docs/adr/ADR-014-modular-backend-and-incremental-extraction.md`
- `docs/adr/ADR-015-workspace-knowledge-capture-and-memory-promotion.md`
- `docs/architecture/maestro_workspace_intelligence.md`
- `docs/architecture/comparar_candidato_spec.md`
- `docs/architecture/domain_and_hitl_protocol.md`
- `backend/app/skills/pesquisa_precos_skill.md`
- `CONTEXT.md`
- `docs/research/2026-09-10-price-research-knowledge-decisions.md`
- issues #64, #66, #71, #98 e #99, consultadas apenas como contraste do material transcrito no repositório.

## 12. Limitações da fonte

`list_threads` não oferece busca textual nem paginação histórica equivalente à busca global; `read_thread` só alcança threads que continuam expostas ao app. `list_archived_threads` retornou uma única página com sete tarefas. A URL compartilhada pôde ser aberta como preview, mas não revelou uma conversa diferente da já descrita. Portanto, ausência de uma regra neste relatório significa “não encontrada nas fontes acessíveis nesta execução”, não prova de que ela jamais tenha sido discutida.
