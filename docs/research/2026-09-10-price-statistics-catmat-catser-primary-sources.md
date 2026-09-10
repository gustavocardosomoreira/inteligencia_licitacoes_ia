# Fontes primárias — estatística de preços e CATMAT/CATSER

`data`: `2026-09-10`

`status`: pesquisa factual; implicações de produto ainda dependem de decisão

## 1. Manual do STJ: saneamento e escolha entre média/mediana

Fonte primária: Superior Tribunal de Justiça, **Manual de Orientação: Pesquisa de Preços — 4ª edição (Lei 14.133/2021)**.

URL oficial: https://bdjur.stj.jus.br/bitstreams/578cde79-9bfc-441e-af88-4279e7ef078f/download

O manual apresenta como método **meramente exemplificativo** uma análise em que cada preço é comparado à média dos demais valores da amostra:

- um preço pode ser considerado excessivamente elevado quando supera em 25% a média dos demais, isto é, quando é superior a 125% dessa média;
- os preços excessivamente elevados são retirados individualmente antes da análise dos inexequíveis;
- depois dessa retirada, o exemplo considera inexequível o preço que representa menos de 75% da média dos demais;
- o manual ressalva que a Administração pode empregar outros métodos, desde que os critérios e parâmetros estejam definidos e fundamentados no processo.

O mesmo manual trata **separadamente** da escolha entre média e mediana. Como parâmetro exemplificativo, usa o coeficiente de variação (CV):

- CV `<= 25%`: dados considerados mais homogêneos; média aritmética indicada;
- CV `> 25%`: maior influência de extremos; mediana indicada.

O manual cita média, desvio-padrão e coeficiente de variação para medir dispersão, mas **não define `média ± 1 desvio-padrão` como o seu método de saneamento**.

### Implicação para o produto

O mapa estatístico pode oferecer `média ± 1 DP` como lente descritiva de dispersão, mas deve nomeá-la como tal. O método exemplificado pelo STJ deve ser uma política própria, versionada e explicável, mostrando para cada observação a média dos demais usada na comparação, o percentual encontrado, a ordem de saneamento e quais valores seriam retirados. Nenhuma dessas marcações deve apagar a observação original nem decidir comparabilidade semântica.

## 2. CATMAT/CATSER: catálogo oficial consultável por API

Fonte primária: Ministério da Gestão e da Inovação em Serviços Públicos, **Manual do Usuário — API do Compras.gov.br**.

URL oficial: https://www.gov.br/compras/pt-br/acesso-a-informacao/manuais/manual-dados-abertos/manual-api-compras.pdf

O módulo de catálogo de materiais permite consultar itens CATMAT por código e também por `descricaoItem`. O retorno documentado inclui, entre outros, grupo, classe, PDM, `codigoItem`, `descricaoItem`, status e atributos relacionados. A consulta é paginada e documenta `tamanhoPagina` com limite máximo de 500 registros.

O módulo de catálogo de serviços permite consultar a estrutura CATSER e os itens de serviço por códigos de seção, divisão, grupo, classe, subclasse, CPC e serviço. O retorno inclui `codigoServico` e `nomeServico`. A documentação também prevê paginação com até 500 registros por página. A interface web oficial do Catálogo pode complementar a descoberta textual quando a API exigir código/hierarquia.

### Implicação para o produto

O Maestro pode resolver um item do Research Referential para um ou mais códigos plausíveis usando fonte oficial e registrar a associação como proposta/proveniência, sem tratar o código como prova de comparabilidade.

## 3. Compras.gov: preços praticados por código CATMAT/CATSER

A mesma API oficial possui um **Módulo Pesquisa de Preço**. Para materiais, a consulta recebe `codigoItemCatalogo` e devolve compras/preços praticados. O manual documenta rotas equivalentes para serviços e rotas de detalhe. Essa base é do ecossistema Compras.gov/SIASG e, portanto, seu escopo não deve ser apresentado como todo o universo PNCP.

### Implicação para o produto

Além da descoberta PNCP por texto e da futura indexação de códigos encontrados em itens PNCP, existe uma segunda via oficial útil:

`Research Referential -> código CATMAT/CATSER plausível -> API de Pesquisa de Preço do Compras.gov -> preços praticados -> investigação/PriceObservation quando a evidência e a comparabilidade forem suficientes`

Essa via é especialmente útil para uma dúvida pontual surgida durante o trabalho, como localizar rapidamente referências públicas para um serviço específico. Ela deve entrar como **sinal/expansão positiva** e preservar a descoberta sem código ou por texto.

## 4. PNCP: código e catálogo presentes no item da contratação

Fonte primária: Portal Nacional de Contratações Públicas, **Manual de Integração do PNCP — Consultar Itens de uma Contratação**.

URL oficial: https://pncp.gov.br/manual/pt-br/latest/contratacao/consultar_itens_de_uma_contratacao.html

O payload documentado do item contém `catalogoCodigoItem`, o objeto `catalogo` (incluindo nome, descrição e URL do catálogo) e `categoriaItemCatalogo`, além da descrição do item e demais dados. Isso permite preservar separadamente o código publicado, o catálogo de referência e a descrição livre efetivamente usada na contratação.

### Implicação para o produto

O `CatalogSignal` deve comparar sinais separados: código publicado, metadados do catálogo, descrição livre do item e Research Referential. Conflito entre esses sinais é dado investigativo; ausência de código não deve produzir penalidade.

## 5. Oportunidades confirmadas por essas fontes

- **Consulta pontual de preço por catálogo:** responder rapidamente a dúvidas surgidas durante a análise usando código CATMAT/CATSER e a API de preços praticados do Compras.gov.
- **Reconciliação código × texto:** alertar quando a descrição livre do PNCP parece incompatível com o código/descrição de catálogo, sem excluir o candidato.
- **Expansão de busca por catálogo:** usar códigos plausíveis para acrescentar novas fontes ao universo de pesquisa, mantendo provenance da via que encontrou cada observação.
- **Estatística reproduzível:** implementar o método exemplificado pelo STJ como política versionada e separada de overlays descritivos como desvio-padrão/IQR.
- **Explicação de saneamento:** clicar em um ponto marcado como extremo e mostrar exatamente o cálculo que o classificou, preservando o preço bruto e a decisão humana/metodológica posterior.
