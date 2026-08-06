# R1 — NotebookLM Structured Output Capabilities
Date: 2026-08-05
Type: research

`wayfinder:research` · Unblocked (frontier)

## Question

Can Google NotebookLM API produce **strict structured outputs** (JSON, tables, scored comparisons) from multi-document reasoning over procurement PDFs? Or does it only produce free-form text summaries?

Research scope:
1. **API capabilities** — What output formats does NotebookLM support? Can you request structured JSON responses?
2. **Multi-document reasoning** — Can it reason over multiple PDFs from one contratação (edital + TR + planilha) in a single call? Over PDFs from multiple contratações?
3. **Extraction quality** — How well does it extract item tables, unit prices, quantities, and specifications compared to local PyPDF + LLM extraction?
4. **Structured output enforcement** — If it doesn't natively produce structured output, can we post-process its output with a schema-enforcement step?
5. **Rate limits and cost** — What are the API limits for batch processing?

Sources to check: NotebookLM API docs, community reports, existing `notebooklm_service.py` implementation.
