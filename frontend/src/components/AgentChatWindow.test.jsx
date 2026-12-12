// @vitest-environment jsdom
import React from 'react';
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { act, render, screen, fireEvent, cleanup, waitFor, within } from '@testing-library/react';
import { useExternalStoreRuntime } from '@assistant-ui/react';
import { AgentChatWindow } from './AgentChatWindow';
import { activityToolSummary } from './MaestroActivity';
import { useWorkspaceStore } from '../store/workspaceStore';

const originalSearchBrowserReferences = useWorkspaceStore.getState().searchBrowserReferences;
const originalLocation = window.location.href;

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
  rawMessages: false,
};
// Legacy presentation fixtures retained for comparison until composed parity.
vi.mock('../adapters/MaestroAgUiRuntimeAdapter', async () => {
  const actual = await import('../test/maestroRuntimeTestUtils');
  return {
    ...actual,
    useMaestroAgUiRuntimeAdapter: () => {
      const activity = mockAdapterState.activity ?? mockAdapterData.activity;
      const turns = mockAdapterState.turns ?? mockAdapterData.turns;
      const projectedMessages = mockAdapterState.rawMessages
        ? mockAdapterData.messages
        : actual.projectAssistantRuntimeMessages(mockAdapterData.messages, activity, turns, true);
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
    // Keep legacy-presentation assertions explicitly scoped to the comparison view.
    window.history.replaceState(null, '', '?maestro-ui=current');
    mockOnNewMessage.mockClear();
    mockAdapterData.resumeCheckpoint = vi.fn();
    mockAdapterData.cancelTurn = vi.fn();
    mockAdapterData.activityHistoryHasMore = null;
    mockAdapterData.activityHistoryStatus = 'idle';
    mockAdapterData.activityHistoryLoading = false;
    mockAdapterData.activityHistoryError = null;
    mockAdapterData.loadMoreActivity.mockClear();
    mockAdapterState.activity = null;
    mockAdapterState.turns = null;
    mockAdapterState.rawMessages = false;
    window.innerWidth = 1024;
    window.localStorage.clear();
    useWorkspaceStore.setState({
      currentWorkspace: { id: 'ws-123', name: 'Pregão Eletrônico 45/2026' },
      activeThreadId: 'conversation-1',
      threads: [{ id: 'conversation-1', activity: [], turns: [] }],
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
    window.history.replaceState(null, '', originalLocation);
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

  it('consumes a Deep Analysis UI intent through the ordinary Maestro message path', async () => {
    useWorkspaceStore.setState({
      pendingMaestroIntent: {
        id: 'intent-151',
        message: 'Faça análise profunda adaptativa de @candidate-37.',
      },
    });

    render(<AgentChatWindow isOpen={true} />);

    await waitFor(() => expect(mockOnNewMessage).toHaveBeenCalledWith({
      text: 'Faça análise profunda adaptativa de @candidate-37.',
      candidateIds: undefined,
    }));
    expect(useWorkspaceStore.getState().pendingMaestroIntent).toBeNull();
    expect(screen.getByTestId('active-chat-window')).toBeDefined();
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
    [false, 'Disponível'],
    [true, 'Em atividade'],
  ])('announces the assistant-ui runtime state while minimized', (running, label) => {
    const previousRunning = mockAdapterData.isRunning;
    mockAdapterData.isRunning = running;
    render(<AgentChatWindow isOpen />);
    expect(screen.getByTestId('resting-chat-pill').textContent).toContain(label);
    mockAdapterData.isRunning = previousRunning;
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

  it('does not create a child inspector from legacy activity projection', () => {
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

    render(<AgentChatWindow isOpen={true} />);
    fireEvent.click(screen.getByTestId('resting-chat-pill'));

    const runActivity = screen.getByTestId('run-activity');
    fireEvent.click(within(runActivity).getByRole('button', { name: /Execução concluída|Atividade da execução/ }));
    expect(within(runActivity).getByText('ler_documento')).toBeDefined();
    expect(within(runActivity).getByText('Item 4.2 exige tração 4x4.')).toBeDefined();
    expect(screen.queryByRole('button', { name: 'Inspecionar Subagente 42' })).toBeNull();
    expect(screen.queryByTestId('subagent-inspector-modal')).toBeNull();
    expect(screen.getByPlaceholderText('Digite sua instrução para o Agente Maestro... (@ ou /)')).toBeDefined();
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
    expect(screen.getByTestId('active-chat-window').className).toContain('maestro-panel--mobile');
    expect(screen.queryByRole('button', { name: 'Inspecionar Trajetória mobile' })).toBeNull();
    expect(screen.queryByTestId('subagent-inspector-modal')).toBeNull();
    expect(screen.getByRole('log')).toBeDefined();
    expect(screen.getByPlaceholderText('Digite sua instrução para o Agente Maestro... (@ ou /)')).toBeDefined();
  });

  it('calls the conversation cancel controller when Interromper is clicked', () => {
    const mockCancel = vi.fn();
    const previousRunning = mockAdapterData.isRunning;
    mockAdapterData.cancelTurn = mockCancel;
    mockAdapterData.isRunning = true;

    render(<AgentChatWindow isOpen={true} />);
    fireEvent.click(screen.getByTestId('resting-chat-pill'));

    const cancelBtn = screen.getByText('Interromper');
    expect(cancelBtn).toBeDefined();

    fireEvent.click(cancelBtn);
    expect(mockCancel).toHaveBeenCalled();
    mockAdapterData.isRunning = previousRunning;
  });

  it('uses the Default composer for canonical references and puts the sole stop button beside the draft', async () => {
    const originalPath = window.location.href;
    const previousRunning = mockAdapterData.isRunning;
    window.history.replaceState(null, '', '/');
    try {
      useWorkspaceStore.setState({ searchBrowserReferences: vi.fn().mockResolvedValue([
        { candidate_id: 61, title: 'Edital 61/2026', reference: '@candidate-61' },
      ]) });
      const ui = render(<AgentChatWindow isOpen />);
      fireEvent.click(screen.getByTestId('resting-chat-pill'));
      const input = await screen.findByRole('textbox', { name: 'Mensagem ao Maestro' }, { timeout: 10000 });
      expect(screen.getByTestId('active-chat-window').dataset.maestroUi).toBe('assistant');
      expect(screen.queryByLabelText('Variações do protótipo')).toBeNull();
      expect(screen.getByText('Cascavel/PR')).toBeDefined();
      fireEvent.change(input, { target: { value: '@edit' } });
      fireEvent.click(await screen.findByRole('option', { name: /Edital 61\/2026/ }));
      fireEvent.change(input, { target: { value: 'Compare o edital' } });
      input.focus();
      fireEvent.click(screen.getByTitle('Minimizar para Botão Ícone'));
      fireEvent.click(screen.getByTestId('resting-chat-pill'));
      expect(screen.getByTestId('chat-composer-input')).toBe(input);
      expect(input.value).toBe('Compare o edital');
      expect(screen.getByRole('button', { name: 'Remover referência Edital 61/2026' })).toBeDefined();
      expect(document.activeElement).toBe(input);
      fireEvent.click(screen.getByRole('button', { name: 'Enviar mensagem ao Maestro' }));
      expect(mockOnNewMessage).toHaveBeenCalledExactlyOnceWith({
        text: '@candidate-61 Compare o edital', candidateIds: [61],
      });

      mockAdapterData.isRunning = true;
      ui.rerender(<AgentChatWindow isOpen />);
      const stop = screen.getByRole('button', { name: 'Interromper execução' });
      expect(input.closest('form').contains(stop)).toBe(true);
      expect(screen.queryByTestId('chat-stop')).toBeNull();
      expect(screen.queryByRole('button', { name: 'Enviar mensagem ao Maestro' })).toBeNull();
      fireEvent.click(stop);
      expect(mockAdapterData.cancelTurn).toHaveBeenCalledOnce();
    } finally {
      mockAdapterData.isRunning = previousRunning;
      window.history.replaceState(null, '', originalPath);
    }
  }, 15000);

  it('collapses all settled assistant frames in one turn to its final speech', async () => {
    const originalPath = window.location.href;
    const previous = {
      messages: mockAdapterData.messages,
      activity: mockAdapterData.activity,
      turns: mockAdapterData.turns,
      isRunning: mockAdapterData.isRunning,
    };
    window.history.replaceState(null, '', '/');
    mockAdapterState.rawMessages = true;
    Object.assign(mockAdapterData, {
      messages: [
        { id: 'user-settled', role: 'user', content: 'Analise.' },
        {
          id: 'settled-turn-intermediate',
          role: 'assistant',
          status: { type: 'requires-action', reason: 'tool-calls' },
          content: [
            { type: 'text', text: 'Fala intermediária que deve recolher.' },
            { type: 'reasoning', id: 'reasoning-settled', text: 'COT PERSISTIDO QUE NÃO PODE APARECER' },
            { type: 'tool-call', toolCallId: 'tool-settled', toolName: 'buscar_pncp',
              args: { query: 'manutenção de elevadores', secret: 'NÃO EXIBIR' }, result: 'Concluída.' },
          ],
        },
        {
          id: 'settled-turn-final',
          role: 'assistant',
          status: { type: 'complete' },
          metadata: { custom: {
            run_started_at: '2026-09-05T12:00:00Z',
            run_completed_at: '2026-09-05T12:00:08Z',
          } },
          content: [{ type: 'text', text: 'Resposta final preservada.' }],
        },
      ],
      activity: [],
      turns: [],
      isRunning: false,
    });
    try {
      render(<AgentChatWindow isOpen />);
      fireEvent.click(screen.getByTestId('resting-chat-pill'));
      await screen.findByRole('textbox', { name: 'Mensagem ao Maestro' }, { timeout: 10000 });

      expect(screen.getByText('Resposta final preservada.')).toBeDefined();
      expect(screen.queryByText('Fala intermediária que deve recolher.')).toBeNull();
      expect(screen.queryByText(/COT PERSISTIDO/)).toBeNull();
      const activity = document.querySelector('[data-slot="run-activity"]');
      expect(activity).toBeDefined();
      expect(within(activity).getByRole('button', { name: 'Trabalhou por 8 s' })).toBeDefined();
      expect(screen.queryByTestId('run-tool-call')).toBeNull();
      fireEvent.click(within(activity).getByRole('button', { name: 'Trabalhou por 8 s' }));
      expect(screen.getByText('Fala intermediária que deve recolher.')).toBeDefined();
      expect(screen.queryByText(/COT PERSISTIDO/)).toBeNull();
      expect(screen.getByTestId('run-tool-call')).toBeDefined();
      expect(screen.getByText('Buscando contratações')).toBeDefined();
      expect(screen.getByText(/manutenção de elevadores/)).toBeDefined();
      expect(screen.queryByText(/NÃO EXIBIR/)).toBeNull();
    } finally {
      Object.assign(mockAdapterData, previous);
      window.history.replaceState(null, '', originalPath);
    }
  }, 15000);

  it('summarizes the newest active tool and keeps the last shown tool between calls', async () => {
    const previous = { ...mockAdapterData };
    const originalPath = window.location.href;
    window.history.replaceState(null, '', '/');
    mockAdapterState.rawMessages = true;
    const first = { type: 'tool-call', toolCallId: 'tool-first', toolName: 'buscar_pncp',
      args: { query: 'piso tátil' } };
    const second = { type: 'tool-call', toolCallId: 'tool-second', toolName: 'ler_documento',
      args: { arquivo: 'projeto.pdf', source_ref: 'interno-privado' } };
    const comment = { type: 'text', text: 'Vou comparar as referências disponíveis.' };
    const setMessages = (parts, running = true) => Object.assign(mockAdapterData, {
      messages: [
        { id: 'user-live', role: 'user', content: 'Analise.' },
        { id: 'assistant-live', role: 'assistant', status: { type: running ? 'running' : 'complete' },
          metadata: { custom: { run_started_at: new Date(Date.now() - 12000).toISOString() } },
          content: parts },
      ],
      activity: [], turns: [], isRunning: running,
    });
    setMessages([comment, first, second]);
    try {
      const { rerender } = render(<AgentChatWindow isOpen />);
      fireEvent.click(screen.getByTestId('resting-chat-pill'));
      await screen.findByRole('textbox', { name: 'Mensagem ao Maestro' }, { timeout: 10000 });
      const activity = document.querySelector('[data-slot="run-activity"]');
      const trigger = within(activity).getByRole('button', { name: 'Trabalhando' });
      expect(trigger.textContent).toContain('Lendo “projeto.pdf”');
      expect(trigger.textContent).toMatch(/\d+ s/);
      expect(screen.queryByText(comment.text)).toBeNull();
      fireEvent.click(trigger);
      expect(screen.getByText(comment.text)).toBeDefined();
      expect(screen.queryByText(/interno-privado/)).toBeNull();
      fireEvent.click(trigger);
      setMessages([comment, first, { ...second, result: 'ok' }]);
      rerender(<AgentChatWindow isOpen />);
      await waitFor(() => expect(within(activity).getByRole('status').textContent).toContain('Buscando “piso tátil”'));
      const followUp = { type: 'text', text: 'Os documentos confirmam a referência.' };
      setMessages([comment, { ...first, result: 'ok' }, { ...second, result: 'ok' }, followUp]);
      rerender(<AgentChatWindow isOpen />);
      await waitFor(() => {
        expect(within(activity).getByRole('status').textContent).toContain('Buscando “piso tátil”');
        expect(screen.queryByText(followUp.text)).toBeNull();
      });
    } finally {
      Object.assign(mockAdapterData, previous);
      window.history.replaceState(null, '', originalPath);
    }
  }, 15000);

  it.each([
    ['complete', 'stop', null],
    ['incomplete', 'cancelled', /Interrompido/],
    ['incomplete', 'error', /Falhou/],
  ])('keeps text-only turns in activity until %s (%s)', async (type, reason, terminalLabel) => {
    const previous = { ...mockAdapterData };
    const originalPath = window.location.href;
    window.history.replaceState(null, '', '/');
    mockAdapterState.rawMessages = true;
    const text = 'O preço de referência é R$ 84,50 por m².';
    const setMessages = status => Object.assign(mockAdapterData, {
      messages: [
        { id: 'user-text-only', role: 'user', content: 'Qual é o preço?' },
        { id: 'assistant-text-only', role: 'assistant', status, content: [{ type: 'text', text }] },
      ],
      activity: [], turns: [], isRunning: status.type === 'running',
    });
    setMessages({ type: 'running' });
    try {
      const { rerender } = render(<AgentChatWindow isOpen />);
      fireEvent.click(screen.getByTestId('resting-chat-pill'));
      await screen.findByRole('textbox', { name: 'Mensagem ao Maestro' }, { timeout: 10000 });
      const activity = document.querySelector('[data-slot="run-activity"]');
      expect(within(activity).getByRole('status').textContent).toBe('Trabalhando');
      expect(screen.queryByText(text)).toBeNull();
      fireEvent.click(within(activity).getByRole('button', { name: 'Trabalhando' }));
      expect(await within(activity).findByText(text)).toBeDefined();
      setMessages({ type, reason });
      rerender(<AgentChatWindow isOpen />);
      if (terminalLabel) {
        const trigger = within(activity).getByRole('button', { name: terminalLabel });
        await waitFor(() => expect(trigger.getAttribute('aria-expanded')).toBe('false'));
        expect(screen.queryByText(text)).toBeNull();
        expect(screen.queryByRole('button', { name: 'Copiar' })).toBeNull();
        fireEvent.click(trigger);
        expect(within(activity).getByText(text)).toBeDefined();
      } else {
        expect(await screen.findByText(text)).toBeDefined();
        expect(document.querySelector('[data-slot="run-activity"]')).toBeNull();
      }
    } finally {
      Object.assign(mockAdapterData, previous);
      window.history.replaceState(null, '', originalPath);
    }
  }, 15000);

  it('uses public tool targets only after complete arguments and rejects internal paths', () => {
    const document = { toolName: 'ler_documento', args: { arquivo: 'projeto.pdf' } };
    expect(activityToolSummary({ ...document, argsText: '{"arquivo":"projeto.pdf' })).toBe('Lendo documento');
    expect(activityToolSummary({ ...document, argsText: '{"arquivo":"projeto.pdf"}' })).toBe('Lendo “projeto.pdf”');
    expect(activityToolSummary({ ...document, args: { arquivo: '/private/projeto.pdf' } })).toBe('Lendo documento');
    expect(activityToolSummary({ toolName: 'obter_detalhes_candidato', args: { candidate_id: 5681 } })).toBe('Consultando contratação 5681');
    expect(activityToolSummary({ toolName: 'internal_tool', args: { query: 'private value' } })).toBe('Executando ferramenta');
  });

  it('labels the canonical price comparability tool and historical transformations', () => {
    expect(activityToolSummary({ toolName: 'precos_comparabilidade_registrar' })).toBe('Registrando comparabilidade');
    expect(activityToolSummary({ toolName: 'precos_salvar' })).toBe('Registrando preço e avaliação');
    expect(activityToolSummary({ toolName: 'precos_base_transformar' })).toBe('Transformando base do preço');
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

  beforeEach(() => {
    window.history.replaceState(null, '', '?maestro-ui=current');
  });

  afterEach(() => {
    Object.assign(mockAdapterData, originalMockData);
    mockAdapterState.activity = null;
    mockAdapterState.turns = null;
    cleanup();
    window.history.replaceState(null, '', originalLocation);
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
        { id: 'act-1', turn_id: 'turn-1', event_type: 'tool', status: 'failed',
          metadata: { tool_name: 'listar_candidatos' }, summary: 'Consulta falhou', created_at: new Date().toISOString() },
        { id: 'act-2', turn_id: 'turn-2', event_type: 'tool', status: 'stopped',
          metadata: { tool_name: 'listar_candidatos' }, summary: 'Consulta interrompida', created_at: new Date().toISOString() }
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
        event_type: 'tool',
        status: 'stopped',
        metadata: { tool_name: 'listar_candidatos' },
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
        event_type: 'tool',
        status: 'running',
        metadata: { tool_name: 'listar_candidatos' },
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

  it('omits reasoning while preserving public tools and the final answer', () => {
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
          { type: 'reasoning', id: '101', text: 'Texto A' },
          { type: 'reasoning', id: '103', text: 'Texto B' },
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
      expect(activity.querySelectorAll('[data-testid="run-reasoning"]')).toHaveLength(0);
      expect(within(activity).getAllByTestId('run-tool-call')).toHaveLength(1);
      expect(screen.queryByText('Texto A')).toBeNull();
      expect(screen.queryByText('Texto B')).toBeNull();
      expect(screen.getByText('Resposta final')).toBeDefined();
    } finally {
      Object.assign(mockAdapterData, previous);
    }
  });

  it('restores one stopped Run Activity with tools and no reasoning summary', () => {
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
    expect(activities[0].textContent).not.toContain('O agente atualizou o raciocínio.');
    expect(activities[0].textContent).toContain('Executando listar_candidatos.');
    expect(activities[0].textContent).toContain('Executando obter_detalhes_candidato.');
    expect(within(activities[0]).getByTestId('run-tool-group')).toBeDefined();
    expect(within(activities[0]).getAllByTestId('run-tool-call')).toHaveLength(2);
  });
});
