# D1 — Agent-Platform Contract Formalization

`wayfinder:grilling` · Unblocked (frontier)

## Question

How do we formalize the boundary between "agent" and "platform" in Python code? Should the contract be a Python `Protocol` class (structural typing — any class that has the right methods satisfies it), an ABC (nominal typing — agents must explicitly subclass it), or just a documented convention (no code enforcement)?

The contract must define:
1. **Input**: What the platform gives the agent to start (workspace context, user message, available tools, session handle).
2. **Output**: What the agent emits (generic SDK event stream: `thought`, `tool_call`, `tool_result`, `checkpoint`, `message`, `artifact`).
3. **Lifecycle**: How the agent is initialized, started, paused (HITL), resumed, and stopped.
4. **Tool registration**: How domain tools are passed to the agent.

This decision gates D2 (tool catalog), D4 (frontend events), D5 (HITL protocol), and all implementation work.
