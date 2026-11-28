// @vitest-environment jsdom
// Real Maestro hook + installed assistant-ui; only the HTTP boundary is controlled.
import React from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, cleanup, render, waitFor } from '@testing-library/react';
import { MaestroWorkspaceRuntimes } from '../components/MaestroWorkspaceRuntimes';
import { useWorkspaceStore } from '../store/workspaceStore';

const initialStore = useWorkspaceStore.getState();
const json = (value) => ({ ok: true, status: 200, json: async () => value });
const conversation = (id) => ({ id, title: id, sdk_conversation_id: null });
const event = (type, data) => `event: ${type}\ndata: ${JSON.stringify(data)}\n\n`;
const text = (message) => message.content.filter((part) => part.type === 'text').map((part) => part.text).join('');

function httpFixture() {
  const requests = [];
  const streams = [];
  const histories = new Map();
  const turns = new Map();
  const pending = new Map();
  const paused = new Set();
  const fetch = vi.fn(async (url, options = {}) => {
    const path = new URL(url).pathname;
    const workspace = path.split('/')[2];
    const key = path.match(/conversations\/([^/]+)/)?.[1] || 'conv-a';
    const body = options.body ? JSON.parse(options.body) : null;
    requests.push({ path, method: options.method || 'GET', body });
    if (path.endsWith('/conversations')) return json(workspace === 'ws-two'
      ? [conversation('conv-c'), conversation('conv-d')]
      : [conversation('conv-a'), conversation('conv-b')]);
    if (/conversations\/[^/]+$/.test(path)) return json(conversation(key));
    if (path.endsWith('/activity')) {
      const id = new URL(url).searchParams.get('conversation_id') || 'conv-a';
      return json({ turns: turns.get(`${workspace}:${id}`) || [], activity: [] });
    }
    if (path.endsWith('/queue')) {
      const queueKey = `${workspace}:${key}`;
      if (!pending.has(queueKey)) pending.set(queueKey, []);
      if (body) {
        paused.delete(queueKey);
        const row = { client_message_id: body.client_message_id, envelope: body, status: 'pending' };
        pending.get(queueKey).push(row);
        return json(row);
      }
      return json({ paused: paused.has(queueKey), blocking_turn: turns.get(queueKey)?.at(-1), items: pending.get(queueKey) });
    }
    if (path.endsWith('/cancel')) {
      paused.add(`${workspace}:conv-a`);
      return { ...json({ status: 'cancel_requested', ready_for_next_run: false }), status: 202 };
    }
    if (path.endsWith('/chat/stream')) {
      const response = new ReadableStream({ start(controller) {
        options.signal?.addEventListener('abort', () => controller.error(new DOMException('HTTP aborted', 'AbortError')), { once: true });
        streams.push({ workspace, body, controller, push(type, data) {
          controller.enqueue(new TextEncoder().encode(event(type, data)));
        }, close() { controller.close(); } });
      } });
      return { ok: true, status: 200, body: response };
    }
    if (path.endsWith('/chat')) return json({ messages: histories.get(`${workspace}:${key}`) || [], sdk_conversation_id: null });
    throw new Error(`Unexpected HTTP: ${options.method || 'GET'} ${url}`);
  });
  return { fetch, streams, histories, turns, pending, paused, requests };
}

function mountMaestro(workspaceId = 'ws-one') {
  let adapter;
  let workspace = workspaceId;
  function Harness() {
    return (
      <MaestroWorkspaceRuntimes workspaceId={workspace} apiBase="http://maestro.test">
        {(current, ownerId) => {
          if (ownerId === workspace) adapter = current;
          return null;
        }}
      </MaestroWorkspaceRuntimes>
    );
  }
  const view = render(<Harness />);
  return { get current() { return adapter; }, ...view, selectWorkspace(id) {
    workspace = id;
    const selected = id === 'ws-two' ? 'conv-c' : 'conv-a';
    useWorkspaceStore.setState({ currentWorkspace: { id }, conversationsLoadedForWorkspace: null,
      activeThreadId: selected, threads: [{ id: selected, activity: [], turns: [] }] });
    view.rerender(<Harness />);
  } };
}

beforeEach(() => {
  useWorkspaceStore.setState({ ...initialStore, currentWorkspace: { id: 'ws-one' }, conversationsLoadedForWorkspace: null,
    activeThreadId: 'conv-a', threads: [{ id: 'conv-a', activity: [], turns: [] }], showThinking: true });
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); useWorkspaceStore.setState(initialStore, true); });

describe('Maestro LocalRuntime substitution — controlled HTTP', () => {
  it('sends its references and renders reasoning/tool/reasoning plus the public persisted history', async () => {
    const http = httpFixture();
    http.histories.set('ws-one:conv-a', [{ id: 17, role: 'user', content: 'História legada' }]);
    vi.stubGlobal('fetch', http.fetch);
    const view = mountMaestro();
    await waitFor(() => expect(view.current.runtime.thread.getState().messages.some((m) => text(m) === 'História legada')).toBe(true));
    act(() => { void view.current.onNewMessage({ text: 'Compare as atas', candidateIds: [3, 7] }); });
    await waitFor(() => expect(http.streams).toHaveLength(1));
    const stream = http.streams[0];
    expect(stream.body).toMatchObject({ conversation_id: 'conv-a', candidate_ids: [3, 7], show_reasoning: true });
    const root = { turn_id: 'turn-a', trajectory_kind: 'main' };
    act(() => {
      stream.push('thought', { ...root, activity_id: 'r1', text: 'Primeira passagem' });
      stream.push('tool_result', { ...root, activity_id: 'tool1', tool_name: 'buscar' });
      stream.push('thought', { ...root, activity_id: 'r2', text: 'Segunda passagem' });
      stream.push('message', { ...root, activity_id: 'm1', text: 'Resultado [candidato:3]', complete: true });
      stream.push('pipeline_step', { ...root, step: 'agent_run', status: 'completed' });
      stream.push('execution_readiness', { ...root, outcome_status: 'completed', ready_for_next_run: true });
      stream.close();
    });
    await waitFor(() => {
      const answer = view.current.runtime.thread.getState().messages.find((m) => text(m).startsWith('Resultado'));
      expect(answer?.content.map((p) => p.type)).toEqual(['reasoning', 'tool-call', 'reasoning', 'text']);
      expect(answer.metadata.custom.turn_id).toBe('turn-a');
    });
    const user = view.current.runtime.thread.getState().messages.find((m) => text(m) === 'Compare as atas');
    expect(user.id).toBe(stream.body.client_message_id);
    expect(view.current.runtime.thread.getState().capabilities.queue).toBe(false);
    expect(useWorkspaceStore.getState().threads.find((t) => t.id === 'conv-a').messages).toBeUndefined();
    expect(http.requests.filter((r) => r.method === 'PUT').every((r) => r.body.messages.every((m) => m.role !== 'assistant' || !m.turn_id))).toBe(true);
  });

  it('admits B with its refs, pauses on CANCEL and dispatches B before C only after durable readiness', async () => {
    const http = httpFixture();
    vi.stubGlobal('fetch', http.fetch);
    const view = mountMaestro();
    await waitFor(() => expect(view.current.runtime.thread.getState().isLoading).toBe(false));
    act(() => { void view.current.onNewMessage({ text: 'A', candidateIds: [1] }); });
    await waitFor(() => expect(http.streams).toHaveLength(1));
    const root = { id: 'turn-a', turn_id: 'turn-a', trajectory_kind: 'main', outcome_status: 'running', ready_for_next_run: false };
    http.turns.set('ws-one:conv-a', [root]);
    act(() => http.streams[0].push('message', { ...root, text: 'A parcial', delta: true }));
    await waitFor(() => expect(view.current.activeStreamTurnId).toBe('turn-a'));
    await act(async () => { await view.current.onNewMessage({ text: 'B', candidateIds: [8, 13] }); });
    const admissionB = http.requests.find((r) => r.method === 'POST' && r.path.endsWith('/queue'));
    expect(admissionB.body.candidate_ids).toEqual([8, 13]);
    expect(http.streams).toHaveLength(1);
    await act(async () => { await view.current.cancelTurn(); });
    await waitFor(() => expect(view.current.runtime.thread.getState().isRunning).toBe(false));
    expect(http.paused.has('ws-one:conv-a')).toBe(true);
    expect(http.streams).toHaveLength(1);
    // A terminal outcome alone is not readiness.
    http.turns.set('ws-one:conv-a', [{ ...root, outcome_status: 'stopped', ready_for_next_run: false }]);
    await act(async () => {});
    expect(http.streams).toHaveLength(1);
    // Readiness is now durable, but B stays paused until the explicit NORMAL C.
    http.turns.set('ws-one:conv-a', [{ ...root, outcome_status: 'stopped', ready_for_next_run: true }]);
    expect(http.streams).toHaveLength(1);
    await act(async () => { await view.current.onNewMessage({ text: 'C', candidateIds: [21] }); });
    await waitFor(() => expect(http.streams).toHaveLength(2));
    expect(http.streams[1].body).toMatchObject({ message: 'B', candidate_ids: [8, 13], client_message_id: admissionB.body.client_message_id });
    act(() => {
      http.streams[1].push('message', { turn_id: 'turn-b', text: 'B concluída', complete: true });
      http.streams[1].push('pipeline_step', { turn_id: 'turn-b', step: 'agent_run', status: 'completed' });
      http.streams[1].push('execution_readiness', { turn_id: 'turn-b', outcome_status: 'completed', ready_for_next_run: true });
      http.streams[1].close();
    });
    await waitFor(() => expect(http.streams).toHaveLength(3));
    expect(http.streams[2].body).toMatchObject({ message: 'C', candidate_ids: [21] });
    expect(http.requests.some((r) => r.path.endsWith('/steering'))).toBe(false);
    expect(http.requests.some((r) => r.method === 'PUT')).toBe(false);
  });

  it('keeps the active answer with conversation A when visiting B and returning', async () => {
    const http = httpFixture();
    http.histories.set('ws-one:conv-b', [{ id: 81, role: 'assistant', content: 'História de B' }]);
    vi.stubGlobal('fetch', http.fetch);
    const view = mountMaestro();
    await waitFor(() => expect(view.current.runtime.thread.getState().isLoading).toBe(false));
    act(() => { void view.current.onNewMessage('A em andamento'); });
    await waitFor(() => expect(http.streams).toHaveLength(1));
    act(() => http.streams[0].push('message', { turn_id: 'turn-a', text: 'Parcial de A', delta: true }));
    await waitFor(() => expect(view.current.runtime.thread.getState().messages.some((m) => text(m) === 'Parcial de A')).toBe(true));
    await act(async () => { await view.current.runtime.threads.switchToThread('conv-b'); });
    await waitFor(() => expect(view.current.runtime.thread.getState().messages.some((m) => text(m) === 'História de B')).toBe(true));
    expect(view.current.runtime.thread.getState().messages.some((m) => text(m) === 'Parcial de A')).toBe(false);
    await act(async () => { await view.current.runtime.threads.switchToThread('conv-a'); });
    await waitFor(() => expect(view.current.runtime.thread.getState().messages.some((m) => text(m) === 'Parcial de A')).toBe(true));
  });

  it('preserves the in-flight public answer when returning to its workspace before backend final persistence', async () => {
    const http = httpFixture();
    http.histories.set('ws-one:conv-a', [{ id: 17, role: 'user', content: 'História de workspace 1' }]);
    http.histories.set('ws-two:conv-c', [{ id: 18, role: 'user', content: 'História de workspace 2' }]);
    vi.stubGlobal('fetch', http.fetch);
    const view = mountMaestro();
    await waitFor(() => expect(view.current.runtime.thread.getState().messages.some((m) => text(m) === 'História de workspace 1')).toBe(true));
    act(() => { void view.current.onNewMessage({ text: 'A em andamento', candidateIds: [3] }); });
    await waitFor(() => expect(http.streams).toHaveLength(1));
    act(() => http.streams[0].push('message', { turn_id: 'turn-a', text: 'Parcial ainda não finalizada', delta: true }));
    await waitFor(() => expect(view.current.runtime.thread.getState().messages.some((m) => text(m) === 'Parcial ainda não finalizada')).toBe(true));
    act(() => view.selectWorkspace('ws-two'));
    await waitFor(() => expect(view.current.runtime.thread.getState().messages.some((m) => text(m) === 'História de workspace 2')).toBe(true));
    expect(view.current.runtime.thread.getState().messages.some((m) => text(m) === 'Parcial ainda não finalizada')).toBe(false);
    // The original server stream continues while its native owner is hidden.
    act(() => http.streams[0].push('message', { turn_id: 'turn-a', text: ' e atualizada em segundo plano', delta: true }));
    act(() => view.selectWorkspace('ws-one'));
    await waitFor(() => expect(view.current.runtime.thread.getState().isLoading).toBe(false));
    await waitFor(() => expect(view.current.runtime.thread.getState().messages.some((m) => text(m) === 'Parcial ainda não finalizada e atualizada em segundo plano')).toBe(true));
    expect(http.streams).toHaveLength(1);
    expect(http.requests.some((r) => r.path.includes('/ws-one/conversations/conv-c')
      || r.path.includes('/ws-two/conversations/conv-a'))).toBe(false);
    expect(http.requests.some((r) => r.path.endsWith('/cancel'))).toBe(false);
  });
});
