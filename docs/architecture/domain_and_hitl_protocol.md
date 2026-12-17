# Domain Tools Catalog, Art. 23 & HITL Protocol

`date`: `2026-08-26`
`updated`: `2026-12-13`
`status`: `ACTIVE CANONICAL REFERENCE`

> **Canonical Technical Reference** detailing the Domain Tool Catalog (`tools.py`), dual-payload JSON schemas, Art. 23 market research protocol, and the Stateless Suspension HITL Protocol for **Inteligência de Licitações IA**.

> **2026-12-07 — catálogo e evidência vigentes:** a [spec #193](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/193) substitui os nomes e contratos das seções 1–3 onde divergirem, inclusive a escala percentual e a antiga meta informada como argumento mutável de consulta. O catálogo executável está em `backend/app/domain/maestro_tool_contracts.schemas.json`. A pesquisa vigente usa avaliação qualitativa, seleção explícita da amostra e consulta de `precos_consultar` sem alteração da meta. Metas estruturadas do usuário são recebidas no contexto confiável do turno. As descrições anteriores permanecem como referência histórica. `pncp_expandir` não possui trava própria de autorização; Maestro interpreta intenção e decide quando o HITL nativo é apropriado, política comportamental aprovada na #192 e descrita na [ADR-011](../adr/ADR-011-directory-focus-packet-context-assembly.md) e na [spec do Maestro](maestro_workspace_intelligence.md).

> **Decisões pós-revisão da #193 (2026-12-09).** O contrato atualizado de expansão está na [ADR-004](../adr/ADR-004-buscar-pncp-side-effects.md). As regras vigentes de gravação de preços, conversão sem aceite específico e relatório estão na [ADR-012](../adr/ADR-012-auditable-price-evidence-and-directional-objectives.md) e na [spec de transformação](price_basis_transformation_spec.md). Esses documentos prevalecem sobre as descrições históricas nas seções 1–3 e sobre requisitos anteriores da #193 que conflitem com essas decisões.

### Contratos vigentes de Pesquisa de Preços

- `precos_salvar` registra, avalia ou corrige uma observação em transação única. O documento versionado deve estar vinculado a uma contratação; referenciais da Início continuam legíveis como insumos da necessidade. A correção substitui o fato integralmente com ID preservado e avaliações afetadas na revisão vigente. Nulos excepcionais permanecem representáveis e impedem o cálculo quando faltar dado indispensável.
- A avaliação por observação/alvo registra grau qualitativo na escala ativa, uso principal, complementar ou fora e uma justificativa que relaciona o grau ao uso, incluindo diferenças materiais e inferências relevantes. Registra também a relação de base e, quando aplicável, os operandos da transformação. Uma avaliação isolada usa a referência da observação existente e preserva os alvos omitidos. O julgamento semântico pertence ao Maestro.
- `precos_observacao_excluir_registro_indevido` exclui uma única observação errada ou duplicada, com referência exata e justificativa, tratando os vínculos de avaliação, transformação e achados vigentes. Evidência válida permanece registrada qualquer que seja a comparabilidade.
- A transformação em `precos_salvar` preserva original, convertido, fórmula, operandos e justificativa. A seleção qualitativa e a elegibilidade objetiva governam a entrada nas estatísticas, sem aceite/HITL específico de conversão.
- `precos_consultar`, prévia e relatório de trabalho usam o estado atual. O histórico de PDFs guarda os arquivos efetivamente emitidos por ID, data e Workspace, com consulta e download dos bytes originais. Os mecanismos anteriores de congelamento por avaliação e por candidato são supersedidos; snapshots documentais e de cobertura e pacotes imutáveis de avaliação continuam independentes.
- Maestro decide quando executar `pncp_expandir` ou usar o HITL nativo geral; a ferramenta não possui trava adicional de autorização. A #192 distingue pedido explícito de expansão, pedido de avaliação e mudança material proposta pelo Maestro. Em Benchmarking, perguntas simples podem ser respondidas diretamente e o trabalho durável usa os contratos atuais de perguntas e progresso. `precos_salvar` pode registrar preço documentado pertinente sob o contrato existente; se o pedido incluir Pesquisa de Preços, aplicam-se as regras por alvo de avaliação, conversão e amostra. A admissão específica de achados de Benchmarking (#100), `aprendizado_propor` (#126) e ferramentas web futuras seguem indisponíveis.

---

## 1. Former Domain Tool Catalog (`tools.py`) — historical

The former catalog exposed the following domain tools via `create_domain_tools(db: Session, workspace_id: str) -> list[Callable]`. The list is preserved as historical context; #193 and the post-review contracts above govern the current catalog.

1. `ler_documento(...) -> dict`: Resolves one canonical candidate document and returns bounded source text, durable `source_ref`, real `passage_ids`, coverage and continuation state. It does not call a hidden LLM.
2. `registrar_observacao_preco(source_ref, observacao) -> dict`: Deterministically admits one Maestro/child-interpreted price observation after validating source/version, passages, scope and canonical fields.
3. `consultar_pesquisa_precos(reference_target_key=None, ...) -> dict`: Returns a compact target-scoped projection of observations, assessments, transformations, collection progress and gaps for resumption.
4. `registrar_comparabilidade_preco(observation_id, reference_target_key, score_percent, ...) -> dict`: Persists the revisioned relation between one observation and one confirmed target; score uses 0–100 and price-basis relation is explicit.
5. `transformar_base_preco(...) -> dict`: Performs auditable arithmetic over an admitted observation without overwriting the source value; converted bases retain the established acceptance rule.
6. AGY child-trajectory capability (`deep-document-analysis`): Maestro uses it adaptively for long or multi-step Investigations. Main and child receive the same source/admission interfaces; the child cannot start nested children initially.
7. `salvar_aprendizado(insight: str, categoria: str) -> dict`: Compatibility interface for Workspace learning persistence. Under ADR-015, arbitrary model text does not become Experiential Memory without explicit promotion.
8. `listar_candidatos(...) -> list[dict]`: Bounded/paginated candidate-state refresh. The complete compact Workspace Directory is already injected into each Maestro turn.
9. `obter_detalhes_candidato(candidate_id) -> dict`: Canonical candidate detail projection, including available document identities.
10. `salvar_analise(candidate_id, analise_dict) -> dict`: Compatibility analysis persistence; it is not a Price Research evidence-admission path.
11. `gerar_relatorio_art23(...) -> dict`: Calculates the target-scoped Art. 23 projection over the canonical evidence population. Confirmed target quantity and persisted search state prevail over model-authored narrative.
12. `buscar_pncp(query: str) -> dict` and `buscar_evidencias_preco(...) -> dict`: Expand the candidate/evidence search while preserving homologated-first policy and durable search receipts.
13. Investigation coverage/synthesis tools and UI side-effect helpers retain their existing responsibilities; they cannot manufacture Price Observations or comparability assessments.

`extrair_tabela_de_precos` and `comparar_candidato` are retired from the canonical
Pesquisa de Preços catalog. Historical caches/analyses remain readable but do not form a
second evidence ledger. ADR-005 defines the source/interpretation/admission seam.

---

## 2. Analysis and Evidence Payloads — historical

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

## 3. Former Price Research Evidence Protocol — historical

The active flow is defined in [maestro_workspace_intelligence.md](./maestro_workspace_intelligence.md), ADR-012 and the post-review contracts above. The following records the former protocol; its percentage, conversion acceptance and old tool contracts are superseded:

1. **Validity is observation-level, not candidate-level**:
   - One contratação may produce zero, one, or several item/lot Price Observations.
   - A directly valid observation has explicit verified evidence and structured comparability score $\ge 80\%$ under the active referential revision.
   - Similarity, price existence, source distinctness, and report eligibility are checked separately.
2. **Default target five; explicit user target; minimum three**:
   - Maestro defaults to **5 directly valid observations from distinct sources for each confirmed Reference Target** to preserve room for justified exclusions.
   - When the user explicitly requests another number of references, Maestro passes that cardinality as `requested_direct_observations`; it replaces the default acquisition target for the affected target during the turn and remains visible in progress/report projections.
   - A final sample of 3 or 4 for a Reference Target may be used with an explicit limitation when the active target is higher. Three remains the minimum usable sample. The acquisition target is not a universal legal-quorum claim or a technical cutoff on additional search.
   - Below 3 for a Reference Target, Maestro continues bounded search expansion and eventually requests direction after reasonable routes are exhausted. The user may always request more searching.
   - Completing one Reference Target does not complete another target in the same Referential Revision.
3. **Homologated-first evidence policy**:
   - Maestro extends the search for comparable homologated prices before supplementing with officially published estimated prices.
   - The estimated route is available only after a persisted receipt proves that an actual bounded homologated search ran for that Reference Target and Referential Revision.
   - Once that invariant is satisfied, Maestro decides whether to reformulate homologated search, try another route, or explicitly request estimated search. The backend records route facts and never infers global homologated exhaustion from one bounded query.
   - Estimated observations enter live statistics only after that explicit estimated route has actually been executed for the target/revision.
   - Homologated and estimated bases remain separate and auditable; any combined methodology discloses its composition.
   - Homologation documents and records are potential primary evidence and are never skipped solely by type.
4. **Directional intent cannot change validity**:
   - Neutral, upper-oriented, lower-oriented, bounded, and exploratory objectives may guide searching and methodology.
   - They never alter the comparison score, suppress contrary valid evidence, or turn a desired threshold into the answer.
5. **Audit safety and no hallucination**:
   - If source material contains no explicit price, the observation is absent; a model must not invent one.
   - Price-basis transformations preserve the source observation and create a separately auditable deterministic result under ADR-012 and `price_basis_transformation_spec.md`; `converted_basis` requires explicit acceptance before primary-statistics admission.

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
    API->>Agent: Native AGY system instructions + root-turn snapshot
    Agent->>Agent: Execute tools and child trajectories

    opt Durable work supported by the active contracts
        Agent->>DB: Persist question, progress or supported price evidence
        DB-->>Agent: Return canonical tool receipt
    end
    
    opt Material uncertainty or Maestro judges reasonable routes exhausted
        Agent->>Agent: Native ask_question
        Agent-->>API: Emits supported generic checkpoint
        API->>DB: Persists safe awaiting-input state
        API-->>UI: Streams AgentEvent(CHECKPOINT)
    end

    Note over UI, DB: Usuário escolhe opção ou digita instrução no chat
    UI->>API: User answer in the same conversation
    API->>DB: Loads conversation and supported interaction state
    API->>Agent: Resumes the originating turn with its fixed snapshot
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
   - Material proposed changes that depend on user direction may include expansion, stopping below the usable sample, changing approach, or confirming a Referential revision. Explicit expansion instructions authorize the operation; requests for assessment are answered before expansion.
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
