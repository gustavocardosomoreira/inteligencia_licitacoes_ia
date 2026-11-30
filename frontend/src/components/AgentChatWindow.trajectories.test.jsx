// @vitest-environment jsdom
import React from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { AgentChatWindow } from './AgentChatWindow';
import { useWorkspaceStore } from '../store/workspaceStore';

describe('chat with durable verified child activity', () => {
  const initialState = useWorkspaceStore.getState();
  const remoteCatalogResponse = (url) => {
    const value = String(url);
    if (value.endsWith('/conversations')) {
      return Response.json([{ id: 'conversation-test', title: 'Análise' }]);
    }
    if (value.endsWith('/conversations/conversation-test')) {
      return Response.json({ id: 'conversation-test', title: 'Análise' });
    }
    return null;
  };

  beforeEach(() => {
    window.localStorage.clear();
    useWorkspaceStore.setState({
      ...initialState,
      currentWorkspace: { id: 'workspace-test', descricao_necessidade: 'Equipamentos' },
      activeThreadId: 'conversation-test',
      threads: [{ id: 'conversation-test', messages: [], activity: [], turns: [] }],
      showThinking: false,
    });
  });

  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
    useWorkspaceStore.setState(initialState, true);
  });

  it('keeps the verified child inside its parent answer pill after hydration', async () => {
    const timestamp = '2026-09-02T17:55:07Z';
    const projection = {
      turns: [
        { id: 'turn-parent', trajectory_id: 'turn-parent', trajectory_kind: 'main', outcome_status: 'completed' },
        { id: 'turn-child', trajectory_id: 'child-public', trajectory_kind: 'child', parent_turn_id: 'turn-parent', outcome_status: 'completed' },
      ],
      activity: [
        { id: 1, turn_id: 'turn-parent', event_type: 'tool', status: 'completed', summary: 'ler_documento concluída.', metadata: { tool_name: 'ler_documento' }, created_at: timestamp },
        { id: 2, turn_id: 'turn-child', parent_turn_id: 'turn-parent', trajectory_id: 'child-public', trajectory_kind: 'child', trajectory_attribution: 'verified', subagent_id: 'child-public', event_type: 'message', status: 'updated', summary: 'Resposta atualizada.', created_at: timestamp },
      ],
    };
    vi.stubGlobal('fetch', vi.fn(async (url) => {
      const catalogResponse = remoteCatalogResponse(url);
      if (catalogResponse) return catalogResponse;
      if (String(url).includes('/activity?')) return Response.json({ ...projection, has_more: false, next_cursor: null });
      if (String(url).endsWith('/conversations/conversation-test/chat')) {
        return Response.json({ messages: [
          { id: 1, role: 'user', content: 'Analise o documento.', created_at: timestamp },
          { id: 2, role: 'assistant', turn_id: 'turn-parent', content: 'Análise final com limitações.', created_at: timestamp },
        ] });
      }
      throw new Error(`Unexpected request: ${url}`);
    }));

    render(<AgentChatWindow isOpen />);
    fireEvent.click(screen.getByTestId('resting-chat-pill'));
    await screen.findByText('Análise final com limitações.');
    const activity = await screen.findByTestId('run-activity');
    expect(screen.getAllByTestId('run-activity')).toHaveLength(1);
    expect(activity.closest('[data-testid="chat-message"]')?.getAttribute('data-turn-id')).toBe('turn-parent');
    fireEvent.click(within(activity).getByRole('button', { name: 'Execução concluída' }));
    expect(within(activity).getByText('ler_documento')).toBeTruthy();
    expect(within(activity).getByText('ler_documento concluída.')).toBeTruthy();
    expect(within(activity).getByText('Resposta atualizada.')).toBeTruthy();
    expect(within(activity).getByRole('button', { name: 'Inspecionar trajetória' })).toBeTruthy();
  });
  it('retains verified child activity when live parent and child share a response step', async () => {
    const parent = { turn_id: 'turn-parent', trajectory_id: 'turn-parent', trajectory_kind: 'main', trajectory_attribution: 'verified' };
    const child = { turn_id: 'turn-parent', trajectory_id: 'child-public', trajectory_kind: 'child', parent_turn_id: 'turn-parent', trajectory_attribution: 'verified' };
    const tool = { id: 1, turn_id: 'turn-parent', sequence: 0, event_type: 'tool', status: 'started', summary: 'ler_documento em execução.', metadata: { tool_name: 'ler_documento' } };
    const childActivity = { id: 3, turn_id: 'turn-child', sequence: 0, subagent_id: 'child-public', parent_turn_id: 'turn-parent', trajectory_kind: 'child', trajectory_attribution: 'verified', event_type: 'message', status: 'updated', summary: 'Resposta atualizada.' };
    const frames = [
      ['tool_call', { ...parent, activity_id: 1, activity: tool, tool_name: 'ler_documento' }],
      ['message', { ...parent, activity_id: 2, step_id: 'response', text: 'Analisando.', delta: false }],
      ['message', { ...child, activity_id: 3, activity: childActivity, text: 'Resumo exclusivo da filha.', delta: false }],
      ['message', { ...parent, activity_id: 2, step_id: 'response', text: 'Análise final do pai.', delta: false }],
      ['pipeline_step', { ...parent, activity_id: 4, step_id: 'pipeline:agent_run', step: 'agent_run', status: 'completed' }],
    ].map(([event, data]) => `event: ${event}\ndata: ${JSON.stringify(data)}\n\n`).join('');
    vi.stubGlobal('fetch', vi.fn(async (url, options = {}) => {
      const catalogResponse = remoteCatalogResponse(url);
      if (catalogResponse) return catalogResponse;
      if (String(url).includes('/activity?')) return Response.json({ turns: [], activity: [], has_more: false, next_cursor: null });
      if (String(url).endsWith('/conversations/conversation-test/chat')) return Response.json({ messages: [] });
      if (String(url).endsWith('/chat/stream') && options.method === 'POST') {
        return new Response(frames, { headers: { 'Content-Type': 'text/event-stream' } });
      }
      throw new Error(`Unexpected request: ${url}`);
    }));

    await act(async () => { render(<AgentChatWindow isOpen />); });
    fireEvent.click(screen.getByTestId('resting-chat-pill'));
    fireEvent.change(screen.getByTestId('chat-composer-input'), { target: { value: 'Faça análise profunda.' } });
    fireEvent.click(screen.getByTestId('chat-send'));
    await screen.findByText('Análise final do pai.');
    await waitFor(() => expect(screen.getByTestId('chat-composer-input').disabled).toBe(false));

    const activity = screen.getByTestId('run-activity');
    expect(screen.getAllByTestId('run-activity')).toHaveLength(1);
    expect(activity.closest('[data-testid="chat-message"]')?.getAttribute('data-turn-id')).toBe('turn-parent');
    fireEvent.click(within(activity).getByRole('button', { name: /Execução concluída|Atividade da execução/ }));
    expect(within(activity).getByText('Resposta atualizada.')).toBeTruthy();
    expect(within(activity).queryByText('Resumo exclusivo da filha.')).toBeNull();
    expect(within(activity).getByRole('button', { name: 'Inspecionar trajetória' })).toBeTruthy();
  });

  it('keeps a concurrent stream 409 visible and leaves the conversation reusable', async () => {
    vi.stubGlobal('fetch', vi.fn(async (url, options = {}) => {
      const catalogResponse = remoteCatalogResponse(url);
      if (catalogResponse) return catalogResponse;
      if (String(url).includes('/activity?')) return Response.json({ turns: [], activity: [], has_more: false, next_cursor: null });
      if (String(url).endsWith('/conversations/conversation-test/chat') && options.method !== 'PUT') {
        return Response.json({ messages: [] });
      }
      if (String(url).endsWith('/chat/stream') && options.method === 'POST') {
        return Response.json(
          { detail: 'Já existe um turno ativo nesta conversa.' },
          { status: 409 },
        );
      }
      if (String(url).endsWith('/conversations/conversation-test/chat') && options.method === 'PUT') {
        return Response.json({ ok: true });
      }
      throw new Error(`Unexpected request: ${url}`);
    }));

    render(<AgentChatWindow isOpen />);
    fireEvent.click(screen.getByTestId('resting-chat-pill'));
    fireEvent.change(screen.getByTestId('chat-composer-input'), { target: { value: 'Esta mensagem é concorrente.' } });
    fireEvent.click(screen.getByTestId('chat-send'));

    await waitFor(() => {
      expect(screen.getByRole('log').textContent).toMatch(/Erro.*409|intera(?:ção|cao).*andamento|aguarde/i);
    });
    await waitFor(() => expect(screen.getByTestId('chat-composer-input').disabled).toBe(false));
    expect(screen.getByTestId('active-chat-window')).toBeTruthy();
  });

  it('continues the same live stream while minimized and restores the composer draft with the final answer', async () => {
    let controller;
    const stream = new ReadableStream({ start(value) { controller = value; } });
    const encoder = new TextEncoder();
    const frame = (event, data) => controller.enqueue(encoder.encode(`event: ${event}\ndata: ${JSON.stringify(data)}\n\n`));
    vi.stubGlobal('fetch', vi.fn(async (url, options = {}) => {
      const catalogResponse = remoteCatalogResponse(url);
      if (catalogResponse) return catalogResponse;
      if (String(url).includes('/activity?')) return Response.json({ turns: [], activity: [], has_more: false, next_cursor: null });
      if (String(url).endsWith('/conversations/conversation-test/chat')) return Response.json({ messages: [] });
      if (String(url).endsWith('/chat/stream') && options.method === 'POST') {
        return new Response(stream, { headers: { 'Content-Type': 'text/event-stream' } });
      }
      throw new Error(`Unexpected request: ${url}`);
    }));
    render(<AgentChatWindow isOpen />);
    fireEvent.click(screen.getByTestId('resting-chat-pill'));
    const input = screen.getByTestId('chat-composer-input');
    fireEvent.change(input, { target: { value: 'Analise a garantia.' } });
    fireEvent.click(screen.getByTestId('chat-send'));
    await act(async () => {
      frame('message', { turn_id: 'live-turn', activity_id: 1, step_id: 'response', text: 'Analisando a garantia.', delta: false });
    });
    await screen.findByText('Analisando a garantia.');
    fireEvent.change(input, { target: { value: 'Rascunho de orientação' } });
    fireEvent.click(screen.getByTitle('Minimizar para Botão Ícone'));
    expect(screen.getByTestId('resting-chat-pill').getAttribute('data-state')).toBe('streaming');
    await act(async () => {
      frame('message', { turn_id: 'live-turn', activity_id: 1, step_id: 'response', text: 'Garantia analisada com limitações.', delta: false });
      frame('pipeline_step', { turn_id: 'live-turn', activity_id: 2, step_id: 'pipeline:agent_run', step: 'agent_run', status: 'completed' });
      controller.close();
    });
    fireEvent.click(screen.getByTestId('resting-chat-pill'));
    await screen.findByText('Garantia analisada com limitações.');
    expect(screen.getByTestId('chat-composer-input')).toBe(input);
    expect(input.value).toBe('Rascunho de orientação');
    expect(input.disabled).toBe(false);
    expect(fetch.mock.calls.filter(([url]) => String(url).endsWith('/chat/stream'))).toHaveLength(1);
  });
});
