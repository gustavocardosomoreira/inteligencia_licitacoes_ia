# 03: Carregar atividades de conversas longas sem perda silenciosa

**Source ID:** T05
**Blocked by:** [01: Reconciliar a base e preservar as garantias de execução](01-base-e-lifecycle.md)
**Status:** FIX concluído; REVIEW/integração pendentes
**Mode:** principal
**Execution authorization:** em 2026-11-25, FIX limitado ao P2 de checkpoint HITL legado e ao P3 de mapa single-flight duplicado, em GPT-5.6 Sol Web High; sem subagentes, desempate por ID ou avanço para outra etapa.

**What to build:** Permitir consultar o histórico de turnos e atividades por continuação explícita, sem apresentar a primeira página como histórico completo. Atividades antigas sem associação completa a um turno devem continuar visíveis.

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

Paginação aditiva de turnos/activity do endpoint até a hidratação da conversa, com cursor estável/opaco e merge idempotente. Corrigir a posição de activity órfã usando relações e ordem duráveis quando existirem, sem inventar cronologia. Não paginar mensagens apenas por simetria nem introduzir outro owner do histórico.

## Contratos preservados

- História antiga e statuses partial/stopped/no-answer permanecem disponíveis.
- Safe metadata, HITL e child verified/unverified são preservados.
- Não migrar, apagar ou sintetizar registros para facilitar a paginação.

## Acceptance criteria

- [ ] Mais de uma página é carregada com ordem estável, sem perda, duplicata ou reordenação.
- [ ] A UI identifica continuação pendente e não chama uma página limitada de histórico completo.
- [ ] Repetir a hidratação é idempotente e convive corretamente com atividade chegando ao vivo.
- [ ] Activity órfã permanece visível, inclusive quando não há parent confiável.
- [ ] Cursor inválido ou falha de página não apaga o histórico já carregado.

## Testes pela interface

Exercitar a interface HTTP de leitura e a hidratação do runtime com fixtures multi-page read-only. RED para truncamento/duplicação reais; caracterizar os estados legados. Uma fixture equivalente ao elevador é evidência representativa, não prova de integridade daquele workspace real.

TDD para defeitos/comportamentos novos: um RED real e uma mudança mínima por vez.
Refactor/reconciliação: caracterização/paridade verde antes de trocar o mecanismo, sem RED artificial.
Usar as interfaces observáveis descritas neste ticket; uma seam nova ou mudança material de contrato
precisa ser explicitada antes de criar testes sobre ela. Na execução autorizada, concluir com revisão
de Spec e Standards antes de considerar o ticket entregue. Nenhum teste/implementação é executado nesta publicação.

## Checkpoints e retomada

1. Reproduzir limite e ordenar fixtures de referência.
2. Implementar continuação do endpoint até a UI e merge/dedupe.
3. Verificar repetição, falha parcial, live concorrente e registros órfãos.

Registrar evidências, limites e ponto de retomada no próprio ticket quando houver execução autorizada.
Verificar a documentação do contrato entregue conforme [critério comum codebase-design](../ORCHESTRATION.md#documentação-e-codebase-design): atualizar o existente se necessário, ou registrar dispensa justificada.
Cada checkpoint mantém o caminho ativo coerente; a existência de múltiplos agentes não justifica ativação parcial.

## Fallback

Manter compatibilidade de leitura transitoriamente quando necessária, com um só owner de hidratação. Não ocultar órfãos nem declarar histórico completo se a continuação falhar.

## FIX focal — 2026-11-25

- **P2 confirmado e corrigido:** a restauração de checkpoint histórico agora exige `has_more === false`. Respostas legadas com `has_more` ausente ou `null` permanecem `unsupported`, não reabrem checkpoint antigo e preservam um checkpoint live que já estava no estado da conversa. Quatro casos de regressão (ausente/null × sem checkpoint live/com checkpoint live) falharam antes da correção. O teste existente de restauração legítima foi atualizado para declarar explicitamente `has_more: false`; a página final continua restaurando o checkpoint histórico.
- **P3 simplificado com paridade:** removido `activityHistoryRequestsRef` e sua proteção/limpeza interna. `activityHistoryLoadsRef` permanece como único single-flight em `loadActivityHistory`, inclusive como guarda consultada pelo efeito de montagem. A caracterização de duas chamadas concorrentes a `loadMoreActivity` passou antes e depois da simplificação, com uma única requisição HTTP e uma única continuação compartilhada.
- **Validação:** `vitest run src/adapters/MaestroRuntimeAdapter.test.js` — 103/103; build Vite aprovado; `git diff --check` aprovado. Oxlint sem erros, com três warnings em código preexistente não tocado (cleanup de ref, dependência de callback e catch não utilizado). A suíte inclui retry após falha, preservação do histórico carregado e merge com atividade live.
- **Documentação:** nenhuma alteração à spec/ADR de contrato foi necessária; as interfaces públicas, o cursor, a paginação e a semântica de erro permanecem iguais. Este registro e o progresso próprio documentam a guarda de restauração e o owner single-flight.
- **Composição futura X1 com T04 (`968693d`):** T05 continua baseado em `f36a6e3` e não incorpora T04. Na composição, preservar em `backend/app/services/turn_activity.py` a identidade pública de activity (`id`/`activity_id`) e a remoção de `step_id` público do T04, mantendo o fallback de `conversation_id` pelo turno do T05. Em `frontend/src/adapters/MaestroRuntimeAdapter.js`, combinar a identidade `activity_id`/deduplicação `byActivity` do T04 com a hidratação paginada e o merge live/histórico do T05; não reintroduzir dependência da identidade SDK `step_id`. A validação combinada deve cobrir A→tool→B, chamadas iguais da mesma tool com IDs distintos, start/result com o mesmo ID, mesmo evento por SSE e GET sem `step_id`, página histórica chegando durante live, cursor e retry. Nenhuma composição foi feita nesta etapa.
- **Limites:** sem DB real/elevador, provider, browser real, Railway ou validação distribuída; sem REVIEW, integração, push ou deploy nesta etapa.

## Limites de execução

- Esta publicação só prepara o trabalho: não autoriza implementação, commit/push/merge/deploy, DB/Railway ou chamadas pagas.
- Não alterar contratos consultivos/de análise, criar ferramentas ou reorganizar descrições; isso pertence à frente original.
- Regra vigente: até quatro subagentes 5.6 Sol Web Alto em tickets desbloqueados, com write sets seguros e informação após cada etapa. Nenhum subagente abre outros.
- Preservar patch, snapshots, ledger, referências múltiplas, HITL e trabalho alheio. Não reescrever main.
