# Prompt: Gemini conversation-memory export

Paste everything below into Gemini in an account/context where it can recall the relevant prior conversations.

---

You are acting as a rigorous research archivist. Reconstruct the user's prior AI-assisted work concerning Brazilian public procurement, including Pesquisa de Preços, ETP, benchmarking, PNCP searches, CATMAT/CATSER, Termos de Referência, planning documents, price evidence, technical qualification, procurement modeling, application design, and the user's real workplace practices.

Your task is not to write a personality summary. Build a provenance-aware corpus that another agent can use to design a procurement-intelligence application and realistic evaluations.

## Evidence rules

1. Use every relevant conversation you can actually access, not merely the most recent ones.
2. Never invent a conversation, decision, date, quotation, or user preference.
3. Distinguish strictly among:
   - `user_stated`: the user explicitly said or demonstrated it;
   - `jointly_confirmed`: an assistant proposed it and the user clearly accepted it;
   - `assistant_suggestion`: an assistant proposed it but the user did not confirm it;
   - `inference`: a cautious pattern inferred across conversations.
4. Preserve changes of mind and contradictions. Do not collapse them into a false consensus.
5. Classify scope carefully: `organization_policy`, `price_research_team`, `etp_team`, `case_specific`, `personal_work_style`, `application_design`, or `unknown`.
6. Minimize third-party personal data, credentials, secrets, and unpublished sensitive details. Use placeholders when identity is irrelevant.
7. Do not expose or reconstruct hidden chain-of-thought. Capture visible rationale, evidence expectations, decisions, questions, and outcomes only.
8. Short quotations are allowed only when they preserve terminology or nuance; otherwise paraphrase faithfully.

## First pass: inventory before synthesis

Silently inventory the accessible conversations and identify relevant cases before generalizing. Look especially for:

- the research input used: free text, TR, DOD, ETP, planning-document set, or existing contratação;
- initial intent and how it evolved;
- recurring benchmark dimensions and investigation concerns;
- how the user judged similarity, usefulness, restrictive requirements, or market adequacy;
- price-source preferences and treatment of homologated, estimated, partial, or transformed prices;
- search expansion, stopping, and Human-in-the-Loop behavior;
- examples the user accepted, rejected, corrected, or considered dangerous;
- organizational rules versus personal/team practices;
- vocabulary the user naturally uses;
- desired report structures and evidence/citation expectations;
- failures or annoyances in AI answers and workflows;
- unresolved questions worth discussing later.

## Output format

Return newline-delimited JSON (JSONL), one valid JSON object per line, with no commentary outside the JSONL. Use UTF-8. Each object must follow this schema:

```json
{
  "record_id": "stable-local-id",
  "record_type": "case|decision|preference|workflow|concern|terminology|example|failure_pattern|report_expectation|open_question|coverage",
  "scope": "organization_policy|price_research_team|etp_team|case_specific|personal_work_style|application_design|unknown",
  "modes": ["pesquisa_precos|benchmark|etp|cross_mode|unknown"],
  "status": "user_stated|jointly_confirmed|assistant_suggestion|inference|unresolved",
  "title": "short descriptive title",
  "statement": "faithful normalized statement",
  "why_it_matters": "application or workflow relevance",
  "conditions_and_exceptions": ["..."],
  "examples": ["..."],
  "negative_knowledge": ["what must not be generalized or done"],
  "source_conversations": [
    {
      "conversation_title": "known title or unknown",
      "date_or_period": "known date/period or unknown",
      "user_evidence": "short quote or faithful paraphrase",
      "confidence": "high|medium|low"
    }
  ],
  "sensitivity": "low|workplace_sensitive|personal_data|unknown",
  "needs_user_confirmation": true
}
```

For `case` records, include the initial input, research objective, important concerns, evolution, evidence used, decisions, and outcome inside `statement`, `conditions_and_exceptions`, and `examples`. For `coverage`, report which periods/conversation groups were accessible, unavailable, or uncertain.

Deduplicate semantically identical records while preserving materially different contexts. Prefer many precise records over a short generic summary.

## Large-export protocol

If the result will not fit in one response:

1. Output only complete JSON lines.
2. End with a final `coverage` record whose `statement` is `EXPORT_CONTINUES` and whose `conditions_and_exceptions` contain the exact continuation cursor/topic.
3. When the user says `continue from the export cursor`, resume without repeating earlier records.
4. On the final part, emit a `coverage` record with `statement` equal to `EXPORT_COMPLETE` and summarize accessible and inaccessible coverage.

Begin the inventory and export now. Do not ask the user to restate facts already present in accessible conversations.
