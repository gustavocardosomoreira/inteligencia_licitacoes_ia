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
  it('tracks the latest meaningful live state across reasoning, tools, and answer text', () => {
    const baseTurn = {
      id: 'turn-stateful',
      outcome_status: 'running',
      started_at: new Date().toISOString(),
    };
    const reasoning = {
      id: 1,
      turn_id: 'turn-stateful',
      event_type: 'reasoning',
      status: 'updated',
      summary: 'O agente atualizou o raciocínio.',
      created_at: new Date().toISOString(),
    };
    const { rerender } = render(
      <GroupedReasoning activity={[reasoning]} turn={baseTurn} isStreaming />
    );
    expect(screen.getByRole('button', { name: /Pensando/i })).toBeTruthy();

    rerender(
      <GroupedReasoning
        activity={[
          reasoning,
          {
            id: 2,
            turn_id: 'turn-stateful',
            event_type: 'tool',
            status: 'started',
            summary: 'listar_candidatos em execução.',
            metadata: { tool_name: 'listar_candidatos' },
            created_at: new Date().toISOString(),
          },
        ]}
        turn={baseTurn}
        isStreaming
      />
    );
    expect(screen.getByRole('button', { name: /Usando listar_candidatos/i })).toBeTruthy();

    rerender(
      <GroupedReasoning
        activity={[
          reasoning,
          {
            id: 2,
            turn_id: 'turn-stateful',
            event_type: 'tool',
            status: 'completed',
            summary: 'listar_candidatos concluída.',
            metadata: { tool_name: 'listar_candidatos' },
            created_at: new Date().toISOString(),
          },
          { ...reasoning, id: 3 },
        ]}
        turn={baseTurn}
        isStreaming
      />
    );
    expect(screen.getByRole('button', { name: /Pensando/i })).toBeTruthy();

    rerender(
      <GroupedReasoning
        activity={[
          reasoning,
          {
            id: 4,
            turn_id: 'turn-stateful',
            event_type: 'message',
            status: 'updated',
            summary: 'Resposta atualizada.',
            created_at: new Date().toISOString(),
          },
        ]}
        turn={baseTurn}
        isStreaming
      />
    );
    expect(screen.getByRole('button', { name: /Respondendo/i })).toBeTruthy();
  });

  it('renders provider-visible reasoning inside the detailed pill without the generic duplicate', () => {
    const { container } = render(
      <GroupedReasoning
        thoughts={[{
          id: 'provider-reasoning',
          text: 'Comparei os critérios retornados pelo provedor.',
          turn_id: 'turn-provider-reasoning',
        }]}
        activity={[{
          id: 1,
          turn_id: 'turn-provider-reasoning',
          event_type: 'reasoning',
          status: 'updated',
          summary: 'O agente atualizou o raciocínio.',
        }]}
        turn={{ id: 'turn-provider-reasoning', outcome_status: 'completed' }}
        showReasoning
      />
    );

    fireEvent.click(within(container).getByRole('button', { name: /Trabalhou por/i }));
    expect(within(container).getByText('Comparei os critérios retornados pelo provedor.')).toBeTruthy();
    expect(within(container).queryByText('O agente atualizou o raciocínio.')).toBeNull();
  });

  it('keeps a concise reasoning-only pill without exposing reasoning contents', () => {
    const { container } = render(
      <GroupedReasoning
        activity={[{
          id: 1,
          turn_id: 'turn-concise',
          event_type: 'reasoning',
          status: 'updated',
          summary: 'O agente atualizou o raciocínio.',
        }]}
        turn={{ id: 'turn-concise', outcome_status: 'running' }}
        showReasoning={false}
        isStreaming
      />
    );

    expect(within(container).getByRole('button', { name: /Pensando/i })).toBeTruthy();
    expect(container.textContent).not.toContain('O agente atualizou o raciocínio.');
  });

  it('does not render a reasoning pill for a reply with only message and terminal agent progress', () => {
    const { container } = render(
      <GroupedReasoning
        activity={[
          {
            id: 1,
            turn_id: 'turn-no-activity',
            event_type: 'message',
            status: 'completed',
            summary: 'Resposta atualizada.',
            created_at: '2026-09-03T17:10:31Z',
          },
          {
            id: 2,
            turn_id: 'turn-no-activity',
            event_type: 'progress',
            status: 'completed',
            summary: 'Execução do agente concluída.',
            metadata: { step: 'agent_run', status: 'completed' },
            created_at: '2026-09-03T17:10:32Z',
          },
        ]}
        turn={{
          id: 'turn-no-activity',
          outcome_status: 'completed',
          started_at: '2026-09-03T17:10:27Z',
          completed_at: '2026-09-03T17:10:32Z',
        }}
      />
    );

    expect(container.querySelector('[data-testid="reasoning-pill"]')).toBeNull();
  });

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

  it('labels a cancelled turn as Stopped with its elapsed duration', () => {
    render(
      <GroupedReasoning
        activity={[
          { id: 1, turn_id: 'turn-1', event_type: 'progress', status: 'cancelled', summary: 'Etapa turn: cancelled.', metadata: { step: 'turn', status: 'cancelled' }, created_at: '2026-08-30T10:00:00Z' },
        ]}
        turn={{ id: 'turn-1', outcome_status: 'cancelled', started_at: '2026-08-30T10:00:00Z', completed_at: '2026-08-30T10:00:02Z' }}
      />
    );

    expect(screen.getByRole('button', { name: /Stopped · 2s/i })).toBeTruthy();
  });

  it('keeps the durable elapsed clock anchored to the first visible activity', () => {
    render(
      <GroupedReasoning
        activity={[
          {
            id: 1,
            turn_id: 'turn-delayed-activity',
            event_type: 'tool',
            status: 'completed',
            summary: 'listar_candidatos concluída.',
            metadata: { tool_name: 'listar_candidatos' },
            created_at: '2026-08-30T10:00:10Z',
          },
        ]}
        turn={{
          id: 'turn-delayed-activity',
          outcome_status: 'completed',
          started_at: '2026-08-30T10:00:00Z',
          completed_at: '2026-08-30T10:00:12Z',
        }}
      />
    );

    expect(screen.getByRole('button', { name: /Trabalhou por 2s/i })).toBeTruthy();
  });

  it('labels a live checkpoint as Needs your input', () => {
    render(
      <GroupedReasoning
        activity={[
          { id: 1, turn_id: 'turn-2', event_type: 'checkpoint', status: 'awaiting_input', summary: 'Escolha uma opção.', created_at: '2026-08-30T10:00:00Z' },
        ]}
        turn={{ id: 'turn-2', outcome_status: 'awaiting_input', started_at: '2026-08-30T10:00:00Z' }}
      />
    );

    expect(screen.getByRole('button', { name: /Needs your input/i })).toBeTruthy();
  });

  it('does not group an unverified trajectory as a child subagent', () => {
    const { container } = render(
      <GroupedReasoning
        activity={[
          {
            id: 1,
            event_type: 'reasoning',
            status: 'progress',
            summary: 'O agente atualizou o raciocínio.',
            trajectory_id: 'unverified-trajectory',
            trajectory_kind: 'child',
            trajectory_attribution: 'unverified',
          },
        ]}
      />
    );

    expect(container.querySelectorAll('.reasoning-accordion')).toHaveLength(1);
    expect(screen.queryByRole('button', { name: /Inspecionar/i })).toBeNull();
  });
});
