// @vitest-environment jsdom
import React from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { AssistantRuntimeProvider } from '@assistant-ui/react';
import { useMaestroAgUiRuntimeAdapter } from '../adapters/MaestroAgUiRuntimeAdapter';
import { useWorkspaceStore } from '../store/workspaceStore';
import { MaestroThreadSwitcher } from './MaestroThreadSwitcher';
import ChatComposer from './ChatComposer';

const initialState = useWorkspaceStore.getState();
let captured;

const conversation = (id, title = id) => ({ id, title, created_at: null, updated_at: null });
const json = (value, init) => Response.json(value, init);
const sse = (...events) => new Response(
  events.map(event => `data: ${JSON.stringify(event)}\n\n`).join(''),
  { headers: { 'Content-Type': 'text/event-stream' } },
);

function Harness() {
  const adapter = useMaestroAgUiRuntimeAdapter({ workspaceId: 'ws-thread-list', apiBase: 'http://test-api' });
  captured = adapter;
  return (
    <AssistantRuntimeProvider runtime={adapter.runtime}>
      <MaestroThreadSwitcher onNewThreadIntent={adapter.prepareNewThread} />
      <ChatComposer handleSendMessage={adapter.onNewMessage} isRunning={adapter.isRunning} />
    </AssistantRuntimeProvider>
  );
}

describe('MaestroThreadSwitcher with native AG-UI thread runtime', () => {
  let catalog;
  let requests;
  let renameFailure;
  let deleteReplacement;

  beforeEach(() => {
    window.localStorage.clear();
    catalog = [
      conversation('conversation-primary', 'Conversa Principal'),
      conversation('conversation-2', 'Análise extra'),
    ];
    requests = [];
    renameFailure = null;
    deleteReplacement = conversation('conversation-replacement', 'Conversa substituta');
    useWorkspaceStore.setState({
      ...initialState,
      currentWorkspace: { id: 'ws-thread-list' },
      activeThreadId: 'conversation-primary',
      threads: [{ id: 'conversation-primary', activity: [], turns: [] }],
      conversationsLoadedForWorkspace: null,
      showThinking: false,
    }, true);

    vi.stubGlobal('fetch', vi.fn(async (url, options = {}) => {
      const target = String(url);
      const method = options.method || 'GET';
      const body = options.body ? JSON.parse(options.body) : null;
      requests.push({ target, method, body });

      if (target === 'http://test-api/workspace/ws-thread-list/conversations' && method === 'GET') {
        return json(catalog);
      }
      if (target === 'http://test-api/workspace/ws-thread-list/conversations' && method === 'POST') {
        const created = conversation('conversation-new', body?.title || 'Nova Conversa');
        catalog = [...catalog, created];
        return json(created);
      }

      const history = target.match(/\/workspace\/ws-thread-list\/conversations\/([^/]+)\/agui\/history$/);
      if (history && method === 'GET') {
        return json({ threadId: decodeURIComponent(history[1]), messages: [], running: false });
      }
      const run = target.match(/\/workspace\/ws-thread-list\/conversations\/([^/]+)\/agui\/run$/);
      if (run && method === 'POST') {
        const threadId = decodeURIComponent(run[1]);
        return sse(
          { type: 'RUN_STARTED', threadId, runId: body.runId },
          { type: 'RUN_FINISHED', threadId, runId: body.runId, result: {} },
        );
      }

      const item = target.match(/\/workspace\/ws-thread-list\/conversations\/([^/?]+)$/);
      if (item && method === 'GET') {
        const id = decodeURIComponent(item[1]);
        return json(catalog.find(entry => entry.id === id) || conversation(id));
      }
      if (item && method === 'PATCH') {
        if (renameFailure) return json({ detail: renameFailure }, { status: 500 });
        const id = decodeURIComponent(item[1]);
        const updated = { ...(catalog.find(entry => entry.id === id) || conversation(id)), title: body.title };
        catalog = catalog.map(entry => entry.id === id ? updated : entry);
        return json(updated);
      }
      if (item && method === 'DELETE') {
        const id = decodeURIComponent(item[1]);
        catalog = catalog.filter(entry => entry.id !== id);
        const replacement = catalog[0] || deleteReplacement;
        if (catalog.length === 0) catalog = [replacement];
        return json({ deleted_conversation_id: id, replacement_conversation: replacement });
      }
      throw new Error(`Unexpected request: ${method} ${target}`);
    }));
  });

  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
    useWorkspaceStore.setState(initialState, true);
    captured = undefined;
  });

  async function mountReady() {
    render(<Harness />);
    await act(async () => { await captured.runtime.threads.getLoadThreadsPromise(); });
    await waitFor(() => expect(captured.runtime.thread.getState().isSendDisabled).toBe(false));
  }

  it('lists and switches remote conversations without creating a phantom conversation', async () => {
    await mountReady();
    fireEvent.click(screen.getByLabelText('Selecionar ou criar conversa'));
    fireEvent.click(await screen.findByText('Análise extra'));
    await waitFor(() => expect(useWorkspaceStore.getState().activeThreadId).toBe('conversation-2'));
    await waitFor(() => expect(captured.runtime.threads.mainItem.getState().remoteId).toBe('conversation-2'));
    expect(requests.filter(request => request.method === 'POST' && request.target.endsWith('/conversations'))).toHaveLength(0);
  });

  it('dismisses on outside pointer interaction while keeping internal interaction open', async () => {
    await mountReady();
    const trigger = screen.getByLabelText('Selecionar ou criar conversa');
    fireEvent.click(trigger);
    const details = trigger.closest('details');
    expect(details.open).toBe(true);

    fireEvent.pointerDown(await screen.findByText('Análise extra'));
    expect(details.open).toBe(true);

    fireEvent.pointerDown(document.body);
    expect(details.open).toBe(false);
  });

  it('creates a native draft and sends canonical references through AG-UI', async () => {
    await mountReady();
    fireEvent.click(screen.getByLabelText('Selecionar ou criar conversa'));
    fireEvent.click(screen.getByText('Nova Conversa'));
    await waitFor(() => expect(captured.runtime.threads.mainItem.getState().remoteId).toBe('conversation-new'));
    await act(async () => {
      expect(await captured.onNewMessage({ text: 'Analise', candidateIds: [61] })).toBe(true);
    });
    await waitFor(() => expect(requests.some(request => request.target.endsWith('/conversation-new/agui/run'))).toBe(true));
    const request = requests.find(entry => entry.target.endsWith('/conversation-new/agui/run'));
    expect(request.body).toMatchObject({
      threadId: 'conversation-new',
      forwardedProps: { runConfig: { workspace_id: 'ws-thread-list', conversation_id: 'conversation-new', candidate_ids: [61] } },
    });
  });

  it('renames only after the remote catalog persists and keeps editing open on failure', async () => {
    await mountReady();
    fireEvent.click(screen.getByLabelText('Selecionar ou criar conversa'));
    fireEvent.click(screen.getByLabelText('Renomear Análise extra'));
    fireEvent.change(screen.getByLabelText('Título da conversa'), { target: { value: 'Análise revisada' } });
    fireEvent.click(screen.getByLabelText('Salvar título'));
    await waitFor(() => expect(requests.some(request => request.method === 'PATCH' && request.body?.title === 'Análise revisada')).toBe(true));
    await waitFor(() => expect(screen.queryByLabelText('Título da conversa')).toBeNull());

    renameFailure = 'Falha ao renomear';
    fireEvent.click(screen.getByLabelText('Renomear Análise revisada'));
    fireEvent.change(screen.getByLabelText('Título da conversa'), { target: { value: 'Outra análise' } });
    fireEvent.click(screen.getByLabelText('Salvar título'));
    expect((await screen.findByRole('alert')).textContent).toContain('Falha ao renomear');
    expect(screen.getByLabelText('Título da conversa')).toBeTruthy();
  });

  it('honors delete confirmation and keeps the server replacement visible after deleting the final conversation', async () => {
    catalog = [conversation('conversation-only', 'Conversa única')];
    useWorkspaceStore.setState({
      activeThreadId: 'conversation-only',
      threads: [{ id: 'conversation-only', activity: [], turns: [] }],
    });
    await mountReady();
    const confirm = vi.spyOn(window, 'confirm').mockReturnValueOnce(false).mockReturnValueOnce(true);
    fireEvent.click(screen.getByLabelText('Selecionar ou criar conversa'));
    fireEvent.click(screen.getByLabelText('Excluir Conversa única'));
    expect(requests.filter(request => request.method === 'DELETE')).toHaveLength(0);
    fireEvent.click(screen.getByLabelText('Excluir Conversa única'));
    await waitFor(() => expect(requests.filter(request => request.method === 'DELETE')).toHaveLength(1));
    expect(await screen.findByLabelText('Excluir Conversa substituta')).toBeTruthy();
    expect(confirm).toHaveBeenCalledTimes(2);
  });
});
