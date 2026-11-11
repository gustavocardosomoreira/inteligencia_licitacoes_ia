# #183 — reconstrução seletiva sobre badf72f

Atualizado em 2026-11-09. Branch `codex/issue-183-redesign`.
Contrato: [spec consolidada](home_item_table_preparation_183_spec.md).
Decisões: [P01–P17/N01–N25](home_item_fidelity_183_prompt_review.md).

## Histórico aproveitado e descartado

A branch anterior `codex/issue-183-item-fidelity` permaneceu intacta como evidência.
Não houve rebase/reset/cherry-pick integral; os hunks independentes foram reaplicados
na nova worktree baseada exatamente em badf72f.

| Origem | Destino na reconstrução |
| --- | --- |
| 6244445: Nginx, envelope multipart e 413 não JSON | Reaplicados com os testes de upload |
| 6244445: originais/texto, manifest/hashes, autorização, revisão e ferramentas referenciais | Reaplicados; tabela também permanece consultável após confirmação |
| 6244445: índice do Maestro e vínculo de trajetória à revisão | Reaplicados; índice de outra revisão é omitido quando a trajetória está fixada |
| 6244445: helpers documentais compartilhados | Extração neutra para document_context.py, conservando seleção/cobertura da baseline |
| 6244445: prefer_breadth/prefer_item_details e ordenação por score | Não reaplicados |
| 6244445: dois campos e edição de especificacao | Não reaplicados; novos itens usam descrição única |
| 6244445: lotes, staging, conferências semânticas e auditoria de contagem | Não reaplicados |
| 42bcaa0: acúmulo de lacunas e lacunas_resolvidas | Não reaplicado |
| 7b70cc9: identidade usada para coordenar staging/publicações | Não reaplicado; identidade técnica da baseline permanece para cada linha |
| Diagnóstico local antigo de lacunas_resolvidas | Não reaplicado |
| Correção local antiga de ordem dos trechos | A baseline já renderiza em ordem; sem ranking novo, não é necessário transplantar o patch |
| UI de Pontos para conferir | Reaplicada para ambos os modos e alertas do importador |
| Deltas de prompt | Somente as decisões aprovadas; sem exemplos por produto ou auditorias adicionais |

## Novo código e comportamento

`item_table.py` lê CSV/XLSX deterministicamente e valida as quatro colunas e suas
linhas. Reconhece primeira aba/primeira linha não vazia, caixa/espaços dos cabeçalhos,
colunas extras, numeração hierárquica, quantidades brasileiras, células vazias e
duplicidades. Não interpreta PDFs nem chama IA. Referências explícitas CATMAT/CATSER
são retiradas das novas descrições, sem afetar pesquisa/base oficial.

A rota multipart existente recebe `role=items`; não foi criada outra rota de upload
fora do allowance Nginx. Tabela substituta inválida conserva a anterior; erros ficam
junto ao campo, e remoção da substituta também remove a anterior quando necessário.
Os limites por arquivo e preparação incluem a tabela.

O agente pode solicitar a tabela no cenário complexo por uma saída normal
`table_required`. A UI conserva texto/anexos e retorna ao campo inicial. Quando há
tabela, a ferramenta de publicação expõe somente metadados; o caso de aplicação
acrescenta os itens originais ou o draft humano atual. A LLM não os reescreve nem os
retranscreve. Reparos adicionais são limitados à publicação rejeitada; publicação
válida não dispara novas conferências semânticas.

A proposta nova não contém especificacao e conserva a numeração como identificador
textual, inclusive hierárquico. O schema da leitura de referenciais confirmados foi
separado do schema de criação, mantendo registros históricos com número inteiro,
descrição original e especificacao. Não há migração, recálculo ou reescrita de dados.
O painel continua mostrando a especificação quando ela existe em registros legados.

## Evidência mecânica

- Frontend completo: 413 testes/39 arquivos passaram. Após acrescentar o teste de
  remoção de substituta inválida, os 35 testes da Home passaram (414 testes distintos
  cobertos entre as duas rodadas).
- E2E isolado: 2 passaram, em 320 e 1440 px. APIs interceptadas; servidor Vite próprio
  na porta 5183, sem backend do usuário. Conferidas as capturas de tela.
- Backend completo: 1.384 passaram, 11 skips e uma falha na leitura histórica de
  especificacao pelo schema da proposta nova. A falha revelou a dependência real
  descrita acima e foi corrigida separando os schemas.
- Após a correção: 168 testes afetados passaram, abrangendo preparação, tabela,
  confirmação/fontes, HTTP do Workspace e AGY/Maestro. Não foi repetida a suíte
  completa após essa correção localizada.
- Um teste adicional do schema de leitura passou: preserva integralmente texto e
  especificação legados sem acrescentar especificacao às linhas novas (169 testes
  backend distintos cobertos nas rodadas finais).
- Nginx real → API temporária: passou novamente em 111,42 s na composição atual.
  PDF de 1.104.735 bytes e arquivo de 25 MiB aceitos; excessos por arquivo/corpo e
  limites de 100 MiB/20 arquivos rejeitados corretamente. Contêiner removido ao fim.
- Build, lint, compileall e diff-check passaram; avisos preexistentes permanecem.

A importação de 220 linhas foi exercitada pela API real com SDK fake publicando
apenas metadados. Cada número, descrição e quantidade foi conferido. Isso comprova
a propriedade determinística das linhas, sem alegar capacidade interpretativa da IA.
Também foram exercitados confirmação, descarte da preparação e leitura da tabela
original pelo caso referencial real, com SQLite/armazenamento descartáveis.

## Limites e próximo passo

### Atualização de diagnóstico e correção — 2026-11-10

Os registros abaixo de ausência de inferência/commit descrevem o checkpoint de
2026-11-09. A reconstrução foi salva em `b65c890`; a correção pontual posterior do
feedback de referências e da instrução de nova tentativa fica em commit separado.
Os 131 testes afetados passaram. A avaliação real por Luna e as limitações estão
no [handoff atual](../handoffs/wave2-final-handoff.md): três execuções naturais do
PDF da Marinha preservaram a descrição; no cenário de rejeição induzida, a referência
foi corrigida, mas outros campos também foram reescritos. A instrução de preservação
literal é insuficiente como garantia. Duas tentativas controladas anteriores foram
inválidas por erro no adaptador temporário, não por falha do app.
Não houve merge, push, deploy ou alteração de modelos/providers/thinking/effort.

### Correções selecionadas da revisão — 2026-11-09

As duas revisões independentes terminaram sem subdelegação. O usuário selecionou
Standards P3 e os dois primeiros Spec P2 para correção:

- O glossário passa a definir descrição completa em campo único. A definição de
  especificação foi removida por orientação explícita do usuário.
- As linhas revisadas ficam associadas à tabela durante a preparação, mesmo quando
  alterações no texto ou nos documentos invalidam a proposta. O contexto do agente e
  a publicação usam essas linhas; a extração original fica intacta. A Home também
  conserva as edições locais durante a reinterpretação e tentativas após falha.
  Substituir ou remover a tabela encerra a associação às linhas anteriores.
- A publicação pode conservar mais de 15 itens já presentes no draft humano. Uma
  publicação acima desse limite com novas identidades de item continua rejeitada;
  o limite não impede o usuário de ampliar a proposta manualmente.

Os achados sobre leitura de revisão sucessora legada sem `source_hashes` e formas
adicionais de CATMAT/CATSER permanecem pendentes, fora da correção selecionada.
Nenhuma redação de prompt ou configuração de modelo/provider foi alterada nesta rodada.
Validação desta correção: 126 testes backend de tabela/preparação/API do Workspace
e 38 testes da Home passaram; build, lint e diff-check aprovados, com os avisos
preexistentes. Os testes exercitam o ciclo de edição, invalidação, nova interpretação
e troca/remoção da tabela; não representam avaliação semântica de uma LLM real.

Não houve nova inferência real nesta reconstrução. A classificação pela LLM e a
fidelidade no cenário simples ainda precisam de avaliação com originais disponíveis
após a revisão do prompt consolidado. As execuções anteriores foram inconsistentes
e não são aceite da nova composição. Maricá foi dispensado pelo usuário.

Reviews adicionais aguardam instruções do usuário. Não houve commit, push, merge
ou deploy nesta rodada. Modelos/providers/thinking/effort, app,
banco e processos usados na validação #172 não foram alterados.
