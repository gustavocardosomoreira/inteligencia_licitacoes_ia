// @vitest-environment jsdom
import React from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { AssistantRuntimeProvider, ComposerPrimitive } from '@assistant-ui/react';
import { useMaestroRuntimeAdapter } from '../adapters/MaestroRuntimeAdapter';
import { useWorkspaceStore } from '../store/workspaceStore';
import { MaestroThreadSwitcher } from './MaestroThreadSwitcher';

const initialState = useWorkspaceStore.getState();
let capturedRuntime;
let capturedSend;

function Harness() {
  const { runtime, prepareNewThread, onNewMessage } = useMaestroRuntimeAdapter({ workspaceId: 'ws-thread-list' });
  capturedRuntime = runtime;
  capturedSend = onNewMessage;
  return (
    <AssistantRuntimeProvider runtime={runtime}>
      <MaestroThreadSwitcher onNewThreadIntent={prepareNewThread} />
      <ComposerPrimitive.Root aria-label="Composer de teste">
        <ComposerPrimitive.Input aria-label="Mensagem de teste" />
        <ComposerPrimitive.Send aria-label="Enviar mensagem de teste">Enviar</ComposerPrimitive.Send>
      </ComposerPrimitive.Root>
    </AssistantRuntimeProvider>
  );
}

describe('MaestroThreadSwitcher with remote assistant-ui thread runtime', () => {
  let catalog;
  let renameRequest;
  let deleteRequest;

  const conversation = (id, title) => ({
    id,
    title,
    created_at: null,
    updated_at: null,
    sdk_conversation_id: null,
  });

  const catalogCalls = (method = undefined) => fetch.mock.calls.filter(([url, options = {}]) => (
    String(url).endsWith('/workspace/ws-thread-list/conversations')
      && (options.method || undefined) === method
  ));

  const conversationCalls = (threadId, method) => fetch.mock.calls.filter(([url, options = {}]) => (
    String(url).endsWith(`/workspace/ws-thread-list/conversations/${threadId}`)
      && (options.method || undefined) === method
  ));

  beforeEach(() => {
    window.localStorage.clear();
    catalog = [
      conversation('default', 'Conversa Principal'),
      conversation('conversation-2', 'Análise extra'),
    ];
    renameRequest = async (threadId, options) => {
      const title = JSON.parse(options.body).title;
      const current = catalog.find((item) => item.id === threadId);
      const updated = { ...current, title };
      catalog = catalog.map((item) => item.id === threadId ? updated : item);
      return Response.json(updated);
    };
    deleteRequest = async (threadId) => {
      catalog = catalog.filter((item) => item.id !== threadId);
      let replacement = catalog[0];
      if (!replacement) {
        replacement = conversation('conversation-replacement', 'Conversa substituta');
        catalog = [replacement];
      }
      return Response.json({
        deleted_conversation_id: threadId,
        replacement_conversation: replacement,
      });
    };
    useWorkspaceStore.setState({
      ...initialState,
      currentWorkspace: { id: 'ws-thread-list', name: 'Workspace' },
      activeThreadId: 'default',
      threads: [
        { id: 'default', messages: [], activity: [], turns: [], sdkConversationId: null },
      ],
      conversationsLoadedForWorkspace: 'ws-thread-list',
      showThinking: false,
      error: null,
    }, true);
    vi.stubGlobal('fetch', vi.fn(async (url, options = {}) => {
      const target = String(url);
      if (target.endsWith('/chat/stream') && options.method === 'POST') {
        return new Response(
          'event: pipeline_step\ndata: {"turn_id":"turn-new","step":"agent_run","status":"completed"}\n\n',
          { headers: { 'Content-Type': 'text/event-stream' } },
        );
      }
      if (target.endsWith('/workspace/ws-thread-list/conversations') && !options.method) {
        return Response.json(catalog);
      }
      if (target.endsWith('/workspace/ws-thread-list/conversations') && options.method === 'POST') {
        const title = JSON.parse(options.body).title;
        const created = conversation('conversation-new', title);
        catalog = [...catalog, created];
        return Response.json(created, { status: 201 });
      }
      const match = target.match(/\/workspace\/ws-thread-list\/conversations\/([^/?]+)$/);
      if (match && !options.method) {
        const item = catalog.find((entry) => entry.id === decodeURIComponent(match[1]));
        return item
          ? Response.json(item)
          : Response.json({ detail: 'Conversa não encontrada' }, { status: 404 });
      }
      if (match && options.method === 'PATCH') {
        return renameRequest(decodeURIComponent(match[1]), options);
      }
      if (match && options.method === 'DELETE') {
        return deleteRequest(decodeURIComponent(match[1]), options);
      }
      if (target.includes('/chat')) return Response.json({ messages: [] });
      if (target.includes('/activity')) return Response.json({ activity: [], turns: [] });
      return Response.json({});
    }));
  });

  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
    useWorkspaceStore.setState(initialState, true);
  });

  it('lists workspace threads without creating a phantom conversation and switches remotely', async () => {
    render(<Harness />);
    fireEvent.click(screen.getByLabelText('Selecionar ou criar conversa'));

    expect(await screen.findByText('Análise extra')).toBeTruthy();
    expect(catalogCalls('POST')).toHaveLength(0);

    fireEvent.click(screen.getByText('Análise extra'));
    await waitFor(() => expect(useWorkspaceStore.getState().activeThreadId).toBe('conversation-2'));
    expect(useWorkspaceStore.getState().threads.find((thread) => thread.id === 'conversation-2'))
      .toMatchObject({ id: 'conversation-2', messages: [], activity: [], turns: [] });
    expect(useWorkspaceStore.getState().threads.find((thread) => thread.id === 'conversation-2'))
      .not.toHaveProperty('title');
  });

  it('restores a saved remote selection through the catalog without mirroring metadata', async () => {
    useWorkspaceStore.setState({
      activeThreadId: 'conversation-2',
      threads: [],
      conversationsLoadedForWorkspace: null,
    });

    render(<Harness />);

    await waitFor(() => expect(useWorkspaceStore.getState().conversationsLoadedForWorkspace).toBe('ws-thread-list'));
    expect(useWorkspaceStore.getState().activeThreadId).toBe('conversation-2');
    expect(capturedRuntime.threads.mainItem.getState().remoteId).toBe('conversation-2');
    expect(capturedRuntime.threads.mainItem.getState().title).toBe('Análise extra');
    expect(useWorkspaceStore.getState().threads).toHaveLength(1);
    expect(useWorkspaceStore.getState().threads[0]).toMatchObject({
      id: 'conversation-2', messages: [], activity: [], turns: [], sdkConversationId: null,
    });
    expect(useWorkspaceStore.getState().threads[0]).not.toHaveProperty('title');
  });

  it('surfaces retention failures from the remote catalog without installing a fallback owner', async () => {
    fetch.mockImplementationOnce(async () => Response.json(
      { detail: 'Catálogo expirado pela política de retenção.' },
      { status: 410 },
    ));

    render(<Harness />);

    await waitFor(() => expect(useWorkspaceStore.getState().error)
      .toBe('Catálogo expirado pela política de retenção.'));
    expect(catalogCalls('POST')).toHaveLength(0);
    expect(useWorkspaceStore.getState().threads).toHaveLength(1);
    expect(useWorkspaceStore.getState().threads[0]).toMatchObject({
      id: 'default', messages: [], activity: [], turns: [], sdkConversationId: null,
    });
    expect(useWorkspaceStore.getState().threads[0]).not.toHaveProperty('title');
  });

  it('persists new, rename and confirmed delete directly through the remote catalog', async () => {
    render(<Harness />);
    fireEvent.click(screen.getByLabelText('Selecionar ou criar conversa'));
    await screen.findByText('Análise extra');

    fireEvent.click(screen.getByRole('button', { name: 'Nova Conversa' }));
    await waitFor(() => expect(capturedRuntime.threads.mainItem.getState().status).toBe('new'));
    await act(async () => {
      await capturedRuntime.thread.append('Mensagem na nova conversa');
    });
    await waitFor(() => expect(catalogCalls('POST')).toHaveLength(1));
    expect(JSON.parse(catalogCalls('POST')[0][1].body)).toEqual({ title: 'Nova Conversa' });
    const streamCall = fetch.mock.calls.find(([url, options]) => (
      String(url).endsWith('/chat/stream') && options?.method === 'POST'
    ));
    expect(streamCall).toBeTruthy();
    expect(JSON.parse(streamCall[1].body).conversation_id).toBe('conversation-new');

    fireEvent.click(screen.getByLabelText('Selecionar ou criar conversa'));
    fireEvent.click(screen.getByLabelText('Renomear Análise extra'));
    const input = screen.getByLabelText('Título da conversa');
    fireEvent.change(input, { target: { value: 'Análise revisada' } });
    fireEvent.click(screen.getByLabelText('Salvar título'));
    await waitFor(() => expect(conversationCalls('conversation-2', 'PATCH')).toHaveLength(1));
    expect(JSON.parse(conversationCalls('conversation-2', 'PATCH')[0][1].body))
      .toEqual({ title: 'Análise revisada' });

    const confirmSpy = vi.spyOn(window, 'confirm').mockReturnValue(true);
    fireEvent.click(screen.getByLabelText('Excluir Análise revisada'));
    await waitFor(() => expect(conversationCalls('conversation-2', 'DELETE')).toHaveLength(1));
    expect(confirmSpy).toHaveBeenCalledWith(expect.stringContaining('Análise revisada'));
    confirmSpy.mockRestore();
  });

  it('keeps rename editable and shows the persistence error when the shared rename operation fails', async () => {
    let rejectRename;
    renameRequest = () => new Promise((resolve, reject) => {
      rejectRename = reject;
    });
    render(<Harness />);
    fireEvent.click(screen.getByLabelText('Selecionar ou criar conversa'));
    await screen.findByText('Análise extra');
    fireEvent.click(screen.getByLabelText('Renomear Análise extra'));
    const input = screen.getByLabelText('Título da conversa');
    fireEvent.change(input, { target: { value: 'Análise revisada' } });
    fireEvent.click(screen.getByLabelText('Salvar título'));

    // The editor remains available while persistence is pending.
    expect(screen.getByLabelText('Título da conversa')).toBe(input);
    await waitFor(() => expect(conversationCalls('conversation-2', 'PATCH')).toHaveLength(1));

    await act(async () => {
      rejectRename(new Error('Falha ao salvar o título.'));
      await Promise.resolve();
    });

    expect(screen.getByLabelText('Título da conversa')).toBe(input);
    expect(input.value).toBe('Análise revisada');
    expect(screen.getByRole('alert').textContent).toContain('Falha ao salvar o título.');
    expect(capturedRuntime.threads.getItemById('conversation-2').getState().title).toBe('Análise extra');
  });

  it('closes rename only after the shared operation persists the updated title', async () => {
    let resolveRename;
    renameRequest = (threadId, options) => new Promise((resolve) => {
      resolveRename = () => {
        const title = JSON.parse(options.body).title;
        const current = catalog.find((item) => item.id === threadId);
        const updated = { ...current, title };
        catalog = catalog.map((item) => item.id === threadId ? updated : item);
        resolve(Response.json(updated));
      };
    });
    render(<Harness />);
    fireEvent.click(screen.getByLabelText('Selecionar ou criar conversa'));
    await screen.findByText('Análise extra');
    fireEvent.click(screen.getByLabelText('Renomear Análise extra'));
    const input = screen.getByLabelText('Título da conversa');
    fireEvent.change(input, { target: { value: 'Análise persistida' } });
    fireEvent.click(screen.getByLabelText('Salvar título'));

    await waitFor(() => expect(conversationCalls('conversation-2', 'PATCH')).toHaveLength(1));
    expect(screen.getByLabelText('Título da conversa')).toBe(input);

    await act(async () => {
      resolveRename();
    });

    expect(await screen.findByText('Análise persistida')).toBeTruthy();
    expect(screen.queryByLabelText('Título da conversa')).toBeNull();
  });

  it('validates rename locally and cancels deletion before store mutation', async () => {
    render(<Harness />);
    fireEvent.click(screen.getByLabelText('Selecionar ou criar conversa'));
    await screen.findByText('Análise extra');
    fireEvent.click(screen.getByLabelText('Renomear Análise extra'));

    const input = screen.getByLabelText('Título da conversa');
    fireEvent.change(input, { target: { value: '   ' } });
    fireEvent.click(screen.getByLabelText('Salvar título'));
    expect(screen.getByRole('alert').textContent).toContain('Digite um título');
    expect(conversationCalls('conversation-2', 'PATCH')).toHaveLength(0);

    fireEvent.change(input, { target: { value: 'x'.repeat(121) } });
    fireEvent.click(screen.getByLabelText('Salvar título'));
    expect(screen.getByRole('alert').textContent).toContain('no máximo 120 caracteres');
    expect(conversationCalls('conversation-2', 'PATCH')).toHaveLength(0);

    fireEvent.keyDown(input, { key: 'Escape' });
    const confirmSpy = vi.spyOn(window, 'confirm').mockReturnValue(false);
    fireEvent.click(screen.getByLabelText('Excluir Análise extra'));
    expect(confirmSpy).toHaveBeenCalled();
    expect(conversationCalls('conversation-2', 'DELETE')).toHaveLength(0);
    confirmSpy.mockRestore();
  });

  it('initializes a new durable thread before sending canonical references through Maestro', async () => {
    render(<Harness />);
    fireEvent.click(screen.getByLabelText('Selecionar ou criar conversa'));
    await screen.findByText('Análise extra');
    fireEvent.click(screen.getByRole('button', { name: 'Nova Conversa' }));
    await waitFor(() => expect(capturedRuntime.threads.mainItem.getState().status).toBe('new'));
    await act(async () => {
      await capturedSend({ text: '@candidate-61 compare', candidateIds: [61] });
    });
    expect(catalogCalls('POST')).toHaveLength(1);
    const [, options] = fetch.mock.calls.find(([url, options]) => String(url).endsWith('/chat/stream') && options?.method === 'POST');
    expect(JSON.parse(options.body)).toMatchObject({ conversation_id: 'conversation-new', candidate_ids: [61] });
  });

  it('drops a pending draft when its initialization crosses into another workspace', async () => {
    let releaseCreation;
    const creationGate = new Promise((resolve) => { releaseCreation = resolve; });
    const calls = [];

    fetch.mockImplementation(async (url, options = {}) => {
      const target = String(url);
      const body = options.body ? JSON.parse(options.body) : null;
      calls.push({ target, method: options.method || 'GET', body });

      if (target === 'http://test-api/workspace/A/conversations' && options.method === 'POST') {
        await creationGate;
        return Response.json({ id: 'conv-A', workspace_id: 'A', title: 'A' }, { status: 201 });
      }
      if (target === 'http://test-api/workspace/B/conversations' && options.method === 'POST') {
        return Response.json({ id: 'conv-B', workspace_id: 'B', title: 'B' }, { status: 201 });
      }
      if (target.endsWith('/chat/stream') && options.method === 'POST') {
        return new Response(
          'event: pipeline_step\ndata: {"turn_id":"turn-stale","step":"agent_run","status":"completed"}\n\n',
          { headers: { 'Content-Type': 'text/event-stream' } },
        );
      }
      if (target.endsWith('/chat') && options.method === 'PUT') return Response.json({});
      if (target.includes('/activity')) return Response.json({ activity: [], turns: [], has_more: false });
      if (target.endsWith('/conversations')) return Response.json([]);
      if (target.endsWith('/chat')) return Response.json({ messages: [] });
      return Response.json({});
    });

    function WorkspaceHarness() {
      const workspaceId = useWorkspaceStore((state) => state.currentWorkspace?.id);
      const { runtime } = useMaestroRuntimeAdapter({ workspaceId, apiBase: 'http://test-api' });
      capturedRuntime = runtime;
      return (
        <AssistantRuntimeProvider runtime={runtime}>
          <ComposerPrimitive.Root aria-label="Composer ownership">
            <ComposerPrimitive.Input aria-label="Mensagem ownership" />
            <ComposerPrimitive.Send aria-label="Enviar ownership">Enviar</ComposerPrimitive.Send>
          </ComposerPrimitive.Root>
        </AssistantRuntimeProvider>
      );
    }

    useWorkspaceStore.setState({
      currentWorkspace: { id: 'A', name: 'A' },
      conversationsLoadedForWorkspace: 'A',
      threads: [],
      activeThreadId: null,
    });
    render(<WorkspaceHarness />);

    fireEvent.change(screen.getByLabelText('Mensagem ownership'), {
      target: { value: 'intenção de A' },
    });
    fireEvent.click(screen.getByLabelText('Enviar ownership'));
    await waitFor(() => expect(calls.some((call) => (
      call.target.endsWith('/workspace/A/conversations') && call.method === 'POST'
    ))).toBe(true));

    act(() => useWorkspaceStore.setState({
      currentWorkspace: { id: 'B', name: 'B' },
      conversationsLoadedForWorkspace: 'B',
      threads: [],
      activeThreadId: null,
    }));
    await act(async () => {
      releaseCreation();
      await creationGate;
      await Promise.resolve();
      await Promise.resolve();
    });

    expect(calls.filter((call) => (
      call.target === 'http://test-api/workspace/A/conversations' && call.method === 'POST'
    ))).toHaveLength(1);
    expect(calls.filter((call) => (
      call.target === 'http://test-api/workspace/B/conversations' && call.method === 'POST'
    ))).toHaveLength(0);
    expect(calls.filter((call) => (
      call.target.endsWith('/chat/stream') && call.method === 'POST'
    ))).toHaveLength(0);
    expect(useWorkspaceStore.getState().currentWorkspace?.id).toBe('B');
    expect(useWorkspaceStore.getState().conversationsLoadedForWorkspace).toBe('B');
    fireEvent.change(screen.getByLabelText('Mensagem ownership'), {
      target: { value: 'intenção de B' },
    });
    fireEvent.click(screen.getByLabelText('Enviar ownership'));
    await waitFor(() => expect(calls.filter((call) => (
      call.target.endsWith('/chat/stream') && call.method === 'POST'
    ))).toHaveLength(1));
    expect(calls.find((call) => (
      call.target.endsWith('/chat/stream') && call.method === 'POST'
    ))?.body).toMatchObject({ conversation_id: 'conv-B' });
  });

  it('drops a pending custom Maestro send when initialization crosses a keyed workspace remount', async () => {
    let releaseCreation;
    const creationGate = new Promise((resolve) => { releaseCreation = resolve; });
    const calls = [];

    fetch.mockImplementation(async (url, options = {}) => {
      const target = String(url);
      const body = options.body ? JSON.parse(options.body) : null;
      calls.push({ target, method: options.method || 'GET', body });

      if (target === 'http://test-api/workspace/A/conversations' && options.method === 'POST') {
        await creationGate;
        return Response.json({ id: 'conv-A', workspace_id: 'A', title: 'A' }, { status: 201 });
      }
      if (target === 'http://test-api/workspace/B/conversations' && options.method === 'POST') {
        return Response.json({ id: 'conv-B', workspace_id: 'B', title: 'B' }, { status: 201 });
      }
      if (target.endsWith('/chat/stream') && options.method === 'POST') {
        return new Response(
          'event: pipeline_step\ndata: {"turn_id":"turn-stale","step":"agent_run","status":"completed"}\n\n',
          { headers: { 'Content-Type': 'text/event-stream' } },
        );
      }
      if (target.endsWith('/chat') && options.method === 'PUT') return Response.json({});
      if (target.includes('/activity')) return Response.json({ activity: [], turns: [], has_more: false });
      if (target.endsWith('/conversations')) return Response.json([]);
      if (target.endsWith('/chat')) return Response.json({ messages: [] });
      return Response.json({});
    });

    function WorkspaceHarness({ workspaceId }) {
      const { runtime, onNewMessage } = useMaestroRuntimeAdapter({ workspaceId, apiBase: 'http://test-api' });
      capturedRuntime = runtime;
      capturedSend = onNewMessage;
      return <AssistantRuntimeProvider runtime={runtime}><div>workspace-{workspaceId}</div></AssistantRuntimeProvider>;
    }

    function KeyedWorkspaceRoot() {
      const workspaceId = useWorkspaceStore((state) => state.currentWorkspace?.id);
      return workspaceId ? <WorkspaceHarness key={workspaceId} workspaceId={workspaceId} /> : null;
    }

    useWorkspaceStore.setState({
      currentWorkspace: { id: 'A', name: 'A' },
      conversationsLoadedForWorkspace: 'A',
      threads: [],
      activeThreadId: null,
    });
    render(<KeyedWorkspaceRoot />);
    const staleSend = capturedSend;
    let pendingSend;
    await act(async () => {
      pendingSend = staleSend({ text: '@candidate-61 intenção de A', candidateIds: [61] });
      await Promise.resolve();
    });
    await waitFor(() => expect(calls.some((call) => (
      call.target === 'http://test-api/workspace/A/conversations' && call.method === 'POST'
    ))).toBe(true));

    act(() => useWorkspaceStore.setState({
      currentWorkspace: { id: 'B', name: 'B' },
      conversationsLoadedForWorkspace: 'B',
      threads: [],
      activeThreadId: null,
    }));
    expect(screen.getByText('workspace-B')).toBeTruthy();

    await act(async () => {
      releaseCreation();
      await creationGate;
      await pendingSend;
    });

    expect(calls.filter((call) => (
      call.target.includes('/workspace/A/') && call.target.endsWith('/chat/stream') && call.method === 'POST'
    ))).toEqual([]);
  });

  it('does not mirror operational cache mutations into the native catalog or reload it', async () => {
    render(<Harness />);
    fireEvent.click(screen.getByLabelText('Selecionar ou criar conversa'));
    await screen.findByText('Análise extra');
    expect(catalogCalls()).toHaveLength(1);
    act(() => useWorkspaceStore.setState((state) => ({ threads: [...state.threads,
      { id: 'late-conversation', messages: [], activity: [], turns: [] },
    ] })));
    expect(screen.queryByText('Carregada depois')).toBeNull();
    await act(async () => { await Promise.resolve(); });
    expect(catalogCalls()).toHaveLength(1);
    expect(catalogCalls('POST')).toHaveLength(0);
  });

  it('keeps the server replacement visible after deleting the final conversation', async () => {
    catalog = [conversation('conversation-only', 'Conversa única')];
    useWorkspaceStore.setState({
      activeThreadId: 'conversation-only',
      threads: [
        { id: 'conversation-only', messages: [], activity: [], turns: [] },
      ],
    });

    const confirmSpy = vi.spyOn(window, 'confirm').mockReturnValue(true);
    render(<Harness />);
    fireEvent.click(screen.getByLabelText('Selecionar ou criar conversa'));
    await screen.findByLabelText('Excluir Conversa única');
    fireEvent.click(screen.getByLabelText('Excluir Conversa única'));

    expect(await screen.findByLabelText('Excluir Conversa substituta')).toBeTruthy();
    expect(fetch.mock.calls.filter(([url, options = {}]) => (
      String(url).endsWith('/conversations/conversation-only') && options.method === 'DELETE'
    ))).toHaveLength(1);
    confirmSpy.mockRestore();
  });

  it('keeps rename editable when the real persistence action is rejected by the backend', async () => {
    renameRequest = async () => Response.json(
      { detail: 'Sem autorização para renomear.' },
      { status: 403 },
    );

    render(<Harness />);
    fireEvent.click(screen.getByLabelText('Selecionar ou criar conversa'));
    await screen.findByText('Análise extra');
    fireEvent.click(screen.getByLabelText('Renomear Análise extra'));
    const input = screen.getByLabelText('Título da conversa');
    fireEvent.change(input, { target: { value: 'Título sem permissão' } });
    fireEvent.click(screen.getByLabelText('Salvar título'));

    await waitFor(() => expect(screen.getByRole('alert').textContent).toContain('Sem autorização para renomear.'));
    expect(screen.getByLabelText('Título da conversa')).toBe(input);
    expect(input.value).toBe('Título sem permissão');
    expect(capturedRuntime.threads.getItemById('conversation-2').getState().title).toBe('Análise extra');
    expect(useWorkspaceStore.getState().error).toBe('Sem autorização para renomear.');
  });
});
