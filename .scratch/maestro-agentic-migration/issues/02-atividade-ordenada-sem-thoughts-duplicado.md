# 02: Exibir etapas de atividade ordenadas e remover o cache duplicado de pensamentos

- **Source ID:** T04
- **Blocked by:** [01: Reconciliar a base e preservar as garantias de execução](01-base-e-lifecycle.md)
- **Status:** fix-implemented-awaiting-review (P2 corrigido; REVIEW/aceite ainda pendentes)
- **Mode:** principal
**Execution authorization:** até quatro subagentes 5.6 Sol Web Alto em tickets desbloqueados sob [regras de execução](../ORCHESTRATION.md); informar e parar após cada IMPLEMENT/REVIEW/FIX para orientação humana

**What to build:** Na conversa em execução, representar texto A, chamada de ferramenta e texto B como etapas distintas na ordem recebida. Eliminar o estado derivado duplicado de pensamentos sem perder o histórico, o modo verboso ou a inspeção de subagentes.

## Contexto e autoridade

Este ticket é uma fatia do plano de simplificação AGY/assistant-ui/UX do Maestro.
Leia o [contrato e índice local](../spec.md) e a [spec canônica](../../../docs/architecture/maestro_agentic_architecture_audit_spec.md),
especialmente §§11.2 e 13. A [análise de ordem por bug](../../../docs/research/2026-11-24-maestro-bugfix-simplification-order-review.md)
separa prioridade de ferramentas de dependências técnicas. Não reabrir auditoria ampla para executar esta fatia;
revalidar somente estado da branch, interfaces e fatos relevantes ao ticket.

**Regra confirmada pelo usuário:** preservar o que o app já oferece é a preferência. Se isso impedir
uma simplificação com ganho concreto de biblioteca/manutenção, apresentar a capacidade afetada, o benefício
e a alternativa ao usuário e aguardar a decisão antes da perda funcional. Essa exceção não autoriza retirada automática.
Preservar dados/histórico/elevador; não atribuir a fixtures a validação de um workspace real não examinado.

## Escopo

Uma fatia completa do Step/evento público ao mapper e à renderização, com backend e frontend coordenados. Remover o acumulador global e o agrupamento por trajetória inteira quando eles apagam fronteiras reais, além dos setters/hidratações redundantes do cache do thread. Preservar a projeção segura; não inventar fronteiras que o upstream não forneceu.

## Contratos preservados

- IDs públicos, ordem, estados e correlação interna do SDK permanecem consistentes.
- Texto legado efetivamente persistido, resumos, modo verboso e estado específico útil do child inspector permanecem disponíveis.
- A UI não executa novamente ferramentas já executadas pelo provider; payload interno não vira informação pública.
- Não criar uma nova obrigação de persistir reasoning que hoje só existe durante o streaming.

## Acceptance criteria

- [x] Um cenário A → ferramenta → B com textos/IDs distintos produz partes distintas, na mesma ordem, pela interface pública.
- [x] O cache derivado de pensamentos do thread e as rotas redundantes de hidratação foram removidos.
- [x] Reabrir fixtures antigas preserva o que realmente foi salvo; não há exclusão de coluna, registro ou história.
- [x] A inspeção de child verified/unverified e o modo verboso mantêm paridade funcional.
- [x] Nenhuma alteração de contrato das ferramentas de domínio foi incorporada.

## Testes pela interface

Testar o stream/projeção pública e as mensagens do runtime consumidas pela UI, com fixtures de protocolo. RED para a mistura de segmentos, caracterização verde para histórico/child/verbose e ausência de payload privado. Prova de provider só é necessária se for alterado o fallback específico de reasoning, o que não é requisito deste ticket.

TDD para defeitos/comportamentos novos: um RED real e uma mudança mínima por vez.
Refactor/reconciliação: caracterização/paridade verde antes de trocar o mecanismo, sem RED artificial.
Usar as interfaces observáveis descritas neste ticket; uma seam nova ou mudança material de contrato
precisa ser explicitada antes de criar testes sobre ela. Na execução autorizada, concluir com revisão
de Spec e Standards antes de considerar o ticket entregue. Nenhum teste/implementação é executado nesta publicação.

## Checkpoints e retomada

1. Caracterizar história, child e projeção segura; reproduzir a mistura de segmentos.
2. Corrigir a segmentação na origem e no adapter como uma única fatia verificável.
3. Remover o cache redundante mantendo os mesmos contratos.

Registrar evidências, limites e ponto de retomada no próprio ticket quando houver execução autorizada.
Verificar a documentação do contrato entregue conforme [critério comum codebase-design](../ORCHESTRATION.md#documentação-e-codebase-design): atualizar o existente se necessário, ou registrar dispensa justificada.
Cada checkpoint mantém o caminho ativo coerente; a existência de múltiplos agentes não justifica ativação parcial.

## Fallback

Sem fronteira upstream comprovável, apresentar somente a informação que existe e manter o fallback atual do provider. Se paridade exigir perda funcional, apresentar a troca ao usuário antes da retirada.

## Limites de execução

- Esta publicação só prepara o trabalho: não autoriza implementação, commit/push/merge/deploy, DB/Railway ou chamadas pagas.
- Não alterar contratos consultivos/de análise, criar ferramentas ou reorganizar descrições; isso pertence à frente original.
- Regra vigente: até quatro subagentes 5.6 Sol Web Alto em tickets desbloqueados, com write sets seguros e informação após cada etapa. Nenhum subagente abre outros.
- Preservar patch, snapshots, ledger, referências múltiplas, HITL e trabalho alheio. Não reescrever main.

## IMPLEMENT — 2026-11-25

Somente IMPLEMENT autorizado nesta rodada, com fallback humano 6.1 Sol Extra High;
modelo/effort efetivos confirmados. Base fixa `0b3cc3a2223f8f820c7bfcd3d995780177abc2e1`,
branch/worktree exigidos. Revisão independente e aceite do ticket continuam pendentes;
nenhuma REVIEW/FIX posterior ou outro ticket iniciado.

- Fatia entregue: Steps/eventos públicos → SSE com envelopes por segmento → partes
  identificadas no adapter → renderização A/ferramenta/B. Deltas compartilham somente
  seu segmento; snapshots substituem somente seu próprio trecho. Sem Step ID, somente
  uma fronteira real de ferramenta da mesma trajetória encerra o trecho atual.
- Removidos cache derivado `thread.thoughts`, setters e hidratações redundantes.
  Legado salvo permanece nas mensagens; summaries/identidades/status na activity;
  estado próprio do child inspector preservado. Sem migração/schema/remoção de dados.
- RED reais e caracterização verde, comandos e limites em
  [02-implement-sol61-xhigh-progress](../runs/02-implement-sol61-xhigh-progress.md).
- Frontend completo: **474 passed / 41 arquivos**; build/lint e teste isolado da ordem
  renderizada aprovados. Backend pertinente: **100 passed, 9 skipped, 1 failed**;
  falha `partial_answer[exception]` reproduzida carregando o módulo imutável da base
  `0b3cc3a`: ExceptionGroup do transporte em vez do RuntimeError esperado pelo teste.
- Documentação proporcional: docstrings do endpoint/snapshot atualizadas para identidade,
  ordem e persistência; contrato canônico r9 §§11.2/13 já exige precisamente o entregue,
  sem nova seam/responsabilidade/configuração. Nenhuma spec/ADR adicional necessária.
  Índices/spec/status globais geridos pela principal não foram editados.
- Sem tools de domínio/fallback de provider alterados, execução duplicada no browser,
  reasoning novo persistido, acesso ao DB/histórico real do usuário, Railway, provider
  pago, push, merge ou deploy. Fixtures não comprovam integridade do elevador real.

Retomada: principal avalia este IMPLEMENT e decide eventual REVIEW; não liberar
dependentes automaticamente. Evidências finais/commit no progresso próprio.

Commit IMPLEMENT: `5d54055` (seis arquivos de código/testes, pai direto `0b3cc3a`).
Mypy focal: os mesmos 12 erros na base fixa e no atual, nenhum novo na fatia.
Ticket/progresso locais; documentação/scratch preexistentes fora do commit.

## T04 REVIEW concluída — aguardando orientação para eventual FIX

Banach concluiu `runs/02-review-sol56.md`: SPEC **1 P2**, STANDARDS **0**.
Conferiu segmentação A/tool/B, delta/snapshot, legado/verbose/child e projeção segura;
backend2, adapter11 e renderização1 focais aprovados. Sem código alterado ou nova prova real.
P2: `step_id` serializa identidade SDK (`agy:...`) publicamente, contrário a r9 §11.2.2;
comportamento já existia na base, mas novo teste o afirma. Principal conferiu contrato/SSE/
serialização e uso de `activity_id` na UI. Não é regressão de segmentação nem prova de
exposição de conteúdo privado. Julgamento: desvio contratual procedente de acoplamento,
correção pontual recomendada na fronteira pública antes da integração, preservando IDs internos
para correlação e usando identidade do app. Não criar novo estado/serviço nem remover IDs
às cegas: preservar compatibilidade/merge da hidratação; T05 toca essa área em seu checkout.
Aguardar orientação para FIX; nenhum fix/re-review/integracao iniciado; T04 não declarado aceito.
Banach encerrado após consumir resultado. T05/T08/T10 continuam com atividade real recente
confirmada via read_thread, não por timeout: T05 já altera/testa paginação; T08 estuda fechamento;
T10 prepara prova pinada. Sem novos agentes. T11 segue encerrado por capacidade.

## T04 FIX concluído — 2026-11-25

O P2 de contrato foi corrigido na fronteira pública. `step_id` permanece na atividade
persistida como chave interna de correlação, mas não é serializado no SSE nem no GET
de activity. O SSE usa `activity_id`; o GET usa `id` da mesma linha de domínio.
`public_agent_event_payload` também deixa de incluir `step_id` em tool_call/tool_result,
cobrindo o caminho compatível que reutiliza esse helper.

O adapter consolida eventos pelo ID de activity compartilhado entre stream e reload.
Conclusão de tool atualiza a mesma activity; chamadas distintas da mesma ferramenta,
com IDs próprios, permanecem separadas. A caracterização cobre deltas de reasoning,
snapshot, ordem A/tool/B e duas chamadas iguais sem `step_id` público. IDs de trajetória,
atribuição child verified/unverified, allowlist, HITL, modo verboso e `providerExecuted`
permanecem nos caminhos existentes.

RED/GREEN e checks completos em [progresso do FIX](../runs/02-fix-public-ids-sol56-progress.md).
Nenhuma migração/schema, alteração de ID persistido, reescrita de histórico ou persistência
nova de reasoning. A spec canônica r9 §§11.2.2/13 já descreve este contrato; docstrings
dos serializers e este ticket registram a fronteira, sem nova spec/ADR.

**Integração coordenada com T05:** T05 também toca serializer/adapter em checkout isolado.
Ao integrar, preservar estas superfícies: `serialize_activity` publica `id` sem `step_id`;
SSE publica `activity_id` sem `step_id`; `hydrateWorkspaceTurnActivity` e `updateThreadActivity`
usam a identidade de activity para reconciliar live/reload e deduplicar tool_call/tool_result.
Não copiar nem integrar o patch T05 nesta etapa.

FIX encerrado com commit próprio. REVIEW, aceite, integração e qualquer ticket seguinte
continuam pendentes de orientação humana.
