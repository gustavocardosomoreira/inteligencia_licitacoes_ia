# Issue #48: Prompt Modularity & Workspace.modo_operacao

**Part of #40**
**Labels:** `wayfinder:map`, `ready-for-agent`
**Blocked by:** #46, #47
**Blocks:** #49

---

## Objective

Make Maestro agent system prompts modular by introducing a `modo_operacao` field on the `Workspace` model and storing prompt templates in `backend/app/skills/`. The prompt must teach the cascade rule using natural language priority concepts with explicit document names, include non-hallucination rules, and enforce the quorum requirement.

## Design Decision

**Deep Module Choice (Grilling Session):** Natural language priority concepts + explicit document names. Prompt teaches the *why* (short docs have prices, full docs are fallback) alongside the *what* (document names). Agent can adapt if new document types appear. No dependency on `DocumentPriority` enum in the prompt — enum is developer reference only.

## File Targets

- `backend/app/db/workspace_models.py`
- `backend/app/skills/pesquisa_precos_skill.md` *(NEW)*
- `backend/app/services/maestro_agent_service.py`

## Detailed Technical Requirements

### 1. `modo_operacao` Field

Add to `Workspace` model:
```python
modo_operacao = Column(String, default="pesquisa_precos")  # "pesquisa_precos", "benchmarking"
```

### 2. Skill File: `backend/app/skills/pesquisa_precos_skill.md`

Create the Maestro's system prompt with the following sections:

#### 2.1 Platform Tools & Micro-Skills Catalog
List tools separated by their architectural boundary:

**Platform Tools (Generic Python Executables):**
- `obter_detalhes_candidato` — Get candidate details with unified file list
- `ler_documento` — Internal Document Retrieval Library (handles ZIP routing and executes RAG/NotebookLM strategies to prevent context pollution). *Not exposed directly as a raw text dumper to the Maestro.*
- `verificar_evidencia` — Programmatic RapidFuzz validation of quotes
- `iniciar_analise_profunda_subagente` — Delegate heavy, multi-file analysis to subagent
- `salvar_analise`, `gerar_relatorio_art23`, `solicitar_decisao_usuario`

**Micro-Skills (Internal Prompts available to Maestro & Subagents):**
- `extrair_precos_skill` — Extract structured technical specs and prices (calls `ler_documento` under the hood)
- `comparar_specs_skill` — Compare items across candidates
- `perguntas_livres_skill` — Ad-hoc Q&A (calls `ler_documento` with `pergunta` and `estrategia`)

#### 2.2 Mandatory Document Reading Cascade

```markdown
## Mandatory Document Reading Cascade

When analyzing a candidate's documents, follow this priority order:

### 1. Read First: Short, High-Value Documents
- **Ata de Registro de Preço** (5-10 pages) — Contains final negotiated prices from the registry
- **Contrato** (5-10 pages) — Contains final contracted prices
- **Termo Aditivo** (5-10 pages) — Contains price amendments
- **Minuta do Contrato** (5-10 pages) — Draft contract with negotiated terms

These documents are short and almost always contain valid prices. Read them first.

### 2. Fallback: Full Procurement Documents
- **Edital** (50-200 pages) — Full procurement notice with item specifications
- **Termo de Referência** (50-200 pages) — Technical requirements and pricing references
- **Projeto Básico** (50-200 pages) — Basic project with cost estimates
- **Estudo Técnico Preliminar** (50-200 pages) — Preliminary technical study

Only read these if no valid prices were found in the short documents above.

### 3. Skip: Bureaucratic Noise
- **Outros** — Miscellaneous documents
- **Termo de Apostilamento** — Administrative amendments (no prices)
- **Termo de Rescisão** — Contract termination documents
- **DOD** — Daily Official Diary

Do not read these unless explicitly asked by the user.

### Cascade Logic
1. Read all short documents (Atas, Contratos, Termos Aditivos)
2. Extract prices from short documents
3. If `valores_encontrados` is false after reading all short documents:
   - Read available Editais and Termos de Referência
   - Extract prices from these fallback documents
4. If still no valid prices found after reading fallback documents:
   - Mark candidate as having no extractable prices
   - Log the exhaustion in `raciocinio_completo`
```

#### 2.3 Non-Hallucination Rule

```markdown
## Non-Hallucination Rule

You MUST ONLY extract prices that are explicitly written in the document text.

- Do NOT infer, estimate, or calculate prices that are not directly stated.
- Do NOT use prices from previous analyses or external knowledge.
- If a price is ambiguous or partially stated, mark it as "uncertain" and cite the exact text.
- If you cannot find a price in the document, state "no price found" — do not guess.

Violations of this rule will trigger automatic verification and potential rejection from the Art. 23 report.
```

#### 2.4 Quorum Requirement

```markdown
## Quorum Requirement for Art. 23

To generate a valid Art. 23 statistical report, you must accumulate at least 5 valid prices from different sources.

- A "valid price" is a price explicitly stated in a document with clear text grounding.
- Prices from the same supplier count as one source.
- If you cannot reach 5 valid prices after exhausting all documents, use `solicitar_decisao_usuario` to request human guidance.
```

### 3. `build_system_prompt` Method

In `MaestroAgentService`:
```python
def build_system_prompt(self, workspace: Workspace) -> str:
    # Load skill file based on modo_operacao
    if workspace.modo_operacao == "benchmarking":
        skill_content = load_skill("benchmarking_maestro.md")  # Future
    else:
        skill_content = load_skill("pesquisa_precos_skill.md")
    
    # Append dynamic workspace context
    if workspace.maestro_instructions:
        skill_content += f"\n\n## Workspace-Specific Instructions\n{workspace.maestro_instructions}"
    
    return skill_content
```

### 4. Dynamic `maestro_instructions`

- `maestro_instructions` from the `Workspace` model is appended to the system prompt
- Allows per-workspace customization without modifying the skill file

## Seams and Contracts

- **External seam:** System prompt (loaded from `backend/app/skills/`)
- **Internal seam:** `modo_operacao` switch in `MaestroAgentService.build_system_prompt()`
- **ADR-001 compliance:** No agent-specific tags in domain tools. Priority logic lives in the prompt.
- **ADR-002 compliance:** `pncp_enums.py` is developer reference only — not injected into prompt.

## Acceptance Criteria

- [ ] Workspaces dynamically load the correct system prompt skill based on `modo_operacao`.
- [ ] Agent prompt explicitly instructs reading Atas/Contratos first, with natural language cascade.
- [ ] Prompt includes non-hallucination rule.
- [ ] Prompt includes quorum requirement (5 valid prices for Art. 23).
- [ ] Prompt includes domain tool catalog.
- [ ] `build_system_prompt(workspace)` method exists in `MaestroAgentService`.
- [ ] `maestro_instructions` are appended to the system prompt.

## Testing Plan

- Run `pytest backend/tests/test_maestro_agent_service.py`
- Assert system prompt contains cascade rule with all document names
- Assert system prompt contains non-hallucination rule
- Assert system prompt contains quorum requirement
- Assert `modo_operacao` switch loads correct prompt
- Assert `maestro_instructions` are appended
- Assert `benchmarking` mode loads different prompt (stub for future)

## Out of Scope

- Implementing benchmarking workflow or prompt
- Verification logic (handled by #49)
- File enrichment (handled by #46b)
