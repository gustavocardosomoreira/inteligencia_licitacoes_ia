// @vitest-environment jsdom
import React from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { WorkspacePage } from './WorkspacePage';
import { useWorkspaceStore } from '../store/workspaceStore';

vi.mock('../components/CriteriaPanel', () => ({ CriteriaPanel: () => null }));
vi.mock('../components/BatchControls', () => ({ BatchControls: () => null }));
vi.mock('../components/CandidateQueue', () => ({
  CandidateQueue: ({ toolbarActions, onVisibleCandidateIdsChange }) => (
    <div data-testid="candidate-queue-mock">
      {toolbarActions}Fila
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
vi.mock('@assistant-ui/react', () => ({
  AssistantRuntimeProvider: ({ children }) => <>{children}</>,
}));
vi.mock('../adapters/MaestroRuntimeAdapter', () => ({
  useMaestroRuntimeAdapter: () => ({
    runtime: {}, messages: [], activity: [], thoughts: [], turns: [],
    isRunning: false, onNewMessage: vi.fn(),
  }),
}));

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
      defaultChatLayout: 'floating', chatLayoutOverride: null,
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
    window.matchMedia = vi.fn(() => ({ matches: true }));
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

    const first = screen.getByRole('menuitem', { name: 'Mostrar filtros' });
    const second = screen.getByRole('menuitem', { name: 'Atualizar fila' });
    const last = screen.getByRole('menuitemradio', { name: 'Maestro lateral' });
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
    openWorkspaceActions();
    fireEvent.click(screen.getByRole('menuitem', { name: 'Mostrar filtros' }));
    const filters = screen.getByRole('region', { name: 'Filtros do Workspace' });
    expect(filters.classList.contains('workspace-filter-popover')).toBe(true);
    expect(screen.getByTestId('candidate-queue-mock')).toBe(queue);
    fireEvent.keyDown(screen.getByRole('button', { name: 'Fechar filtros' }), { key: 'Escape' });
    expect(screen.queryByRole('region', { name: 'Filtros do Workspace' })).toBeNull();
  });

  it.each([
    ['drawer', 'Desafixar para Janela Central'],
    ['floating', 'Fixar no Painel Lateral (Drawer)'],
  ])('opens the actual chat using the saved %s default', (layout, toggleTitle) => {
    useWorkspaceStore.getState().setDefaultChatLayout(layout);
    render(<WorkspacePage />);
    openChat();
    expect(screen.getByTitle(toggleTitle)).toBeDefined();
    expect(localStorage.getItem('maestro_default_chat_layout')).toBe(layout);
  });

  it('keeps toolbar and chat choices through rerenders and navigation without replacing the saved default', () => {
    useWorkspaceStore.getState().setDefaultChatLayout('drawer');
    const view = render(<WorkspacePage />);
    openChat();
    fireEvent.click(screen.getByTitle('Desafixar para Janela Central'));
    view.rerender(<WorkspacePage />);
    expect(screen.getByTitle('Fixar no Painel Lateral (Drawer)')).toBeDefined();
    openWorkspaceActions();
    expect(screen.getByRole('menuitemradio', { name: 'Maestro flutuante' }).getAttribute('aria-checked')).toBe('true');

    view.unmount();
    render(<WorkspacePage />);
    openChat();
    expect(screen.getByTitle('Fixar no Painel Lateral (Drawer)')).toBeDefined();
    openWorkspaceActions();
    fireEvent.click(screen.getByRole('menuitemradio', { name: 'Maestro lateral' }));
    expect(screen.getByTitle('Desafixar para Janela Central')).toBeDefined();
    expect(localStorage.getItem('maestro_default_chat_layout')).toBe('drawer');
  });

  it('uses a newly selected Settings default when returning to the Workspace', () => {
    const view = render(<WorkspacePage />);
    openWorkspaceActions();
    fireEvent.click(screen.getByRole('menuitemradio', { name: 'Maestro lateral' }));
    view.unmount();
    act(() => useWorkspaceStore.getState().setDefaultChatLayout('floating'));
    render(<WorkspacePage />);
    openChat();
    expect(screen.getByTitle('Fixar no Painel Lateral (Drawer)')).toBeDefined();
  });

  it('opens the actual chat using the saved floating default', () => {
    useWorkspaceStore.getState().setDefaultChatLayout('floating');
    render(<WorkspacePage />);
    openChat();
    expect(screen.getByTitle('Fixar no Painel Lateral (Drawer)')).toBeDefined();
    expect(localStorage.getItem('maestro_default_chat_layout')).toBe('floating');
  });

  it('keeps the chosen layout when the active Workspace changes without unmounting', () => {
    render(<WorkspacePage />);
    openChat();
    openWorkspaceActions();
    fireEvent.click(screen.getByRole('menuitemradio', { name: 'Maestro lateral' }));
    act(() => useWorkspaceStore.setState({ currentWorkspace: { id: 'ws-2' } }));
    expect(screen.getByTitle('Desafixar para Janela Central')).toBeDefined();
  });

  it('keeps the mobile sheet and restores the desktop drawer after resizing', () => {
    useWorkspaceStore.getState().setDefaultChatLayout('drawer');
    window.innerWidth = 390;
    render(<WorkspacePage />);
    expect(openChat().style.width).toBe('100%');
    window.innerWidth = 1280;
    fireEvent(window, new Event('resize'));
    expect(screen.getByTitle('Desafixar para Janela Central')).toBeDefined();
    expect(screen.getByTestId('active-chat-window').style.width).not.toBe('100%');
  });

  it('moves real workspace actions into one overflow menu without prototype layout labels', () => {
    render(<WorkspacePage />);

    expect(screen.queryByRole('button', { name: 'Floating Bar' })).toBeNull();
    expect(screen.queryByRole('button', { name: 'Overlay Drawer' })).toBeNull();
    openWorkspaceActions();

    expect(screen.getByRole('menuitem', { name: 'Mostrar filtros' })).toBeDefined();
    expect(screen.getByRole('menuitem', { name: 'Atualizar fila' })).toBeDefined();
    expect(screen.getByRole('menuitem', { name: 'Análise profunda' })).toBeDefined();
    expect(screen.getByRole('menuitem', { name: 'Relatório Art. 23' })).toBeDefined();
    expect(screen.getByRole('menuitemradio', { name: 'Maestro flutuante' })).toBeDefined();
    expect(screen.getByRole('menuitemradio', { name: 'Maestro lateral' })).toBeDefined();

    fireEvent.keyDown(document, { key: 'Escape' });
    expect(screen.queryByRole('menu')).toBeNull();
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
      chatLayoutOverride: null,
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
    window.matchMedia = vi.fn(() => ({ matches: true }));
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

    expect(screen.getByRole('button', { name: 'Abrir painel Itens e consultas' })).toBeDefined();
    expect(screen.getByRole('button', { name: 'Abrir painel Estatísticas' })).toBeDefined();
    expect(screen.queryByRole('button', { name: 'Abrir leitor de Benchmarking' })).toBeNull();

    act(() => useWorkspaceStore.setState({
      currentWorkspace: {
        ...useWorkspaceStore.getState().currentWorkspace,
        modo_operacao: 'benchmarking',
      },
    }));

    expect(screen.getByRole('button', { name: 'Abrir painel Perguntas' })).toBeDefined();
    expect(screen.queryByRole('button', { name: 'Abrir painel Estatísticas' })).toBeNull();
    openWorkspaceActions();
    expect(screen.getByRole('menuitem', { name: 'Abrir leitor de Benchmarking' })).toBeDefined();
    expect(screen.queryByTestId('benchmark-reader')).toBeNull();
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
    expect(panel.textContent).toContain('Amostra n = 2');
    expect(panel.textContent).toContain('1 valor homologado · 1 valor estimado');
    expect(panel.textContent).toContain('1 linha sigilosa excluída');
    expect(panel.textContent).toContain('1 linha sem valor');
    expect(panel.textContent).toMatch(/MédiaR\$\s*200,00/);
    expect(panel.textContent).toMatch(/MedianaR\$\s*200,00/);
    expect(panel.textContent).toMatch(/MenorR\$\s*100,00/);
    expect(panel.textContent).toMatch(/MaiorR\$\s*300,00/);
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
    expect(panel.textContent).toContain('Amostra n = 1');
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
    expect(panel.textContent).toContain('O valor da contratação vinculada não é misturado aqui.');
    expect(panel.textContent).not.toContain('900.000');
    expect(panel.textContent).not.toContain('950.000');
  });

  it('keeps independent rail and reader state when moving between capabilities', () => {
    render(<WorkspacePage />);

    fireEvent.click(screen.getByRole('button', { name: 'Abrir painel Itens e consultas' }));
    fireEvent.click(screen.getByRole('button', { name: 'Fixar painel Itens e consultas' }));

    act(() => useWorkspaceStore.setState({
      currentWorkspace: {
        ...useWorkspaceStore.getState().currentWorkspace,
        modo_operacao: 'benchmarking',
      },
    }));
    fireEvent.click(screen.getByRole('button', { name: 'Abrir painel Perguntas' }));
    openWorkspaceActions();
    fireEvent.click(screen.getByRole('menuitem', { name: 'Abrir leitor de Benchmarking' }));
    expect(screen.getByTestId('benchmark-reader')).toBeDefined();

    act(() => useWorkspaceStore.setState({
      currentWorkspace: {
        ...useWorkspaceStore.getState().currentWorkspace,
        modo_operacao: 'pesquisa_precos',
      },
    }));
    expect(screen.getByRole('button', { name: 'Desafixar painel Itens e consultas' }).getAttribute('aria-pressed')).toBe('true');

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
    fireEvent.mouseEnter(document.querySelector('.workspace-rail-left'));
    expect(document.querySelector('.workspace-rail-left').classList.contains('is-collapsed')).toBe(true);
    act(() => useWorkspaceStore.setState({ currentWorkspace: {
      ...useWorkspaceStore.getState().currentWorkspace, modo_operacao: 'benchmarking',
    } }));
    expect(document.querySelector('.workspace-rail-left').classList.contains('is-collapsed')).toBe(true);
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

    render(<WorkspacePage />);
    fireEvent.click(screen.getByRole('button', { name: 'Abrir painel Perguntas' }));
    fireEvent.click(screen.getByRole('button', { name: 'Perguntar ao Maestro' }));

    expect(startDeepAnalysis).toHaveBeenCalledWith(null, 'Compare as garantias contratuais.');
    expect(screen.queryByTestId('benchmark-reader')).toBeNull();
    useWorkspaceStore.setState({ startDeepAnalysis: originalStartDeepAnalysis });
  });
});
