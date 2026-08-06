# D5 — HITL Protocol in SDK Model
Date: 2026-08-05
Type: task

`wayfinder:grilling` · **CLOSED / RESOLVED**

## Question

How does Human-in-the-Loop work when the agent is a genuine SDK agentic loop?

## Resolution & Decisions Made

The HITL protocol will use a **Stateless Suspension** architecture, matching industry standards for production LLM agents (e.g., LangGraph). This ensures the backend is resilient to server restarts and can scale horizontally without holding open long-lived threads while waiting for the user.

1. **Stateless Suspension via Custom Exception**:
   When the LLM calls the `solicitar_decisao_usuario` tool, the tool implementation does not wait. Instead, it immediately raises a custom exception (e.g., `HitlCheckpointInterrupt(pergunta, opcoes)`). 
   The service wrapping the `agent.chat()` loop catches this exception, saves the agent's conversation history to the database, emits the `CHECKPOINT` event to the frontend, and cleanly exits the process/HTTP request.

2. **Resumption via Tool Return Injection**:
   When the user responds via the frontend (hitting a `POST /api/workspaces/{id}/resume` endpoint), the backend loads the agent's history from the database.
   To resume, the backend manually constructs a "Tool Return" message containing the user's answer and appends it to the history (satisfying the dangling `solicitar_decisao_usuario` tool call). It then calls `agent.chat()` with this updated history, allowing the LLM to wake up and seamlessly continue its loop as if the tool had just returned.
