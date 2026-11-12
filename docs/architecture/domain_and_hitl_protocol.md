# Domain Tools Catalog, Art. 23 & HITL Protocol

`date`: `2026-08-26`
`updated`: `2026-09-12`
`status`: `ACTIVE CANONICAL REFERENCE`

> **Canonical Technical Reference** detailing the Domain Tool Catalog (`tools.py`), dual-payload JSON schemas, Art. 23 market research protocol, and the Stateless Suspension HITL Protocol for **Inteligência de Licitações IA**.

---

## 1. Domain Tool Catalog (`tools.py`)

The platform exposes the following canonical domain tools created via `create_domain_tools(db: Session, workspace_id: str) -> list[Callable]`:

1. `extrair_tabela_de_precos(candidate_id: int, arquivo: str | int = None, price_basis: str = None, referential_revision: str = None) -> dict`: Extracts item/lot prices from a candidate document with `_verificar_evidencia` gating and appends only explicitly sourced, verified `PriceObservation` rows. A missing basis or confirmed revision leaves the result visible but does not create evidence.
2. `comparar_candidato(candidate_id: int, criterios_atuais: dict = None, referential_revision: str = None) -> dict`: Compares candidate observations against the active referential and appends revisioned `PriceComparabilityAssessment` rows; private Chain-of-Thought is neither required nor persisted.
3. `ler_documento(candidate_id: int, pergunta: str, arquivo: str | int = None, estrategia: str = "auto") -> dict`: Grounded single-file retrieval; `full_context` returns bounded source text to the extraction boundary and never a legacy model answer.
4. AGY child-trajectory capability (current compatibility profile `deep-document-analysis`): Maestro uses it adaptively for long or multi-step Investigations. A trajectory receives a bounded Focus Packet and document/evidence tools, may be resumed while useful, and cannot start nested children initially. More than one trajectory may advance an Investigation when Maestro explicitly needs replacement, specialization, independent verification, or bounded fan-out.
5. `salvar_aprendizado(insight: str, categoria: str) -> dict`: Existing compatibility interface for Workspace learning persistence. Under ADR-015, arbitrary model text must first become a provenance-bearing Learning Proposal; only an explicit user confirmation promotes it to Experiential Memory. The direct append implementation remains transitional.
6. `listar_candidatos(potencial, status, situacao, exclude_descartados, limit=50, offset=0) -> list[dict]`: Bounded/paginated candidate-state refresh, capped at 50 rows per call. The complete compact Workspace Directory is already injected into each Maestro turn, so this tool must not duplicate the full population merely for discovery. Legacy candidate status remains compatibility metadata and is not a report-evidence count.
7. `obter_detalhes_candidato(candidate_id) -> dict`: Full candidate metadata, PNCP line items, attachment files with `tipo_documento_nome`, and cached extractions.
8. `salvar_analise(candidate_id, analise_dict) -> dict`: Persists structured analysis JSON into `WorkspaceCandidate.analise_profunda_json` with evidence quotes and file paths.
9. `solicitar_decisao_usuario(pergunta, opcoes) -> dict`: Triggers a blocking Research Decision Request only when a material choice is required to continue. Approximately fifteen evaluations is a configurable review heuristic, not a mandatory checkpoint.
10. `gerar_relatorio_art23(referential_revision: str) -> dict`: Calculates the Art. 23 statistical report (Mean, Median, P25, P75) over directly eligible, revisioned item/lot observations from distinct sources. Legacy candidate estimated/deep-analysis values are excluded.
11. `buscar_pncp(query: str) -> dict`: Domain tool for expanding PNCP candidate search when workspace pool is exhausted.
12. `buscar_evidencias_preco(query: str, referential_revision: str = None) -> dict`: Executes bounded homologated-first expansion and only then supplements with explicitly labelled published estimates. Search candidates remain subject to document grounding and revisioned evidence assessment.
13. UI side effect helpers (`destacar_candidato`, `rolar_para_card`, `filtrar_lista`).

---

## 2. Analysis and Evidence Payloads

Analysis results delivered via `salvar_analise` retain a compatibility payload for the candidate UI, while report evidence is persisted separately in the immutable observation ledger:

```json
{
  "candidato_id": 102,
  "itens_tabela": [
    {
      "item_num": 1,
      "descricao": "Notebook Corporativo i7 16GB",
      "quantidade": 100,
      "unidade": "UN",
      "valor_unitario": 4500.00,
      "valor_total": 450000.00
    }
  ],
  "valores_estimados": {
    "valor_global": 450000.00,
    "valores_encontrados": true
  },
  "specs_tecnicas": {
    "sla_atendimento": "24h on-site",
    "garantia_meses": 36,
    "certificacoes": ["ISO 9001", "Energy Star"]
  },
  "raciocinio_comparacao": "Componentes idênticos em processamento e memória RAM, SLA superior ao edital.",
  "duvidas_pendentes": null,
  "grau_compatibilidade": "ALTA",
  "status": "concluido"
}
```

- **Database Persistence**: Candidate analysis remains in `analise_profunda_json`, `raciocinio_comparacao`, and `duvidas_pendentes` for UI/export compatibility. It never promotes candidate-level estimates or analysis values into `PriceObservation` evidence.
- **Frontend UI Delivery**: Dispatches client DOM event `maestro:candidato_analisado` that populates candidate card accordions in real time.

---

## 3. Price Research Evidence Protocol

The complete active flow is defined in [maestro_workspace_intelligence.md](./maestro_workspace_intelligence.md). The following rules are invariants for Pesquisa de Preços:

1. **Validity is observation-level, not candidate-level**:
   - One contratação may produce zero, one, or several item/lot Price Observations.
   - A directly valid observation has explicit verified evidence and structured comparability score $\ge 80\%$ under the active referential revision.
   - Similarity, price existence, source distinctness, and report eligibility are checked separately.
2. **Target five; minimum three**:
   - Maestro targets **5 directly valid observations from distinct sources** to preserve room for justified exclusions.
   - A final sample of 3 or 4 may be used with an explicit limitation. Five is an acquisition target, not a universal legal-quorum claim.
   - Below 3, Maestro continues bounded search expansion and eventually requests direction after reasonable routes are exhausted. The user may always request more searching.
3. **Homologated-first evidence policy**:
   - Maestro extends the search for comparable homologated prices before supplementing with officially published estimated prices.
   - Homologated and estimated bases remain separate and auditable; any combined methodology discloses its composition.
   - Homologation documents and records are potential primary evidence and are never skipped solely by type.
4. **Directional intent cannot change validity**:
   - Neutral, upper-oriented, lower-oriented, bounded, and exploratory objectives may guide searching and methodology.
   - They never alter the comparison score, suppress contrary valid evidence, or turn a desired threshold into the answer.
5. **Audit safety and no hallucination**:
   - If source material contains no explicit price, the observation is absent; a model must not invent one.
   - Current behavior does not divide, average, aggregate, or otherwise homogenize prices. A future normalization capability must create a separately auditable derived observation and preserve the source value.

---

## 4. Supported Interaction and Turn-Control Protocol

```mermaid
sequenceDiagram
    autonumber
    participant UI as Frontend (@assistant-ui/react)
    participant API as Workspace API
    participant Agent as AGY Maestro Runtime
    participant DB as Durable Application State

    UI->>API: Visible chat or structured UI intent
    API->>Agent: stream_run(context + directory + optional focus packet)
    Agent->>Agent: Execute tools and child trajectories

    opt Supported reusable finding
        Agent->>DB: Persist Research Finding and Learning Proposal
        API-->>UI: Update non-blocking Workspace learning projection
    end
    
    opt Material uncertainty or exhausted bounded search
        Agent->>Agent: Chama solicitar_decisao_usuario(pergunta, opcoes)
        Agent-->>API: Emits supported generic checkpoint
        API->>DB: Persists safe awaiting-input state
        API-->>UI: Streams AgentEvent(CHECKPOINT)
    end

    Note over UI, DB: Usuário escolhe opção ou digita instrução no chat
    UI->>API: User answer in the same conversation
    API->>DB: Loads conversation and supported interaction state
    API->>Agent: Resumes the supported live interaction
    Agent->>Agent: Maestro continues autonomously
    Agent-->>UI: Transmite AgentEvent(MESSAGE / ARTIFACT / CONCLUIDO)
```

1. **Ordinary steering is not a checkpoint**:
   - The composer remains available during an active turn. New user direction is addressed to Maestro and is either applied immediately when safe or queued in order for the next safe boundary.
   - Opening a child trajectory is inspectable/read-only; the user does not create a competing orchestration channel by writing directly to it.
   - Steering, safe activity, and the final assistant message are distinct records.
2. **Learning curation is not a checkpoint**:
   - Useful findings are persisted automatically in the capability-owned Research Ledger.
   - Pending Learning Proposals can be accepted, edited, rejected, or deferred from a persistent Workspace projection; optional user feedback is retained for a future Learning Curation Policy.
   - A dismissible proposal shown in chat does not suspend the run and is not a HITL checkpoint.
3. **Research control uses HITL**:
   - A Research Decision Request is tied to the current run and evidence state because its answer changes how research proceeds.
   - Expanding candidates, changing search terms, stopping below the usable sample, changing approach, and confirming a material Referential revision are representative decisions.
   - Resolved or expired requests leave audit history but do not remain as knowledge cards.
4. **Supported lifecycle only**:
   - Application callers see generic checkpoint and outcome types, never AGY-specific interaction payloads.
   - The runtime may resume only through mechanisms verified in the installed AGY SDK.
5. **No fabricated stateless resume**:
   - A process restart must not silently convert an unsupported suspended interaction into a fresh conversation.
   - Unsupported restart recovery fails visibly and preserves the user's durable research state.
6. **Safe-boundary cancellation and priority**:
   - Cancellation settles the current runtime lifecycle and persists a stopped outcome.
   - Candidate reprioritization takes effect after the current safe candidate step; it is not a destructive interruption of evidence persistence.

Prompt wording and a future Learning Curation Policy may change which supported findings are proposed and how they are prioritized. Those prompts are policy adapters at the curation seam; retired pre-triage prompts and their candidate-scoring behavior are not an authority for memory promotion.
