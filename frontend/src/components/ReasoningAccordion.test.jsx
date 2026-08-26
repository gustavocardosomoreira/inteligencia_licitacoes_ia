// @vitest-environment jsdom
import React from 'react';
import { describe, expect, it } from 'vitest';
import { fireEvent, render, screen } from '@testing-library/react';
import ReasoningAccordion from './ReasoningAccordion';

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
