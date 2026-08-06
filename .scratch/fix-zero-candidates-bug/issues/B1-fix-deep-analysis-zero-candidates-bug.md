# B1 — Fix Deep Analysis Zero Candidates Bug
Date: 2026-08-05
Type: bug

**What to build:**
Investigate and resolve the issue in `MaestroAgentService` and `analysis_stream.py` where triggering "Análise Profunda (Lote)" yields "0 contratações com documentação rica" and finishes with "0 contratações analisadas" even when candidates with downloaded PDFs/attachments exist. Ensure automatic acceptance of candidates with similarity >= 80% and graceful fallback inspection.

**Blocked by:** None — can start immediately.

**Status:** completed

- [x] Ensure document richness scanner checks downloaded candidate attachments.
- [x] Implement automatic approval for high-match candidates (>= 80%) without triggering unnecessary checkpoints.
- [x] Add fallback inspection when metadata classification is missing or strict filter yields 0 candidates.
- [x] Add pytest unit/integration tests verifying non-zero candidate scan execution.
