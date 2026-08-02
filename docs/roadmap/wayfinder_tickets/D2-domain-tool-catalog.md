# D2 — Domain Tool Catalog Design

`wayfinder:grilling` · Blocked by D1

## Question

What is the exact set of Python-function tools that the platform exposes to any agent? For each tool: name, signature, docstring, return type, and side effects.

Preliminary list from grilling:
- `ler_documento(candidate_id)` — extract text/specs from a candidate's PDFs (routes to NotebookLM or local internally)
- `comparar_itens(spec_a, spec_b)` — compare item specifications, return similarity score
- `salvar_analise(candidate_id, result)` — persist structured analysis to DB
- `solicitar_decisao_usuario(question, options)` — HITL pause, blocks until user responds
- `destacar_candidato(candidate_id)` — fire-and-forget UI highlight
- `rolar_para_card(candidate_id)` — fire-and-forget UI scroll
- `filtrar_lista(termo)` — fire-and-forget UI filter
- `gerar_relatorio_art23(workspace_id)` — produce final Excel/PDF report
- `buscar_pncp(query)` — break-glass re-search (rare)
- `listar_candidatos(filters)` — query workspace candidates from DB
- `obter_detalhes_candidato(candidate_id)` — get full metadata + files for a candidate

This needs to be finalized through grilling once D1 (contract shape) is decided.
