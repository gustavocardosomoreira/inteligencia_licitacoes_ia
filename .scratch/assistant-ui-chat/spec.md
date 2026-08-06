# Spec: Integrate assistant-ui Chat, Reasoning Accordion & Proactive HITL

`effort-slug`: `assistant-ui-chat`
`type`: `feature`
`status`: `RESOLVED`

## Summary
Unified the agent chat interface into `AgentChatWindow.jsx` using `@assistant-ui/react`.

## Delivered Capabilities
- Embedded `@assistant-ui/react` runtime provider and chat thread.
- Collapsed `<Reasoning>` CoT accordion blocks.
- Markdown table formatting.
- Thread history persistence per workspace (`workspace_chats`).
- Interactive HITL decision cards (max 3 buttons + 1 text input field).
