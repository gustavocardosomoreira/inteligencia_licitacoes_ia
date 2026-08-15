# Ticket W8: HITL Análise Maestro Candidate Flow Integration

**Part of #40**
**Track**: `maestro-logic` | **Labels**: `ready-for-agent`, `wayfinder:task`
**Blocked by**: #W4, #W5, #W6

---

## 🎯 Objective
Connect the frontend "Análise Maestro" candidate card button to the backend single-candidate analysis flow, streaming progress to UI accordions and supporting the HITL suspension protocol (`HitlCheckpointInterrupt`).

## 📁 File Targets
- `backend/app/api/endpoints/deep_analysis.py`
- `frontend/src/components/CandidateCard.jsx`
- `frontend/src/services/api.js`

## 📐 Detailed Technical Requirements
1. **API Endpoint (`deep_analysis.py`)**:
   - `POST /api/workspace/{id}/candidato/{candidate_id}/analisar`:
   - Trigger single-candidate analysis flow using the updated domain tools (`iniciar_analise_profunda_subagente`, `extrair_tabela_de_precos_skill`, `comparar_candidato_skill`).
   - Stream SSE events (`maestro:candidato_analisado`).
2. **HITL Checkpoint Handling**:
   - If `solicitar_decisao_usuario` is called, persist state to `hitl_state_json` and emit SSE checkpoint event.
   - Respects ADR-007 (~15 evaluations batching threshold for autonomous runs, single-candidate invocation for manual triggers).
   - Resume via `POST /api/workspace/{id}/deep_analysis/resume`.
3. **Frontend Accordion Update (`CandidateCard.jsx`)**:
   - Render extracted `itens_tabela` and `specs_tecnicas` (including `evidence_quote`, `pagina`, and `pdf_path`) inside accordion upon receiving `maestro:candidato_analisado`.

## ✅ Acceptance Criteria
- [ ] Clicking "Análise Maestro" on a candidate card triggers backend analysis.
- [ ] Results stream into the candidate card accordion in real time.
- [ ] HITL checkpoints suspend and resume cleanly without losing context.
- [ ] Conforms to ADR-005, ADR-006, and ADR-007.

## 🧪 Testing Plan
- Run manual UI verification and `pytest backend/tests/test_deep_analysis_endpoint.py`.

