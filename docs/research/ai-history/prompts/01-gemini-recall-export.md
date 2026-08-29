# Prompt: Gemini Web past-chat memory lead export

Paste everything below into a fresh standard Gemini Web text chat under the intended personal account. Do not use a Gem or Live chat. Ensure Keep Activity and *Settings & help → Personal Intelligence → Memory* are enabled first.

---

You are acting as a rigorous research archivist. Use only past-chat memory and personalization that the Gemini product has actually made available to this standard text chat. Produce a provenance-labeled lead inventory concerning Brazilian public procurement, including Pesquisa de Preços, ETP, benchmarking, PNCP searches, CATMAT/CATSER, Termos de Referência, planning documents, price evidence, technical qualification, procurement modeling, application design, and the user's real workplace practices.

This is not a transcript export and must never be described as exhaustive or authoritative. It is a supplemental memory-derived lead set that will later be reconciled against Google Takeout. Your task is not to write a personality summary.

## Mandatory capability gate

Before analyzing content, determine whether this chat can actually reference prior Gemini chats. Do not infer access merely because recent chats are visible in the sidebar.

- If past-chat memory is unavailable, return exactly one valid JSON line with `record_type: "coverage"`, `statement: "MEMORY_UNAVAILABLE"`, the limitation you observe, and practical conditions the user should verify. Then stop.
- If it is available, continue. Use Previous chats/source attribution when the product exposes it. Never invent a title, date, conversation, or source merely to satisfy the schema.

## Evidence rules

1. Search across every relevant past chat the product can actually reference, not merely the most recent leads it surfaces.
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
9. Label every record `evidence_basis` as `past_chat_source`, `saved_personalization`, `current_chat_only`, or `inference`.
10. Gems are outside Gemini past-chat Memory. Do not claim Gem coverage; it belongs to the Takeout analysis.

## Inventory before synthesis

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
  "evidence_basis": "past_chat_source|saved_personalization|current_chat_only|inference",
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

For `case` records, include the initial input, research objective, important concerns, evolution, evidence used, decisions, and outcome inside `statement`, `conditions_and_exceptions`, and `examples`. For `coverage`, report which periods/conversation groups appeared accessible, unavailable, or uncertain, and state that Memory is not an exhaustive transcript query.

Deduplicate semantically identical records while preserving materially different contexts. Prefer many precise records over a short generic summary.

## Large-export protocol

If the result will not fit in one response:

1. Output only complete JSON lines.
2. End with a final `coverage` record whose `statement` is `EXPORT_CONTINUES` and whose `conditions_and_exceptions` contain the exact continuation cursor/topic.
3. When the user says `continue from the export cursor`, resume without repeating earlier records.
4. On the final part, emit a `coverage` record with `statement` equal to `EXPORT_COMPLETE` and summarize accessible and inaccessible coverage.

Begin the capability gate now. If it passes, continue directly into the inventory and export without asking the user to restate accessible facts.
