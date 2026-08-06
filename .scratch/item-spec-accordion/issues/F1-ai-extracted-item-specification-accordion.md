# F1 — AI-Extracted Item Specification Card Accordion
Date: 2026-08-05
Type: feature

**What to build:**
Upgrade `CandidateCard.jsx` and `DeepAnalysisView.jsx` to render AI-extracted item specifications and pricing tables in an expandable card accordion using `@assistant-ui/react-markdown`. Support both JSON and Markdown table outputs from worker micro-skills.

**Blocked by:** Integrate assistant-ui Chat, Reasoning Accordion and Proactive HITL

**Status:** completed

- [x] Integrate Markdown table component for specification breakdown inside card accordions.
- [x] Render item specification tables in `DeepAnalysisView.jsx` and `CandidateCard.jsx`.
- [x] Format extracted items with Description, Qty, Unit, Unit Price, Total Price, and Compliance Badges.
- [x] Render citations with PDF page links.
- [x] Preserve PDF citation tooltips (`PdfCitation`) within Markdown rendering.
- [x] Ensure non-destructive data conservation (relaxing criteria accumulates items without deleting 100% matches).
