## Problem Statement
O processo de análise profunda de editais de licitação (`ler_documento`) consome recursos pesados de rede, OCR e chamadas LLM de contexto longo. Em uma busca típica no PNCP (até 200 resultados), uma grande parcela dos editais pertence a domínios manifestamente incompatíveis (ex.: medicamentos em busca de estufas agrícolas). Avaliar todos os 200 candidatos individualmente (*eager evaluation*) introduz latência inaceitável de I/O, desperdiça tokens de API e degrada a experiência do usuário.

## Solution
Implementar um mecanismo de **PNCP Quick Discard** em lotes de até 15 candidatos por chamada LLM. A geração do JSON deve ser orientada a raciocínio prévio (*Reason-First Chain-of-Thought*), forçando a justificativa antes da classificação booleana para evitar alucinações. O descarte rápido é gerido por um despachador de janela deslizante (*Lazy Windowing / Prefetch*): o sistema avalia os 15 primeiros e pausa; ao alcançar o 14º candidato, a próxima janela (15–30) é pré-carregada sob demanda. Respostas parciais ou falhas aplicam política de segurança (*Fail-Open*).

## User Stories
1. As a public procurement analyst, I want the system to immediately discard obviously unrelated candidates without downloading their PDF files, so that my search results are generated significantly faster.
2. As a system orchestrator, I want candidate evaluations to run in structured batches of 15 items per LLM call, so that network round-trips and API costs are minimized by over 90%.
3. As an LLM evaluator, I want the output schema to require the `reason` text before emitting the boolean verdict, so that token generation leverages autoregressive attention to prevent hallucinated discards.
4. As a system operator, I want the Quick Discard pipeline to evaluate only the active window of 15 candidates, so that compute is not wasted evaluating tail candidates (16-200) if early quorum is met.
5. As a workflow orchestrator, I want an idempotent prefetch trigger when reaching candidate 14, so that the next batch of 15 candidates is evaluated just-in-time without stalling the user interaction or duplicating LLM calls.
6. As a fail-safe mechanism, I want any missing candidate IDs in the LLM batch response to default to keeping the candidates ("fail-open"), so that LLM omissions never lead to data loss.
7. As a procurement analyst, I want generic items like "Serviço" or standardized engineering vocabulary to be preserved for deep analysis, so that potential matches with broad descriptions are protected by defense-in-depth logic.

## Implementation Decisions
- **Batch Evaluation:** Substituição de validações 1 a 1 por lotes de 15 candidatos (`avaliar_lote_llm`).
- **Reason-First Autoregression:** Schema JSON exige estritamente `"reason"` antes de `"is_irrelevant"`.
- **Set-Diff Reconciliation (Fail-Open):** Cruzamento de IDs solicitados vs. IDs retornados. IDs omitidos pelo LLM ou com erro de parsing sofrem *fail-open* automático (`is_irrelevant: false`) com log sintético.
- **Lazy Windowing & Prefetch:** Despachador de janela (`obter_ou_avaliar_janela`) controla o índice ativo. Gatilho dispara pré-busca da próxima janela no candidato 14, com trava de estado (`PENDING`, `FETCHING`) para idempotência.
- **Defense-in-Depth para Hard Exceptions:** Mesmo que o LLM descarte um *Non-Descript Item* (ex: "Serviço"), uma validação de código pós-LLM anula o descarte forçando `is_irrelevant = False`.

## Testing Decisions
- **TDD Matrix:**
  1. `test_batch_15_happy_path`: Retorno de todos os 15 IDs.
  2. `test_batch_partial_missing_ids_fail_open`: LLM retorna 10 IDs; garante que os 5 faltantes sofrem fail-open.
  3. `test_batch_hallucinated_ids`: IDs gerados que não estavam no lote são ignorados.
  4. `test_reason_first_token_order`: Verifica que a justificativa precede a flag booleana.
  5. `test_hard_exceptions_defense_in_depth`: Anulação de descarte errôneo em itens genéricos.
  6. `test_lazy_window_prefetch_idempotency`: Garante que múltiplas consultas no índice 14 não duplicam chamadas de lote.

## Out of Scope
- Extração de texto de PDFs (fica a cargo do `ler_documento`).
- Rankeamento semântico vetorial.

## Acceptance Criteria
- [ ] O método `avaliar_lote_llm` avalia até 15 candidatos por requisição e retorna avaliações mapeadas.
- [ ] O parser JSON exige estritamente `reason` antes de `is_irrelevant`.
- [ ] Omissão de IDs pelo LLM no array de retorno ativa *Fail-Open* mantendo os candidatos não avaliados.
- [ ] Despachador de janela suporta avaliação sob demanda com gatilho idempotente (ex: candidato 14 pré-carrega 15-30).
- [ ] Regras de *Non-Descript Items* e *Engineering Vocabulary* possuem validação de código pós-LLM (Defense-in-depth).
- [ ] Testes unitários listados na matriz estão implementados e passando.
