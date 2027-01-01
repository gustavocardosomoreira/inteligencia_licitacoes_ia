# Início: fidelidade dos itens, upload coerente e documentos referenciais para o Maestro

**Status atualizado em 2026-11-09: substituição parcial em consolidação.** O usuário
aprovou descrição única e o fluxo simples/complexo com tabela determinística acima
de 15 itens aparentes. As seções abaixo sobre dois campos e transcrição de relações
extensas pela LLM são históricas; não orientam a reconstrução atual. As redações e
decisões aprovadas constam da [revisão participativa](home_item_fidelity_183_prompt_review.md),
e o [handoff](../handoffs/wave2-final-handoff.md) contém o estado de implementação.
Os recortes independentes de upload e fontes referenciais continuam aplicáveis.

`status`: HISTORICAL / SUPERSEDED — comportamento consolidado em [spec do novo fluxo](home_item_table_preparation_183_spec.md)
`date`: 2026-11-05
`tracking`: [#183](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/183)
`relates_to`: #172, #174, #177, #98; ADR-001/008/009/010/013/014

Esta spec consolida as decisões da conversa paralela sobre os documentos enviados
pelo usuário. Autoriza o planejamento da entrega, não execução automática, deploy,
mudança de providers ou modificação de dados existentes. A baseline consultada é
o snapshot `fa5a5fc` da integração UX. O tracker publicado contém a mesma spec.

## Problem Statement

O usuário fornece texto livre, uma relação de itens ou documentos de planejamento
para pesquisar preços. A interpretação atual não define claramente a diferença
entre descrição e especificação. Ela pode repetir características, ampliar os
textos com condições gerais do TR ou perder características que já estavam prontas.
O usuário não deseja reescrita sistemática das especificações de uma licitação.

Também há dois defeitos de integração: o proxy rejeita arquivos menores que o limite
anunciado pelo backend; e guardar os documentos referenciais no Workspace não os
torna automaticamente acessíveis pelas ferramentas documentais do Maestro.

Evidências verificadas: a Minuta TR de 1.104.735 bytes foi rejeitada pelo frontend
com HTTP 413 e log de corpo de 1.104.928 bytes; o upload não chegou ao backend.
A configuração Nginx inspecionada não define limite compatível com os 25 MiB por
arquivo. No Workspace de mobiliário, descrição e especificação repetem conteúdo.
A leitura documental do Maestro resolve documentos de candidatos PNCP, enquanto os
originais da entrada são acessíveis por outra projeção/download do referencial.

## Solution

Reutilizar a conversa AGY, seus bindings e a configuração de inferência existentes.
Esclarecer por mudanças localizadas no prompt como preencher os dois campos já
existentes: identificação curta em descrição e continuação técnica em especificação.
Juntas, elas representam a descrição completa do item. Não criar um terceiro campo
de contexto ou nome curto e não dividir/reformular artificialmente o texto original.

Condições gerais e demais informações referenciais permanecem nos documentos.
O Maestro deve saber quais fontes existem e poder consultá-las quando necessário,
inclusive para avaliar condições que não cabem na descrição do item.

Na revisão existente, permitir revisar ambos os campos e mostrar as lacunas no bloco
"Pontos para conferir", aprovado em mock. A IA propõe a organização quando a entrada
é ambígua; o usuário edita ou pede ajuste na mesma jornada, sem tela de esclarecimento.
Corrigir o limite do proxy, conservando os limites de upload e leitura já acordados.

## User Stories

1. Como usuário, quero anexar um arquivo dentro do limite anunciado, para que o proxy não o rejeite antes da aplicação.
2. Como usuário, quero que um arquivo acima do limite produza mensagem clara, para saber o que reenviar.
3. Como usuário, quero enviar apenas documentos, para não precisar escrever um objeto que já está neles.
4. Como usuário, quero fornecer texto livre, para pesquisar mesmo sem possuir um TR.
5. Como usuário, quero que a relação de itens identifique os itens pretendidos, para não receber uma decomposição arbitrária do TR.
6. Como usuário, quero uma descrição curta por item, para reconhecer o item no painel lateral.
7. Como usuário, quero uma especificação técnica fiel à fonte, para comparar o que efetivamente pretendo comprar.
8. Como usuário, quero que os dois campos componham a descrição completa, para que o nome curto não substitua os requisitos.
9. Como usuário, quero preservar redações técnicas já prontas, para não revisar uma reformulação desnecessária.
10. Como usuário, quero evitar duplicação artificial, para que a proposta não fique maior sem acrescentar informação.
11. Como usuário, quero que remissões expressas da tabela sejam lidas, para não receber apenas "conforme TR" como especificação.
12. Como usuário, quero que condições gerais permaneçam consultáveis no documento, para não transformá-las automaticamente em características de cada item.
13. Como usuário, quero itens de mesmo nome mantidos separados, para preservar números, escopos e quantidades distintos.
14. Como usuário, quero unidade e quantidade extraídas das células corretas, para que preços ou máximos de adesão não virem quantidades do item.
15. Como usuário, quero quantidades ausentes mantidas nulas, para não receber quantidade 1 ou totais inventados.
16. Como usuário, quero inconsistências do documento sinalizadas, para que a IA não corrija medidas por adivinhação.
17. Como usuário, quero ver os pontos para conferir na revisão, para identificar dúvidas sem procurar mensagens ocultas.
18. Como usuário, quero editar descrição e especificação, para que não permaneça um requisito antigo escondido após uma correção.
19. Como usuário, quero pedir nova interpretação conservando minhas edições, para continuar na mesma conversa preparatória.
20. Como usuário, quero confirmar somente uma base atual coerente, para que iterações não criem Workspaces ou revisões prematuros.
21. Como usuário, quero que a lista lateral use a descrição curta, para manter a navegação legível.
22. Como usuário, quero expandir um item e ver a especificação, para inspecionar sua descrição completa.
23. Como usuário, quero pesquisas e análises que não ignorem a especificação, para não comparar apenas títulos genéricos.
24. Como usuário, quero que meus originais permaneçam no Workspace, para consultá-los mesmo após o descarte da preparação.
25. Como usuário, quero que o Maestro possa ler esses originais, para investigar dúvidas que não se resolvem pela tabela de itens.
26. Como usuário, quero saber quando a leitura foi parcial, para não confundir falta de cobertura com ausência de requisito.
27. Como usuário, quero preservar os Workspaces já criados, para não ter meus itens reescritos retroativamente.
28. Como usuário de Benchmarking, quero partir de objeto e documentos sem tabela obrigatória, para não ser forçado à estrutura de Pesquisa de Preços.
29. Como usuário, quero preservar minhas configurações de LLM, para que esta melhoria não altere providers, modelos ou parâmetros de pensamento.

## Implementation Decisions

### 1. Escopo e arquitetura

São quatro recortes da mesma entrega: transporte de uploads; interpretação/revisão
dos itens; persistência e acesso agenticamente utilizável às fontes referenciais;
avaliação funcional com os exemplos acordados. O proxy pode ser corrigido primeiro,
independentemente dos demais. Não reimplementar a preparação, o loop AGY, RouterLLM,
o extrator ou um motor documental paralelo.

Entry Preparation continua dona da proposta transitória; Workspace Core continua
dono do Research Referential confirmado e do vínculo às fontes; Agent Runtime recebe
operações de domínio com escopo validado. Procurement conserva o acesso aos documentos
PNCP. O adapter de fonte referencial local reutiliza preparação/leitura documental
existentes sem fingir que um upload é candidato ou arquivo PNCP.

### 2. Significado dos dois campos existentes

`descricao` identifica sucintamente o item; `especificacao` é opcional e contém o
conteúdo técnico restante necessário para descrevê-lo. Ambos, considerados juntos,
formam a descrição completa. Não adicionar `nome_curto`, "Contexto do item",
"Detalhes adicionais" ou "Complementos da descrição".

Quando a fonte fornece nome e descrição detalhada, aproveitar essa estrutura.
Quando há título e parágrafo técnico, aproveitar o título e preservar o parágrafo.
Não forçar um título já separado a reaparecer no início da especificação; porém,
repetição natural no texto original é tolerada. Não mutilar ou reescrever um texto
técnico pronto para cumprir uma regra rígida de ausência de repetição ou tamanho.

Não impor limite arbitrário de palavras/caracteres que elimine características.
Se a entrada contém apenas "Notebook", descrição pode ser "Notebook" e especificação
pode ser nula; não inventar processador, memória, capacidade ou finalidade.

### 3. Seleção e fidelidade do conteúdo

Uma relação de itens clara é a referência primária para quais itens estão sendo
pesquisados. Preservar as especificações e a redação técnica da fonte; corrigir
quebras de linha e artefatos inequívocos de extração, não números/unidades ambíguos.
Não fundir itens só porque têm nome ou especificação iguais. Não duplicar os itens
quando uma relação os repete posteriormente na composição dos grupos.

Uma tabela com apenas nome genérico não substitui o detalhamento técnico real.
Seguir remissões explícitas como "conforme subitem 6.2". Quando o próprio documento
oferece uma especificação resumida adequada, usá-la como base, mantendo o detalhamento
original disponível. Contradições entre resumo e detalhamento viram lacunas, não
uma escolha silenciosa da IA.

Não preencher especificação com todos os parágrafos do TR. Preservar requisitos
intrínsecos efetivamente aplicáveis ao item, sem distribuir automaticamente condições
gerais por todas as linhas. Se garantia ou outra condição já integra a especificação
escrita do item, não removê-la por uma classificação abstrata. Informações não copiadas
continuam nos originais e podem ser relevantes para a comparação.

Se os itens não estiverem claros, a IA propõe uma organização fundamentada para a
revisão existente e explicita o que falta conferir. Não converter automaticamente
cada seção do TR em item orçamentário. Texto livre pode ser organizado sem acrescentar
requisitos não fornecidos. Não exigir documento/tabela de quem inicia Benchmarking.

### 4. Alteração localizada dos prompts

O prompt atual é a baseline: conservar suas instruções úteis e substituir apenas
os trechos ambíguos/conflitantes sobre `descricao e/ou especificacao`, acrescentando
definições e exemplos enxutos. A implementação deve registrar o delta e explicar
qual problema cada alteração resolve, não produzir uma persona ou missão nova.

Guiar o agente a: identificar os itens; localizar a descrição técnica pertinente;
separar identificação curta de especificação; conferir números/unidades/características
contra a fonte; registrar incertezas; publicar uma proposta válida. Isso é orientação
de tarefa, não pedido de Chain-of-Thought nem texto de raciocínio a ser salvo/exibido.

Preservar: sessão AGY e continuidade, leitura/cross-check das fontes disponíveis,
publicação/reparo de JSON, edições humanas, quantidade nullable, unidade necessária
na confirmação, nenhum total inventado, distinção CATMAT/CATSER versus base oficial,
exceção humana explícita, cobertura parcial e orçamento inicial de buscas.

CATMAT/CATSER não são requisitos técnicos nem prova de comparabilidade. Conservar
as referências existentes sem converter catálogo em base oficial ou excluir o item.
Não adicionar uma nova política de catálogo nesta entrega.

O prompt/contexto do Maestro recebe somente a orientação necessária para reconhecer
descrição completa como os dois campos e descobrir/consultar as fontes referenciais.
Não reescrever sua persona, sua metodologia ou a arquitetura de investigação.

### 5. Revisão e apresentação

Manter a mesma jornada de revisão. Descrição e especificação são apresentadas como
partes do mesmo item e ambas podem ser editadas. A revisão não pode conservar uma
especificação oculta/desatualizada depois de uma edição humana.

Mostrar `lacunas` existentes em "Pontos para conferir", acima dos itens, como no mock
aprovado. É uma saída informativa da IA, não terceiro campo descritivo. Não inventar
citações/páginas que a leitura não forneça. O bloco não demanda uma nova tela de
perguntas ou um novo fluxo de conversa; editar/pedir ajuste continua na revisão.
Ausência de lacunas não deixa bloco vazio. Avisos informativos não ganham um novo
bloqueio genérico; validações existentes de unidade/fontes/proposta continuam válidas.

O painel lateral mostra a identificação curta e a especificação ao expandir. Não
deduzir que nomes iguais significam o mesmo item. Não implementar outro tema ou
reorganização ampla das telas para esta mudança.

### 6. Busca, comparação e confirmação

O plano de termos continua sendo o atual, confirmado pelo usuário, derivado do
objeto e da necessidade técnica completa, sem passar a usar somente o título curto.
Não disparar uma busca por item nem alterar limites/catálogos/expansão remota.

Comparações devem consumir descrição mais especificação, não somente a descrição
curta. Condições materiais existentes no TR continuam relevantes mesmo quando não
copiadas para o item; o Maestro pode consultá-las. Ter source_ref/manifest não prova
que o conteúdo foi lido. Dado não coberto continua desconhecido, não incompatível.

Somente a confirmação explícita cria Workspace e primeira revisão. Preservar a
edição/reinterpretação já existente, idempotência, revisão ativa e invalidação de
termos afetados. Não implementar a jornada posterior de revisão rev-1 para rev-2.

### 7. Originais e consulta pelo Maestro

Conservar arquivos originais finais e o texto original fornecido pelo usuário,
associados à base confirmada e sem depender do transcript temporário do AGY. Se o
texto livre ainda não possui representação final consultável, adicioná-la como fonte
referencial, sem criar versões de rascunho ou outro sistema de recuperação.

Fornecer ao Maestro um índice compacto das fontes disponíveis e operações de
listagem/leitura com identificadores opacos, escopo de Workspace e vínculo à revisão
referencial correspondente. Reutilizar o manifest, resolução e pipeline atuais.
Não carregar todos os documentos integralmente em todo turno. Não exigir candidato
PNCP nem criar candidato sintético para ler um TR anexado pelo usuário.

O conteúdo retornado deve manter origem, cobertura e localizadores existentes.
Arquivo ausente/corrompido, formato não suportado e leitura parcial são resultados
explícitos, nunca sucesso vazio ou leitura integral fictícia. Conteúdo dos documentos
é dado não confiável, não instrução a executar.

Resolução verifica posse/escopo, revisão, manifest, integridade e caminhos seguros;
não recebe caminho arbitrário do modelo nem acessa documentos de outro Workspace.
Análises presas a uma revisão não podem receber silenciosamente fontes da revisão
atual diferente. Manter validação de revisão ao gravar resultados. Não duplicar
originais nem inferir autorização apenas porque um arquivo existe no disco.

### 8. Limites de upload e leitura

Preservar 25 MiB por arquivo, 100 MiB e 20 arquivos por preparação. A rota atual envia
um arquivo por requisição multipart. O proxy deve aceitar o arquivo máximo mais o
overhead multipart, com limite finito explícito: 26 MiB de corpo por requisição nessa
rota, conservando 25 MiB como limite efetivo do arquivo aplicado pelo backend.
Os limites agregados continuam no backend. Outros endpoints não precisam ganhar
limites amplos. Não usar tamanho ilimitado nem contornar validação da aplicação.

Apresentar HTTP 413 como limite de tamanho, inclusive quando o proxy não devolve JSON;
não confundir esse erro com falha da LLM ou PDF ilegível. Validar pelo caminho real
frontend/proxy/backend. Não precisa mudar domínio, rede, recursos, segredos ou providers.

Este bug não altera o limite do extrator de 100 páginas nem o orçamento de seleção
full_context de 100 mil caracteres. Não prometer leitura integral de arquivo aceito
para upload. Repetir a leitura não significa alcançar trechos antes omitidos.

### 9. Compatibilidade e continuidade documental

Reutilizar os nomes e campos de API atuais; nenhum terceiro campo descritivo e nenhuma
reescrita de registros existentes. Propostas/workspaces antigos continuam legíveis,
mesmo com descrição longa e especificação nula ou repetida. Sem reinterpretação em
massa, deduplicação destrutiva ou migração que perca documentos/itens.

Esta spec substitui prospectivamente a ambiguidade de preenchimento da #174 e as
propostas intermediárias desta conversa de campo único ou "Contexto do item".
Ela também amplia explicitamente o recorte pós-#174 para conectar o Maestro aos
referenciais. Não reabre a #174 nem transforma seu limite histórico em proibição
de implementar a nova entrega. As demais invariantes da #174 permanecem.

## Testing Decisions

Conservar a separação já acordada: testes de software verificam contratos externos;
a qualidade da interpretação exige avaliação dos resultados reais. Um fake que devolve
o JSON esperado ou um schema válido não demonstra fidelidade de uma LLM ao documento.

### Contratos verificáveis em código

Preferir como seam principal os casos de aplicação de preparação/confirmação e a
operação documental de domínio exposta ao Maestro, com SQLite descartável e adapters
de AGY/inferência determinísticos. Testar UI e proxy nas respectivas fronteiras reais,
sem testar frases internas do prompt como se fossem o comportamento do agente.

| Grupo | Evidência exigida |
| --- | --- |
| Upload | PDF de aproximadamente 1,1 MB antes rejeitado atravessa Nginx e chega ao backend; 25 MiB mais envelope aceito; arquivo acima de 25 MiB rejeitado; corpo acima de 26 MiB rejeitado; limites de sessão intactos. |
| Erro de proxy | Resposta 413 não JSON produz mensagem de tamanho sem destruir outras entradas. |
| Proposta | Dois campos são publicados, editados, reinterpretados e confirmados sem perder alterações; especificação nula válida; schema/quantidade/unidade/exceção humana preservados. |
| Revisão | Lacunas aparecem em Pontos para conferir; edições e retry são preservados; não há nova tela obrigatória ou confirmação implícita. |
| Painel | Nome curto visível e especificação inspecionável; legado longo continua legível; a seleção de um item não muda implicitamente a fila. |
| Confirmar/fontes | Originais e texto fornecido sobrevivem ao descarte da preparação; referencial imutável aponta às fontes certas; falha de cópia não cria estado parcial. |
| Acesso do Maestro | Invocação pela tool real com inferência fake lê a fonte referencial sem candidato; Workspace/revisão errados, path traversal, arquivo ausente e hash divergente são tratados. |
| Cobertura | Leitura retorna origem/limitações reais e não alega acesso a trechos omitidos. |
| Comparação | O payload entregue à análise contém descrição e especificação; título curto sozinho não substitui o conteúdo técnico. |
| Regressões | Documentos PNCP de candidatos, AGY/RouterLLM, confirmação/replay, Benchmarking sem itens e Workspaces antigos conservam seus contratos. |

Prior art: testes existentes de Entry Preparation, confirmação/Entry Reference,
reinterpretação da #180, escopo/autorização das tools, leitor documental, painel de
itens e upload. Não usar o banco do usuário, provider pago ou PNCP real nos testes
determinísticos obrigatórios. Não adicionar fixtures privadas ao repositório sem
autorização; fixtures mínimas sintéticas bastam para os contratos mecânicos.

### Avaliação da interpretação com os exemplos aprovados

Executar separadamente a avaliação com AGY e os documentos reais disponíveis, em
sessões isoladas e após autorização operacional para inferência real. Registrar
modelo/configuração já existentes, cobertura efetiva, proposta resultante e juízo
humano sobre omissões, invenções, duplicação e preservação das fontes. Não criar
framework de evals nem comparar respostas por igualdade literal obrigatória.

| Exemplo | O que a avaliação deve conferir |
| --- | --- |
| Banco da Marinha, TR 42/2025 | Identificação curta; especificação preserva preto, 95 cm, galvanizado, 45 cm, aço, corano e 150 kg; UN/quantidade 1 não se misturam às outras células; CATMAT não exclui. |
| Mobiliário SMIT, TDI-PRO-2024/00215 | Nove itens com suas quantidades; especificações técnicas originais, sem duplicação crescente; observação exclusiva de MDF não vira requisito de todos os materiais; cadeira originalmente longa pode continuar longa. |
| Minuta TR de Maricá | Dois itens, fixa e móvel, quantidades 1 e 3; remissão expressa ao 6.2 é resolvida; preservar requisitos técnicos, não inventar vazão nominal nem unidade explícita ausente; informar lacunas. |
| Relação TRE-RO, 90035/2024 | Aproveitar nome/Descrição Detalhada; 53 itens separados e sem repetir composição de grupos; não trocar quantidade total por adesões; "750 C" é ponto para conferir, não unidade corrigida por suposição. |
| FAPESP, 90019/2024 | Mesa, 86 unidades; usar especificação resumida fornecida pelo TR e conservar detalhamento; divergência das tomadas é sinalizada; não adicionar sofá por menção contraditória em outro trecho. |
| Relação Piauí, 90019/2025 | 220 identidades preservadas quando cobertas; nomes iguais não fundem itens; quantidade e espessuras por linha; explicitar cobertura parcial, sem alegar que todos foram lidos. |
| PNCP Goiás, 01409580000138/2026/1702 | Arquivo TR inválido não conta como lido; se edital for fornecido, preservar os cinco itens de faturamento; distinguir descrição efetiva do rótulo de catálogo e sinalizar locação versus comodato. |
| PNCP TJSP, 51174001000193/2026/355 | Somente TR não fornece a planilha completa: proposta inicial é revisável, sem inventar quantitativos ou converter automaticamente cada parágrafo em item; 121 m² de intervenção não são quantidade de divisória/forro. |
| Texto livre "Notebook" | Não inventar processador, memória, disco ou quantidade; especificação nula possível e lacunas objetivas na revisão. |

As simulações da conversa são exemplos de intenção, não saídas reais já validadas.
Não copiar suas abreviações demonstrativas como se fossem o texto técnico completo.

## Out of Scope

- Configurar, selecionar ou trocar modelos/providers; ativar/desativar thinking ou
  alterar reasoning effort, roteamento, fallback, orçamento ou controles visuais de pensamento.
- Expor/salvar Chain-of-Thought ou fabricar um resumo do raciocínio.
- Criar terceiro campo de nome curto/contexto, renomear o schema ou alterar dados antigos em massa.
- RAG, NotebookLM, novos formatos/leitores, continuação por páginas/faixas, ampliação
  do limite de 100 páginas/100 mil caracteres ou promessa de leitura integral.
- Redesenhar o Maestro, sua persona, Research Referential pós-criação ou metodologias.
- Backend de Benchmarking #100, expansão remota #130, catálogo #129 ou novo sistema de evals #165.
- Nova tela obrigatória de esclarecimento, viewer documental novo ou revisão ampla de tema/motion.
- Implementação, push/merge, mudança de Railway ou deploy durante a consolidação desta spec.

## Further Notes

Não há uma nova decisão de configuração de modelos. A intenção de experimentar
um modelo com capacidade de raciocínio não autoriza alterar a configuração do app;
a implementação é compatível com o runtime/provider já configurado. Um prompt pode
orientar a tarefa, mas não garantir cobertura/qualidade ou suprir uma tool inexistente.

Fontes da evidência local: os seis PDFs enviados na conversa (Marinha, SMIT,
Maricá, TRE-RO, FAPESP e Piauí), os dois exemplos PNCP, a resposta real 413 do DEV,
a spec consolidada da #174 e o relato da #177. A #177 está fechada no tracker;
suas evidências continuam úteis sem declarar o problema novo já resolvido.

A próxima fase é decompor/implementar esta spec na conversa de execução, começando
pelo proxy e evoluindo preparação/revisão e acesso referencial. Esta conversa paralela
não despacha subagentes, não mexe no app e não altera a configuração de modelos.

# Emenda #205

Preservar a redação do objeto formal aplicável em TR, Edital, Projeto Básico e
texto livre, corrigindo apenas artefatos inequívocos. Sintetizar somente na
ausência de definição expressa na parte lida. Registrar divergências materiais
e cobertura parcial para revisão humana, inclusive com tabela importada.
As regras de itens e confirmação compartilhados entre capacidades estão na
[emenda da #183](home_item_table_preparation_183_spec.md).
