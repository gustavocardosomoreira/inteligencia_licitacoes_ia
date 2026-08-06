# Feature Spec: PNCP Visual Theme & Agent Behavior Strategy

`effort-slug`: `pncp-ui-and-behavior`
`status`: `IN_PROGRESS`

## Summary
Canonical specification for PNCP visual theme alignment (`Raleway` typography, slate `#f8fafc` card containers, navy `#003366` action pills) and unobtrusive agent behavior micro-feedback loops.

## Core Capabilities & Guidelines
1. **PNCP Design System Alignment**:
   - Primary Font: `Raleway` for headings and body text.
   - Metadata Font: `Inconsolata` for numbers and codes.
   - Color Palette: Official PNCP portal navy `#003366`, slate grays `#f8fafc` / `#475569`.
2. **Unclipped Object Description**: Paragraph text display in `CandidateCard.jsx` without line-clamp truncation.
3. **Agent Micro-Feedback**: Dynamic Client Tool DOM event dispatching (`maestro:destacar_candidato`, `maestro:candidato_analisado`, `maestro:checkpoint`).
4. **Planned Enhancements**:
   - Interactive mouse hover tooltips across primary action buttons.
   - Plan-before-act skill (`planejar_pesquisa.md`).
