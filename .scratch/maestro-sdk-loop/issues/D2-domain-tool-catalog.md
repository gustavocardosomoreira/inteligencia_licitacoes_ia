# D2 — Domain Tool Catalog Design
Date: 2026-08-05
Type: task

`wayfinder:grilling` · **CLOSED / RESOLVED**

## Question

What is the exact set of Python-function tools that the platform exposes to any agent? For each tool: name, signature, docstring, return type, and side effects.

## Resolution & Decisions Made

1. **Tool Binding & Instantiation**: Tool factory `create_domain_tools(db: Session, workspace_id: str) -> list[Callable]` captures `db` and `workspace_id` in closure. The LLM only sees domain parameters, insulating it from infrastructure parameters.
2. **Context-Efficient Inspection**: `listar_candidatos` returns compact summary dicts; `obter_detalhes_candidato` returns full candidate metadata + PNCP item list + attachment files list + existing analysis.
3. **ZIP & Unzipped File Referencing**: `arquivo: str | int = None` accepts integer PNCP attachment IDs, unzipped string filenames/paths, or `None` (auto-selects technical docs & unzips archives automatically).
4. **Tool Catalog**:
   - `extrair_especificacoes(alvo: str | int, arquivo: str | int = None) -> dict`: Extracts itemized specs *ipsis litteris* (from Reference TR if `alvo="tr"`, or Candidate PDF if `alvo=candidate_id`).
   - `comparar_itens(candidate_id: int) -> dict`: Compares candidate extracted specs *ipsis litteris* against Reference TR specs. Returns similarity score (0.0 to 1.0), item breakdown, and recommendation (`MATCH_AUTO_APROVADO`, `REQUER_HITL`, `DISCARD`).
   - `ler_documento(candidate_id: int, pergunta: str, arquivo: str | int = None, estrategia: str = "auto") -> dict`: Qualitative Q&A over candidate files. Strategies: `"auto"`, `"full_context"`, `"rag"`, `"notebooklm"`, `"subagente"`.
   - `listar_candidatos(potencial, status) -> list[dict]`
   - `obter_detalhes_candidato(candidate_id) -> dict`
   - `salvar_analise(candidate_id, analise_dict) -> dict`
   - `solicitar_decisao_usuario(pergunta, opcoes) -> dict` (HITL)
   - `destacar_candidato` / `rolar_para_card` / `filtrar_lista` (UI side effects)
   - `gerar_relatorio_art23() -> dict`
   - `buscar_pncp(query: str) -> dict` (break-glass re-search)
