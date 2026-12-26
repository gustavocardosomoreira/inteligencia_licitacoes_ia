// @vitest-environment jsdom
import React from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { useExternalStoreRuntime } from '@assistant-ui/react';
import { WorkspacePage } from './WorkspacePage';
import App from '../App';
import { useWorkspaceStore } from '../store/workspaceStore';
import { createInterfaceNavegarTool } from '../adapters/interfaceNavegar';
const cancelReferentialEdit = () => {
  const back = screen.queryByRole('button', { name: 'Voltar à edição' });
  if (back) fireEvent.click(back);
  fireEvent.click(screen.getByRole('button', { name: 'Cancelar' }));
};


vi.mock('./HomePage', () => ({ HomePage: () => null }));
vi.mock('./ConfigPage', () => ({ ConfigPage: () => null }));
vi.mock('../components/LLMStatusBar', () => ({ LLMStatusBar: () => null }));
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

  it('reads and edits existing price analysis criteria in Benchmarking', async () => {
    const id = 'ws-benchmark-criteria';
    useWorkspaceStore.setState({ activeTab: 'workspace', isLoadingWorkspace: false,
      currentWorkspace: { id, nome: 'Benchmarking', modo_operacao: 'benchmarking', active_referential_revision: 'rev-1' } });
    let criteria = { version: 1, text: 'Priorizar contratos comparáveis.', referential_revision: 'rev-1' };
    const writes = [];
    vi.stubGlobal('fetch', vi.fn(async (url, options = {}) => {
      const response = body => ({ ok: true, status: 200, json: async () => body });
      if (url.endsWith('/analysis-criteria')) {
        if (options.method === 'PUT') {
          const command = JSON.parse(options.body);
          writes.push(command);
          criteria = { ...criteria, version: 2, text: command.text };
        }
        return response(criteria);
      }
      if (url.endsWith('/investigations') || url.endsWith('/candidate-decisions')) return response([]);
      return response({ workspace_id: id, referential_revision: 'rev-1', descricao_necessidade: 'Compra',
        entry_reference: { itens: [] }, sources: [] });
    }));
    render(<App />);
    fireEvent.click(screen.getByRole('button', { name: 'Consultar referencial' }));
    fireEvent.click(await screen.findByText('Critérios de análise', { selector: 'h3' }));
    expect(await screen.findByText('Priorizar contratos comparáveis.')).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: 'Editar critérios' }));
    fireEvent.change(screen.getByRole('textbox', { name: 'Texto dos critérios' }), { target: { value: 'Priorizar contratos recentes.' } });
    fireEvent.click(screen.getByRole('button', { name: 'Salvar critérios' }));
    expect(await screen.findByText('Priorizar contratos recentes.')).toBeTruthy();
    expect(writes).toEqual([{ text: 'Priorizar contratos recentes.', expected_version: 1 }]);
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
        descricao_necessidade: 'Objeto confirmado', objeto: 'Objeto legado', entry_reference: { itens: [] },
        sources: [], sinonimos_tecnicos: [],
      }),
    }));
    render(<App />);
    const headerTrigger = screen.getByRole('button', { name: 'Consultar referencial' });
    headerTrigger.focus();
    fireEvent.click(headerTrigger);
    expect(await screen.findByText('Objeto confirmado')).toBeDefined();
    expect(screen.getAllByRole('dialog', { name: 'Objeto confirmado' })).toHaveLength(1);
    fireEvent.click(screen.getByRole('button', { name: 'Fechar referencial' }));
    await waitFor(() => expect(screen.queryByRole('dialog', { name: 'Objeto confirmado' })).toBeNull());
    expect(document.activeElement).toBe(headerTrigger);

    const chat = openChat();
    const maestroTrigger = chat.querySelector('[aria-label="Consultar referencial"]');
    expect(maestroTrigger).not.toBeNull();
    maestroTrigger.focus();
    fireEvent.click(maestroTrigger);
    expect(await screen.findByText('Objeto confirmado')).toBeDefined();
    expect(screen.getAllByRole('dialog', { name: 'Objeto confirmado' })).toHaveLength(1);
    fireEvent.keyDown(screen.getByRole('button', { name: 'Fechar referencial' }), { key: 'Escape' });
    await waitFor(() => expect(screen.queryByRole('dialog', { name: 'Objeto confirmado' })).toBeNull());
    expect(document.activeElement).toBe(maestroTrigger);
  });

  it('opens the shared editor from a Maestro proposal and reports only the explicit confirmation', async () => {
    const id = 'ws-maestro-proposal';
    let revision = 'rev-2';
    let description = 'Aquisição de água';
    const commands = [];
    useWorkspaceStore.setState({ activeTab: 'workspace', isLoadingWorkspace: false,
      currentWorkspace: { id, nome: 'Pesquisa', active_referential_revision: revision }, activeThreadId: 'default',
    });
    vi.stubGlobal('fetch', vi.fn(async (url, options = {}) => {
      const response = body => ({ ok: true, status: 200, json: async () => body });
      if (url.endsWith('/analysis-criteria')) return response({ version: 0, text: '' });
      if (url.endsWith('/referential-edit')) return response({ base_revision: revision, descricao_necessidade: description,
        criterios: { objeto: description, sinonimos_tecnicos: ['água mineral'] }, projection_conflict: false });
      if (url.endsWith('/referential-revisions/confirm') && options.method === 'POST') {
        commands.push(JSON.parse(options.body));
        description = commands.at(-1).descricao_necessidade;
        revision = 'rev-3';
        return response({ revision_id: revision, changed: true });
      }
      if (url.endsWith(`/workspace/${id}`)) return response({ id, nome: 'Pesquisa', active_referential_revision: revision,
        descricao_necessidade: description, criterios_json: JSON.stringify({ objeto: description }) });
      if (url.endsWith('/candidate-decisions') || url.endsWith('/investigations')) return response([]);
      if (url.endsWith('/referential-revisions')) return response([{ revision_id: 'rev-1', sequence: 1, descricao_necessidade: 'Objeto inicial', criterios: { objeto: 'Objeto inicial' } }, { revision_id: 'rev-2', sequence: 2, descricao_necessidade: description, criterios: { objeto: description } }]);
      if (url.endsWith('/entry-reference?referential_revision=rev-1')) return response({ workspace_id: id, referential_revision: 'rev-1', objeto: 'Objeto inicial', entry_reference: { itens: [] }, sources: [] });
      return response({ workspace_id: id, referential_revision: revision, objeto: description, entry_reference: { itens: [] }, sources: [] });
    }));
    render(<App />);
    fireEvent.click(screen.getByRole('button', { name: 'Consultar referencial' }));
    fireEvent.click(await screen.findByRole('button', { name: 'Consultar revisões' }));
    fireEvent.click(await screen.findByRole('button', { name: 'Revisão 1' }));
    await screen.findByText('Objeto inicial');
    expect(screen.getByRole('button', { name: 'Voltar à revisão vigente' })).toBeDefined();
    expect(screen.queryByRole('button', { name: 'Editar referencial' })).toBeNull();
    const tool = createInterfaceNavegarTool(id);
    let outcome;
    act(() => { void tool.execute({ destino: { acao: 'propor_revisao_referencial', base_revision: 'rev-2',
      descricao_necessidade: 'Aquisição de água sem gás' } }, { toolCallId: 'proposal-1' }).then(value => { outcome = value; }); });
    const dialog = await screen.findByRole('dialog');
    expect(screen.getAllByRole('dialog')).toHaveLength(1);
    const diff = await screen.findByRole('region', { name: 'Objeto / necessidade — alterações' });
    expect(diff.querySelector('ins')?.textContent).toContain('sem gás');
    expect(commands).toHaveLength(0);
    expect(outcome).toBeUndefined();
    fireEvent.click(screen.getByRole('button', { name: 'Voltar à edição' }));
    fireEvent.change(await screen.findByRole('textbox', { name: 'Objeto / necessidade' }), { target: { value: 'Aquisição de água mineral sem gás' } });
    fireEvent.click(screen.getByRole('button', { name: 'Salvar' }));
    await screen.findByRole('region', { name: 'Objeto / necessidade — alterações' });
    expect(commands).toHaveLength(0);
    expect(outcome).toBeUndefined();
    fireEvent.click(screen.getByRole('button', { name: 'Confirmar' }));
    await waitFor(() => expect(outcome?.dados?.revisao_confirmada).toEqual({ revision_id: 'rev-3', changed: true }));
    expect(outcome.dados.resultado_revisao).toBe('confirmada');
    expect(commands).toEqual([{ base_revision: 'rev-2', command_id: expect.any(String),
      descricao_necessidade: 'Aquisição de água mineral sem gás',
      criterios: { objeto: 'Aquisição de água mineral sem gás', sinonimos_tecnicos: ['água mineral'] } }]);
    await waitFor(() => expect(screen.getByRole('dialog')).toBe(dialog));
    await waitFor(() => expect(screen.getByText('Aquisição de água mineral sem gás')).toBeDefined());
  });

  it('does not overwrite a manual edit or accept a stale Maestro proposal, and reports local cancellation', async () => {
    const id = 'ws-maestro-protection';
    useWorkspaceStore.setState({ activeTab: 'workspace', isLoadingWorkspace: false,
      currentWorkspace: { id, nome: 'Pesquisa', active_referential_revision: 'rev-2' }, activeThreadId: 'default',
    });
    const fetch = vi.fn(async url => ({ ok: true, json: async () => {
      if (url.endsWith('/analysis-criteria')) return { version: 0, text: '' };
      if (url.endsWith('/referential-edit')) return { base_revision: 'rev-2', descricao_necessidade: 'Objeto vigente',
        criterios: { objeto: 'Objeto vigente' }, projection_conflict: false };
      return { workspace_id: id, referential_revision: 'rev-2', objeto: 'Objeto vigente', entry_reference: { itens: [] }, sources: [] };
    } }));
    vi.stubGlobal('fetch', fetch);
    render(<App />);
    const tool = createInterfaceNavegarTool(id);
    const call = (revision, description, toolCallId) => tool.execute({ destino: { acao: 'propor_revisao_referencial',
      base_revision: revision, descricao_necessidade: description } }, { toolCallId });
    let stale;
    await act(async () => { stale = await call('rev-1', 'Proposta antiga', 'stale'); });
    expect(stale.dados.entrega).toBe('indisponivel');
    expect(screen.queryByRole('button', { name: 'Fechar referencial' })).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: 'Consultar referencial' }));
    fireEvent.click(await screen.findByRole('button', { name: 'Editar referencial' }));
    fireEvent.change(await screen.findByRole('textbox', { name: 'Objeto / necessidade' }), { target: { value: 'Minha edição local' } });
    let blocked;
    await act(async () => { blocked = await call('rev-2', 'Outra proposta', 'blocked'); });
    expect(blocked.dados.entrega).toBe('indisponivel');
    expect(screen.getByRole('textbox', { name: 'Objeto / necessidade' }).value).toBe('Minha edição local');
    cancelReferentialEdit();
    let outcome;
    act(() => { void call('rev-2', 'Nova proposta', 'cancel').then(value => { outcome = value; }); });
    await screen.findByRole('region', { name: 'Objeto / necessidade — alterações' });
    expect(outcome).toBeUndefined();
    cancelReferentialEdit();
    await waitFor(() => expect(outcome?.dados?.resultado_revisao).toBe('cancelada'));
    expect(outcome.dados.revisao_confirmada).toBeUndefined();
    expect(fetch.mock.calls.some(([, options]) => options?.method === 'POST')).toBe(false);
  });

  function structuredProposalFixture(id) {
    const a = { item_key: 'stable-a', numero: '1', descricao: 'Água mineral', especificacao: 'Sem gás', unidade: 'GL', quantidade: 10,
      incluir_na_pesquisa: true, source_refs: ['source-a'], base_oficial: null, confirmacao_excepcional: false };
    const b = { item_key: 'stable-b', numero: '2', descricao: 'Copo', unidade: 'PCT', quantidade: 5,
      incluir_na_pesquisa: true, source_refs: [], base_oficial: null, confirmacao_excepcional: false };
    const reference = { itens: [a, b], fonte_ids: ['source-a', 'source-b'], source_hashes: { 'source-a': 'hash-a', 'source-b': 'hash-b' }, selected_source_ids: ['source-a'] };
    const criteria = { objeto: 'Água e copos', entry_reference: reference, sinonimos_tecnicos: ['água'] };
    const commands = [];
    let revision = 'rev-1';
    useWorkspaceStore.setState({ activeTab: 'workspace', isLoadingWorkspace: false,
      currentWorkspace: { id, nome: 'Pesquisa', active_referential_revision: revision }, activeThreadId: 'default' });
    const fetch = vi.fn(async (url, options = {}) => {
      const response = body => ({ ok: true, status: 200, json: async () => body });
      if (url.endsWith('/analysis-criteria')) return response({ version: 0, text: '' });
      if (url.endsWith('/referential-edit')) return response({ base_revision: revision, descricao_necessidade: 'Água e copos', criterios: criteria, projection_conflict: false });
      if (url.endsWith('/referential-edit/sources')) return response({ referential_revision: revision, sources: [
        { source_id: 'source-a', name: 'TR.pdf', selected: true }, { source_id: 'source-b', name: 'ETP.pdf', selected: false },
      ] });
      if (url.endsWith('/referential-revisions/confirm') && options.method === 'POST') {
        commands.push(JSON.parse(options.body)); revision = 'rev-2'; return response({ revision_id: revision, changed: true });
      }
      if (url.endsWith(`/workspace/${id}`)) return response({ id, nome: 'Pesquisa', active_referential_revision: revision, descricao_necessidade: 'Água e copos', criterios_json: JSON.stringify(criteria) });
      if (url.endsWith('/candidate-decisions')) return response([]);
      return response({ workspace_id: id, referential_revision: revision, objeto: 'Água e copos', entry_reference: reference, sources: [] });
    });
    vi.stubGlobal('fetch', fetch);
    render(<App />);
    const tool = createInterfaceNavegarTool(id);
    const call = (proposal, toolCallId, abortSignal) => tool.execute({ destino: { acao: 'propor_revisao_referencial', base_revision: 'rev-1', ...proposal } }, { toolCallId, abortSignal });
    return { a, b, reference, criteria, commands, call, fetch };
  }

  it('proposes a complete item list without allowing Maestro to assign protected fields or identities', async () => {
    const { a, reference, criteria, commands, call } = structuredProposalFixture('ws-maestro-items');
    const existing = { item_key: a.item_key, numero: '1', descricao: 'Água mineral\n\nSem gás', unidade: 'GL', quantidade: 20 };
    const added = { item_key: null, numero: '3', descricao: 'Suporte', unidade: 'UN', quantidade: 2 };
    for (const itens of [[{ ...existing, item_key: 'foreign' }], [existing, existing], [{ ...existing, source_refs: ['invented'] }]]) {
      let rejected;
      await act(async () => { rejected = await call({ itens }, 'invalid'); });
      expect(rejected.dados.entrega).toBe('indisponivel');
      expect(screen.queryByRole('button', { name: 'Fechar referencial' })).toBeNull();
    }
    let outcome;
    act(() => { void call({ itens: [existing, added] }, 'items').then(value => { outcome = value; }); });
    await screen.findByRole('button', { name: 'Fechar referencial' });
    await waitFor(() => {
      const grid = screen.getByRole('grid', { name: 'Itens editáveis do referencial' });
      expect(grid.querySelector('[data-id="stable-a"] [data-field="quantidade"] del')?.textContent).toBe('10');
      expect(grid.querySelector('[data-id="stable-a"] [data-field="quantidade"] ins')?.textContent).toBe('20');
      expect(grid.textContent).toContain('Item incluído');
      expect(grid.textContent).toContain('Item removido');
    });
    expect(commands).toHaveLength(0);
    expect(outcome).toBeUndefined();
    fireEvent.click(screen.getByRole('button', { name: 'Confirmar' }));
    await waitFor(() => expect(outcome?.dados?.resultado_revisao).toBe('confirmada'));
    expect(commands).toEqual([{ base_revision: 'rev-1', command_id: expect.any(String), descricao_necessidade: 'Água e copos',
      criterios: { ...criteria, entry_reference: { ...reference, itens: [
        { ...existing, incluir_na_pesquisa: true, source_refs: a.source_refs, base_oficial: null, confirmacao_excepcional: false },
        { ...added, incluir_na_pesquisa: true, item_key: expect.stringMatching(/^manual-[a-f0-9]{32}$/), source_refs: [], base_oficial: null, confirmacao_excepcional: false },
      ] } } }]);
  });

  it('proposes only authorized sources from the revision catalog without altering provenance', async () => {
    const { criteria, reference, commands, call } = structuredProposalFixture('ws-maestro-sources');
    for (const selected_source_ids of [['foreign'], ['source-b', 'source-b']]) {
      let rejected;
      await act(async () => { rejected = await call({ selected_source_ids }, 'invalid-source'); });
      expect(rejected.dados.entrega).toBe('indisponivel');
      expect(screen.queryByRole('button', { name: 'Fechar referencial' })).toBeNull();
    }
    let outcome;
    act(() => { void call({ selected_source_ids: ['source-b'] }, 'sources').then(value => { outcome = value; }); });
    const region = await screen.findByRole('region', { name: 'Alterações das fontes referenciais' });
    expect(region.querySelector('del')?.textContent).toBe('TR.pdf');
    expect(region.querySelector('ins')?.textContent).toBe('ETP.pdf');
    expect(commands).toHaveLength(0);
    expect(outcome).toBeUndefined();
    fireEvent.click(screen.getByRole('button', { name: 'Confirmar' }));
    await waitFor(() => expect(outcome?.dados?.resultado_revisao).toBe('confirmada'));
    expect(commands).toEqual([{ base_revision: 'rev-1', command_id: expect.any(String), descricao_necessidade: 'Água e copos',
      criterios: { ...criteria, entry_reference: { ...reference, selected_source_ids: ['source-b'] } } }]);
  });

  it('keeps a local Maestro proposal across conversation changes and aborts only its original tool call', async () => {
    const { commands, call } = structuredProposalFixture('ws-maestro-abort');
    const controller = new AbortController();
    let outcome;
    act(() => { void call({ descricao_necessidade: 'Água e copos biodegradáveis' }, 'original', controller.signal).then(value => { outcome = value; }); });
    await screen.findByRole('region', { name: 'Objeto / necessidade — alterações' });
    fireEvent.click(screen.getByRole('button', { name: 'Fechar referencial' }));
    act(() => useWorkspaceStore.setState({ activeThreadId: 'other-conversation' }));
    let rejected;
    await act(async () => { rejected = await call({ descricao_necessidade: 'Proposta concorrente' }, 'other'); });
    expect(rejected.dados.entrega).toBe('indisponivel');
    expect(outcome).toBeUndefined();
    act(() => controller.abort());
    await waitFor(() => expect(outcome?.dados?.resultado_revisao).toBe('nao_confirmada'));
    expect(outcome.dados.revisao_confirmada).toBeUndefined();
    fireEvent.click(screen.getByRole('button', { name: 'Consultar referencial' }));
    const diff = await screen.findByRole('region', { name: 'Objeto / necessidade — alterações' });
    expect(diff.querySelector('ins')?.textContent).toContain('biodegradáveis');
    expect(commands).toHaveLength(0);
    fireEvent.click(screen.getByRole('button', { name: 'Confirmar' }));
    await waitFor(() => expect(commands).toHaveLength(1));
    expect(commands[0].descricao_necessidade).toBe('Água e copos biodegradáveis');
    expect(outcome.dados.resultado_revisao).toBe('nao_confirmada');
  });

  it('warns about leaving the page while an unconfirmed edit remains in the open frontend', async () => {
    const id = 'ws-edit-warning';
    useWorkspaceStore.setState({ activeTab: 'workspace', isLoadingWorkspace: false,
      currentWorkspace: { id, nome: 'Pesquisa', active_referential_revision: 'rev-1' },
    });
    vi.stubGlobal('fetch', vi.fn(async url => ({ ok: true, json: async () => {
      if (url.endsWith('/analysis-criteria')) return { version: 0, text: '' };
      if (url.endsWith('/referential-edit')) return {
        base_revision: 'rev-1', descricao_necessidade: 'Aquisição de água', criterios: { objeto: 'Aquisição de água' }, projection_conflict: false,
      };
      return { workspace_id: id, referential_revision: 'rev-1', objeto: 'Aquisição de água', entry_reference: { itens: [] }, sources: [] };
    } })));
    render(<App />);
    fireEvent.click(screen.getByRole('button', { name: 'Consultar referencial' }));
    fireEvent.click(screen.getByRole('button', { name: 'Editar referencial' }));
    fireEvent.change(await screen.findByRole('textbox', { name: 'Objeto / necessidade' }), { target: { value: 'Aquisição de água sem gás' } });
    fireEvent.click(screen.getByRole('button', { name: 'Fechar referencial' }));
    const leave = () => window.dispatchEvent(new Event('beforeunload', { cancelable: true }));
    expect(leave()).toBe(false);
    fireEvent.click(screen.getByRole('button', { name: 'Consultar referencial' }));
    expect((await screen.findByRole('textbox', { name: 'Objeto / necessidade' })).value).toBe('Aquisição de água sem gás');
    cancelReferentialEdit();
    expect(leave()).toBe(true);
  });

  it('warns on item-only and source-only changes while the referential dialog is closed', async () => {
    const id = 'ws-edit-structured-warning';
    useWorkspaceStore.setState({ activeTab: 'workspace', isLoadingWorkspace: false,
      currentWorkspace: { id, nome: 'Pesquisa', active_referential_revision: 'rev-1' },
    });
    const reference = { itens: [{ item_key: 'a', numero: '1', descricao: 'Água', unidade: 'UN', quantidade: 10,
      incluir_na_pesquisa: true, source_refs: ['source-a'], base_oficial: null, confirmacao_excepcional: false }],
      fonte_ids: ['source-a'], source_hashes: { 'source-a': 'hash-a' } };
    vi.stubGlobal('fetch', vi.fn(async url => ({ ok: true, json: async () => {
      if (url.endsWith('/analysis-criteria')) return { version: 0, text: '' };
      if (url.endsWith('/referential-edit/sources')) return { referential_revision: 'rev-1', sources: [{ source_id: 'source-a', name: 'TR.pdf', selected: true }] };
      if (url.endsWith('/referential-edit')) return {
        base_revision: 'rev-1', descricao_necessidade: 'Aquisição de água', criterios: { objeto: 'Aquisição de água', entry_reference: reference }, projection_conflict: false,
      };
      return { workspace_id: id, referential_revision: 'rev-1', objeto: 'Aquisição de água', entry_reference: reference, sources: [] };
    } })));
    render(<App />);
    const open = () => fireEvent.click(screen.getByRole('button', { name: 'Consultar referencial' }));
    const close = () => fireEvent.click(screen.getByRole('button', { name: 'Fechar referencial' }));
    const begin = () => fireEvent.click(screen.getByRole('button', { name: 'Editar referencial' }));
    const cancel = () => cancelReferentialEdit();
    const leave = () => window.dispatchEvent(new Event('beforeunload', { cancelable: true }));
    open(); begin();
    fireEvent.change(await screen.findByRole('textbox', { name: 'Descrição do item 1' }), { target: { value: 'Água sem gás' } });
    close();
    expect(leave()).toBe(false);
    open(); cancel();
    expect(leave()).toBe(true);
    begin();
    fireEvent.click(await screen.findByRole('button', { name: 'Retirar TR.pdf do referencial' }));
    close();
    expect(leave()).toBe(false);
    open(); cancel();
    expect(leave()).toBe(true);
  });

  it('refreshes the confirmed referential without reloading the Workspace or its conversation', async () => {
    const id = 'ws-edit-refresh';
    let revision = 'rev-1';
    let description = 'Aquisição de água';
    useWorkspaceStore.setState({ activeTab: 'workspace', isLoadingWorkspace: false,
      currentWorkspace: { id, nome: 'Pesquisa', active_referential_revision: revision, descricao_necessidade: description },
      browserView: 'atas', browserQuery: 'água', browserOffset: 50, activeThreadId: 'default',
    });
    const fetch = vi.fn(async (url, options = {}) => {
      const response = body => ({ ok: true, status: 200, json: async () => body });
      if (url.endsWith('/analysis-criteria')) return response({ version: 0, text: '' });
      if (url.endsWith('/referential-edit')) return response({ base_revision: revision, descricao_necessidade: description,
        criterios: { objeto: description }, projection_conflict: false });
      if (url.endsWith('/referential-revisions/confirm') && options.method === 'POST') {
        const command = JSON.parse(options.body);
        description = command.descricao_necessidade;
        revision = 'rev-2';
        return response({ revision_id: revision, changed: true });
      }
      if (url.endsWith(`/workspace/${id}`)) return response({ id, active_referential_revision: revision,
        descricao_necessidade: description, criterios_json: JSON.stringify({ objeto: description }) });
      if (url.endsWith('/candidate-decisions')) return response([]);
      return response({ workspace_id: id, referential_revision: revision, objeto: description, entry_reference: { itens: [] }, sources: [] });
    });
    vi.stubGlobal('fetch', fetch);
    render(<App />);
    fireEvent.click(screen.getByRole('button', { name: 'Consultar referencial' }));
    fireEvent.click(screen.getByRole('button', { name: 'Editar referencial' }));
    fireEvent.change(await screen.findByRole('textbox', { name: 'Objeto / necessidade' }), { target: { value: 'Aquisição de água sem gás' } });
    fireEvent.click(screen.getByRole('button', { name: 'Salvar' }));
    await screen.findByRole('region', { name: 'Objeto / necessidade — alterações' });
    fireEvent.click(screen.getByRole('button', { name: 'Confirmar' }));
    await screen.findByRole('button', { name: 'Editar referencial' });
    expect(await screen.findByText('Aquisição de água sem gás')).toBeDefined();
    expect(useWorkspaceStore.getState()).toMatchObject({
      currentWorkspace: { id, active_referential_revision: 'rev-2' },
      browserView: 'atas', browserQuery: 'água', browserOffset: 50, activeThreadId: 'default',
    });
    expect(fetch.mock.calls.filter(([url]) => url.endsWith('/referential-revisions/confirm'))).toHaveLength(1);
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

  it('opens the shared referential from the legacy filters instead of editing confirmed criteria directly', async () => {
    const id = 'confirmed-legacy-filter';
    useWorkspaceStore.setState({ activeTab: 'workspace', isLoadingWorkspace: false,
      currentWorkspace: { id, nome: 'Pesquisa', active_referential_revision: 'rev-1', descricao_necessidade: 'Objeto confirmado',
        criterios_json: JSON.stringify({ objeto: 'Objeto confirmado' }) },
    });
    const fetch = vi.fn(async url => ({ ok: true, status: 200, json: async () => {
      if (url.endsWith('/analysis-criteria')) return { version: 0, text: '' };
      if (url.endsWith('/referential-edit')) return { base_revision: 'rev-1', descricao_necessidade: 'Objeto confirmado', criterios: { objeto: 'Objeto confirmado' }, projection_conflict: false };
      return { workspace_id: id, referential_revision: 'rev-1', objeto: 'Objeto confirmado', entry_reference: { itens: [] }, sources: [] };
    } }));
    vi.stubGlobal('fetch', fetch);
    render(<App />);
    fireEvent.click(screen.getByRole('button', { name: 'Abrir filtros' }));
    fireEvent.click(screen.getByRole('button', { name: 'Abrir referencial' }));
    fireEvent.click(await screen.findByRole('button', { name: 'Editar referencial' }));
    expect((await screen.findByRole('textbox', { name: 'Objeto / necessidade' })).value).toBe('Objeto confirmado');
    expect(fetch.mock.calls.some(([url, options]) => url.endsWith('/criteria') && options?.method === 'PATCH')).toBe(false);
    cancelReferentialEdit();
  });
});
