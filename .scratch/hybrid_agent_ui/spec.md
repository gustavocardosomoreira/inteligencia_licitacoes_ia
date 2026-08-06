# Feature Spec: Hybrid Agent UI Layout & Card Accordion

`effort-slug`: `hybrid_agent_ui`
`status`: `RESOLVED / PROD-READY`

## Summary
Specification for the initial UI sprint unifying `@assistant-ui/react`, collapsed reasoning accordions, live text filtering, and AI-extracted item tables inside candidate cards.

## Delivered Capabilities
1. **Zero Candidates Bug Resolution**: Scanner checks downloaded candidate attachments.
2. **`@assistant-ui/react` Integration**: Embedded `AgentChatWindow.jsx` thread with `<Reasoning>` collapsible steps.
3. **Candidate Card Accordion**: `CandidateCard.jsx` and `DeepAnalysisView.jsx` markdown table rendering for extracted specifications.
4. **Instant Text Search Filter**: Instant search in `CandidateQueue.jsx` by organ, title, UF, or PNCP control number.
