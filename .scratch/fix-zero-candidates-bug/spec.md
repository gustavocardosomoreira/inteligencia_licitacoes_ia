# Spec: Fix Deep Analysis Zero Candidates Bug

`effort-slug`: `fix-zero-candidates-bug`
`type`: `bug-fix`
`status`: `RESOLVED`

## Summary
Resolved issue in `MaestroAgentService` and `analysis_stream.py` where triggering "Análise Profunda (Lote)" yielded zero candidates analyzed despite downloaded attachments.

## Changes Verified
- Document richness scanner verifies downloaded candidate attachments.
- Automatic approval for high-match candidates (>=80%).
- Fallback inspection for candidates lacking strict metadata classification.
