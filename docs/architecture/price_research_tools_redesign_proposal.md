# Proposta: ferramentas de Pesquisa de Preços com admissão independente da inferência

`status`: **ENTREGUE — HISTÓRICO DA PROPOSTA APROVADA**

`closed`: 2026-11-13

`date`: 2026-11-12

Implementada em `b5364b4`, integrada à main por `66744ec` e exercitada no
Railway DEV em 2026-11-13. O usuário confirmou o funcionamento no Workspace;
a discussão sobre qualidade do resultado permanece pendente. A
[ADR-005](../adr/ADR-005-deep-module-extraction-evidence-verification.md) e as
specs ativas definem o contrato vigente. Este documento preserva a proposta
original e seus critérios; verbos no futuro e a sequência abaixo são históricos.
O [handoff atual](../handoffs/wave2-final-handoff.md) distingue validação local,
execução real e limites do aceite.

## 1. Problema demonstrado e limite da conclusão

A falha de extração foi observada em `extrair_tabela_de_precos`, não na operação
de interpretação de `ler_documento`: esta já devolve fonte sem chamar LLM.
O turno DEV `0aac121c00a64badaa582e7236962d6d` terminou pedindo direção, sem
observações novas. Seus logs registraram 11 deadlines locais de aproximadamente
30 segundos, um 503 do provider e rejeição de `unidade: null` no schema da
extração. A resposta bruta da inferência interna não foi preservada, portanto
não há prova de por que a LLM deixou a unidade nula.

O caso 5347/`contrato__4` falhou apesar de possuir somente 1.914 caracteres de OCR,
com os cabeçalhos e valores preservados. Falta de RAG ou excesso de texto não
explica esse caso. Uma tentativa posterior associou valores de outra fonte ao
mesmo candidato; sua origem não foi isolada e nada foi persistido por ela.
[Evidência e limites](../research/2026-11-12-maestro-failure-policy-and-score-contract.md).

O acoplamento de código é verificável: a ferramenta exposta para criar preços
documentais passa obrigatoriamente por `_extract_price_table_deep`. O Maestro e
o filho não dispõem de uma operação equivalente que admita os fatos que eles
próprios já interpretaram. O filho recebe o mesmo extrator e herda o problema.
`comparar_candidato` é outra ferramenta com inferência interna, mas não houve
evento de comparabilidade na última execução; não é uma segunda falha comprovada.

**Justificativa arquitetural:** retirar a inferência obrigatória do caminho de
admissão elimina esse acoplamento e concentra a interpretação no runtime AGY.
Isso não demonstra que toda ferramenta com LLM seja incorreta nem que provider
indisponível, erro semântico ou toda falha anterior desaparecerá.

## 2. Decisão recomendada

Substituir as duas ferramentas de inferência `extrair_tabela_de_precos` e
`comparar_candidato` no catálogo da Pesquisa de Preços por duas operações:
`registrar_observacao_preco` e `consultar_pesquisa_precos`.

Manter e completar `ler_documento`, `registrar_comparabilidade_preco`,
`transformar_base_preco` e `gerar_relatorio_art23`. As buscas continuam podendo
persistir candidatos: não se impõe que toda ferramenta seja somente leitura.
O critério é separar interpretação probabilística das operações de fonte,
admissão, avaliação persistida e cálculo.

```mermaid
flowchart TD
    M[Maestro no AGY] --> L[ler_documento: fonte com referências]
    M --> C[Filho nativo AGY quando necessário]
    C --> L
    M --> A[registrar_observacao_preco]
    C --> A
    L --> S[Snapshot da fonte em Procurement]
    S --> A
    A --> O[PriceObservation em Price Research]
    M --> Q[consultar_pesquisa_precos]
    Q --> O
    M --> V[registrar_comparabilidade_preco por item alvo]
    C --> V
    O --> V
    V --> T[transformar_base_preco quando necessário]
    V --> R[População canônica e relatório]
    T --> R
```

Não haverá uma ferramenta que crie seu próprio agente ou um novo loop de
orquestração. A delegação usa `deep-document-analysis` e o ciclo nativo já
existente. Perguntas pontuais continuam no principal; múltiplos documentos,
reconciliação, especialização ou risco de contexto podem justificar um filho.
Não há filho obrigatório por PDF ou por candidato.

## 3. Interface de cada ferramenta afetada

### `ler_documento`: manter e completar o acesso à fonte

Entrada: candidato e arquivo canônicos; seleção opcional por páginas, cursor ou
busca literal. As seleções são tipadas e mutuamente exclusivas. `pergunta` pode
permanecer como compatibilidade/hint, sem prometer resposta gerada por LLM.

Saída `DocumentoLido`:

- `source_ref`: referência resolvida pelo servidor para candidato, documento e
  versão lida; inclui membro de arquivo compactado quando aplicável;
- trechos com `passage_id`, texto e página/offset quando comprovados;
- cobertura de extração e de leitura separadas, partes pendentes e `next_cursor`;
- estado explícito de fonte ilegível/indisponível, sem interpretá-lo como ausência
  de preço.

O snapshot textual é persistido no armazenamento documental existente e vinculado
ao hash da versão; não depende apenas do cache em memória ou da conversa. Uma
nova leitura pode reutilizá-lo depois de reinício/compactação. A fonte publicada
alterada não substitui silenciosamente a versão que sustenta um fato anterior.

Reutilizar extração, OCR, paginação e armazenamento existentes. Completar seleção
retomável dos trechos já extraídos e leitura de faixas ainda pendentes; busca
literal só declara cobertura sobre o texto realmente processado. Preservar
cabeçalhos e vizinhança das tabelas. Não habilitar RAG/NotebookLM nem diminuir
contexto por outro número arbitrário. Os limites técnicos continuam explícitos;
não exigem enviar o documento inteiro ao principal.

### `registrar_observacao_preco`: nova operação, sem inferência

Interface ilustrativa:

```python
registrar_observacao_preco(
    source_ref: str,
    observacao: PriceObservationProposal,
) -> ObservationAdmissionResult
```

`PriceObservationProposal` usa os campos canônicos existentes: `item_key`,
`observation_level`, `description`, `quantity`, `unit`, `unit_price`,
`total_price`, `price_basis` e referências aos trechos de suporte. `price_basis`
é enum explícito `homologated | estimated`; `winning_bid` não é aceito por acaso.
Campos desconhecidos admitem null no argumento; não recebem quantidade 1, preço
zero ou unidade UN como preenchimento. Os trechos devem sustentar preço e base
comercial, podendo incluir cabeçalho e condições em referências separadas.

O servidor resolve `source_ref` no Workspace e na versão documental autorizados,
materializa a citação a partir dos trechos armazenados e usa a interface única
de verificação. O modelo não fornece caminho de arquivo, estado `verified`, autor
ou uma identidade de fonte diferente da referência resolvida.

Price Research valida tipos, números, campos necessários, escopo e regras de
admissão; chama os casos de evidência existentes. O ID idempotente é calculado
pelo servidor sobre fonte/versão e proposta canônica, sem depender da redação
do resumo ou da revisão que motivou a descoberta. Repetir a mesma admissão
retorna o mesmo `observation_id`, inclusive após reinício. Proposta diferente não
é reapresentada silenciosamente como se fosse o resultado antigo; fatos prévios
são preservados, e eventual conflito fica visível para reconciliação.

Uma chamada admite **uma observação**, para que uma linha incompleta não descarte
as demais. O AGY pode emitir várias chamadas no mesmo passo. Não há novo lote de
inferência, catálogo de rascunhos ou segunda base de evidência.

Resultados:

- `recorded | already_recorded`: ID real e projeção compacta do fato;
- `needs_more_evidence`: campos/trechos faltantes, sem criar PriceObservation;
- `rejected`: motivo tipado, como referência de outra fonte;
- `source_changed | source_unavailable`: preservar progresso e reler/retomar
  conforme o caso.

Tentativas incompletas permanecem no progresso/auditoria já existentes; o agente
pode buscar o cabeçalho ou outra página e reapresentar a proposta. Um problema
de dado não consome retries de provider nem abre circuito global. Referências
válidas provam a localização do suporte, não toda a interpretação semântica:
associar uma cifra a uma coluna/unidade errada continua sendo alvo de evals.

### `registrar_comparabilidade_preco`: manter como caminho único de comparação

Recebe `observation_id`, revisão ativa, `reference_target_key`, `score_percent`
(0–100), justificativa, dimensões, diferenças e relação de base. A relação
`same_basis | derived_from_global | converted_basis | unclear` e a compreensão
da unidade precisam ser decisões explícitas, não defaults permissivos.

O backend confere vínculo com o item alvo e deriva elegibilidade com a política
existente. O modelo não pode promover evidência nem declarar uma transformação
convertida aceita pelo usuário. Score alto não supera base/unidade não resolvidas.
Uma nota 0.90 continua significando 0,90%; não será multiplicada por heurística.

`comparar_candidato` sai desse catálogo: seu score geral e `usable_item_filter`
não são uma segunda amostra estatística. Análises gerais e dados históricos
permanecem acessíveis, mas não se tornam PriceObservations ou comparabilidade
canônica por conversão implícita.

### `consultar_pesquisa_precos`: nova leitura compacta do estado real

Entrada: revisão/item alvo e filtros opcionais por candidato, observação ou cursor.
Compor os casos existentes de leitura de observações, avaliações, transformações
e `collection_status`, acrescentando paginação/projeção compacta no adapter.

Retornar IDs reutilizáveis, preço observado, fonte, avaliação atual, estado de
transformação, quantidades elegíveis, meta/mínimo e lacunas. O resumo pode cobrir
todos os itens, mas as observações detalhadas são paginadas e filtradas. Não
reenviar todo o OCR, histórico de avaliações ou milhares de linhas ao Maestro.
O filho recebe o mesmo leitor restrito ao escopo da sua trajetória.
Incluir o item alvo confirmado com descrição/especificação, unidade, quantidade
e participação na pesquisa, emitindo sua chave no servidor. Principal e filho
interpretam contra essa necessidade; não recebem somente um ID sem contexto.

Isso permite retomar outra conversa sem reextrair os mesmos documentos, sem
inventar IDs e sem usar `extracoes_json` como um ledger concorrente.

### `transformar_base_preco`: preservar a aritmética e o aceite existentes

Continua recebendo observação/avaliação, relação, bases, operandos e evidências.
Reusar as referências de fonte para localizar os operandos e a verificação única.
A conta continua no backend. O valor coletado nunca é sobrescrito pelo calculado.
`converted_basis` mantém o aceite explícito já estabelecido pela ADR-012/#166.

### `gerar_relatorio_art23`: preservar cálculo; completar escopo e resultado

Consumir a população canônica por item alvo/revisão, a mesma usada pela consulta,
tela e exportação. Quantidade pesquisada vem do item confirmado; não é uma
quantidade escolhida silenciosamente pelo modelo. O estado de expansão comprovado
vem da coordenação/busca, não apenas de um booleano afirmado pela LLM.

Devolver a projeção de trabalho e o resultado de domínio: meta atingida, mínimo
com limitação ou amostra insuficiente, sempre com exclusões, unidades e fontes.
Três ou quatro observações seguem a limitação da política; menos de três não
são apresentadas como uma pesquisa bem-sucedida. A narrativa não redefine esses
resultados. O relatório de trabalho não obriga congelamento da amostra.

`ReportService` também possui inferência para síntese/parecer e já oferece
fallback. Ela fica fora do caminho de criação dos preços: texto auxiliar não
pode impedir a entrega da tabela nem alegar suficiência/exequibilidade que o
estado canônico não sustenta. Auditar essa projeção faz parte do aceite final;
não se atribui a ela a falha observada na extração.

## 4. Lacuna de vínculo com o item pesquisado

No código inspecionado, `PriceComparabilityAssessment` associa observação à
revisão, mas não tem chave explícita do item do referencial. `item_key` pertence
ao item/lote da **fonte**. As consultas/populações atuais também não recebem
esse alvo. Isso não demonstra uma causa da falha dos elevadores, mas impede
prometer uma arquitetura completa para pesquisas com vários itens distintos.

Adicionar `reference_target_key` à avaliação e carregá-la nas consultas, montagem
de população, transformações por assessment e snapshots novos de relatório.
O servidor emite as chaves a partir dos itens da revisão imutável, preservando
duplicidades e itens não participantes da pesquisa. Se não houver ID no snapshot,
usar uma chave de posição estável **dentro daquela revisão**, não descrição livre.
É um vínculo de comparabilidade, não um campo referencial da PriceObservation.
O alvo pode ser um item independente ou o conjunto quando o referencial
confirmado exigir avaliação integrada. Nesse último caso, o servidor emite a
chave do escopo integrado, sem deixar o modelo misturar itens arbitrariamente
ou impor separação item a item onde o objeto exige comparação do conjunto.

Migração aditiva: avaliações antigas sem vínculo não são distribuídas entre
itens nem têm scores/valores reescritos. Permanecem históricas e podem ser
reavaliadas com os mesmos observation_ids. Relatórios congelados antigos são
preservados. A meta de um item não é preenchida com preços de outro objeto.

## 5. Mapa completo do catálogo

| Ferramenta/área | Destino na proposta |
| --- | --- |
| `extrair_tabela_de_precos` | Retirar do catálogo de Pesquisa de Preços; substituir leitura + interpretação AGY + registro explícito. Remover a inferência antiga após migrar os callers. |
| `comparar_candidato` | Retirar desse catálogo; comparação válida para a amostra passa pela observação/item alvo. Preservar análises históricas e migrar callers suportados antes de retirar implementação. |
| `ler_documento` | Completar paginação/seleção e referências de fonte; manter sem LLM. |
| `registrar_observacao_preco` | Nova admissão restrita, idempotente e sem LLM. |
| `registrar_comparabilidade_preco` | Manter; tornar alvo e decisões semânticas explícitos. |
| `consultar_pesquisa_precos` | Nova consulta compacta do estado canônico e lacunas por item. |
| `transformar_base_preco` | Manter contratos da #166; integrar referências compartilhadas. |
| `gerar_relatorio_art23` | Manter população/cálculo; levar item alvo e estado real até a apresentação. |
| `listar_candidatos`, `obter_detalhes_candidato` | Preservar seleção, catálogo de arquivos e projeções limitadas. |
| `buscar_pncp`, `buscar_evidencias_preco` | Preservar aquisição, deduplicação, persistência e política de expansão; conectar a contagem ao item alvo. |
| `listar_fontes_referenciais`, `ler_fonte_referencial` | Preservar leitura e proveniência. |
| `salvar_analise`, `salvar_aprendizado`, `destacar_candidato` | Preservar suas responsabilidades; não admitir preços por esses atalhos. |
| Preparar/registrar cobertura e registrar síntese | Preservar Investigation e Findings; consumir IDs admitidos/avaliações do alvo correto. |
| Subagente e skill da Pesquisa de Preços | Atualizar catálogo e instruções para exatamente o mesmo fluxo canônico. |

Não se refazem ferramentas que já possuem responsabilidade adequada. O conjunto
substitui duas ferramentas por duas; não cria MCP, RAG, outro SDK ou ResearchEngine.

## 6. Execução completa, contexto e falhas

1. Maestro consulta o estado já persistido e identifica itens com lacunas.
2. Seleciona candidatos/fontes; usa leitura delimitada ou delegação nativa.
3. O intérprete lê cabeçalhos/condições necessários e propõe fatos observados.
4. A admissão retorna ID real ou pendência tipada; fatos válidos já gravados são
   preservados se outro candidato/documento falhar.
5. Principal ou filho registra comparabilidade para o item alvo, executando
   transformações apenas quando justificadas. O filho devolve IDs e limitações,
   sem despejar todos os documentos no principal.
6. Maestro verifica a contagem canônica e expande segundo a política existente.
   Falta de fonte legível não significa ausência de preço no documento inteiro.
7. Ao atingir a meta, ou o mínimo com limitação permitida, produz o relatório.
   Se esgotar caminhos autorizados abaixo do mínimo, informa a limitação e a
   decisão necessária. Uma falha operacional de provider não vira pergunta
   semântica ao usuário nem autoriza inventar evidência.

Toda interpretação passa pelo streaming AGY/Router já existente, cujo deadline
acompanha inatividade/progresso. Isso retira o prazo total fixo da chamada
síncrona escondida no extrator; não aumenta a configuração de timeout e não
resolve um provider que não entrega progresso ou retorna 429/503.
Router continua dono de fallback/circuito/telemetria, com o patch de classificação
de deadlines locais preservado. Não adicionar retries na ferramenta e mais um
loop externo. Repetir leitura paginada ou registro corrigido é trabalho distinto;
repetir a mesma falha sem informação nova não é recuperação.

AGY continua dono de conversa e compactação. Snapshot, preços e avaliações
persistidos permitem retomada fora da memória do modelo. Nenhuma transação fica
aberta durante download/OCR/inferência; cada escrita revalida escopo/contexto.
Atividade pública mostra etapa, fonte e erro tipado, não OCR completo ou raciocínio
privado. Conclusão do turno continua distinta da suficiência da pesquisa; não
criar outro estado global concorrente para o SDK.

## 7. Exemplo que o desenho deve resolver

Na fonte 5347, o observado é R$3.200 pelo serviço mensal dos dois elevadores,
R$38.400 anuais e R$96.000 por 30 meses. O intérprete deve preservar a base
conjunta; não apresentar R$3.200 como preço por elevador, nem registrar R$1.600
como valor literalmente coletado. Se a decomposição for semanticamente válida
para o alvo, R$1.600 deve surgir separadamente de uma transformação R$3.200/2,
com suporte para ambos os operandos. Se a base permanecer incerta, fica pendente
ou inelegível sem descartar outros preços.

Uma referência pertencente a 5347 não pode resolver trechos de outra contratação.
Valores R$280/R$385 associados àquela referência são contraexemplo obrigatório
nos evals. Verificar a pertença do trecho é determinístico; a fidelidade semântica
dos campos ao trecho também precisa ser medida, sem prometer que um hash a prova.

## 8. #167, ADRs e critérios de aceite

A #167 continua sendo a avaliação do verificador de citações. Incluir nos evals
a opção de citações materializadas por referências, comparando-a ao placeholder
atual e às estratégias já previstas. Não reintroduzir chamadas LLM de recuperação
obrigatórias ou regras fuzzy sem evidência. Não declarar o problema mais amplo
de associação semântica de números resolvido pela #167, cujo escopo o exclui.
A #165 é o tracker de evals contínuos; #62 não é dependência deste desenho.

A especificação de cobertura dizia que a correspondência literal era obrigatória,
em conflito com a ADR-005 e o verificador executado. Esse parágrafo foi alinhado
ao contrato atual, sem alterar código. A proposta de referências de fonte acima
continua distinta dessa correção documental e depende da revisão arquitetural.

Para implementar, revisar explicitamente a ADR-005: o módulo profundo passa a
encapsular acesso/verificação/admissão, sem impor uma segunda inferência. Preservar
ADRs 006/009 (orquestração), 010 (referencial), 012/#166 (evidência/transformação)
e 014 (módulos existentes). Atualizar glossário, specs de leitura/cobertura, skill,
catálogos do principal/filho e as projeções/exports afetadas na mesma entrega.

Critérios originais da proposta (a evidência de execução e seus limites estão no handoff):

- Contratos reais de ferramenta AGY: schema tipado, null legítimo, erros acionáveis
  e ausência de chamadas LLM dentro de fonte/admissão/comparabilidade/cálculo.
- Fonte real curta de 5347: extrair corretamente preço e base comercial, obter
  observation_id e avaliar o alvo sem a inferência síncrona antiga.
- Referência de outro documento/Workspace ou versão incompatível: rejeitar sem
  admitir um preço na fonte errada.
- Linha incompleta e outra completa: só a completa gera observação; recuperação
  do cabeçalho pode completar a outra sem reextrair tudo.
- Mesma admissão após retry/restart: mesmo ID, sem duplicação de amostra. Mudança
  de referencial não duplica o fato nem reaproveita avaliação como se fosse atual.
- Preço mensal conjunto, global, derivado e convertido: valores/contas corretos,
  origem preservada e aceite de conversão respeitado.
- Dois itens diferentes: avaliações e amostras separadas; atingir a meta em um
  não conclui o outro. Score 90 é 90%, sem reparo heurístico de históricos 0.90.
- Progresso de streaming além de 30 s: continuar no caminho AGY; inatividade/429/503
  preservam trabalho e encerram/retomam conforme o contrato operacional existente.
- Retomada em nova conversa/compactação: consultar estado e reutilizar preços,
  sem depender da lembrança dos documentos pelo modelo.
- Pesquisa completa via frontend DEV, no modelo armazenado autorizado, sem
  redeploy/restart no turno: preços corretos, avaliações, população e relatório
  coerentes. Três/quatro e amostra insuficiente devem mostrar o estado verdadeiro.

## 9. Ordem de implementação proposta

Após discutir/aprovar o desenho: (1) alinhar ADR/contratos; (2) adicionar referências
de leitura e admissão reutilizando Procurement/Price Research; (3) completar o
vínculo com item alvo e consulta/população; (4) migrar simultaneamente catálogo,
skill e filho, retirando as inferências antigas desse fluxo; (5) validar casos
focados e evals antes do teste completo no DEV. Não deixar os dois fluxos
concorrentes no prompt nem fazer merge indiscriminado dos patches candidatos.

Os patches posteriores à RAM mantêm os limites de validação registrados. A
tolerância a unidade nula será absorvida pelo contrato de pendência, não vendida
como recuperação da unidade; o score explícito e a distinção de deadline local
continuam úteis. Nenhum patch se torna comprovado para a pesquisa inteira pela
aprovação desta arquitetura. Esta etapa não modifica código, dados, providers,
configuração, credenciais ou deployments.
