# Início — itens simples, tabela do usuário e fontes referenciais (#183)

`status`: implementação local, aguardando revisão e validação semântica
`date`: 2026-11-10
`tracking`: #183
`baseline`: badf72f

## Emenda #205 — referencial compartilhado

As regras abaixo permanecem como histórico da #183 onde houver conflito.
Pesquisa de Preços e Benchmarking compartilham importação, edição, participação,
proveniência e autorização excepcional de bases oficiais. Benchmarking aceita
zero itens ativos, unidade e quantidade desconhecidas e intenção inicial nula.
Na ausência de tabela, até 15 itens podem ser extraídos nos dois modos. A partir
de 16, Preços exige tabela e Benchmarking oferece importação facultativa, com aviso
ao continuar sem itens. A edição humana não tem esse limite. Alternar a capacidade
preserva a proposta sem nova interpretação. A utilização de itens sem unidade em
comparações de preços exige resolução da base pelos contratos existentes.

O objeto formal aplicável prevalece sobre sínteses. Lacunas documentais pertinentes
continuam permitidas na importação. A atualização exclusiva de termos preserva
os demais campos e considera as descrições completas dos itens pertinentes.
Após uma reinterpretação que altera essa base e mantém os mesmos termos, a
confirmação exige revisão explícita dos termos. A avaliação semântica real do
agente preparatório permanece pendente de ambiente com provedor disponível.

Esta é a spec consolidada do redesenho aprovado na conversa. Substitui o plano
anterior de dois campos e interpretação de relações extensas da
[spec original](home_item_fidelity_reference_documents_spec.md).
As decisões individuais e redações aprovadas estão no
[registro P01–P17/N01–N25](home_item_fidelity_183_prompt_review.md).

## Entrada e propriedade dos itens

Na Pesquisa de Preços, sem tabela, a LLM classifica a entrada antes de transcrever
a relação: até 15 itens aparentes é simples; 16 ou mais é complexo. No caso simples
publica a proposta normalmente. No complexo, solicita a tabela sem extrair a relação
nem publicar proposta parcial. A solicitação é saída normal da preparação.

A tela inicial oferece importação opcional de tabela .xlsx/.csv dentro do campo
“Objeto ou necessidade da contratação”, disponível também para 15 itens ou menos.
A solicitação da LLM retorna à mesma tela e conserva texto e documentos já enviados.
O botão fica no canto inferior direito do campo; o formato é explicado por ajuda
ao passar o mouse, focar com teclado ou clicar/tocar no ícone. Quando a tabela é
exigida, botão e aviso discreto destacam a necessidade de importação para continuar.
Entrada e revisão são estados do mesmo formulário, sem rótulos numerados de etapa.
Após interpretar, o título passa a confirmação, o mesmo campo mostra o objeto
organizado e os elementos de revisão aparecem abaixo por expansão animada.
Anexos conservam sua posição abaixo do objeto. O rodapé conserva modalidade e ação
principal, acrescentando economicidade de ata em Preços. Workspaces recentes
permanecem abaixo; a tabela editável MUI Data Grid tem altura limitada e navegação
para relações extensas. Somente o título “Objeto” passa de 13 para 14 px.
Seleção e arrastar/soltar aceitam uma única tabela por vez. A soltura ocorre
somente no alvo ao redor do botão, inclusive para substituir tabela válida ou
inválida; o restante do campo continua editável e redimensionável. PDF solto no
alvo da tabela recebe orientação para usar “Anexar”. Extensão e limite de
25 MiB são conferidos no frontend; o envio ocorre imediatamente para validar
leitura, colunas e linhas no backend existente, antes de qualquer interpretação.
A entrada informa validação em andamento, sucesso ou erro. A tabela válida anterior
e suas edições permanecem até a substituta passar; múltiplos arquivos são rejeitados
sem escolher um. Documentos comuns continuam aguardando a ação principal.
Nome, estado (✓ ou ×), troca e remoção ficam no canto inferior direito do campo
em sucesso e falha. A explicação específica da falha aparece logo abaixo do campo.
Na revisão, a tabela importada não aparece em “Arquivos considerados”:
seu resultado é a relação de itens apresentada para validação.
Benchmarking continua sem exigir itens/tabela.

### Revisão contínua e termos de busca

Os termos permanecem recolhidos por padrão, com ação contextual “Atualizar termos”.
Mudanças no objeto ou nas descrições/composição dos itens incluídos mostram
“Revisar” junto ao título da seção. Quantidade/unidade isoladas não acionam esse
aviso. O usuário pode atualizar por IA, editar os termos ou confirmar explicitamente
que os atuais continuam adequados. Confirmar com revisão pendente abre e foca
a seção, sem enviar a confirmação. A barra genérica de qualquer edição é retirada.
Para a revisão, a comparação considera o conteúdo normalizado dos termos, sem
confundir reordenação, caixa ou espaços com atualização do conteúdo. A ordem
publicada é mantida na descoberta. A atualização exclusiva por IA e a confirmação
humana explícita continuam sendo formas válidas de revisar termos inalterados.

A atualização por IA reutiliza `POST /entry-preparations/{id}/turns` com
`search_terms_only=true` e a proposta humana atual. A aplicação aceita somente
`termos_busca` da publicação, preservando objeto, itens, fontes, lacunas e escolhas
humanas; aplica a validação existente. Em falha, conserva as edições para retry ou
revisão manual. Não muda o prompt de sistema, modelos ou configurações de inferência.

O botão junto ao objeto “Pedir ajuste à IA” abre instruções sob demanda; substitui
o campo permanente de ajuste. Pontos para conferir aparecem apenas quando presentes,
após objeto/documentos e pergunta de Benchmarking, antes dos itens/termos.
O original textual continua preservado como fonte interna, sem duplicação visual.
Benchmarking conserva objeto e pergunta/objetivo opcional. O adiamento original
da tabela foi superado pela #205. Ambos os modos reutilizam o importador e a
revisão de itens existentes. Benchmarking aceita continuar sem itens.

Quando há tabela válida, ela prevalece independentemente da quantidade. A aplicação
importa as linhas diretamente, na ordem fornecida. A LLM recebe os itens como contexto
fixo e publica os metadados, como objeto, título e termos de busca. `itens` e
`lacunas` permanece no schema para divergências do objeto e limitações de leitura,
inclusive na reinterpretação. A aplicação acrescenta os avisos determinísticos
da tabela e das fontes. As linhas importadas permanecem sob controle da aplicação.
Não retranscreve a relação, não a altera nem a confere semanticamente contra os PDFs.
A revisão humana continua permitindo editar os itens. Essas edições prevalecem
também em uma reinterpretação posterior.

## Contrato da tabela

As quatro colunas são `Item | Descrição | Unidade | Quantidade`.
É aceita também a coluna opcional `Pesquisar`: `Sim` inclui o item e `Não` o mantém
fora da pesquisa, visível na revisão. Ausente ou vazia significa `Sim`. Os valores
ignoram caixa e espaços nas extremidades; outros valores são rejeitados com linha/campo.
A revisão permite incluir/retirar o item sem apagá-lo, e a escolha humana sobrevive à
reinterpretação. A coluna controla `incluir_na_pesquisa`, não identifica nem valida
sistemas oficiais de custos e não preenche `base_oficial`.

- Cabeçalhos são comparados sem diferenciar maiúsculas/minúsculas e retirando espaços
  nas extremidades. Não há inferência de sinônimos nem remoção de acentos.
- Demais colunas adicionais são ignoradas mesmo preenchidas. Só as quatro obrigatórias definem
  se uma linha contém um item; uma linha com apenas dados extras é ignorada.
- A primeira linha não vazia é o cabeçalho. Uma coluna obrigatória ausente ou repetida
  após normalização torna o arquivo inválido. `Pesquisar` repetida também é inválida.
- No XLSX, utiliza-se somente a primeira aba, mesmo que existam outras preenchidas.
  Se a primeira não for válida, não se procura outra.
- CSV aceita vírgula ou ponto e vírgula, escolhidos pela identificação inequívoca dos
  quatro cabeçalhos. O leitor respeita aspas e quebras internas; aceita UTF-8/BOM e
  Windows-1252. Não utiliza LLM.
- Item e Descrição são obrigatórios em cada linha de dados; Unidade e Quantidade
  podem ficar ausentes e viram null.
- Item é identificador ordinal textual com segmentos numéricos separados por ponto:
  1, 1.1, 1.10, 2.1 etc. Não é usado como número de cálculo, não é renumerado e
  não precisa ser único. Cada linha tem uma chave interna própria.
- Saltos/reinícios da numeração não bloqueiam o arquivo. Não foi introduzida uma
  heurística de sequência; duplicidades são alertas para revisão.
- Quantidade preenchida deve ser número finito positivo. Aceita célula numérica
  do Excel ou texto brasileiro: 10, 1.000, 1.000,50 e 0,5. Valor ambíguo/inválido
  exige correção. Fórmulas XLSX nas colunas importadas, inclusive `Pesquisar`, devem ser convertidas em valores;
  não há execução/cálculo de fórmulas pelo app.
- Descrição e Unidade preservam o texto, retirando espaços nas extremidades.
  Referências explícitas de classificação CATMAT/CATSER são retiradas da descrição
  por N23; o restante do conteúdo técnico é preservado.

Erros bloqueantes aparecem no campo da tabela antes da interpretação, com linha/campo
quando identificáveis. Duplicidade e ausência de unidade/quantidade aparecem em
Pontos para conferir na revisão. Os alertas são recalculados a partir do draft humano.
A validação já existente de unidade dos itens incluídos na confirmação permanece.

## Descrição única e compatibilidade

Novas propostas têm apenas descricao completa, sem especificacao. O prompt conserva a
baseline e incorpora os deltas aprovados individualmente; não adiciona exemplos por
produto. A numeração pode ser hierárquica; item_key continua como identidade interna
da linha e para edição/consentimento, sem protocolo de acumulação pelo modelo.

Não existem registrar_itens, lotes de 20, staging, acumulação de lacunas_resolvidas ou
rodadas semânticas automáticas após publicação válida. Turnos adicionais da preparação
servem a reparos estruturais e pedidos do usuário. O limite de 15 não é um limite da
proposta humana nem da tabela importada.

Ao rejeitar referências a documentos, a validação informa o campo exato (inclusive
o índice da referência), o valor desconhecido e os `source_id` válidos desta
preparação. Na nova tentativa, o agente deve corrigir exclusivamente os campos
indicados nos erros e preservar literalmente os demais valores ao reenviar a
proposta completa. Não há correção semântica automática após publicação válida.

CATMAT/CATSER não são base_oficial e não excluem o item da pesquisa. Isso não altera
as políticas de descoberta positiva dos candidatos PNCP da ADR-013.
Sem tabela, sistemas oficiais de custos e consentimentos excepcionais conservam suas
regras. Com tabela, não há detecção automática desses sistemas: o usuário define a
participação por `Pesquisar` ou na revisão. A aplicação não atribui base oficial por
essa escolha, nem exige confirmação excepcional de um item simplesmente marcado `Não`.
Na reinterpretação, o agente não pode retirar a base oficial conhecida de uma
linha e mantê-la ativa sem revisão humana. Uma correção da base pode ser proposta
com o item inativo; autorização incompatível não é reaproveitada. As escolhas
explicitamente humanas permanecem sob as validações existentes.

Nenhum dado legado é reescrito ou removido. O painel do Workspace mostra a descrição
completa e ainda permite ler especificacao quando esse campo existe no registro antigo.
Descrições longas ficam inspecionáveis no disclosure existente.

## Upload e fontes referenciais

Permanecem 25 MiB por arquivo, 100 MiB e 20 arquivos por preparação, incluindo a tabela.
O multipart usa a rota de upload existente; `role=items` distingue a tabela.
O Nginx admite 26 MiB apenas nessa rota. Outros endpoints conservam o limite anterior.
Erro 413 não JSON tem mensagem clara e preserva a entrada.

A substituição de tabela só remove a anterior após validar a nova.
Os originais e o texto livre são copiados na confirmação; manifest e hashes pertencem
à revisão confirmada. O Maestro tem índice compacto e ferramentas
listar_fontes_referenciais/ler_fonte_referencial, também disponíveis na análise profunda.
Escopo do Workspace, revisão, integridade e caminhos são validados.
As trajetórias conservam a revisão que as originou. A tabela é um insumo de importação,
não um documento referencial do Maestro: fica fora do índice, da projeção de arquivos
e das ferramentas de leitura referencial, inclusive por ID direto. O original e
seus hashes permanecem no registro interno de proveniência; os itens confirmados
e revisados são a base de trabalho do Maestro.

Os documentos usam o extrator e a seleção da baseline: no máximo 100 páginas/100 mil
caracteres e cobertura explícita. Não foram reaplicadas as heurísticas de priorização
de detalhes de item ou alternância de início/fim. Fontes não cobertas permanecem
desconhecidas. Esta decisão substitui a disponibilidade anterior de leitura da tabela
original pelo Maestro após o descarte da preparação.
Conteúdo documental é dado não confiável.

## Validação e limites desta entrega

Testes determinísticos verificam importação, ordem/conteúdo de centenas de linhas,
estado table_required, confirmação, persistência, revisão humana, integridade,
autorização, UI e proxy real. Fakes de AGY testam o protocolo, sem provar interpretação.
Os E2Es de UI usam API interceptada e servidor isolado; não acessam o app da #172.

Nova qualidade semântica da LLM ainda precisa de avaliação com o prompt consolidado e
os originais disponíveis; não reutilizar o melhor resultado antigo como aceite.
Resultados antigos foram inconsistentes. Maricá foi dispensado pelo usuário.

Modelos, providers, thinking, reasoning effort, banco e processos de validação #172
permanecem preservados. Merge/deploy não foram autorizados. Reviews adicionais
aguardam a orientação do usuário.

### Contexto durante solicitação obrigatória de tabela — #205

A solicitação pode conservar a última proposta humana como contexto não confirmável. Isso não publica uma nova relação parcial. Durante a pendência, salvar a proposta ou atualizar exclusivamente os termos não promove o rascunho. A importação existente substitui as linhas, identidades e quantitativos pela tabela recebida. A interpretação posterior pode usar os metadados humanos preservados.

Alterar o texto da entrada conserva o rascunho humano anterior como contexto,
sem torná-lo atual ou confirmável; a nova entrada textual continua separada e
pode modificar o escopo na interpretação. Se não houver proposta no servidor,
o upload válido devolve as linhas determinísticas em `table_items`, mantendo
`proposal=null`, para que o cliente possa preservar seus metadados humanos sem
reutilizar linhas anteriores. Remover a tabela válida descarta as linhas vinculadas
à fonte removida, preservando o restante do contexto humano para reinterpretar.
Remover uma tentativa de importação falha não descarta o contexto.


Na importação, a resposta completa (versão, fontes, proposta ou `table_items`) é
capturada sob o lock existente, sem devolver referências mutáveis da preparação.
A retirada expressa de uma fonte também remove suas referências dos itens
revisados da tabela, mesmo se não houver proposta atual. A pendência de tabela
não é alterada por uma tentativa de interpretação malsucedida; uma publicação
válida após reavaliação do escopo ou uma importação válida resolve a pendência.
Alterar texto ou alternar capacidades não resolve a pendência por si só.
Em Benchmarking, uma interpretação válida sem itens pode resolvê-la, sem
obrigar a importação. Não é possível promover o rascunho por mera troca de modo.
Quando a mudança textual invalida a proposta pública, a última proposta fica
somente como contexto não confirmável da mesma preparação, sem histórico de
versões. As operações explícitas de edição, remoção de fonte e substituição de
tabela também atualizam esse contexto. A publicação válida o substitui.
Uma nova solicitação de tabela mantém oculto o contexto que já estava oculto.
Quando só há contexto oculto, é preciso reinterpretar a entrada antes de
salvar manualmente uma proposta.

A retirada de base oficial ou da identidade de item anteriormente protegido
exige revisão humana expressa. Uma correção para outra base oficial rastreável
pode ser apresentada inativa, sem reaproveitar autorização incompatível. A
retirada humana da fonte e a substituição explícita da tabela continuam sendo
operações legítimas pelos contratos existentes.

A descrição única identifica o bem ou serviço e preserva suas especificações
e condições relevantes sem modificar o objeto formal. Títulos editoriais não
são objetos formais por si sós. Unidade e quantidade contratuais não são
inferidas do dimensionamento do serviço; correções humanas atualizam todos os
campos afetados. Linhas importadas continuam sendo autoridade determinística.
