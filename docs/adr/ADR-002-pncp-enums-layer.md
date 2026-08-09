ADR-002: PNCP Wire-Format Enums Live in `integrations/`, Re-Exported from `domain/`
=========================================================================

Date: 2026-08-09
Status: accepted
Relates to: Issue #41, ADR-001

## Context

The PNCP API defines several integer and string code tables (document types, modalities,
dispute modes, instrument types) that the backend must decode when processing procurement
data. A strongly-typed Python enum module is needed to replace fragile integer/string
comparisons throughout the codebase.

The question is where this module should live in the package layout:

- `backend/app/domain/` — contains pure business models (`models.py`, `ranking.py`, `hitl.py`, `tools.py`).
  Currently imported by services and the agent harness. Cross-layer imports (services → domain)
  already exist.
- `backend/app/integrations/` — contains `pncp.py` (the HTTP client that consumes these codes).
  Co-locating the enums here signals that they mirror the PNCP wire contract, not business concepts.

The enums are *pure constants* with no runtime or infrastructure dependencies — they import
only `enum.IntEnum`, `enum.StrEnum`, and `typing.Optional`. They are used by both the
integration layer (parsing API responses) and the domain/service layer (file prioritization,
agent tool output tagging).

## Decision

1. **Canonical location**: `backend/app/integrations/pncp_enums.py`
   - All definitions live here.
   - Co-located with `pncp.py` (the wire-format consumer).
   - Clearly signals: "these values mirror the PNCP wire contract."

2. **Compatibility re-export**: `backend/app/domain/pncp_enums.py`
   - `from app.integrations.pncp_enums import *`
   - Prevents breakage if code already imports from `app.domain.pncp_enums`.

3. **Enum set** (5 enums + helpers):
   - `TipoDocumentoId` (IntEnum) — file-listing codes, §5.12
   - `TipoDocumentoNome` (StrEnum) — human-readable names for the above
   - `ModalidadeId` (IntEnum) — procurement modality codes, §5.2
   - `ModoDisputaId` (IntEnum) — dispute mode codes, §5.3
   - `TipoInstrumentoConvocatorio` (IntEnum) — search-index instrument codes, §5.1
   - `DocumentPriority` (str, Enum) — `SHORT_PDF` / `FULL_PDF` / `SKIP`
   - `PRIORITY_BY_ID` — mapping from `TipoDocumentoId` → `DocumentPriority`
   - `get_document_priority()`, `is_short_pdf()`, `is_skip_document()` — helpers

4. **Source of truth**: Manual de Integração PNCP (not the issue ticket, whose initial
   value mapping was incorrect — it listed Edital=1 when the Manual says Aviso de
   Contratação Direta=1, Edital=2).

## Consequences

- `integrations/pncp_enums.py` is a leaf dependency (no circular import risk).
- `domain/pncp_enums.py` is a thin re-export stub — zero logic, zero maintenance burden.
- Future refactors (T3: wire `classificar_prioridade_documento` to enums) import from
  `app.integrations.pncp_enums` directly.
- The distinction between `TipoDocumentoId` (file-listing, Edital=2) and
  `TipoInstrumentoConvocatorio` (search-index, Edital=1) is explicitly documented
  in `CONTEXT.md` to prevent future confusion.
