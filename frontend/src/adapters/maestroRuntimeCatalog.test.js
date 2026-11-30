// @vitest-environment jsdom
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { waitFor } from '@testing-library/react';
import { createRemoteThreadListAdapter, createClientMessageId } from './maestroRuntimeCatalog';
import { useWorkspaceStore } from '../store/workspaceStore';

describe('RemoteThreadListAdapter workspace ownership', () => {
  const apiBase = 'http://test-api';
  const initialWorkspaceState = useWorkspaceStore.getState();
  const conversation = (id, title = id) => ({
    id,
    title,
    created_at: null,
    updated_at: null,
  });
  const runtimeThread = (id) => ({
    id,
    messages: [],
    activity: [],
    turns: [],
  });
  const selectWorkspace = ({ id, activeThreadId, loaded = id, error = null, threads = [] }) => {
    useWorkspaceStore.setState({
      currentWorkspace: { id },
      activeThreadId,
      conversationsLoadedForWorkspace: loaded,
      threads,
      error,
    });
  };
  const assertWorkspaceB = ({ activeThreadId = 'b-selected', stored = 'b-selected' } = {}) => {
    const state = useWorkspaceStore.getState();
    expect(state.currentWorkspace?.id).toBe('ws-b');
    expect(state.activeThreadId).toBe(activeThreadId);
    expect(state.threads.map((thread) => thread.id)).toEqual(activeThreadId ? ['b-selected'] : []);
    expect(state.conversationsLoadedForWorkspace).toBe('ws-b');
    expect(state.error).toBe('erro-b-preservado');
    expect(window.localStorage.getItem('maestro_active_conversation:ws-b')).toBe(stored);
  };

  beforeEach(() => {
    window.localStorage.clear();
    vi.restoreAllMocks();
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    window.localStorage.clear();
    useWorkspaceStore.setState(initialWorkspaceState, true);
  });

  it('ignores a stale catalog response after the user switches from workspace A to B', async () => {
    let releaseA;
    vi.stubGlobal('fetch', vi.fn(() => new Promise((resolve) => { releaseA = resolve; })));
    selectWorkspace({
      id: 'ws-a',
      activeThreadId: 'a-selected',
      loaded: null,
      threads: [runtimeThread('a-selected')],
    });
    const pending = createRemoteThreadListAdapter({ apiBase, workspaceId: 'ws-a' }).list();
    await waitFor(() => expect(releaseA).toBeTypeOf('function'));

    window.localStorage.setItem('maestro_active_conversation:ws-b', 'b-selected');
    selectWorkspace({
      id: 'ws-b',
      activeThreadId: 'b-selected',
      threads: [runtimeThread('b-selected')],
      error: 'erro-b-preservado',
    });
    releaseA(Response.json([conversation('a-selected'), conversation('a-other')]));
    await pending;

    assertWorkspaceB();
  });

  it('ignores stale fetch and initialize cache writes after switching to workspace B', async () => {
    for (const operation of ['fetch', 'initialize']) {
      let releaseA;
      vi.stubGlobal('fetch', vi.fn(() => new Promise((resolve) => { releaseA = resolve; })));
      selectWorkspace({
        id: 'ws-a',
        activeThreadId: 'a-selected',
        threads: [runtimeThread('a-selected')],
      });
      const adapter = createRemoteThreadListAdapter({ apiBase, workspaceId: 'ws-a' });
      const pending = operation === 'fetch'
        ? adapter.fetch('a-late')
        : adapter.initialize();
      await waitFor(() => expect(releaseA).toBeTypeOf('function'));

      window.localStorage.setItem('maestro_active_conversation:ws-b', 'b-selected');
      selectWorkspace({
        id: 'ws-b',
        activeThreadId: 'b-selected',
        threads: [runtimeThread('b-selected')],
        error: 'erro-b-preservado',
      });
      releaseA(Response.json(conversation(`a-${operation}-late`)));
      await pending;

      assertWorkspaceB();
      vi.unstubAllGlobals();
    }
  });

  it('ignores stale delete replacement side effects after switching to workspace B', async () => {
    let releaseA;
    vi.stubGlobal('fetch', vi.fn(() => new Promise((resolve) => { releaseA = resolve; })));
    selectWorkspace({
      id: 'ws-a',
      activeThreadId: 'a-selected',
      threads: [runtimeThread('a-selected')],
    });
    const pending = createRemoteThreadListAdapter({ apiBase, workspaceId: 'ws-a' }).delete('a-selected');
    await waitFor(() => expect(releaseA).toBeTypeOf('function'));

    selectWorkspace({
      id: 'ws-b',
      activeThreadId: null,
      threads: [],
      error: 'erro-b-preservado',
    });
    releaseA(Response.json({
      deleted_conversation_id: 'a-selected',
      replacement_conversation: conversation('a-replacement'),
    }));
    await pending;

    assertWorkspaceB({ activeThreadId: null, stored: null });
  });

  it('does not replace workspace B global error with a stale rename failure from A', async () => {
    let releaseA;
    vi.stubGlobal('fetch', vi.fn(() => new Promise((resolve) => { releaseA = resolve; })));
    selectWorkspace({
      id: 'ws-a',
      activeThreadId: 'a-selected',
      threads: [runtimeThread('a-selected')],
    });
    const pending = createRemoteThreadListAdapter({ apiBase, workspaceId: 'ws-a' })
      .rename('a-selected', 'Novo título A');
    await waitFor(() => expect(releaseA).toBeTypeOf('function'));

    window.localStorage.setItem('maestro_active_conversation:ws-b', 'b-selected');
    selectWorkspace({
      id: 'ws-b',
      activeThreadId: 'b-selected',
      threads: [runtimeThread('b-selected')],
      error: 'erro-b-preservado',
    });
    releaseA(Response.json({ detail: 'Falha tardia A' }, { status: 500 }));
    await expect(pending).rejects.toThrow('Falha tardia A');

    assertWorkspaceB();
  });

  it('still applies catalog and fetch results while the adapter workspace remains current', async () => {
    vi.stubGlobal('fetch', vi.fn(async (url) => {
      if (String(url).endsWith('/conversations')) {
        return Response.json([conversation('a-first'), conversation('a-second')]);
      }
      if (String(url).endsWith('/conversations/a-second')) {
        return Response.json(conversation('a-second'));
      }
      throw new Error(`Unexpected fetch: ${url}`);
    }));
    selectWorkspace({ id: 'ws-a', activeThreadId: null, loaded: null, threads: [] });
    const adapter = createRemoteThreadListAdapter({ apiBase, workspaceId: 'ws-a' });

    await adapter.list();
    expect(useWorkspaceStore.getState()).toMatchObject({
      activeThreadId: 'a-first',
      conversationsLoadedForWorkspace: 'ws-a',
    });
    await adapter.fetch('a-second');
    expect(useWorkspaceStore.getState().threads.map((thread) => thread.id)).toEqual(['a-first', 'a-second']);
    expect(window.localStorage.getItem('maestro_active_conversation:ws-a')).toBe('a-first');
  });
});

describe('client message identity', () => {
  it('creates distinct user message IDs', () => {
    const first = createClientMessageId();
    expect(first).toMatch(/^user-/);
    expect(createClientMessageId()).not.toBe(first);
  });
});
