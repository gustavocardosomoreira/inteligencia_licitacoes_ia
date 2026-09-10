# Caderno de produto e prática de licitações

`tipo`: memória de trabalho durável / second brain do projeto

`atualizado_em`: `2026-09-10`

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

### Research Referential, Dossier e conhecimento

- **DECIDIDO** — o Research Referential representa o entendimento confirmado da necessidade: objeto, requisitos, objetivo, preocupações, hipóteses e perguntas abertas. Uma mudança material confirmada cria uma revisão sucessora imutável.
- **DECIDIDO** — o Candidate Dossier é a projeção focalizada de um candidato por uso. Ele combina fatos PNCP, itens, arquivos, evidências, decisões, estado de pesquisa e conhecimento confirmado, mas não possui banco próprio. Referência: #127 e `candidate_dossier_spec.md`.
- **DECIDIDO** — Research Findings permanecem no Research Ledger da capacidade. Learning Proposals são sugestões não bloqueadoras. Apenas aceitação explícita promove uma proposta para Experiential Memory. Research Decision Requests são HITL bloqueador ligado ao estado da pesquisa. Referência: ADR-015 e #126.
- **PRÁTICA** — dúvidas relevantes surgem durante a análise de um processo e não podem ser todas previstas no Research Referential inicial. Exemplos concretos: verificar, naquele momento, se a exigência de garantia contratual é adequada ao risco de uma gestão integrada de aterro sanitário desativado; localizar fonte pública para o preço de um item específico, como tratamento de chorume.
- **HIPÓTESE** — o Maestro precisa aceitar uma investigação ad hoc a qualquer momento do Workspace, preservar o contexto do processo e encaminhar a pergunta para a capacidade/fonte adequada sem exigir planejamento prévio.
- **HIPÓTESE** — a investigação ad hoc pode produzir tipos diferentes de estado: resposta conversacional transitória; Research Finding com fonte quando a conclusão for útil ao caso; PriceObservation quando surgir evidência de preço; Learning Proposal quando houver uma lição reutilizável; proposta de nova revisão do Research Referential somente quando a descoberta mudar materialmente o entendimento confirmado da necessidade.
- **IDEIA** — registrar cada investigação ad hoc com pergunta, contexto que a originou, fontes consultadas, resposta/conclusão, confiança, vínculo com candidato/item/documento e eventual efeito sobre o estado da pesquisa. Isso cria rastreabilidade sem transformar toda dúvida em uma revisão do referencial.

## 2. Pesquisa de Preços — conhecimento do domínio

### Evidência e amostra

- **DECIDIDO** — um `PriceObservation` é um preço factual por item ou lote, com fonte, unidade, quantidade, base de preço, citação e verificação. Comparabilidade é uma avaliação separada e vinculada à revisão do Research Referential. Referência: ADR-012.
- **DECIDIDO** — alvo operacional de cinco observações diretamente comparáveis de fontes distintas; mínimo de três, com limitação explícita quando houver apenas três ou quatro.
- **DECIDIDO** — observações parciais permanecem visíveis, mas não entram automaticamente na estatística primária.
- **PRÁTICA** — preferir preços homologados. Preços estimados oficialmente publicados podem suplementar a pesquisa somente depois de busca adicional por homologados e devem permanecer identificados em distribuição separada.
- **IDEIA** — uma pesquisa futura restrita a atas de registro de preços pode ser útil, mas deverá ser política explícita de seleção de fonte; não pode alterar silenciosamente a validade de evidências existentes.

### Como comparar

- **PRÁTICA** — a comparação deve percorrer critérios de forma estruturada e explicável, confrontando descrição, especificação, unidade, quantidade, escopo, condições e diferenças materiais; não basta similaridade textual ou código de catálogo.
- **DECIDIDO** — o produto registra justificativa estruturada e evidência, não Chain-of-Thought privado do modelo.
- **PRÁTICA** — um mesmo candidato pode fornecer zero, uma ou várias observações úteis; o total global da contratação não representa automaticamente um preço comparável.
- **PRÁTICA** — valor unitário e valor global respondem perguntas diferentes. Só podem compartilhar uma visualização quando a base, unidade, quantidade e composição estão explicitamente reconciliadas.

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
- **IDEIA** — permitir alternância entre valor unitário e valor global, sem misturar populações incompatíveis.
- **PRÁTICA** — o Manual de Orientação de Pesquisa de Preços do STJ (4ª edição) exemplifica o saneamento comparando cada preço com a média dos demais: excessivamente elevado quando supera 125% dessa média e, após retirar os elevados, inexequível quando fica abaixo de 75% da média dos demais. O manual declara o método exemplificativo e admite outros critérios fundamentados. Fonte: `docs/research/2026-09-10-price-statistics-catmat-catser-primary-sources.md`.
- **PRÁTICA** — o STJ usa o coeficiente de variação como exemplo para escolher estimador: CV <= 25% indica média; CV > 25% indica mediana. Isso é diferente da regra de saneamento acima.
- **IDEIA** — comparar visualmente média, mediana, quartis, CV e métodos saneados versionados. `Média ± 1 desvio-padrão` pode existir como overlay descritivo de dispersão, sem ser chamado de método do STJ nem de faixa automática de aceitabilidade.
- **IDEIA** — atualizar o mapa à medida que páginas PNCP, itens, preços, evidências e avaliações chegam. Um ponto pode evoluir de “descoberto” para “fundamentado” e “comparável”, preservando identidade e histórico visual.
- **DECIDIDO** — o mapa deve separar claramente preço bruto/exploratório de `PriceObservation` auditável e de observação elegível para a estatística primária.
- **DECIDIDO** — outlier estatístico é alerta para investigação; não é exclusão, não decide comparabilidade e não apaga o ponto.
- **DECIDIDO** — o mapa é uma projeção reconstruível sobre Procurement e Price Research, não um segundo ledger de preços nem o relatório final congelado.
- **PENDENTE** — decidir a população inicial, métodos oficiais, regras de unidade/normalização, overlays permitidos e semântica das animações. Tracker: #128.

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

- **DECIDIDO** — 200 é o orçamento operacional inicial do app, não o tamanho da amostra auditável e não deve ser apresentado como mercado completo.
- **DECIDIDO** — o default permanece 200 por enquanto.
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

## 7. Trackers ativos relacionados

- [#99](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/99) — evidência auditável de Pesquisa de Preços;
- [#126](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/126) — Learning Proposals e promoção de memória;
- [#127](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/127) — Candidate Dossier;
- [#128](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/128) — mapa estatístico vivo;
- [#129](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/129) — CATMAT/CATSER e interação com Maestro;
- [#130](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/130) — descoberta progressiva além de 200.
- [#132](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/132) — investigação ad hoc durante a análise do Workspace.
- [#133](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/133) — edição auditável de mensagens anteriores;
- [#134](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/134) — busca instantânea em metadados enriquecidos;
- [#135](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/135) — lixeira de Workspaces com retenção;
- [#136](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/136) — observabilidade PNCP.

## 8. Registro de evolução

- **2026-09-10** — criado o caderno; consolidados Pesquisa de Preços, mapa estatístico, CATMAT/CATSER, escala PNCP, memória e oportunidades levantadas na conversa atual e em ADRs/notas recentes.
- **2026-09-10** — adicionada a necessidade de investigações ad hoc surgidas durante a análise, incluindo dúvidas normativas e busca pontual de fontes de preço; registrado que nem toda nova pergunta exige revisão do Research Referential.
- **2026-09-10** — auditado o backlog histórico `planned_features.md`; itens atuais foram ligados a trackers, quatro lacunas receberam #133–#136 e a migração RouterLLM → LiteLLM Proxy foi classificada como superada pela ADR-009.
