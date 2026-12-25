// @vitest-environment jsdom
import React from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { useExternalStoreRuntime } from '@assistant-ui/react';
import { WorkspacePage } from './WorkspacePage';
import App from '../App';
import { useWorkspaceStore } from '../store/workspaceStore';

vi.mock('./HomePage', () => ({ HomePage: () => null }));
vi.mock('./ConfigPage', () => ({ ConfigPage: () => null }));
vi.mock('../components/LLMStatusBar', () => ({ LLMStatusBar: () => null }));
vi.mock('../components/CriteriaPanel', () => ({ CriteriaPanel: () => null }));
vi.mock('../components/BatchControls', () => ({ BatchControls: () => null }));
vi.mock('../components/CandidateQueue', () => ({
  CandidateQueue: ({ toolbarActions, filtersOpen, onToggleFilters, onVisibleCandidateIdsChange }) => (
    <div data-testid="candidate-queue-mock">
      {toolbarActions}Fila
      <button type="button" aria-label="Abrir filtros" aria-expanded={filtersOpen} onClick={onToggleFilters}>
        Filtros
      </button>
      <button
        type="button"
        data-testid="candidate-queue-visible-two"
        onClick={() => onVisibleCandidateIdsChange?.(['2'])}
      >
        Projetar candidato 2
      </button>
    </div>
  ),
}));
vi.mock('../components/ReportModal', () => ({ ReportModal: () => null }));
// Legacy presentation fixtures retained for comparison until composed parity.
vi.mock('../adapters/MaestroAgUiRuntimeAdapter', async () => {
  const actual = await import('../test/maestroRuntimeTestUtils');
  const messages = [];
  const onNewMessage = vi.fn();
  return {
    ...actual,
    useMaestroAgUiRuntimeAdapter: () => {
      const runtime = useExternalStoreRuntime({
        messages,
        convertMessage: actual.toAssistantUIMessage,
        isRunning: false,
        onNew: (message) => onNewMessage(actual.extractUserText(message)),
      });
      return {
        runtime, messages, activity: [], thoughts: [], turns: [],
        isRunning: false, onNewMessage,
      };
    },
  };
});

function openChat() {
  fireEvent.click(screen.getByTestId('resting-chat-pill'));
  return screen.getByTestId('active-chat-window');
}

function openWorkspaceActions() {
  fireEvent.click(screen.getByRole('button', { name: 'Mais ações do Workspace' }));
}

describe('Workspace chat layout preference', () => {
  beforeEach(() => {
    window.innerWidth = 1280;
    localStorage.clear();
    useWorkspaceStore.setState({
      currentWorkspace: { id: 'ws-1', descricao_necessidade: 'Pesquisa', total_candidates: 0 },
      browserView: 'editais', browserRows: [], isLoadingBrowser: false,
      candidateDecisionStates: { 999: { analysis_lifecycle: 'completed', is_canonical: true } },
      candidateDecisionStatesStatus: 'ready',
      candidateDecisionStatesError: null,
      candidateDecisionStatesWorkspaceId: 'ws-1',
      defaultChatLayout: 'floating',
      threads: [], activeThreadId: 'default', analysisStatus: 'idle',
      analysisProgress: { atual: 0, total: 0 }, checkpointData: null,
      pendingMaestroIntent: null,
    });
  });
  afterEach(() => {
    cleanup();
    vi.useRealTimers();
  });

  it('animates the Workspace actions menu exit before unmounting it', () => {
    vi.useFakeTimers();
    render(<WorkspacePage />);
    openWorkspaceActions();

    const menu = screen.getByRole('menu', { name: 'Ações do Workspace' });
    fireEvent.keyDown(document, { key: 'Escape' });

    expect(menu.dataset.phase).toBe('exiting');
    expect(screen.getByRole('button', { name: 'Mais ações do Workspace' }).getAttribute('aria-expanded')).toBe('true');
    act(() => vi.advanceTimersByTime(140));
    expect(screen.queryByRole('menu')).toBeNull();
    expect(screen.getByRole('button', { name: 'Mais ações do Workspace' }).getAttribute('aria-expanded')).toBe('false');
  });

  it('closes the Workspace actions menu immediately when reduced motion is enabled', () => {
    const originalMatchMedia = window.matchMedia;
    window.matchMedia = vi.fn((query) => ({ ...originalMatchMedia(query), matches: true }));
    try {
      render(<WorkspacePage />);
      openWorkspaceActions();
      fireEvent.keyDown(document, { key: 'Escape' });

      expect(screen.queryByRole('menu')).toBeNull();
      expect(screen.getByRole('button', { name: 'Mais ações do Workspace' }).getAttribute('aria-expanded')).toBe('false');
    } finally {
      window.matchMedia = originalMatchMedia;
    }
  });

  it('supports expected keyboard focus and arrow navigation in the Workspace actions menu', () => {
    render(<WorkspacePage />);
    const trigger = screen.getByRole('button', { name: 'Mais ações do Workspace' });
    trigger.focus();
    openWorkspaceActions();

    const first = screen.getByRole('menuitem', { name: 'Recarregar dados do workspace' });
    const second = screen.getByRole('menuitem', { name: 'Análise profunda' });
    const last = screen.getByRole('menuitem', { name: 'Baixar analisados (ZIP)' });
    expect(document.activeElement).toBe(first);

    fireEvent.keyDown(first, { key: 'ArrowDown' });
    expect(document.activeElement).toBe(second);
    fireEvent.keyDown(second, { key: 'End' });
    expect(document.activeElement).toBe(last);
    fireEvent.keyDown(last, { key: 'ArrowDown' });
    expect(document.activeElement).toBe(first);
    fireEvent.keyDown(first, { key: 'ArrowUp' });
    expect(document.activeElement).toBe(last);
    fireEvent.keyDown(last, { key: 'Home' });
    expect(document.activeElement).toBe(first);

    fireEvent.keyDown(first, { key: 'Escape' });
    expect(document.activeElement).toBe(trigger);
  });

  it('opens and dismisses filters without adding another toolbar row', () => {
    render(<WorkspacePage />);
    const queue = screen.getByTestId('candidate-queue-mock');
    fireEvent.click(screen.getByRole('button', { name: 'Abrir filtros' }));
    const filters = screen.getByRole('region', { name: 'Filtros do Workspace' });
    expect(filters.classList.contains('workspace-filter-popover')).toBe(true);
    expect(screen.getByTestId('candidate-queue-mock')).toBe(queue);
    fireEvent.keyDown(screen.getByRole('button', { name: 'Fechar filtros' }), { key: 'Escape' });
    expect(screen.queryByRole('region', { name: 'Filtros do Workspace' })).toBeNull();
  });

  it.each([
    ['drawer'],
    ['floating'],
  ])('opens the actual chat using the saved %s default', (layout) => {
    useWorkspaceStore.getState().setDefaultChatLayout(layout);
    render(<WorkspacePage />);
    expect(openChat().dataset.layout).toBe(layout);
    expect(localStorage.getItem('maestro_default_chat_layout')).toBe(layout);
  });

  it('keeps the Settings layout through rerenders and navigation without a duplicate Workspace control', () => {
    useWorkspaceStore.getState().setDefaultChatLayout('drawer');
    const view = render(<WorkspacePage />);
    openChat();
    view.rerender(<WorkspacePage />);
    expect(screen.getByTestId('active-chat-window').dataset.layout).toBe('drawer');
    openWorkspaceActions();
    expect(screen.queryByRole('menuitemradio')).toBeNull();
    expect(screen.queryByTitle('Desafixar para Janela Central')).toBeNull();

    view.unmount();
    render(<WorkspacePage />);
    expect(openChat().dataset.layout).toBe('drawer');
    expect(localStorage.getItem('maestro_default_chat_layout')).toBe('drawer');
  });

  it('uses a newly selected Settings default when returning to the Workspace', () => {
    useWorkspaceStore.getState().setDefaultChatLayout('drawer');
    const view = render(<WorkspacePage />);
    view.unmount();
    act(() => useWorkspaceStore.getState().setDefaultChatLayout('floating'));
    render(<WorkspacePage />);
    expect(openChat().dataset.layout).toBe('floating');
  });

  it('opens the actual chat using the saved floating default', () => {
    useWorkspaceStore.getState().setDefaultChatLayout('floating');
    render(<WorkspacePage />);
    expect(openChat().dataset.layout).toBe('floating');
    expect(localStorage.getItem('maestro_default_chat_layout')).toBe('floating');
  });

  it('keeps the chosen layout when the active Workspace changes without unmounting', () => {
    useWorkspaceStore.getState().setDefaultChatLayout('drawer');
    render(<WorkspacePage />);
    openChat();
    act(() => useWorkspaceStore.setState({ currentWorkspace: { id: 'ws-2' } }));
    expect(screen.getByTestId('active-chat-window').dataset.layout).toBe('drawer');
  });

  it('keeps the mobile sheet and restores the desktop drawer after resizing', () => {
    useWorkspaceStore.getState().setDefaultChatLayout('drawer');
    window.innerWidth = 390;
    render(<WorkspacePage />);
    expect(openChat().style.width).toBe('100%');
    window.innerWidth = 1280;
    fireEvent(window, new Event('resize'));
    expect(screen.getByTestId('active-chat-window').dataset.layout).toBe('drawer');
    expect(screen.getByTestId('active-chat-window').style.width).not.toBe('100%');
  });

  it('moves real workspace actions into one overflow menu without prototype layout labels', () => {
    render(<WorkspacePage />);

    expect(screen.queryByRole('button', { name: 'Floating Bar' })).toBeNull();
    expect(screen.queryByRole('button', { name: 'Overlay Drawer' })).toBeNull();
    openWorkspaceActions();

    expect(screen.getByRole('menuitem', { name: 'Recarregar dados do workspace' })).toBeDefined();
    expect(screen.getByRole('menuitem', { name: 'Análise profunda' })).toBeDefined();
    expect(screen.queryByRole('menuitem', { name: 'Mostrar filtros' })).toBeNull();
    expect(screen.queryByRole('menuitem', { name: 'Relatório Art. 23' })).toBeNull();
    expect(screen.getByRole('button', { name: 'Abrir filtros' })).toBeDefined();
    expect(screen.getByRole('button', { name: 'Relatório Art. 23' })).toBeDefined();
    expect(screen.queryByRole('menuitemradio')).toBeNull();

    fireEvent.keyDown(document, { key: 'Escape' });
    expect(screen.queryByRole('menu')).toBeNull();
  });

  it('disables analyzed export with a visible reason when the global decision projection is confirmed empty', () => {
    useWorkspaceStore.setState({
      candidateDecisionStates: {},
      candidateDecisionStatesStatus: 'ready',
      candidateDecisionStatesWorkspaceId: 'ws-1',
    });
    render(<WorkspacePage />);
    openWorkspaceActions();

    expect(screen.getByRole('menuitem', { name: 'Baixar analisados (ZIP)' }).disabled).toBe(true);
    expect(screen.getByText('Nenhuma análise concluída.')).toBeDefined();
  });

  it('uses the global decision projection even when the completed candidate is outside the visible page', () => {
    useWorkspaceStore.setState({
      browserRows: [{ candidate_id: 1 }],
      candidateDecisionStates: {
        1: { analysis_lifecycle: 'running', is_canonical: true },
        200: { analysis_lifecycle: 'completed', is_canonical: true },
      },
      candidateDecisionStatesStatus: 'ready',
      candidateDecisionStatesWorkspaceId: 'ws-1',
    });
    render(<WorkspacePage />);
    openWorkspaceActions();

    expect(screen.getByRole('menuitem', { name: 'Baixar analisados (ZIP)' }).disabled).toBe(false);
  });

  it('keeps a ready selected ZIP accessible without any current visual selection', () => {
    useWorkspaceStore.setState({
      documentExportProgress: {
        analyzed: null,
        selected: {
          id: 'job-selected-ready',
          scope: 'selected',
          requestedScope: 'selected',
          status: 'completed',
          filename: 'selecionados.zip',
        },
      },
      selectedCandidateIds: [],
    });
    render(<WorkspacePage />);
    openWorkspaceActions();

    expect(screen.getByRole('menuitem', { name: 'Baixar novamente ZIP selecionado' })).toBeDefined();
  });

  it('distinguishes loading and decision-load errors from a confirmed empty projection', () => {
    useWorkspaceStore.setState({
      candidateDecisionStates: {},
      candidateDecisionStatesStatus: 'loading',
      candidateDecisionStatesWorkspaceId: 'ws-1',
    });
    const view = render(<WorkspacePage />);
    openWorkspaceActions();
    expect(screen.getByText('Verificando análises concluídas…')).toBeDefined();

    fireEvent.keyDown(document, { key: 'Escape' });
    act(() => useWorkspaceStore.setState({
      candidateDecisionStatesStatus: 'error',
      candidateDecisionStatesError: 'Falha ao carregar decisões.',
    }));
    view.rerender(<WorkspacePage />);
    openWorkspaceActions();
    expect(screen.getByText('Falha ao carregar decisões.')).toBeDefined();
  });
});

describe('Workspace capability shell', () => {
  beforeEach(() => {
    localStorage.clear();
    useWorkspaceStore.setState({
      currentWorkspace: {
        id: 'ws-capability',
        descricao_necessidade: 'Notebooks',
        total_candidates: 3,
        modo_operacao: 'pesquisa_precos',
      },
      candidates: [{ id: 7, title: 'Edital 7' }],
      browserView: 'atas',
      browserQuery: 'notebook',
      browserOffset: 50,
      browserScrollPositions: { editais: 100, atas: 220 },
      selectedCandidateDetail: { candidate: { id: 7 } },
      isPreviewOpen: true,
      activeThreadId: 'default',
      pendingMaestroIntent: null,
      isSwitchingWorkspaceCapability: false,
      workspaceCapabilityError: null,
      defaultChatLayout: 'floating',
      threads: [],
      analysisStatus: 'idle',
      analysisProgress: { atual: 0, total: 0 },
      checkpointData: null,
    });
  });

  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
    useWorkspaceStore.setState({ activeTab: 'home' });
  });

  it('switches capability on the same shell without remounting the candidate queue', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({
        id: 'ws-capability',
        descricao_necessidade: 'Notebooks',
        total_candidates: 3,
        modo_operacao: 'benchmarking',
      }),
    }));
    render(<WorkspacePage />);
    const queue = screen.getByTestId('candidate-queue-mock');

    fireEvent.change(screen.getByRole('combobox', { name: 'Capacidade do Workspace' }), { target: { value: 'benchmarking' } });

    await waitFor(() => {
      expect(useWorkspaceStore.getState().currentWorkspace.modo_operacao).toBe('benchmarking');
    });
    expect(screen.getByTestId('candidate-queue-mock')).toBe(queue);
    expect(useWorkspaceStore.getState()).toMatchObject({
      browserView: 'atas',
      browserQuery: 'notebook',
      browserOffset: 50,
      browserScrollPositions: { editais: 100, atas: 220 },
      isPreviewOpen: true,
    });
  });

  it('switches capability without motion when reduced motion is enabled', async () => {
    const originalMatchMedia = window.matchMedia;
    window.matchMedia = vi.fn((query) => ({ ...originalMatchMedia(query), matches: true }));
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({
        id: 'ws-capability',
        descricao_necessidade: 'Notebooks',
        total_candidates: 3,
        modo_operacao: 'benchmarking',
      }),
    }));
    try {
      render(<WorkspacePage />);
      fireEvent.change(screen.getByRole('combobox', { name: 'Capacidade do Workspace' }), { target: { value: 'benchmarking' } });

      await waitFor(() => {
        expect(useWorkspaceStore.getState().currentWorkspace.modo_operacao).toBe('benchmarking');
      });
      expect(document.querySelector('.workspace-main').dataset.capabilityTransition).toBe('false');
      expect(screen.getByTestId('candidate-queue-mock')).toBeDefined();
      expect(useWorkspaceStore.getState()).toMatchObject({
        isPreviewOpen: true,
        selectedCandidateDetail: { candidate: { id: 7 } },
      });
    } finally {
      window.matchMedia = originalMatchMedia;
    }
  });

  it('projects the approved price and benchmarking shell surfaces without inventing domain data', () => {
    render(<WorkspacePage />);

    expect(screen.queryByRole('button', { name: 'Abrir painel Itens e consultas' })).toBeNull();
    expect(screen.getByRole('button', { name: 'Abrir painel Estatísticas' })).toBeDefined();
    expect(screen.queryByRole('button', { name: 'Abrir leitor de Benchmarking' })).toBeNull();

    act(() => useWorkspaceStore.setState({
      currentWorkspace: {
        ...useWorkspaceStore.getState().currentWorkspace,
        modo_operacao: 'benchmarking',
      },
    }));

    expect(screen.queryByRole('button', { name: 'Abrir painel Perguntas' })).toBeNull();
    expect(screen.getByRole('button', { name: 'Abrir painel Estatísticas' })).toBeDefined();
    openWorkspaceActions();
    expect(screen.getByRole('menuitem', { name: 'Abrir leitor de Benchmarking' })).toBeDefined();
    expect(screen.queryByTestId('benchmark-reader')).toBeNull();
  });

  it('opens one confirmed referential from the header or Maestro and restores focus on close', async () => {
    useWorkspaceStore.setState({
      activeTab: 'workspace', isLoadingWorkspace: false,
      currentWorkspace: { ...useWorkspaceStore.getState().currentWorkspace, active_referential_revision: 'rev-1' },
    });
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({
        workspace_id: 'ws-capability', referential_revision: 'rev-1',
        objeto: 'Objeto confirmado', entry_reference: { itens: [] },
        sources: [], sinonimos_tecnicos: [],
      }),
    }));
    render(<App />);
    const headerTrigger = screen.getByRole('button', { name: 'Consultar referencial' });
    headerTrigger.focus();
    fireEvent.click(headerTrigger);
    expect(await screen.findByText('Objeto confirmado')).toBeDefined();
    expect(screen.getAllByRole('dialog', { name: 'Notebooks' })).toHaveLength(1);
    fireEvent.click(screen.getByRole('button', { name: 'Fechar referencial' }));
    await waitFor(() => expect(screen.queryByRole('dialog', { name: 'Notebooks' })).toBeNull());
    expect(document.activeElement).toBe(headerTrigger);

    const chat = openChat();
    const maestroTrigger = chat.querySelector('[aria-label="Consultar referencial"]');
    expect(maestroTrigger).not.toBeNull();
    maestroTrigger.focus();
    fireEvent.click(maestroTrigger);
    expect(await screen.findByText('Objeto confirmado')).toBeDefined();
    expect(screen.getAllByRole('dialog', { name: 'Notebooks' })).toHaveLength(1);
    fireEvent.keyDown(screen.getByRole('button', { name: 'Fechar referencial' }), { key: 'Escape' });
    await waitFor(() => expect(screen.queryByRole('dialog', { name: 'Notebooks' })).toBeNull());
    expect(document.activeElement).toBe(maestroTrigger);
  });

  it('closes the referential when switching Workspace and ignores its pending read', async () => {
    useWorkspaceStore.setState({ activeTab: 'workspace', isLoadingWorkspace: false });
    let resolveOld;
    const oldRead = new Promise(resolve => { resolveOld = resolve; });
    const fetch = vi.fn((url) => String(url).includes('/ws-capability/entry-reference') ? oldRead : Promise.resolve({
      ok: true,
      json: async () => ({
        workspace_id: 'ws-new', referential_revision: 'rev-new', objeto: 'Objeto novo',
        entry_reference: { itens: [] }, sources: [], sinonimos_tecnicos: [],
      }),
    }));
    vi.stubGlobal('fetch', fetch);
    render(<App />);
    fireEvent.click(screen.getByRole('button', { name: 'Consultar referencial' }));
    expect(screen.getByRole('dialog')).toBeDefined();
    act(() => useWorkspaceStore.setState({
      currentWorkspace: { id: 'ws-new', nome: 'Novo Workspace', active_referential_revision: 'rev-new' },
    }));
    expect(screen.queryByRole('dialog')).toBeNull();
    await act(async () => resolveOld({
      ok: true,
      json: async () => ({ workspace_id: 'ws-capability', objeto: 'Objeto antigo', entry_reference: { itens: [] } }),
    }));
    fireEvent.click(screen.getByRole('button', { name: 'Consultar referencial' }));
    expect(await screen.findByText('Objeto novo')).toBeDefined();
    expect(screen.queryByText('Objeto antigo')).toBeNull();
  });

  it('renders real statistics for the currently visible Editais page', () => {
    useWorkspaceStore.setState({
      browserView: 'editais',
      browserRows: [
        { candidate_id: 1, valor_homologado: 100, valor_estimado: 120, sigiloso: false },
        { candidate_id: 2, valor_homologado: null, valor_estimado: 300, sigiloso: false },
        { candidate_id: 3, valor_homologado: 500, valor_estimado: 490, sigiloso: true },
        { candidate_id: 4, valor_homologado: null, valor_estimado: null, sigiloso: false },
      ],
    });
    render(<WorkspacePage />);
    fireEvent.click(screen.getByRole('button', { name: 'Abrir painel Estatísticas' }));

    const panel = screen.getByRole('region', { name: 'Estatísticas da lista visível' });
    expect(panel.textContent).toContain('LISTA VISÍVEL');
    expect(panel.textContent).toContain('2 editais com valor');
    expect(panel.textContent).toContain('Homologados1 (50%)');
    expect(panel.textContent).toContain('Estimados1 (50%)');
    expect(panel.textContent).toContain('Valor sigiloso1');
    expect(panel.textContent).toContain('Sem valor1');
    expect(panel.textContent).toMatch(/MédiaR\$\s*200,00/);
    expect(panel.textContent).toMatch(/MedianaR\$\s*200,00/);
    expect(panel.textContent).toMatch(/Menor valorR\$\s*100,00/);
    expect(panel.textContent).toMatch(/Maior valorR\$\s*300,00/);
  });

  it('keeps statistics scoped to the Editais that CandidateQueue actually renders', () => {
    useWorkspaceStore.setState({
      browserView: 'editais',
      browserRows: [
        { candidate_id: 1, valor_homologado: 100, valor_estimado: 120, sigiloso: false },
        { candidate_id: 2, valor_homologado: 300, valor_estimado: 320, sigiloso: false },
      ],
    });
    render(<WorkspacePage />);
    fireEvent.click(screen.getByTestId('candidate-queue-visible-two'));
    fireEvent.click(screen.getByRole('button', { name: 'Abrir painel Estatísticas' }));

    const panel = screen.getByRole('region', { name: 'Estatísticas da lista visível' });
    expect(panel.textContent).toContain('1 edital com valor');
    expect(panel.textContent).toMatch(/MédiaR\$\s*300,00/);
    expect(panel.textContent).not.toMatch(/R\$\s*100,00/);
  });

  it('keeps Atas statistics empty instead of borrowing the linked procurement value', () => {
    useWorkspaceStore.setState({
      browserView: 'atas',
      browserRows: [{
        ata_pncp_id: 'ata-1',
        parent_summary: { valor_homologado: 900000, valor_estimado: 950000 },
      }],
    });
    render(<WorkspacePage />);
    fireEvent.click(screen.getByRole('button', { name: 'Abrir painel Estatísticas' }));

    const panel = screen.getByRole('region', { name: 'Estatísticas da lista visível' });
    expect(panel.textContent).toContain('Sem estatística de valor para Atas.');
    expect(panel.textContent).toContain('As linhas de Ata não têm uma base de preço própria');
    expect(panel.textContent).not.toContain('900.000');
    expect(panel.textContent).not.toContain('950.000');
  });

  it('keeps independent rail and reader state when moving between capabilities', () => {
    render(<WorkspacePage />);

    fireEvent.click(screen.getByRole('button', { name: 'Abrir painel Estatísticas' }));
    fireEvent.click(screen.getByRole('button', { name: 'Fixar painel Estatísticas' }));

    act(() => useWorkspaceStore.setState({
      currentWorkspace: {
        ...useWorkspaceStore.getState().currentWorkspace,
        modo_operacao: 'benchmarking',
      },
    }));
    expect(screen.getByRole('button', { name: 'Abrir painel Estatísticas' })).toBeDefined();
    openWorkspaceActions();
    fireEvent.click(screen.getByRole('menuitem', { name: 'Abrir leitor de Benchmarking' }));
    expect(screen.getByTestId('benchmark-reader')).toBeDefined();

    act(() => useWorkspaceStore.setState({
      currentWorkspace: {
        ...useWorkspaceStore.getState().currentWorkspace,
        modo_operacao: 'pesquisa_precos',
      },
    }));
    expect(screen.getByRole('button', { name: 'Desafixar painel Estatísticas' }).getAttribute('aria-pressed')).toBe('true');

    act(() => useWorkspaceStore.setState({
      currentWorkspace: {
        ...useWorkspaceStore.getState().currentWorkspace,
        modo_operacao: 'benchmarking',
      },
    }));
    expect(screen.getByTestId('benchmark-reader')).toBeDefined();
  });

  it('does not open a rail on hover or carry transient rail state into another capability', () => {
    window.innerWidth = 1440;
    render(<WorkspacePage />);
    fireEvent.mouseEnter(document.querySelector('.workspace-rail-right'));
    expect(document.querySelector('.workspace-rail-right').classList.contains('is-collapsed')).toBe(true);
    act(() => useWorkspaceStore.setState({ currentWorkspace: {
      ...useWorkspaceStore.getState().currentWorkspace, modo_operacao: 'benchmarking',
    } }));
    expect(document.querySelector('.workspace-rail-right').classList.contains('is-collapsed')).toBe(true);
  });

  it('surfaces a capability-switch error without changing the active capability or queue', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({
      ok: false,
      status: 409,
      json: async () => ({ detail: 'Benchmarking não pôde ser ativado.' }),
    }));
    render(<WorkspacePage />);
    const queue = screen.getByTestId('candidate-queue-mock');

    fireEvent.change(screen.getByRole('combobox', { name: 'Capacidade do Workspace' }), { target: { value: 'benchmarking' } });

    expect((await screen.findByRole('alert')).textContent).toContain('Benchmarking não pôde ser ativado.');
    expect(useWorkspaceStore.getState().currentWorkspace.modo_operacao).toBe('pesquisa_precos');
    expect(screen.getByTestId('candidate-queue-mock')).toBe(queue);
  });

  it('routes an ad-hoc benchmarking question through the existing Maestro entry path only', () => {
    const originalStartDeepAnalysis = useWorkspaceStore.getState().startDeepAnalysis;
    const startDeepAnalysis = vi.fn();
    useWorkspaceStore.setState({
      currentWorkspace: {
        ...useWorkspaceStore.getState().currentWorkspace,
        modo_operacao: 'benchmarking',
      },
      startDeepAnalysis,
    });
    vi.spyOn(window, 'prompt').mockReturnValue('Compare as garantias contratuais.');

    useWorkspaceStore.setState({ activeTab: 'workspace', isLoadingWorkspace: false });
    render(<App />);
    fireEvent.click(screen.getByRole('button', { name: 'Consultar referencial' }));
    fireEvent.click(screen.getByRole('button', { name: 'Perguntar ao Maestro' }));

    expect(startDeepAnalysis).toHaveBeenCalledWith(null, 'Compare as garantias contratuais.');
    expect(screen.queryByTestId('benchmark-reader')).toBeNull();
    useWorkspaceStore.setState({ startDeepAnalysis: originalStartDeepAnalysis });
  });
});
