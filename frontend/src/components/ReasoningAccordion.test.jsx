// @vitest-environment jsdom
import React from 'react';
import { describe, expect, it } from 'vitest';
import { fireEvent, render, screen, within } from '@testing-library/react';
import ReasoningAccordion, { GroupedReasoning } from './ReasoningAccordion';

describe('ReasoningAccordion live activity lifecycle', () => {
  it('starts collapsed, stays open only when the user opens it, and closes when streaming completes', () => {
    const thought = { id: 'thought-1', text: 'Comparando critérios.', timestamp: Date.now() };
    const { rerender } = render(<ReasoningAccordion thoughts={[thought]} isStreaming />);

    const trigger = screen.getByRole('button', { name: /Pensando/i });
    expect(trigger.getAttribute('aria-expanded')).toBe('false');

    fireEvent.click(trigger);
    expect(trigger.getAttribute('aria-expanded')).toBe('true');

    rerender(<ReasoningAccordion thoughts={[thought, { ...thought, id: 'thought-2', text: 'Consultando documentos.' }]} isStreaming />);
    expect(trigger.getAttribute('aria-expanded')).toBe('true');

    rerender(<ReasoningAccordion thoughts={[thought]} isStreaming={false} />);
    expect(screen.getByRole('button', { name: /Trabalhou por/i }).getAttribute('aria-expanded')).toBe('false');
  });
});

describe('GroupedReasoning safe activity visibility', () => {
  it('hides reasoning activity without hiding tools and does not render a pill without activity', () => {
    const { rerender, container } = render(
      <GroupedReasoning
        thoughts={[{ id: 'legacy', text: 'legacy hidden reasoning' }]}
        activity={[]}
        showReasoning
      />
    );
    expect(container.querySelector('[role="region"]')).toBeNull();

    rerender(
      <GroupedReasoning
        activity={[
          { id: 1, event_type: 'reasoning', status: 'progress', summary: 'O agente atualizou o raciocínio.' },
          { id: 2, event_type: 'tool', status: 'completed', summary: 'buscar_pncp concluída.', metadata: { tool_name: 'buscar_pncp' } },
        ]}
        showReasoning={false}
      />
    );
    const view = within(container);
    const trigger = view.getByRole('button', { name: /Trabalhou por/i });
    fireEvent.click(trigger);
    expect(view.getByText('buscar_pncp concluída.')).toBeTruthy();
    expect(view.queryByText('O agente atualizou o raciocínio.')).toBeNull();
  });
});
