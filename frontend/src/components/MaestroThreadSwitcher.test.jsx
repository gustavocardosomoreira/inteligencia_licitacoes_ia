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
  let createThread;
  let renameThread;
  let deleteThread;
  let switchThread;

  beforeEach(() => {
    window.localStorage.clear();
    createThread = vi.fn(async (title) => {
      const thread = { id: 'conversation-new', title, messages: [], activity: [], turns: [] };
      useWorkspaceStore.setState((state) => ({
        threads: [...state.threads, thread],
        activeThreadId: thread.id,
      }));
      return thread;
    });
    renameThread = vi.fn().mockResolvedValue(true);
    deleteThread = vi.fn().mockResolvedValue(true);
    switchThread = vi.fn((threadId) => useWorkspaceStore.setState({ activeThreadId: threadId }));
    useWorkspaceStore.setState({
      ...initialState,
      currentWorkspace: { id: 'ws-thread-list', name: 'Workspace' },
      activeThreadId: 'default',
      threads: [
        { id: 'default', title: 'Conversa Principal', messages: [], activity: [], turns: [] },
        { id: 'conversation-2', title: 'Análise extra', messages: [], activity: [], turns: [] },
      ],
      createThread,
      renameThread,
      deleteThread,
      switchThread,
      showThinking: false,
    }, true);
    vi.stubGlobal('fetch', vi.fn(async (url, options = {}) => {
      if (String(url).endsWith('/chat/stream') && options.method === 'POST') {
        return new Response(
          'event: pipeline_step\ndata: {"turn_id":"turn-new","step":"agent_run","status":"completed"}\n\n',
          { headers: { 'Content-Type': 'text/event-stream' } },
        );
      }
      if (String(url).includes('/chat')) return Response.json({ messages: [] });
      if (String(url).includes('/activity')) return Response.json({ activity: [], turns: [] });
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
    expect(createThread).not.toHaveBeenCalled();

    fireEvent.click(screen.getByText('Análise extra'));
    await waitFor(() => expect(switchThread).toHaveBeenCalledWith('conversation-2'));
    expect(useWorkspaceStore.getState().activeThreadId).toBe('conversation-2');
  });

  it('delegates new, rename and confirmed delete to WorkspaceStore actions', async () => {
    render(<Harness />);
    fireEvent.click(screen.getByLabelText('Selecionar ou criar conversa'));
    await screen.findByText('Análise extra');

    fireEvent.click(screen.getByRole('button', { name: 'Nova Conversa' }));
    await waitFor(() => expect(capturedRuntime.threads.mainItem.getState().status).toBe('new'));
    await act(async () => {
      await capturedRuntime.thread.append('Mensagem na nova conversa');
    });
    await waitFor(() => expect(createThread).toHaveBeenCalledWith('Nova Conversa'));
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
    await waitFor(() => expect(renameThread).toHaveBeenCalledWith('conversation-2', 'Análise revisada'));

    const confirmSpy = vi.spyOn(window, 'confirm').mockReturnValue(true);
    fireEvent.click(screen.getByLabelText('Excluir Análise revisada'));
    await waitFor(() => expect(deleteThread).toHaveBeenCalledWith('conversation-2'));
    expect(confirmSpy).toHaveBeenCalledWith(expect.stringContaining('Análise revisada'));
    confirmSpy.mockRestore();
  });

  it('keeps rename editable and shows the persistence error when the shared rename operation fails', async () => {
    let rejectRename;
    renameThread.mockImplementation(() => new Promise((resolve, reject) => {
      rejectRename = reject;
    }));
    render(<Harness />);
    fireEvent.click(screen.getByLabelText('Selecionar ou criar conversa'));
    await screen.findByText('Análise extra');
    fireEvent.click(screen.getByLabelText('Renomear Análise extra'));
    const input = screen.getByLabelText('Título da conversa');
    fireEvent.change(input, { target: { value: 'Análise revisada' } });
    fireEvent.click(screen.getByLabelText('Salvar título'));

    // The editor remains available while persistence is pending.
    expect(screen.getByLabelText('Título da conversa')).toBe(input);
    expect(useWorkspaceStore.getState().threads.find((thread) => thread.id === 'conversation-2').title)
      .toBe('Análise extra');
    await waitFor(() => expect(renameThread).toHaveBeenCalledWith('conversation-2', 'Análise revisada'));

    await act(async () => {
      rejectRename(new Error('Falha ao salvar o título.'));
      await Promise.resolve();
    });

    expect(screen.getByLabelText('Título da conversa')).toBe(input);
    expect(input.value).toBe('Análise revisada');
    expect(screen.getByRole('alert').textContent).toContain('Falha ao salvar o título.');
    expect(useWorkspaceStore.getState().threads.find((thread) => thread.id === 'conversation-2').title)
      .toBe('Análise extra');
  });

  it('closes rename only after the shared operation persists the updated title', async () => {
    let resolveRename;
    renameThread.mockImplementation(() => new Promise((resolve) => {
      resolveRename = resolve;
    }));
    render(<Harness />);
    fireEvent.click(screen.getByLabelText('Selecionar ou criar conversa'));
    await screen.findByText('Análise extra');
    fireEvent.click(screen.getByLabelText('Renomear Análise extra'));
    const input = screen.getByLabelText('Título da conversa');
    fireEvent.change(input, { target: { value: 'Análise persistida' } });
    fireEvent.click(screen.getByLabelText('Salvar título'));

    await waitFor(() => expect(renameThread).toHaveBeenCalledWith('conversation-2', 'Análise persistida'));
    expect(screen.getByLabelText('Título da conversa')).toBe(input);

    await act(async () => {
      useWorkspaceStore.setState((state) => ({
        threads: state.threads.map((thread) => thread.id === 'conversation-2'
          ? { ...thread, title: 'Análise persistida' }
          : thread),
      }));
      resolveRename(true);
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
    expect(renameThread).not.toHaveBeenCalled();

    fireEvent.change(input, { target: { value: 'x'.repeat(121) } });
    fireEvent.click(screen.getByLabelText('Salvar título'));
    expect(screen.getByRole('alert').textContent).toContain('no máximo 120 caracteres');
    expect(renameThread).not.toHaveBeenCalled();

    fireEvent.keyDown(input, { key: 'Escape' });
    const confirmSpy = vi.spyOn(window, 'confirm').mockReturnValue(false);
    fireEvent.click(screen.getByLabelText('Excluir Análise extra'));
    expect(confirmSpy).toHaveBeenCalled();
    expect(deleteThread).not.toHaveBeenCalled();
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
    expect(createThread).toHaveBeenCalledTimes(1);
    const [, options] = fetch.mock.calls.find(([url, options]) => String(url).endsWith('/chat/stream') && options?.method === 'POST');
    expect(JSON.parse(options.body)).toMatchObject({ conversation_id: 'conversation-new', candidate_ids: [61] });
  });

  it('updates the library list when workspace conversations hydrate after mount', async () => {
    render(<Harness />);
    fireEvent.click(screen.getByLabelText('Selecionar ou criar conversa'));
    await screen.findByText('Análise extra');
    act(() => useWorkspaceStore.setState((state) => ({ threads: [...state.threads,
      { id: 'late-conversation', title: 'Carregada depois', messages: [], activity: [], turns: [] },
    ] })));
    expect(await screen.findByText('Carregada depois')).toBeTruthy();
    expect(createThread).not.toHaveBeenCalled();
  });
});
