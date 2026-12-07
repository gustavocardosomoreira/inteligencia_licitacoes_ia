# Contratos das ferramentas do Maestro

Estado em 2026-12-07. Especificação resultante do alinhamento com o usuário.
Catálogo de 16 ferramentas. A implementação e a ativação serão executadas pelos
tickets próprios. Prompts e composição do contexto permanecem na #192.

## Problem Statement

O usuário precisa conversar naturalmente com o Maestro sobre contratações,
documentos, Benchmarking e Pesquisa de Preços, com acesso aos dados disponíveis
e registro durável do trabalho útil. O catálogo atual mistura consultas com
abertura de investigação, repete caminhos de aquisição e permite registros
genéricos que competem com preços e avaliações. Parte do trabalho pode acabar
persistida no lugar errado ou ser exigida para encerrar uma consulta simples.

O desenho deve reduzir escolhas ambíguas, conservar as capacidades úteis e
deixar o Maestro responsável pela interpretação e estratégia. As ferramentas
executam consultas, cálculos, validação estrutural e persistência explícita.

## Solution

Adotar 16 operações com nomes ligados ao trabalho de pesquisa em licitações.
Consultas recuperam registros existentes. A expansão PNCP recupera e normalmente
incorpora contratações, devolvendo referências para o exame posterior de itens e
documentos. Preços são registrados após interpretação documental e avaliados
separadamente para cada alvo. Anotações, pendências, cobertura e achados usam o
par de progresso, disponível aos dois modos conforme o suporte implementado.

Maestro registra comparabilidade qualitativa e, separadamente, o uso principal,
complementar ou fora da amostra. O aplicativo calcula sobre a seleção registrada
e informa impedimentos objetivos para correção. A escala percentual permanece
como alternativa histórica. Trabalho de uma conversa pode avançar várias perguntas.

## User Stories

1. Como usuário, quero perguntar quantas contratações estão incorporadas para compreender o acervo disponível.
2. Como usuário, quero localizar contratações por texto e filtros para investigar o subconjunto pertinente.
3. Como usuário, quero consultar atas como atas e identificar sua contratação-pai para manter a distinção administrativa.
4. Como usuário, quero obter detalhes de uma contratação reconhecível para verificar dados, itens e documentos.
5. Como usuário, quero consultar análises históricas para aproveitar o trabalho anterior.
6. Como usuário, quero consultar os itens confirmados da minha necessidade em ambos os modos para orientar a pesquisa.
7. Como usuário, quero preservar itens duplicados na descrição e fora da pesquisa para manter a fidelidade da base confirmada.
8. Como usuário, quero localizar documentos que forneci na Início para que Maestro confronte a necessidade original.
9. Como usuário, quero localizar anexos de contratações, atas e contratos para consultar suas fontes reais.
10. Como usuário, quero percorrer coleções documentais grandes para alcançar arquivos omitidos do índice compacto.
11. Como usuário, quero que um documento identificado possa ser lido diretamente para evitar chamadas redundantes.
12. Como usuário, quero leituras por páginas, busca literal e continuação para trabalhar com documentos extensos.
13. Como usuário, quero distinguir leitura parcial e ausência de informação para avaliar a conclusão.
14. Como usuário, quero referências verificáveis de documentos e trechos para auditar os resultados.
15. Como usuário, quero ampliar o acervo pelo PNCP e incorporar resultados deduplicados para pesquisar novas referências.
16. Como usuário, quero que o recibo da expansão mostre sucessos, duplicados e falhas para compreender o resultado real.
17. Como usuário, quero explorar resultados sem incorporar quando solicitar esse comportamento.
18. Como usuário, quero que consultar dados não abra uma investigação para manter perguntas simples naturais.
19. Como usuário, quero abrir explicitamente uma pergunta durável quando o trabalho justificar acompanhamento.
20. Como usuário, quero retomar a mesma pergunta em outra conversa para conservar seu andamento.
21. Como usuário, quero tratar mais de uma pergunta ou contratação no pedido para aproveitar leituras relacionadas.
22. Como usuário, quero anotação livre e revisável para conservar interpretações provisórias, dúvidas e decisões.
23. Como usuário, quero cobertura vinculada à população realmente examinada para compreender a abrangência da resposta.
24. Como usuário, quero registrar contradições e pendências para continuar o trabalho sem apagar resultados anteriores.
25. Como usuário, quero publicar resultados parciais enquanto a pergunta continua aberta.
26. Como usuário, quero encerrar ou cancelar uma pergunta explicitamente para distinguir seu ciclo de vida de uma resposta.
27. Como usuário, quero preços sustentados pelos documentos e campos desconhecidos preservados como desconhecidos.
28. Como usuário, quero avaliar uma mesma observação para alvos diferentes para aproveitar fatos sem misturar amostras.
29. Como usuário, quero a escala qualitativa ativa e justificativas relevantes ao objeto para entender a comparabilidade.
30. Como usuário, quero controlar o uso principal, complementar ou fora da amostra por decisão justificada do Maestro.
31. Como usuário, quero que impedimentos de cálculo sejam explicados para corrigir a seleção sem mudanças silenciosas.
32. Como usuário, quero transformações com operandos documentados para conferir os valores comparáveis.
33. Como usuário, quero preservar meu aceite de conversão de base comercial para controlar sua admissão estatística.
34. Como usuário, quero relatório e contagens baseados nos registros canônicos para evitar cálculos divergentes.
35. Como usuário, quero propostas de aprendizado sujeitas à minha curadoria para manter orientações confiáveis.
36. Como usuário, quero o Maestro abrindo e destacando dados na interface para acompanhar a explicação.
37. Como usuário, quero que retentativas e desconexões preservem registros únicos e resultados verificáveis.
38. Como usuário, quero isolamento entre espaços de trabalho e conversas para impedir referências trocadas.
39. Como usuário, quero conservar dados legados e a metodologia percentual histórica durante a migração.
40. Como usuário, quero que funcionalidades futuras permaneçam documentadas e sejam ativadas quando seu backend existir.

## Implementation Decisions

### Contrato comum

O backend vincula usuário, permissões, espaço de trabalho, conversa, revisão
confirmada e origem da execução. O modelo recebe referências utilizáveis aos
recursos e não informa esses campos de autoridade. Todo acesso valida associação
do recurso antes de leitura, aquisição ou escrita.

Os schemas usam objetos fechados, tipos explícitos e valores nulos para campos
desconhecidos. Os contratos documentais de entrada e saída acompanham esta spec.
O adapter traduz o dialeto ao SDK/provedor efetivamente usado. Não há dependência
de uma API OpenAI específica nem promessa de suporte irrestrito a JSON Schema.

Coleções devolvem total conhecido ou nulo, quantidade retornada, cobertura e
continuação. Usar ordenação estável. Totais referem-se à mesma população filtrada
das linhas. Uma continuação documental fixa a versão lida. Uma continuação
expirada ou incompatível pede nova consulta e preserva o resultado anterior.

Estados distinguem sucesso, vazio, parcial, rejeição, conflito, resultado
desconhecido e erro. Respostas explicam campos inválidos e recuperação possível.
Escritas devolvem recibo com recursos criados, atualizados, já existentes e falhas.
IDs de transporte, credenciais, caminhos de disco e payloads internos ficam fora
da resposta ao modelo. Citações usam as referências necessárias à chamada seguinte.

O runtime correlaciona uma operação com a chamada real e recupera seu recibo ao
repetir transporte. O domínio conserva identidades semânticas para observações,
avaliações e achados. Timeout com efeito desconhecido exige reconciliação antes
de uma nova tentativa. Chamadas deliberadas distintas permanecem observáveis.

### Catálogo e efeitos

| Ferramenta | Entradas principais | Resultado e efeito |
| --- | --- | --- |
| `contratacoes_listar` | visão contratações/atas, busca, filtros suportados, paginação | Linhas, total, cobertura e continuação do acervo incorporado. Leitura. |
| `contratacao_detalhes` | contratação | Dados úteis, itens, documentos, análises históricas, avisos e cobertura das seções. Reutiliza o Dossier e a aquisição existentes quando necessários. |
| `itens_referencia_listar` | busca, referências opcionais, paginação | Itens confirmados com descrição, unidade, quantidade, identidade e participação. Leitura compartilhada. |
| `documentos_listar` | origem referência/contratação, busca, arquivo-pai opcional, paginação | Índice documental e continuação, incluindo anexos e membros disponíveis. Inspeção de manifesto pode materializar cache técnico conforme contrato existente. |
| `documento_ler` | documento e uma seleção tipada de início/páginas/busca literal/continuação | Trechos identificados, origem, cobertura e continuação. Pode baixar, extrair e guardar a versão documental. |
| `pncp_expandir` | consulta, origem contratações/atas/ambas, base de valor, página, tamanho, incorporar, alvo opcional | Resultados recuperados, referências e recibo da consulta, deduplicação e incorporação. Acesso externo e escrita quando incorporar. |
| `aprendizado_propor` | proposta, justificativa, achados | Proposta pendente de curadoria. Escrita dependente do ciclo de aprendizado implementado. |
| `pergunta_iniciar` | pergunta principal, finalidade, contratações e alvos pertinentes | Pergunta aberta, referência e base de progresso. Escrita explícita. |
| `progresso_consultar` | escopo da pesquisa de preços ou pergunta, paginação | Anotação, pendências, cobertura, achados e referência da base para atualização. Leitura. |
| `progresso_registrar` | escopo, base retornada pela consulta, partes explicitamente atualizadas | Progresso atualizado e recibo. Escrita validada e versionada. |
| `pergunta_concluir` | pergunta, resultado concluída/com limitações/cancelada, justificativa, achados existentes | Encerramento explícito com referências aos resultados. Escrita. |
| `interface_navegar` | ação tipada de abrir/destacar/filtrar/restaurar e seus argumentos | Estado aplicada/emitida/indisponível. Efeito reversível de apresentação. |
| `precos_consultar` | visão resumo/observações/amostra/relatório, alvos, filtros, paginação | Registros, estados por alvo e cálculo sobre a população canônica. Consulta. |
| `precos_observacao_registrar` | documento, trechos e fato de preço tipado | Observação admitida ou pendente e campos a esclarecer. Escrita de fato de fonte. |
| `precos_comparabilidade_registrar` | observação, alvo, grau na escala ativa, justificativa, uso e relação de base | Avaliação revisionada e impedimentos objetivos de cálculo. Escrita semântica produzida pelo Maestro. |
| `precos_base_transformar` | observação, avaliação, bases, valor observado, divisores comprovados, justificativa | Original, fórmula, resultado e estado de aceite. Escrita aritmética auditável. |

A listagem de contratações e a navegação compartilham a semântica dos Browser Cases.
A visão de atas retorna atas e contratação-pai. A consulta identifica a população
filtrada de forma estável para cobertura posterior. Detalhes aceitam a continuação
dos itens devolvida pela própria operação. O Dossier continua fonte comum
dos detalhes e do contexto de foco. Filtros anunciados devem ser suportados pelo
backend real. Filtro não suportado gera erro explícito.

### Expansão e consulta documental

`pncp_expandir` unifica a aquisição geral e as rotas especializadas de preços.
Incorporação é o padrão operacional. A definição publicada informa esse efeito.
Consulta sem incorporação retorna dados e recibo da busca, com referências de
contratação somente quando existirem no acervo. Incorporação, identificação e
recibo da operação precisam permitir reconciliação após interrupção.

Filtros de valores descrevem os campos informados pelo PNCP. Eles não estabelecem
preço unitário auditável nem comparabilidade. A ferramenta não promete descoberta
semântica de semelhantes. Maestro formula consultas possíveis e examina resultados.
Cada fonte retorna cobertura, paginação e falhas próprias. Uma página curta não
prova mercado esgotado. Preservar política vigente de aquisição homologada/estimada.

Os resultados distinguem contratações e atas, com recibo e falhas por origem.
Os filtros estruturados descrevem situação de contratação e vigência de ata quando
suportadas. Datas e demais filtros externos só podem ser anunciados após suporte
real e validação correspondente.

Um pedido explícito de expansão já autoriza a ação correspondente. A expansão
material proposta autonomamente respeita a decisão prévia definida no produto.
A ferramenta não pede uma segunda confirmação depois da incorporação.

Metas de quantidade explicitamente pedidas pelo usuário acompanham o contexto
confiável do turno e são refletidas nas consultas. A consulta não altera metas.

Documentos fornecidos na Início e documentos PNCP usam a mesma família de acesso.
O resultado de leitura inclui `documento_lido`, referência opaca à versão realmente
examinada. Esse identificador e seus trechos são usados nos registros de evidência.
Texto original é identificado como texto fornecido. Documentos listados permanecem
distintos de documentos lidos. Leituras limitadas preservam lacunas, fonte e versão.

### Progresso, resultados e ciclo de vida

O progresso pode pertencer à pesquisa de preços vigente ou a uma pergunta
identificada. Isso permite conservar anotações durante pesquisa de preços sem
abrir implicitamente uma pergunta. Perguntas existentes preservam capacidade e
revisão e podem ser retomadas por conversas diferentes.

Uma consulta devolve uma referência opaca à base do progresso. A atualização
reutiliza essa referência para detectar mudanças concorrentes. Conflito devolve
instrução de recarregar e reconciliar. O modelo não fabrica uma revisão ou timestamp.

Anotação nula preserva o texto. Uma string substitui a versão corrente e conserva
a anterior no histórico. String vazia limpa intencionalmente o texto. Pendências
nulas preservam a lista. Uma lista substitui a projeção corrente e conserva o
histórico. Essas escolhas operacionais dão um significado único a cada argumento.

Cobertura registra resultados por contratação sobre uma referência estável de
população, recuperada na consulta pertinente. A consulta aceita uma seleção explícita
de contratações ou a população pertinente do escopo e devolve sua referência.
Materialização técnica desse snapshot é declarada e não abre pergunta nem altera
o progresso. Atualizar alguns membros preserva
os demais. Crescimento do acervo não amplia silenciosamente a cobertura histórica.
Achados são acrescentados ou sucedidos por referência explícita, com origem e
suporte preservados. Achados sustentados, anotação provisória e evidências de preço
mantêm papéis próprios. O backend da capacidade valida a admissão de cada achado.

A atualização deve ser atômica dentro de uma chamada. Um erro de validação deixa
o progresso anterior íntegro e aponta o campo a corrigir. Uma atualização vazia
é rejeitada. Repetir a mesma operação recupera seu recibo.

Múltiplas perguntas usam referências explícitas em cada escrita. O encerramento
não é efeito de uma resposta ou de uma consulta. Resultado parcial pode ser salvo
com a pergunta aberta. O registro de progresso não exige copiar preços, contagens
ou estatísticas que o aplicativo consegue derivar.

### Preços, comparabilidade e estatística

Observações preservam item/lote da fonte, descrição, base do preço, unidade,
quantidade, valores e trechos de suporte. Campos desconhecidos ficam nulos.
Uma pendência permite nova leitura e reaproveitamento do que já foi registrado.
Observações pertencem à fonte. A data informada pela fonte permanece recuperável.
A relação com cada alvo pertence à avaliação.

A avaliação registra grau na escala ativa, justificativa, diferenças relevantes,
compreensão da unidade e relação entre bases. O grau é validado contra a escala
vigente. O padrão é Muito alta / Alta / Média / Baixa / Incerta. Escalas específicas
fundamentadas permanecem identificáveis e consistentes.

A consulta de preços devolve referência, categorias e significados da escala ativa.
A avaliação utiliza essa referência e um grau pertencente a ela. A consulta dos
itens de referência pode incluir, sob demanda, objetivo inicial, termos de busca e
pontos para conferir. Avaliações numéricas históricas são recuperadas somente pela
opção explícita de histórico e identificadas como método anterior.

O uso principal/complementar/fora é uma escolha explícita do Maestro. A aplicação
verifica existência e escopo dos registros, dados suficientes para cálculo,
evidências referenciadas, duplicações e aceites previstos. Impedimentos são
devolvidos para correção. Não há substituição silenciosa da seleção nem conversão
de rótulos em percentuais. Se a população principal contém impedimento, o relatório
expõe o bloqueio e a população pretendida sem apresentar estatística parcial como
se tivesse utilizado toda a seleção.

Uma nova avaliação pode suceder uma referência anterior sem apagar o histórico.
Avaliações de revisão histórica permanecem consultáveis e precisam ser reavaliadas
para uso na revisão atual. O fato documental continua reutilizável.

Transformações usam valores observados e divisores apoiados em trechos. A aplicação
executa a aritmética. Derivação fundamentada de um global e conversão de base
comercial permanecem distinguíveis. Conversão comercial conserva o aceite explícito
previsto no produto antes de integrar o cálculo principal. O registro da avaliação
não concede esse aceite. Fórmula arbitrária, câmbio e inflação não fazem parte do
contrato atual. A consulta recupera transformações integralmente, incluindo
operandos, fórmula, evidências e aceite da transformação exata sob sua revisão.

`precos_consultar` usa a mesma população e cálculo consumidos pela interface e
relatórios. Cada estatística identifica observações, avaliações, exclusões,
transformações e método. Totais globais não substituem preços unitários na
estatística principal. População vazia retorna estatísticas nulas e contagem zero.
O relatório também identifica quantidade confirmada, total estimado quando
calculável, versão do método, população de cálculo e distribuição das bases de preço.
Exportação e congelamento permanecem ações próprias do produto e não ocorrem na
consulta de relatório.

### Migração e capacidades futuras

O catálogo planejado substitui operações antigas de lista/detalhe/fontes,
aquisição, análise genérica, cobertura e síntese. As funções internas úteis podem
ser reutilizadas. O modelo recebe uma única forma ativa de cada operação.
Compatibilidade transitória de callers fica no servidor com prazo de retirada
definido pelo ticket de migração. Análises, scores, fontes e relatórios históricos
permanecem recuperáveis. Defaults que fabricam compatibilidade alta são retirados.

O runtime pode disponibilizar operações pertinentes ao pedido em ambos os modos.
Modo não é fronteira de autorização. Este trabalho fornece descrições e schemas
corretos ao SDK, sem redesenhar instruções de sistema ou engenharia de contexto.

`aprendizado_propor` depende da curadoria da #126. A admissão de achados de
Benchmarking depende do contrato da #100. Suporte genérico a perguntas e progresso
pode ser entregue antes, com esses limites declarados. Funcionalidade sem backend
fica marcada como não implementada na documentação e indisponível no catálogo
executável. Um descritor desatualizado recebe erro estruturado de indisponibilidade.
`web_pesquisar` e `web_ler` são futuras e ficam fora das 16 ferramentas executáveis.

A avaliação estática de artefatos AGY recomenda preservar as duas operações de
progresso. Markdown pode ser aceito na anotação. Integração de arquivos nativos
entre conversas ou na UI não é necessária para a entrega desta spec.

## Testing Decisions

Fronteira aprovada pelo usuário em 2026-12-07. Validar pela mesma entrada pública
de ferramentas usada pelo Maestro, com dados controlados. Simular apenas I/O
externo necessário. Exercitar aplicação, domínio e persistência reais no maior
nível viável. Testar os efeitos e as respostas observáveis.

1. Listagem UI/tool concorda em população, total, filtros e continuação, distinguindo atas de contratações.
2. Todas as consultas preservam perguntas, metas e progresso existentes. Ler documento pode materializar somente os efeitos documentais declarados.
3. Índice limitado permite alcançar o restante, e referências já conhecidas permitem leitura direta.
4. Leituras por página/busca/continuação conservam documento, versão e cobertura.
5. Duas expansões com interseção incorporam união deduplicada, registram consultas distintas e preservam falha parcial por fonte.
6. Repetição após commit com resposta perdida recupera recibo sem duplicar o efeito. Resultado desconhecido é reconciliável.
7. Progresso é recuperável em outra conversa autorizada, com anotação e achados preservados.
8. Atualização concorrente da anotação gera conflito verificável e conserva ambas as intenções para reconciliação.
9. Perguntas distintas recebem somente seus resultados, inclusive em chamadas sucessivas do mesmo turno.
10. Observação com quantidade/unidade/valor desconhecidos conserva a pendência. Referência documental estrangeira ao espaço de trabalho é rejeitada.
11. Duas avaliações do mesmo fato para alvos diferentes mantêm populações independentes. Escala qualitativa não exige score.
12. Uso principal/complementar/fora é preservado. Falta de dados ou aceite explica o impedimento sem alterar a escolha.
13. Transformação conserva original, operandos, fórmula e estado de aceite. Relatório e UI usam a mesma população.
14. Uma resposta parcial persiste sem encerrar a pergunta. Consulta simples termina sem escrita de síntese compulsória.
15. Dados legados continuam consultáveis e não são promovidos automaticamente à metodologia nova.
16. Ferramentas sem implementação não aparecem como executáveis. Modo não impede leitura compartilhada ou tarefa legitimamente transversal.
17. A ação de interface distingue evento emitido de aplicação confirmada e não altera disposições de domínio.

Há testes anteriores de Browser, fontes documentais, alvos de referência,
transformações, cobertura de investigação e runtime composto. Reutilizar suas
fixtures e interfaces, ampliando a cobertura para os comportamentos acima.
Replays dos pacotes imutáveis verificam invariantes determinísticos. Mudanças de
seleção de ferramentas e de comportamento exigem eval focal com modelo. Testar
schema e persistência não estabelece sozinho qualidade semântica. Custo, tokens,
latência, erros de escolha e chamadas redundantes são observados no eval pertinente.

## Plano de entrega para decomposição em tickets

1. **Consulta do acervo, itens e documentos.** Entregar as cinco leituras pela entrada do Maestro com identidade, cobertura e paginação compartilhadas. Sem bloqueadores internos.
2. **Expansão PNCP única.** Entregar aquisição incorporável, deduplicação, recibos e continuidade até detalhes/documentos. Bloqueada pela primeira fatia.
3. **Perguntas e progresso durável.** Entregar abertura, consulta, atualização e encerramento com anotações, cobertura e histórico. Bloqueada pela primeira fatia. Achados específicos respeitam #100 e #126 conforme a função dependente.
4. **Registro de preço e comparabilidade qualitativa.** Entregar o caminho documento → observação → avaliação/uso, com legado preservado. Bloqueada pela primeira fatia. Pode avançar paralelamente às fatias 2 e 3.
5. **Transformação, amostra e relatório.** Entregar conversão fundamentada e cálculo sobre a seleção explícita. Bloqueada pela quarta fatia.
6. **Catálogo composto e aceite focal.** Integrar as fatias, apresentação reversível e política de disponibilidade, retirar descritores sobrepostos e verificar os casos cruzados. Bloqueada pelas fatias 2, 3 e 5. Ativação de aprendizado aguarda #126. Admissão de Benchmarking aguarda #100.

A decomposição é uma proposta de tickets verticais para aprovação na etapa
`to-tickets`. A label da spec não autoriza iniciar implementação nesta conversa.

## Out of Scope

- Engenharia de contexto, prompts metodológicos e política de compactação da #192.
- Provedor Web, implementação de `web_pesquisar`/`web_ler` e busca semântica PNCP inexistente.
- Implementação integral do ledger de Benchmarking da #100 e curadoria de memória da #126.
- Editor da base e revisões pelo usuário da #189, além da compatibilidade dos contratos.
- Novo harness, fila, scheduler, transcript, cache ou orquestrador paralelo.
- Alteração de produção, dados DEV, configuração Railway, modelos ou credenciais.
- Generalização de transformações financeiras e estatísticas fora dos contratos existentes.
- Redesenho visual dos painéis ou importação dos arquivos nativos de artefato AGY.

## Further Notes

Origem funcional na conversa de desenho de ferramentas encerrada em 2026-12-07.
Os registros anteriores e a avaliação de artefatos acompanham esta especificação
como evidência. Esta spec passa a reger catálogo e contratos quando publicada.
Os trechos anteriores de catálogo em rascunhos passam a referência histórica.

As definições JSON anexas especificam entradas e resultados de forma verificável.
Elas documentam o contrato e não estão conectadas ao runtime. A representação de
validação documental permite verificar cada operação independentemente do transporte.

Nesta rodada, 119 verificações estruturais validaram os 32 schemas de entrada/saída,
incluindo referências, campos desconhecidos, campos obrigatórios, seleções documentais,
valores desconhecidos e formas inválidas de evidência. A revisão independente Web
apontou lacunas de recuperação e representação, corrigidas nos contratos. Esses
checks são validação documental e não afirmam execução das ferramentas ou aceite
semântico de pesquisa.

Anexo de contratos em [maestro_tool_contracts.schemas.json](maestro_tool_contracts.schemas.json).

As escolhas operacionais novas desta síntese são limites de página de até 50,
atualização integral e versionada do texto livre, referência opaca de base para
detecção de conflito e atualização atômica por chamada de progresso. Foram adotadas
para concretizar os schemas e devem constar da revisão da decomposição em tickets.

Relacionadas no GitHub [#98](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/98),
[#100](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/100),
[#126](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/126),
[#141](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/141),
[#86](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/86),
[#189](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/189) e
[#192](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/192).
