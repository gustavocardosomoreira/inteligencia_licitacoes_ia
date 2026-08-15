# Domain Tools Catalog, Art. 23 & HITL Protocol

`date`: `2026-08-05`
`status`: `ACTIVE CANONICAL REFERENCE`

> **Canonical Technical Reference** detailing the Domain Tool Catalog (`tools.py`), dual-payload JSON schemas, Art. 23 market research protocol, and the Stateless Suspension HITL Protocol for **Inteligência de Licitações IA**.

---

## 1. Domain Tool Catalog (`tools.py`)

The platform exposes 10 canonical domain tools created via `create_domain_tools(db: Session, workspace_id: str) -> list[Callable]`:

1. `extrair_tabela_de_precos(alvo: str | int, arquivo: str | int = None) -> dict`: Extracts itemized specs and pricing tables from reference TR or candidate PDF with `_verificar_evidencia` gating.
2. `comparar_candidato(candidate_id: int, criterios_atuais: dict = None) -> dict`: Compares candidate extractions against TR specs using item-by-item Chain-of-Thought (CoT), returning a 0-100 score and `usable_item_filter`.
3. `perguntar_ao_documento(candidate_id: int, pergunta: str, arquivo: str | int) -> dict`: Quick, single-file Q&A returning a concise `resumo_contextual`.
4. `iniciar_analise_profunda_subagente(candidate_id: int) -> dict`: Spawns dedicated subagent for multi-file deep analysis with real-time SSE streaming.
5. `salvar_aprendizado(insight: str, categoria: str) -> dict`: Saves cross-cutting market patterns to workspace DB memory.
6. `listar_candidatos(potencial, status) -> list[dict]`: Compact candidate summary dictionaries for workspace context.
7. `obter_detalhes_candidato(candidate_id) -> dict`: Full candidate metadata, PNCP line items, attachment files with `tipo_documento_nome`, and cached extractions.
8. `salvar_analise(candidate_id, analise_dict) -> dict`: Persists structured analysis JSON into `WorkspaceCandidate.analise_profunda_json` with evidence quotes and file paths.
9. `solicitar_decisao_usuario(pergunta, opcoes) -> dict`: Triggers Human-in-the-Loop checkpoint (aggregated after ~15 candidate evaluations per ADR-007).
10. `gerar_relatorio_art23() -> dict`: Calculates Art. 23 statistical report (Mean, Median, P25, P75) over analyzed candidates.
11. `buscar_pncp(query: str) -> dict`: Domain tool for expanding PNCP candidate search when workspace pool is exhausted.
12. UI side effect helpers (`destacar_candidato`, `rolar_para_card`, `filtrar_lista`).

---

## 2. Dual-Payload Data Pipeline (`salvar_analise`)

All extraction results delivered via `salvar_analise` conform to the dual-payload contract:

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

- **Database Persistence**: Saved directly into `analise_profunda_json`, `raciocinio_comparacao`, and `duvidas_pendentes` columns in SQLite for `.xlsx` / `.pdf` export generation.
- **Frontend UI Delivery**: Dispatches client DOM event `maestro:candidato_analisado` that populates candidate card accordions in real time.

---

## 3. Art. 23 (Lei 14.133/2021) Market Research Protocol

1. **Auto-Aprovação Silenciosa ($\ge 80\%$ / MATCH 100%)**:
   - Contratações avaliadas com similaridade $\ge 80\%$ são auto-aprovadas e salvas via `salvar_analise`.
2. **Quórum Legal de 5 Preços Válidos**:
   - O agente busca autonomamente acumular **5 candidatos válidos com preço** ($\text{score} \ge 80\%$) para calcular Estatísticas de Mercado (Média, Mediana, Percentil 25 e Percentil 75).
3. **Segurança de Auditoria & Não-Alucinação**:
   - Se documentos não contêm valores explícitos (ex: anexo V omisso no PNCP), o agente define `valores_encontrados: false` e `status: "parcial_sem_preco"`.
   - Candidatos sem preço são **automaticamente excluídos** dos cálculos estatísticos para proteger a integridade da auditoria conforme jurisprudência do TCU (Acórdão nº 1.875/2021-Plenário).

---

## 4. Stateless Suspension HITL Protocol

```mermaid
sequenceDiagram
    autonumber
    participant UI as Frontend (@assistant-ui/react)
    participant API as FastAPI (/deep_analysis)
    participant Agent as Maestro Agent Loop
    participant DB as SQLite DB

    UI->>API: POST /iniciar (ou mensagem no Chat)
    API->>Agent: stream_run(context)
    Agent->>Agent: Executa ferramentas (extrair_especificacoes, comparar_itens)
    
    opt Dúvida Recorrente ou Escassez de Candidatos
        Agent->>Agent: Chama solicitar_decisao_usuario(pergunta, opcoes)
        Agent-->>API: Dispara HitlCheckpointInterrupt(pergunta, opcoes)
        API->>DB: Serializa HitlState em hitl_state_json
        API-->>UI: Transmite AgentEvent(CHECKPOINT) via SSE stream
        API-->>API: Encerra requisição HTTP limpa (Stateless Suspension)
    end

    Note over UI, DB: Usuário escolhe opção ou digita instrução no chat
    UI->>API: POST /deep_analysis/resume {checkpoint_id, resposta}
    API->>DB: Carrega HitlState & histórico
    API->>Agent: Injeta mensagem 'Tool Return' na memória e chama stream_run()
    Agent->>Agent: Maestro acorda e continua loop autonomamente
    Agent-->>UI: Transmite AgentEvent(MESSAGE / ARTIFACT / CONCLUIDO)
```

1. **Suspensão por Exceção**:
   - A chamada a `solicitar_decisao_usuario` dispara `HitlCheckpointInterrupt`.
   - `MaestroAgentService` serializa o estado `HitlState` na coluna `hitl_state_json` do workspace e encerra a conexão HTTP.
2. **Retomada via Injeção de Tool Return**:
   - O usuário envia sua resposta via `POST /api/workspace/{id}/deep_analysis/resume`.
   - O backend carrega o histórico, apêndice a mensagem `Tool Return` referente à chamada `solicitar_decisao_usuario`, e retoma `agent.chat()`.
