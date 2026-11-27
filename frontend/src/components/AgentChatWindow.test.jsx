// @vitest-environment jsdom
import React from 'react';
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { act, render, screen, fireEvent, cleanup, waitFor, within } from '@testing-library/react';
import { useExternalStoreRuntime } from '@assistant-ui/react';
import { AgentChatWindow } from './AgentChatWindow';
import { useWorkspaceStore } from '../store/workspaceStore';

const originalSearchBrowserReferences = useWorkspaceStore.getState().searchBrowserReferences;

const mockAdapterData = {
  messages: [
    { id: 'm1', role: 'user', content: 'Olá Maestro' },
    {
      id: 'm2',
      role: 'assistant',
      content: '| Órgão | Valor |\n|---|---|\n| Cascavel/PR | R$ 685.000 |',
      metadata: { custom: { turn_id: 'turn-1' } },
    }
  ],
  activity: [
    { id: 'act-legacy1', turn_id: 'turn-1', subagent_id: '42', metadata: { tool_name: 'ler_documento' }, summary: 'Item 4.2 exige tração 4x4.', created_at: new Date().toISOString() }
  ],
  turns: [],
  thoughts: [],
  activityHistoryHasMore: null,
  activityHistoryStatus: 'idle',
  activityHistoryLoading: false,
  activityHistoryError: null,
  loadMoreActivity: vi.fn(),
  isRunning: false,
  activeStreamTurnId: null,
};

const mockOnNewMessage = vi.fn();
const mockAdapterState = {
  activity: null,
  turns: null,
};
vi.mock('../adapters/MaestroRuntimeAdapter', async (importOriginal) => {
  const actual = await importOriginal();
  return {
    ...actual,
    useMaestroRuntimeAdapter: () => {
      const activity = mockAdapterState.activity ?? mockAdapterData.activity;
      const turns = mockAdapterState.turns ?? mockAdapterData.turns;
      const projectedMessages = actual.projectAssistantRuntimeMessages(
        mockAdapterData.messages,
        activity,
        turns,
        useWorkspaceStore.getState().showThinking === true,
      );
      const runtime = useExternalStoreRuntime({
        messages: projectedMessages,
        convertMessage: actual.toAssistantUIMessage,
        isRunning: mockAdapterData.isRunning,
        onNew: (message) => mockOnNewMessage(actual.extractUserText(message)),
      });
      return {
        ...mockAdapterData,
        runtime,
        activity,
        turns,
        onNewMessage: mockOnNewMessage,
      };
    },
  };
});

describe('AgentChatWindow Component (Ticket 1 / Issue #77 Comprehensive QA Suite)', () => {
  beforeEach(() => {
    mockOnNewMessage.mockClear();
    mockAdapterData.resumeCheckpoint = undefined;
    mockAdapterData.activityHistoryHasMore = null;
    mockAdapterData.activityHistoryStatus = 'idle';
    mockAdapterData.activityHistoryLoading = false;
    mockAdapterData.activityHistoryError = null;
    mockAdapterData.loadMoreActivity.mockClear();
    mockAdapterState.activity = null;
    mockAdapterState.turns = null;
    window.innerWidth = 1024;
    window.localStorage.clear();
    useWorkspaceStore.setState({
      currentWorkspace: { id: 'ws-123', name: 'Pregão Eletrônico 45/2026' },
      analysisStatus: 'idle',
      analysisProgress: { atual: 0, total: 0 },
      checkpointData: null,
      showThinking: false,
      defaultChatLayout: 'floating',
      respondCheckpoint: vi.fn(),
      cancelDeepAnalysis: vi.fn(),
      pendingMaestroIntent: null,
      searchBrowserReferences: originalSearchBrowserReferences,
    });
  });

  afterEach(() => {
    cleanup();
  });

  it('renders resting icon-only FAB button when minimized at bottom center', () => {
    render(<AgentChatWindow isOpen={true} />);

    const restingBtn = screen.getByTestId('resting-chat-pill');
    expect(restingBtn).toBeDefined();
    expect(restingBtn.title).toBe('Abrir Agente Maestro AI');
  });

  it('expands into active chat window and renders markdown tables cleanly', () => {
    render(<AgentChatWindow isOpen={true} />);

    const restingBtn = screen.getByTestId('resting-chat-pill');
    fireEvent.click(restingBtn);

    expect(screen.getByTestId('active-chat-window')).toBeDefined();
    expect(screen.getByText('Agente Maestro')).toBeDefined();
    expect(screen.getByText('Cascavel/PR')).toBeDefined();
    expect(screen.getByText('R$ 685.000')).toBeDefined();
  });

  it('shows pending activity continuation and retries without hiding loaded history', () => {
    mockAdapterData.activityHistoryHasMore = true;
    mockAdapterData.activityHistoryStatus = 'error';
    mockAdapterData.activityHistoryError = 'Não foi possível carregar a continuação do histórico. A atividade já exibida foi preservada.';

    render(<AgentChatWindow isOpen={true} />);
    fireEvent.click(screen.getByTestId('resting-chat-pill'));

    expect(screen.getByTestId('activity-history-error').textContent).toContain('atividade já exibida foi preservada');
    fireEvent.click(screen.getByTestId('activity-history-retry'));
    expect(mockAdapterData.loadMoreActivity).toHaveBeenCalledTimes(1);
  });

  it('offers an explicit continuation when the loaded activity page has a cursor', () => {
    mockAdapterData.activityHistoryHasMore = true;
    mockAdapterData.activityHistoryStatus = 'ready';

    render(<AgentChatWindow isOpen={true} />);
    fireEvent.click(screen.getByTestId('resting-chat-pill'));

    expect(screen.getByText('Há mais atividade registrada para esta conversa.')).toBeDefined();
    fireEvent.click(screen.getByText('Carregar mais atividade'));
    expect(mockAdapterData.loadMoreActivity).toHaveBeenCalledTimes(1);
  });

  it('consumes a Deep Analysis UI intent through the ordinary Maestro message path', async () => {
    useWorkspaceStore.setState({
      pendingMaestroIntent: {
        id: 'intent-151',
        message: 'Faça análise profunda adaptativa de @candidate-37.',
      },
    });

    render(<AgentChatWindow isOpen={true} />);

    await waitFor(() => expect(mockOnNewMessage).toHaveBeenCalledWith(
      'Faça análise profunda adaptativa de @candidate-37.',
    ));
    expect(useWorkspaceStore.getState().pendingMaestroIntent).toBeNull();
    expect(screen.getByTestId('active-chat-window')).toBeDefined();
  });

  it('shows the safe thread error message for a rejected concurrent turn', () => {
    useWorkspaceStore.setState({
      threads: [{
        id: 'default',
        title: 'Conversa Principal',
        messages: [],
        thoughts: [],
        activity: [],
        sdkConversationId: null,
        analysisStatus: 'erro',
        analysisMessage: 'Já existe uma interação em andamento nesta conversa. Aguarde a conclusão e tente novamente.',
      }],
      activeThreadId: 'default',
    });

    render(<AgentChatWindow isOpen={true} />);
    fireEvent.click(screen.getByTestId('resting-chat-pill'));

    expect(screen.getByRole('alert').textContent).toContain('Já existe uma interação em andamento');
  });

  it('collapses back to resting FAB when minimize button is clicked', () => {
    render(<AgentChatWindow isOpen={true} />);

    // Expand
    fireEvent.click(screen.getByTestId('resting-chat-pill'));
    expect(screen.getByTestId('active-chat-window')).toBeDefined();

    // Minimize
    const minimizeBtn = screen.getByTitle('Minimizar para Botão Ícone');
    fireEvent.click(minimizeBtn);

    expect(screen.getByTestId('resting-chat-pill')).toBeDefined();
  });

  it('keeps the composer and reading position mounted and restores focus after minimizing', () => {
    render(<AgentChatWindow isOpen />);
    fireEvent.click(screen.getByTestId('resting-chat-pill'));
    const input = screen.getByTestId('chat-composer-input');
    const feed = screen.getByRole('log');
    input.focus();
    fireEvent.change(input, { target: { value: 'Rascunho preservado' } });
    feed.scrollTop = 83;
    fireEvent.click(screen.getByTitle('Minimizar para Botão Ícone'));
    const panel = screen.getByTestId('active-chat-window');
    expect(panel.hasAttribute('inert')).toBe(true);
    expect(panel.getAttribute('aria-hidden')).toBe('true');
    expect(document.activeElement).toBe(screen.getByTestId('resting-chat-pill'));
    fireEvent.click(screen.getByTestId('resting-chat-pill'));
    expect(screen.getByTestId('chat-composer-input')).toBe(input);
    expect(input.value).toBe('Rascunho preservado');
    expect(feed.scrollTop).toBe(83);
    expect(document.activeElement).toBe(input);
    expect(panel.hasAttribute('inert')).toBe(false);
  });

  it.each([
    ['idle', false, [], 'Disponível'],
    ['analisando', false, [{ id: 'running', outcome_status: 'running' }], 'Em atividade'],
    ['idle', true, [], 'Em atividade'],
    ['checkpoint', true, [], 'Decisão pendente'],
    ['erro', false, [], 'Erro'],
    ['idle', false, [{ id: 'finished', outcome_status: 'completed' }], 'Concluído'],
    ['parado', false, [], 'Stopped'],
  ])('announces the real %s runtime state while minimized', (status, running, turns, label) => {
    useWorkspaceStore.setState({ threads: [], analysisStatus: status });
    const previousRunning = mockAdapterData.isRunning;
    const previousTurns = mockAdapterData.turns;
    Object.assign(mockAdapterData, { isRunning: running, turns });
    render(<AgentChatWindow isOpen />);
    expect(screen.getByTestId('resting-chat-pill').textContent).toContain(label);
    Object.assign(mockAdapterData, { isRunning: previousRunning, turns: previousTurns });
  });

  it('does not pull the reader away from older messages when streaming updates arrive', async () => {
    const originalMessages = mockAdapterData.messages;
    const scrollTo = vi.spyOn(HTMLElement.prototype, 'scrollTo');
    try {
      const { rerender } = render(<AgentChatWindow isOpen />);
      fireEvent.click(screen.getByTestId('resting-chat-pill'));
      const feed = screen.getByRole('log');
      Object.defineProperties(feed, { scrollHeight: { value: 1000 }, clientHeight: { value: 200 } });
      await waitFor(() => expect(scrollTo).toHaveBeenCalled());
      // jsdom's scrollTo shim does not clamp or dispatch the browser's scroll event.
      feed.scrollTop = 800;
      fireEvent.scroll(feed);
      fireEvent.pointerDown(feed);
      feed.scrollTop = 100;
      fireEvent.scroll(feed);
      scrollTo.mockClear();
      mockAdapterData.messages = [...originalMessages, { id: 'new', role: 'assistant', content: 'Resposta nova' }];
      await act(async () => rerender(<AgentChatWindow isOpen />));
      expect(scrollTo).not.toHaveBeenCalled();
      expect(feed.scrollTop).toBe(100);
    } finally {
      mockAdapterData.messages = originalMessages;
      scrollTo.mockRestore();
    }
  });

  it('uses Escape for the open conversation menu before minimizing the panel', () => {
    render(<AgentChatWindow isOpen />);
    fireEvent.click(screen.getByTestId('resting-chat-pill'));
    const switcher = screen.getByLabelText('Selecionar ou criar conversa');
    const switcherDetails = switcher.closest('details');
    fireEvent.click(switcher);
    expect(switcherDetails.open).toBe(true);
    fireEvent.keyDown(switcher, { key: 'Escape' });
    expect(switcherDetails.open).toBe(false);
    expect(screen.getByTestId('active-chat-window').getAttribute('aria-hidden')).toBe('false');
    fireEvent.keyDown(switcher, { key: 'Escape' });
    expect(screen.getByTestId('active-chat-window').getAttribute('aria-hidden')).toBe('true');
  });

  it('keeps keyboard focus inside the mobile sheet until Escape returns to the launcher', () => {
    window.innerWidth = 500;
    render(<AgentChatWindow isOpen />);
    fireEvent.click(screen.getByTestId('resting-chat-pill'));
    const dialog = screen.getByRole('dialog', { name: 'Conversa com o Maestro' });
    const handle = screen.getByTestId('mobile-drag-handle');
    const input = screen.getByTestId('chat-composer-input');
    expect(dialog.getAttribute('aria-modal')).toBe('true');
    input.focus(); // Empty composer: disabled send leaves input last in tab order.
    fireEvent.keyDown(input, { key: 'Tab' });
    expect(document.activeElement).toBe(handle);
    fireEvent.keyDown(handle, { key: 'Tab', shiftKey: true });
    expect(document.activeElement).toBe(input);
    fireEvent.keyDown(input, { key: 'Escape' });
    expect(document.activeElement).toBe(screen.getByTestId('resting-chat-pill'));
  });

  it('preserves selected candidate references through minimize and controlled visibility changes', async () => {
    useWorkspaceStore.setState({ searchBrowserReferences: vi.fn().mockResolvedValue([
      { candidate_id: 37, reference: '@candidate-37', title: 'Equipamento de teste' },
    ]) });
    const { rerender } = render(<AgentChatWindow isOpen />);
    fireEvent.click(screen.getByTestId('resting-chat-pill'));
    const input = screen.getByTestId('chat-composer-input');
    fireEvent.change(input, { target: { value: '@equipa' } });
    fireEvent.click(await screen.findByRole('option', { name: /Equipamento de teste/ }));
    fireEvent.change(input, { target: { value: 'Verifique a garantia' } });
    fireEvent.click(screen.getByTitle('Minimizar para Botão Ícone'));
    rerender(<AgentChatWindow isOpen={false} />);
    rerender(<AgentChatWindow isOpen />);
    fireEvent.click(screen.getByTestId('resting-chat-pill'));
    expect(screen.getByLabelText('Remover referência Equipamento de teste')).toBeTruthy();
    expect(screen.getByTestId('chat-composer-input')).toBe(input);
    fireEvent.click(screen.getByTestId('chat-send'));
    expect(mockOnNewMessage).toHaveBeenCalledWith({
      text: '@candidate-37 Verifique a garantia', candidateIds: [37],
    });
  });

  it('does not carry a selected candidate reference into another thread in the same workspace', async () => {
    useWorkspaceStore.setState({
      activeThreadId: 'thread-A',
      threads: [
        { id: 'thread-A', messages: [], activity: [], turns: [] },
        { id: 'thread-B', messages: [], activity: [], turns: [] },
      ],
      searchBrowserReferences: vi.fn().mockResolvedValue([
        { candidate_id: 37, reference: '@candidate-37', title: 'Equipamento de A' },
      ]),
    });
    render(<AgentChatWindow isOpen />);
    fireEvent.click(screen.getByTestId('resting-chat-pill'));
    const input = screen.getByTestId('chat-composer-input');
    fireEvent.change(input, { target: { value: '@equipa' } });
    fireEvent.click(await screen.findByRole('option', { name: /Equipamento de A/ }));

    act(() => useWorkspaceStore.getState().switchThread('thread-B'));
    expect(useWorkspaceStore.getState().activeThreadId).toBe('thread-B');
    fireEvent.change(input, { target: { value: 'Mensagem exclusiva de B' } });
    fireEvent.submit(input.closest('form'));

    await waitFor(() => expect(mockOnNewMessage).toHaveBeenCalledWith('Mensagem exclusiva de B'));
  });

  it('uses immediate scrolling for reduced motion when following new output', async () => {
    const originalMessages = mockAdapterData.messages;
    const originalMatchMedia = window.matchMedia;
    const scrollTo = vi.spyOn(HTMLElement.prototype, 'scrollTo');
    window.matchMedia = vi.fn((query) => ({ ...originalMatchMedia(query), matches: true }));
    try {
      const { rerender } = render(<AgentChatWindow isOpen />);
      fireEvent.click(screen.getByTestId('resting-chat-pill'));
      const feed = screen.getByRole('log');
      let scrollHeight = 200;
      Object.defineProperties(feed, {
        scrollHeight: { get: () => scrollHeight },
        clientHeight: { value: 200 },
      });
      await waitFor(() => expect(scrollTo).toHaveBeenCalledWith({ top: 200, behavior: 'instant' }));
      scrollTo.mockClear();
      scrollHeight = 400;
      mockAdapterData.messages = [...originalMessages, { id: 'reduced', role: 'assistant', content: 'Atualização' }];
      rerender(<AgentChatWindow isOpen />);
      await waitFor(() => expect(scrollTo).toHaveBeenCalledWith({ top: 400, behavior: 'instant' }));
    } finally {
      mockAdapterData.messages = originalMessages;
      window.matchMedia = originalMatchMedia;
      scrollTo.mockRestore();
    }
  });

  it('follows Settings on desktop without a local layout override button', () => {
    render(<AgentChatWindow isOpen={true} />);

    // Expand
    fireEvent.click(screen.getByTestId('resting-chat-pill'));

    expect(screen.queryByTitle('Fixar no Painel Lateral (Drawer)')).toBeNull();
    act(() => useWorkspaceStore.getState().setDefaultChatLayout('drawer'));
    expect(screen.getByTestId('active-chat-window').dataset.layout).toBe('drawer');
    expect(screen.queryByTitle('Desafixar para Janela Central')).toBeNull();
  });

  it('provides an accessible floating-panel resize handle with sensible desktop bounds', () => {
    render(<AgentChatWindow isOpen={true} />);
    fireEvent.click(screen.getByTestId('resting-chat-pill'));

    const panel = screen.getByTestId('active-chat-window');
    const resizeHandle = screen.getByTestId('agent-resize-handle');

    expect(panel.style.width).toBe('620px');
    expect(panel.style.height).toBe('440px');
    expect(resizeHandle.getAttribute('role')).toBe('separator');
    expect(resizeHandle.getAttribute('aria-label')).toBe('Redimensionar janela do Agente Maestro');
    expect(resizeHandle.getAttribute('aria-orientation')).toBe('horizontal');
    expect(resizeHandle.getAttribute('tabindex')).toBe('0');
    expect(resizeHandle.style.top).toBe('0px');
    expect(resizeHandle.style.bottom).toBe('');
    expect(panel.style.left).toBe('calc(50% - 310px)');
    expect(panel.style.transform).toBe('');

    fireEvent.keyDown(resizeHandle, { key: 'ArrowUp' });
    expect(panel.style.height).toBe('456px');
    fireEvent.keyDown(resizeHandle, { key: 'ArrowDown' });
    expect(panel.style.height).toBe('440px');
  });

  it('resizes the floating panel with pointer input and persists its bounds', () => {
    const { unmount } = render(<AgentChatWindow isOpen={true} />);
    fireEvent.click(screen.getByTestId('resting-chat-pill'));

    const resizeHandle = screen.getByTestId('agent-resize-handle');
    fireEvent.pointerDown(resizeHandle, { clientX: 500, clientY: 400, pointerId: 1 });
    fireEvent.pointerMove(window, { clientX: 580, clientY: 340, pointerId: 1 });
    fireEvent.pointerUp(window, { clientX: 580, clientY: 340, pointerId: 1 });

    expect(screen.getByTestId('active-chat-window').style.width).toBe('700px');
    expect(screen.getByTestId('active-chat-window').style.height).toBe('500px');
    expect(screen.getByTestId('active-chat-window').style.left).toBe('calc(50% - 350px)');

    unmount();
    render(<AgentChatWindow isOpen={true} />);
    fireEvent.click(screen.getByTestId('resting-chat-pill'));

    expect(screen.getByTestId('active-chat-window').style.width).toBe('700px');
    expect(screen.getByTestId('active-chat-window').style.height).toBe('500px');
  });

  it('restores the floating panel when its resize pointer is cancelled', () => {
    render(<AgentChatWindow isOpen={true} />);
    fireEvent.click(screen.getByTestId('resting-chat-pill'));

    const resizeHandle = screen.getByTestId('agent-resize-handle');
    fireEvent.pointerDown(resizeHandle, { clientX: 500, clientY: 400, pointerId: 1 });
    fireEvent.pointerMove(window, { clientX: 580, clientY: 340, pointerId: 1 });
    fireEvent.pointerCancel(window, { clientX: 580, clientY: 340, pointerId: 1 });

    expect(screen.getByTestId('active-chat-window').style.width).toBe('620px');
    expect(screen.getByTestId('active-chat-window').style.height).toBe('440px');
  });

  it('preserves desktop panel preferences while loading on mobile and restores them on desktop', () => {
    window.localStorage.setItem('maestro_agent_panel_bounds_v1', JSON.stringify({
      floating: { width: 700, height: 500 },
      drawer: { width: 560, height: null },
    }));
    window.innerWidth = 500;

    render(<AgentChatWindow isOpen={true} />);
    fireEvent.click(screen.getByTestId('resting-chat-pill'));
    expect(screen.getByTestId('active-chat-window').style.width).toBe('100%');

    window.innerWidth = 1024;
    fireEvent(window, new Event('resize'));
    expect(screen.getByTestId('active-chat-window').style.width).toBe('700px');
    expect(screen.getByTestId('active-chat-window').style.height).toBe('500px');
  });

  it('supports keyboard resizing without coupling the floating and drawer layouts', () => {
    const { rerender } = render(<AgentChatWindow isOpen={true} displayMode="drawer" />);
    fireEvent.click(screen.getByTestId('resting-chat-pill'));

    const drawerHandle = screen.getByTestId('agent-resize-handle');
    expect(drawerHandle.getAttribute('aria-orientation')).toBe('vertical');
    expect(screen.getByTestId('active-chat-window').style.width).toBe('420px');

    fireEvent.keyDown(drawerHandle, { key: 'ArrowLeft' });
    expect(screen.getByTestId('active-chat-window').style.width).toBe('436px');

    fireEvent.keyDown(drawerHandle, { key: 'Home' });
    expect(screen.getByTestId('active-chat-window').style.width).toBe('360px');

    rerender(<AgentChatWindow isOpen={true} displayMode="floating" />);
    expect(screen.getByTestId('active-chat-window').style.width).toBe('620px');

    rerender(<AgentChatWindow isOpen={true} displayMode="drawer" />);
    expect(screen.getByTestId('active-chat-window').style.width).toBe('360px');
  });

  it('renders AGY 2.0 Question Modal with dynamic options and dispatches decision', async () => {
    const mockRespondCheckpoint = vi.fn();
    useWorkspaceStore.setState({
      analysisStatus: 'checkpoint',
      checkpointData: {
        mensagem: 'Dúvida de similaridade no item 3.',
        opcoes: [
          { id: 'opt_a', label: 'Opção Custom A', desc: 'Descrição da Opção A' },
          { id: 'opt_b', label: 'Opção Custom B', desc: 'Descrição da Opção B' }
        ]
      },
      respondCheckpoint: mockRespondCheckpoint
    });

    render(<AgentChatWindow isOpen={true} />);

    // Open chat
    fireEvent.click(screen.getByTestId('resting-chat-pill'));

    expect(screen.getByTestId('agy-question-modal-overlay')).toBeDefined();
    expect(screen.getByText('Dúvida de similaridade no item 3.')).toBeDefined();
    expect(screen.getByText('Opção Custom A')).toBeDefined();

    // Select second option and confirm
    fireEvent.click(screen.getByText('Opção Custom B'));
    const confirmBtn = screen.getByText('Confirmar Decisão');
    fireEvent.click(confirmBtn);

    await waitFor(() => expect(mockRespondCheckpoint).toHaveBeenCalledWith({
      acao: 'opt_b',
      apenas_potencial: null,
      mensagem_livre: null
    }));
  });

  it('does not reopen a stale global checkpoint after the active thread clears it', () => {
    useWorkspaceStore.setState({
      analysisStatus: 'checkpoint',
      checkpointData: {
        checkpoint_id: 'stale-global',
        pergunta: 'Pergunta já respondida',
        opcoes: [{ id: 'old', label: 'Opção antiga' }],
      },
      threads: [{
        id: 'conversation-2',
        title: 'Conversa ativa',
        messages: [],
        thoughts: [],
        analysisStatus: 'analisando',
        checkpointData: null,
      }],
      activeThreadId: 'conversation-2',
    });

    render(<AgentChatWindow isOpen={true} />);
    fireEvent.click(screen.getByTestId('resting-chat-pill'));

    expect(screen.queryByTestId('agy-question-modal-overlay')).toBeNull();
    expect(screen.queryByText('Pergunta já respondida')).toBeNull();
  });

  it('opens and closes the rich Subagent Inspector modal with canonical safe activity', async () => {
    const originalFetch = global.fetch;
    global.fetch = vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({
        investigation_id: 'investigation-42',
        question: 'Subagente 42',
        status: 'completed',
        trajectory: { id: '42' },
        continuation: { status: 'resumable', next_steps: [], limitations: [] },
        activity: [{
          id: 'activity-child-1',
          tool_name: 'ler_documento',
          summary: 'Item 4.2 exige tração 4x4.',
          status: 'completed',
        }],
        admitted_evidence: [],
      }),
    });
    mockAdapterState.activity = [{
      id: 'activity-child-1',
      turn_id: 'turn-1',
      event_type: 'tool',
      summary: 'Item 4.2 exige tração 4x4.',
      created_at: '2026-09-03T20:00:00Z',
      status: 'completed',
      trajectory_id: '42',
      trajectory_kind: 'child',
      trajectory_attribution: 'verified',
      trajectory_label: 'Subagente 42',
      metadata: { tool_name: 'ler_documento' },
    }];
    mockAdapterState.turns = [{
      id: 'turn-1',
      outcome_status: 'completed',
      started_at: '2026-09-03T20:00:00Z',
      completed_at: '2026-09-03T20:00:01Z',
    }];
    useWorkspaceStore.setState({
      showThinking: true
    });

    try {
      render(<AgentChatWindow isOpen={true} />);
      fireEvent.click(screen.getByTestId('resting-chat-pill'));

      const runActivity = screen.getByTestId('run-activity');
      fireEvent.click(within(runActivity).getByRole('button', { name: /Execução concluída|Atividade da execução/ }));
      const inspectBtn = screen.getByRole('button', { name: 'Inspecionar Subagente 42' });
      expect(inspectBtn).toBeDefined();

      fireEvent.click(inspectBtn);

      // Subagent modal is now visible and hydrates only from the safe projection.
      expect(screen.getByTestId('subagent-inspector-modal')).toBeDefined();
      expect(screen.getAllByText(/Subagente 42/i).length).toBeGreaterThanOrEqual(1);
      expect((await screen.findAllByText(/ler_documento/i)).length).toBeGreaterThanOrEqual(1);
      expect(screen.getAllByText(/Item 4.2 exige tração 4x4./i).length).toBeGreaterThanOrEqual(1);
      expect(global.fetch).toHaveBeenCalledWith(
        '/api/workspace/ws-123/investigation-trajectories/42',
      );
      expect(screen.getByPlaceholderText('Digite sua instrução para o Agente Maestro... (@ ou /)')).toBeDefined();

      // Click back button
      const backBtn = screen.getByText('Voltar ao Chat Principal');
      fireEvent.click(backBtn);

      expect(screen.queryByTestId('subagent-inspector-modal')).toBeNull();
    } finally {
      global.fetch = originalFetch;
    }
  });

  it('keeps one principal mobile inspection surface with the Maestro composer available', () => {
    window.innerWidth = 390;
    mockAdapterState.activity = [{
      id: 'activity-child-mobile',
      turn_id: 'turn-mobile',
      event_type: 'tool',
      summary: 'Documento oficial lido no mobile.',
      created_at: '2026-09-14T12:00:00Z',
      status: 'completed',
      trajectory_id: 'trajectory-mobile',
      trajectory_kind: 'child',
      trajectory_attribution: 'verified',
      trajectory_label: 'Trajetória mobile',
      metadata: { tool_name: 'ler_documento' },
    }];
    mockAdapterState.turns = [{
      id: 'turn-mobile',
      outcome_status: 'completed',
      trajectory_id: 'trajectory-mobile',
    }];
    useWorkspaceStore.setState({ showThinking: true });

    render(<AgentChatWindow isOpen={true} />);
    fireEvent.click(screen.getByTestId('resting-chat-pill'));
    const runActivity = screen.getByTestId('run-activity');
    fireEvent.click(within(runActivity).getByRole('button', { name: /Execução concluída|Atividade da execução/ }));
    fireEvent.click(screen.getByRole('button', { name: 'Inspecionar Trajetória mobile' }));

    expect(screen.getByTestId('active-chat-window').className).toContain('maestro-panel--mobile');
    expect(screen.getByTestId('subagent-inspector-modal')).toBeDefined();
    expect(screen.queryByRole('log')).toBeNull();
    expect(screen.getByPlaceholderText('Digite sua instrução para o Agente Maestro... (@ ou /)')).toBeDefined();
  });

  it('triggers cancelDeepAnalysis when Interromper button is clicked during processing', () => {
    const mockCancel = vi.fn();
    useWorkspaceStore.setState({
      analysisStatus: 'analisando',
      cancelDeepAnalysis: mockCancel
    });

    render(<AgentChatWindow isOpen={true} />);
    fireEvent.click(screen.getByTestId('resting-chat-pill'));

    const cancelBtn = screen.getByText('Interromper');
    expect(cancelBtn).toBeDefined();

    fireEvent.click(cancelBtn);
    expect(mockCancel).toHaveBeenCalled();
  });

  it('minimizes active window when Escape key is pressed', () => {
    render(<AgentChatWindow isOpen={true} />);

    // Expand
    fireEvent.click(screen.getByTestId('resting-chat-pill'));
    expect(screen.getByTestId('active-chat-window')).toBeDefined();

    // Press Escape
    fireEvent.keyDown(window, { key: 'Escape' });

    expect(screen.getByTestId('resting-chat-pill')).toBeDefined();
  });

  it('renders mobile drag handle and minimizes on swipe-down touch gesture on mobile', () => {
    // Set window to mobile viewport
    window.innerWidth = 500;
    fireEvent(window, new Event('resize'));

    render(<AgentChatWindow isOpen={true} />);
    fireEvent.click(screen.getByTestId('resting-chat-pill'));

    const dragHandle = screen.getByTestId('mobile-drag-handle');
    expect(dragHandle).toBeDefined();
    expect(screen.queryByTestId('agent-resize-handle')).toBeNull();
    expect(screen.getByTestId('mobile-resize-handle')).toBeDefined();
    expect(screen.getByTestId('active-chat-window').style.width).toBe('100%');
    expect(screen.getByTestId('active-chat-window').style.height).toBe('88dvh');
    expect(screen.getByTestId('active-chat-window').style.minHeight).toBe('88dvh');
    expect(screen.getByTestId('active-chat-window').style.maxHeight).toBe('100dvh');

    // Simulate touch swipe down (> 70px)
    fireEvent.touchStart(dragHandle, { touches: [{ clientY: 100 }] });
    fireEvent.touchMove(dragHandle, { touches: [{ clientY: 200 }] });
    fireEvent.touchEnd(dragHandle, { changedTouches: [{ clientY: 200 }] });

    // Should be minimized back to resting pill
    expect(screen.getByTestId('resting-chat-pill')).toBeDefined();

    // Reset window width
    window.innerWidth = 1024;
    fireEvent(window, new Event('resize'));
  });

  it('resizes the mobile bottom sheet upward without triggering the close gesture', () => {
    window.innerWidth = 500;
    Object.defineProperty(window, 'innerHeight', { configurable: true, value: 800 });
    fireEvent(window, new Event('resize'));

    render(<AgentChatWindow isOpen={true} />);
    fireEvent.click(screen.getByTestId('resting-chat-pill'));

    const resizeHandle = screen.getByTestId('mobile-resize-handle');
    fireEvent.pointerDown(resizeHandle, { clientY: 400, pointerId: 1 });
    fireEvent.pointerMove(window, { clientY: 100, pointerId: 1 });
    fireEvent.pointerCancel(window, { clientY: 100, pointerId: 1 });
    expect(screen.getByTestId('active-chat-window').style.height).toBe('88dvh');

    fireEvent.pointerDown(resizeHandle, { clientY: 400, pointerId: 2 });
    fireEvent.pointerMove(window, { clientY: 100, pointerId: 2 });
    fireEvent.pointerUp(window, { clientY: 100, pointerId: 2 });

    expect(screen.getByTestId('active-chat-window')).toBeDefined();
    expect(screen.getByTestId('active-chat-window').style.height).toBe('100dvh');
    expect(screen.queryByTestId('resting-chat-pill')).toBeNull();

    fireEvent.pointerDown(resizeHandle, { clientY: 400, pointerId: 3 });
    fireEvent.pointerMove(window, { clientY: 500, pointerId: 3 });
    fireEvent.pointerUp(window, { clientY: 500, pointerId: 3 });
    expect(screen.getByTestId('active-chat-window').style.height).toBe('87.5dvh');

    fireEvent.keyDown(resizeHandle, { key: 'ArrowDown' });
    expect(screen.getByTestId('active-chat-window').style.height).toBe('85.5dvh');
    expect(resizeHandle.getAttribute('role')).toBe('separator');
    expect(resizeHandle.getAttribute('tabindex')).toBe('0');

    window.innerWidth = 1024;
    fireEvent(window, new Event('resize'));
  });
});

describe('AgentChatWindow Activity Pills (Bug 2 & 3)', () => {
  const originalMockData = { ...mockAdapterData };

  afterEach(() => {
    Object.assign(mockAdapterData, originalMockData);
    mockAdapterState.activity = null;
    mockAdapterState.turns = null;
    cleanup();
  });

  it('renders one isolated Run Activity disclosure for each turn', () => {
    useWorkspaceStore.setState({
      currentWorkspace: { id: 'ws-123', name: 'Test' },
      analysisStatus: 'idle',
      showThinking: true
    });
    
    Object.assign(mockAdapterData, {
      messages: [],
      activity: [
        { id: 'act-1', turn_id: 'turn-1', summary: 'Thinking 1', created_at: new Date().toISOString() },
        { id: 'act-2', turn_id: 'turn-2', summary: 'Thinking 2', created_at: new Date().toISOString() }
      ],
      turns: [
        { id: 'turn-1', outcome_status: 'failed' },
        { id: 'turn-2', outcome_status: 'stopped' }
      ],
      thoughts: [],
      isRunning: false
    });

    render(<AgentChatWindow isOpen={true} />);
    fireEvent.click(screen.getByTestId('resting-chat-pill'));

    const activities = screen.getAllByTestId('run-activity');
    expect(activities).toHaveLength(2);
    expect(screen.getByText('Execução com erro')).toBeDefined();
    expect(screen.getByText('Execução interrompida')).toBeDefined();
  });

  it('submits the exact checkpoint snapshot before closing the HITL modal', async () => {
    const resumeCheckpoint = vi.fn().mockResolvedValue({
      status: 'accepted',
      turn_id: 'turn-hitl',
    });
    mockAdapterData.resumeCheckpoint = resumeCheckpoint;
    useWorkspaceStore.setState({
      currentWorkspace: { id: 'ws-123', name: 'Test' },
      analysisStatus: 'idle',
      checkpointData: null,
      activeThreadId: 'conversation-hitl',
      threads: [{
        id: 'conversation-hitl',
        messages: [],
        thoughts: [],
        turns: [],
        analysisStatus: 'checkpoint',
        checkpointData: {
          checkpoint_id: 'checkpoint-hitl',
          turn_id: 'turn-hitl',
          pergunta: 'Qual prioridade?',
          opcoes: [{ id: 'fast', label: 'Rapidez' }],
        },
      }],
    });

    render(<AgentChatWindow isOpen={true} />);
    fireEvent.click(screen.getByTestId('resting-chat-pill'));
    const modal = screen.getByTestId('agy-question-modal-overlay');

    // The live stream may report an error/terminal event immediately after the
    // checkpoint and clear the store projection while the question is still
    // visibly awaiting the user's decision. The rendered modal must retain the
    // exact checkpoint identity it showed to the user.
    useWorkspaceStore.setState((state) => ({
      threads: state.threads.map((thread) => thread.id === 'conversation-hitl'
        ? { ...thread, analysisStatus: 'erro', checkpointData: null }
        : thread),
      analysisStatus: 'erro',
      checkpointData: null,
    }));
    await waitFor(() => expect(screen.getByTestId('agy-question-modal-overlay')).toBeDefined());
    expect(screen.getByText('Qual prioridade?')).toBeDefined();

    fireEvent.click(screen.getByText('Confirmar Decisão'));

    await waitFor(() => expect(resumeCheckpoint).toHaveBeenCalledWith(
      'checkpoint-hitl',
      { selectedOptionIds: ['fast'] },
      { turnId: 'turn-hitl', workspaceId: 'ws-123' },
    ));
    await waitFor(() => expect(modal.isConnected).toBe(false));
  });

  it('keeps the main composer addressed to Maestro while a HITL checkpoint is pending', async () => {
    const resumeCheckpoint = vi.fn().mockResolvedValue({ status: 'accepted' });
    mockAdapterData.resumeCheckpoint = resumeCheckpoint;
    useWorkspaceStore.setState({
      currentWorkspace: { id: 'ws-123', name: 'Test' },
      analysisStatus: 'idle',
      checkpointData: null,
      defaultChatLayout: 'floating',
      activeThreadId: 'conversation-hitl-steering',
      threads: [{
        id: 'conversation-hitl-steering',
        messages: [],
        thoughts: [],
        turns: [],
        analysisStatus: 'checkpoint',
        checkpointData: {
          checkpoint_id: 'checkpoint-separate-path',
          turn_id: 'turn-hitl-steering',
          pergunta: 'Qual prioridade?',
          opcoes: [{ id: 'fast', label: 'Rapidez' }],
        },
      }],
    });

    render(<AgentChatWindow isOpen={true} />);
    fireEvent.click(screen.getByTestId('resting-chat-pill'));
    const input = screen.getByPlaceholderText('Digite sua instrução para o Agente Maestro... (@ ou /)');
    fireEvent.change(input, { target: { value: 'Também considere o prazo de garantia.' } });
    fireEvent.submit(input.closest('form'));

    await waitFor(() => expect(mockOnNewMessage).toHaveBeenCalledWith(
      'Também considere o prazo de garantia.',
    ));
    expect(resumeCheckpoint).not.toHaveBeenCalled();
  });

  it('forwards structured canonical references selected by the composer', async () => {
    const ataId = '00394411000109-1-000061/2026-000007';
    useWorkspaceStore.setState({
      currentWorkspace: { id: 'ws-123', name: 'Test' },
      analysisStatus: 'idle',
      checkpointData: null,
      defaultChatLayout: 'floating',
      searchBrowserReferences: vi.fn().mockResolvedValue([
        {
          candidate_id: 61,
          title: 'Edital 61/2026',
          numero_controle_pncp: '00394411000109-1-000061/2026',
          reference: '@candidate-61',
          ata_pncp_id: ataId,
          ata_numero: 'ARP 61/2026',
        },
      ]),
    });

    render(<AgentChatWindow isOpen={true} />);
    fireEvent.click(screen.getByTestId('resting-chat-pill'));
    const input = screen.getByPlaceholderText('Digite sua instrução para o Agente Maestro... (@ ou /)');
    fireEvent.change(input, { target: { value: '@ata' } });
    fireEvent.click(await screen.findByRole('option', { name: /ARP 61\/2026/i }));
    fireEvent.change(input, { target: { value: 'compare os documentos' } });
    fireEvent.submit(input.closest('form'));

    await waitFor(() => expect(mockOnNewMessage).toHaveBeenCalledWith({
      text: `@candidate-61 [Ata ARP 61/2026 · ${ataId}] compare os documentos`,
      candidateIds: [61],
    }));
  });

  it('recovers pending HITL identity from canonical activity when checkpoint projection lost it', async () => {
    const resumeCheckpoint = vi.fn().mockResolvedValue({
      status: 'accepted',
      turn_id: 'turn-activity-hitl',
    });
    mockAdapterData.resumeCheckpoint = resumeCheckpoint;
    mockAdapterState.activity = [{
      id: 'checkpoint-activity',
      turn_id: 'turn-activity-hitl',
      event_type: 'checkpoint',
      status: 'awaiting_input',
      summary: 'Qual prioridade?',
      metadata: {
        checkpoint_id: 'checkpoint-from-activity',
        options: [
          { id: '1', label: 'Rapidez' },
          { id: '2', label: 'Precisão' },
        ],
      },
    }];
    useWorkspaceStore.setState({
      currentWorkspace: { id: 'ws-123', name: 'Test' },
      analysisStatus: 'checkpoint',
      checkpointData: {
        pergunta: 'Qual prioridade?',
        opcoes: [
          { id: '1', label: 'Rapidez' },
          { id: '2', label: 'Precisão' },
        ],
      },
      activeThreadId: 'conversation-activity-hitl',
      threads: [{
        id: 'conversation-activity-hitl',
        messages: [],
        thoughts: [],
        turns: [],
        analysisStatus: 'checkpoint',
        checkpointData: null,
      }],
    });

    render(<AgentChatWindow isOpen={true} />);
    fireEvent.click(screen.getByTestId('resting-chat-pill'));
    fireEvent.click(screen.getByText('Confirmar Decisão'));

    await waitFor(() => expect(resumeCheckpoint).toHaveBeenCalledWith(
      'checkpoint-from-activity',
      { selectedOptionIds: ['1'] },
      { turnId: 'turn-activity-hitl', workspaceId: 'ws-123' },
    ));
    await waitFor(() => expect(screen.queryByTestId('agy-question-modal-overlay')).toBeNull());
  });

  it('recovers pending HITL identity from persisted activity at click time', async () => {
    const resumeCheckpoint = vi.fn().mockResolvedValue({
      status: 'accepted',
      turn_id: 'turn-persisted-hitl',
    });
    mockAdapterData.resumeCheckpoint = resumeCheckpoint;
    mockAdapterState.activity = [];
    const originalFetch = global.fetch;
    global.fetch = vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({
        turns: [{ id: 'turn-persisted-hitl', outcome_status: 'awaiting_input' }],
        activity: [{
          id: 'checkpoint-persisted',
          turn_id: 'turn-persisted-hitl',
          event_type: 'checkpoint',
          status: 'awaiting_input',
          summary: 'Qual prioridade?',
          metadata: {
            checkpoint_id: 'checkpoint-from-persisted-activity',
            options: [{ id: '1', label: 'Rapidez' }],
          },
        }],
      }),
    });
    useWorkspaceStore.setState({
      currentWorkspace: { id: 'ws-123', name: 'Test' },
      analysisStatus: 'checkpoint',
      checkpointData: {
        pergunta: 'Qual prioridade?',
        opcoes: [{ id: '1', label: 'Rapidez' }],
      },
      activeThreadId: 'conversation-persisted-hitl',
      threads: [{
        id: 'conversation-persisted-hitl',
        messages: [],
        thoughts: [],
        turns: [],
        analysisStatus: 'checkpoint',
        checkpointData: null,
      }],
    });

    try {
      render(<AgentChatWindow isOpen={true} />);
      fireEvent.click(screen.getByTestId('resting-chat-pill'));
      fireEvent.click(screen.getByText('Confirmar Decisão'));

      await waitFor(() => expect(resumeCheckpoint).toHaveBeenCalledWith(
        'checkpoint-from-persisted-activity',
        { selectedOptionIds: ['1'] },
        { turnId: 'turn-persisted-hitl', workspaceId: 'ws-123' },
      ));
      expect(global.fetch).toHaveBeenCalledWith(
        '/api/workspace/ws-123/activity?conversation_id=conversation-persisted-hitl',
      );
      await waitFor(() => expect(screen.queryByTestId('agy-question-modal-overlay')).toBeNull());
    } finally {
      global.fetch = originalFetch;
    }
  });

  it('recovers the turn id when the rendered HITL checkpoint only retained its checkpoint id', async () => {
    const resumeCheckpoint = vi.fn().mockResolvedValue({
      status: 'accepted',
      turn_id: 'turn-persisted-hitl',
    });
    mockAdapterData.resumeCheckpoint = resumeCheckpoint;
    mockAdapterState.activity = [];
    const originalFetch = global.fetch;
    global.fetch = vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({
        turns: [{ id: 'turn-persisted-hitl', outcome_status: 'awaiting_input' }],
        activity: [{
          id: 'checkpoint-persisted',
          turn_id: 'turn-persisted-hitl',
          event_type: 'checkpoint',
          status: 'awaiting_input',
          summary: 'Qual prioridade?',
          metadata: {
            checkpoint_id: 'checkpoint-rendered-without-turn',
            options: [{ id: '1', label: 'Rapidez' }],
          },
        }],
      }),
    });
    useWorkspaceStore.setState({
      currentWorkspace: { id: 'ws-123', name: 'Test' },
      analysisStatus: 'checkpoint',
      checkpointData: null,
      activeThreadId: 'conversation-persisted-hitl',
      threads: [{
        id: 'conversation-persisted-hitl',
        messages: [],
        thoughts: [],
        turns: [],
        analysisStatus: 'checkpoint',
        checkpointData: {
          checkpoint_id: 'checkpoint-rendered-without-turn',
          pergunta: 'Qual prioridade?',
          opcoes: [{ id: '1', label: 'Rapidez' }],
        },
      }],
    });

    try {
      render(<AgentChatWindow isOpen={true} />);
      fireEvent.click(screen.getByTestId('resting-chat-pill'));
      fireEvent.click(screen.getByText('Confirmar Decisão'));

      await waitFor(() => expect(resumeCheckpoint).toHaveBeenCalledWith(
        'checkpoint-rendered-without-turn',
        { selectedOptionIds: ['1'] },
        { turnId: 'turn-persisted-hitl', workspaceId: 'ws-123' },
      ));
      expect(global.fetch).toHaveBeenCalledWith(
        '/api/workspace/ws-123/activity?conversation_id=conversation-persisted-hitl',
      );
      await waitFor(() => expect(screen.queryByTestId('agy-question-modal-overlay')).toBeNull());
    } finally {
      global.fetch = originalFetch;
    }
  });

  it('does not mark completed historical Run Activity as running while a new turn has no id yet', () => {
    useWorkspaceStore.setState({
      currentWorkspace: { id: 'ws-123', name: 'Test' },
      analysisStatus: 'idle',
      showThinking: true,
    });

    Object.assign(mockAdapterData, {
      messages: [{
        id: 'assistant-turn-1',
        role: 'assistant',
        content: 'SIM',
        metadata: { custom: { turn_id: 'turn-1' } },
      }],
      activity: [{
        id: 'act-1',
        turn_id: 'turn-1',
        summary: 'Ferramenta concluída.',
        created_at: '2026-09-05T12:00:00Z',
      }],
      turns: [{
        id: 'turn-1',
        outcome_status: 'completed',
        started_at: '2026-09-05T12:00:00Z',
        completed_at: '2026-09-05T12:00:03Z',
      }],
      activeTurn: { id: 'turn-1', outcome_status: 'completed' },
      isRunning: true,
    });

    render(<AgentChatWindow isOpen={true} />);
    fireEvent.click(screen.getByTestId('resting-chat-pill'));

    const activity = screen.getByTestId('run-activity');
    expect(activity.getAttribute('data-run-outcome')).toBe('completed');
    expect(activity.textContent).toContain('Execução concluída');
    expect(activity.textContent).not.toContain('Execução em andamento');
  });

  it('preserves Run Activity for an assistant turn with no final response', () => {
    useWorkspaceStore.setState({
      currentWorkspace: { id: 'ws-123', name: 'Test' },
      analysisStatus: 'idle',
      showThinking: true,
    });

    Object.assign(mockAdapterData, {
      messages: [{
        id: 'assistant-stopped-empty',
        role: 'assistant',
        content: '   ',
        metadata: { custom: { turn_id: 'turn-stopped-empty' } },
      }],
      activity: [{
        id: 'act-stopped-empty',
        turn_id: 'turn-stopped-empty',
        summary: 'Execução interrompida.',
        created_at: '2026-09-05T12:00:00Z',
      }],
      turns: [{
        id: 'turn-stopped-empty',
        outcome_status: 'stopped',
        started_at: '2026-09-05T12:00:00Z',
        completed_at: '2026-09-05T12:00:08Z',
      }],
      activeTurn: null,
      activeStreamTurnId: null,
      isRunning: false,
    });

    render(<AgentChatWindow isOpen={true} />);
    fireEvent.click(screen.getByTestId('resting-chat-pill'));

    const activity = screen.getByTestId('run-activity');
    expect(activity.textContent).toContain('Execução interrompida');
    expect(activity.closest('[data-testid="chat-message"]')?.getAttribute('data-turn-id')).toBe('turn-stopped-empty');
  });

  it('marks the explicitly active stream turn Run Activity as running', () => {
    useWorkspaceStore.setState({
      currentWorkspace: { id: 'ws-123', name: 'Test' },
      analysisStatus: 'idle',
      showThinking: true,
    });

    Object.assign(mockAdapterData, {
      messages: [{
        id: 'assistant-turn-1',
        role: 'assistant',
        content: '',
        metadata: { custom: { turn_id: 'turn-1' } },
      }],
      activity: [{
        id: 'act-1',
        turn_id: 'turn-1',
        summary: 'Consultando candidatos.',
        created_at: '2026-09-05T12:00:00Z',
      }],
      turns: [{
        id: 'turn-1',
        outcome_status: 'running',
        started_at: '2026-09-05T12:00:00Z',
      }],
      activeStreamTurnId: 'turn-1',
      isRunning: true,
    });

    render(<AgentChatWindow isOpen={true} />);
    fireEvent.click(screen.getByTestId('resting-chat-pill'));

    const activity = screen.getByTestId('run-activity');
    expect(activity.getAttribute('data-run-outcome')).toBe('running');
    expect(activity.textContent).toContain('Execução em andamento');
  });

  it('renders distinct A, tool and B parts in protocol order in verbose mode', () => {
    const previous = { ...mockAdapterData };
    useWorkspaceStore.setState({
      currentWorkspace: { id: 'ws-123', name: 'Test' },
      analysisStatus: 'idle', showThinking: true,
    });
    Object.assign(mockAdapterData, {
      messages: [{
        id: 'ordered-answer', role: 'assistant', turn_id: 'ordered-turn',
        status: { type: 'complete' },
        content: [
          { type: 'reasoning', id: '101', reasoning: 'Texto A' },
          { type: 'reasoning', id: '103', reasoning: 'Texto B' },
          { type: 'text', text: 'Resposta final' },
        ],
      }],
      activity: [
        { id: '101', turn_id: 'ordered-turn', event_type: 'reasoning', summary: 'Resumo A' },
        { id: '102', turn_id: 'ordered-turn', event_type: 'tool', status: 'completed',
          metadata: { tool_name: 'listar_candidatos' }, summary: 'Consulta concluída' },
        { id: '103', turn_id: 'ordered-turn', event_type: 'reasoning', summary: 'Resumo B' },
      ],
      turns: [{ id: 'ordered-turn', outcome_status: 'completed' }],
      isRunning: false,
    });
    try {
      render(<AgentChatWindow isOpen={true} />);
      fireEvent.click(screen.getByTestId('resting-chat-pill'));
      const activity = screen.getByTestId('run-activity');
      fireEvent.click(within(activity).getByRole('button', { name: 'Execução concluída' }));
      const parts = activity.querySelectorAll('[data-testid="run-reasoning"], [data-testid="run-tool-call"]');
      expect(Array.from(parts, (part) => part.textContent)).toEqual([
        'Texto A', 'listar_candidatosConsulta concluída', 'Texto B',
      ]);
      expect(screen.getByText('Resposta final')).toBeDefined();
    } finally {
      Object.assign(mockAdapterData, previous);
    }
  });

  it('restores one stopped Run Activity with grouped tools and provider reasoning', () => {
    useWorkspaceStore.setState({
      currentWorkspace: { id: 'ws-123', name: 'Test' },
      analysisStatus: 'idle',
      showThinking: true,
    });

    Object.assign(mockAdapterData, {
      messages: [{
        id: 'assistant-stopped-reasoning',
        role: 'assistant',
        content: [
          { type: 'reasoning', reasoning: 'Vou consultar a lista e depois os detalhes.' },
          { type: 'text', text: '' },
        ],
        metadata: { custom: { turn_id: 'turn-stopped-reasoning' } },
      }],
      activity: [
        {
          id: 'reasoning-1',
          turn_id: 'turn-stopped-reasoning',
          event_type: 'reasoning',
          status: 'progress',
          summary: 'O agente atualizou o raciocínio.',
          created_at: '2026-09-05T12:00:00Z',
        },
        {
          id: 'tool-1',
          turn_id: 'turn-stopped-reasoning',
          event_type: 'tool',
          status: 'completed',
          summary: 'Executando listar_candidatos.',
          metadata: { tool_name: 'listar_candidatos' },
          created_at: '2026-09-05T12:00:01Z',
        },
        {
          id: 'tool-2',
          turn_id: 'turn-stopped-reasoning',
          event_type: 'tool',
          status: 'completed',
          summary: 'Executando obter_detalhes_candidato.',
          metadata: { tool_name: 'obter_detalhes_candidato' },
          created_at: '2026-09-05T12:00:02Z',
        },
        {
          id: 'stopped-1',
          turn_id: 'turn-stopped-reasoning',
          event_type: 'progress',
          status: 'stopped',
          summary: 'Turno interrompido.',
          metadata: { step: 'turn' },
          created_at: '2026-09-05T12:00:03Z',
        },
      ],
      turns: [{
        id: 'turn-stopped-reasoning',
        outcome_status: 'stopped',
        started_at: '2026-09-05T12:00:00Z',
        completed_at: '2026-09-05T12:00:03Z',
      }],
      activeTurn: null,
      activeStreamTurnId: null,
      isRunning: false,
    });

    render(<AgentChatWindow isOpen={true} />);
    fireEvent.click(screen.getByTestId('resting-chat-pill'));

    const activities = screen.getAllByTestId('run-activity');
    expect(activities).toHaveLength(1);
    expect(activities[0].textContent).toContain('Execução interrompida');
    fireEvent.click(within(activities[0]).getByRole('button', { name: 'Execução interrompida' }));
    expect(activities[0].textContent).toContain('Vou consultar a lista e depois os detalhes.');
    expect(activities[0].textContent).toContain('Executando listar_candidatos.');
    expect(activities[0].textContent).toContain('Executando obter_detalhes_candidato.');
    expect(activities[0].textContent).not.toContain('O agente atualizou o raciocínio.');
    expect(within(activities[0]).getByTestId('run-tool-group')).toBeDefined();
    expect(within(activities[0]).getAllByTestId('run-tool-call')).toHaveLength(2);
  });
});
