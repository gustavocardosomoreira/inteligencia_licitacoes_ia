// @vitest-environment jsdom
import React from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import { CandidateCard } from './CandidateCard';
import { AtaCard } from './AtaCard';
import { CandidateQueue } from './CandidateQueue';
import { useWorkspaceStore } from '../store/workspaceStore';

const initialState = useWorkspaceStore.getState();
const candidate = {
  id: 7,
  title: 'Pregão 7/2026',
  description: 'Aquisição de notebooks',
  metadata_json: null,
};

describe('candidate multi-selection interactions', () => {
  beforeEach(() => {
    useWorkspaceStore.setState({
      ...initialState,
      currentWorkspace: { id: 'workspace-selection', modo_operacao: 'pesquisa_precos' },
      candidateSelectionByWorkspace: {},
      selectedCandidateDetail: null,
      isPreviewOpen: false,
    });
  });

  afterEach(() => {
    cleanup();
    vi.useRealTimers();
    useWorkspaceStore.setState(initialState, true);
  });

  it('Ctrl/Cmd-click toggles selection without opening or closing candidate detail', () => {
    const openCandidateDetail = vi.fn();
    const closeCandidateDetail = vi.fn();
    useWorkspaceStore.setState({ openCandidateDetail, closeCandidateDetail });
    render(<CandidateCard candidate={candidate} />);

    const summary = screen.getByTestId('single-card-container').querySelector('.candidate-card-layout');
    fireEvent.click(summary, { ctrlKey: true });

    expect(openCandidateDetail).not.toHaveBeenCalled();
    expect(closeCandidateDetail).not.toHaveBeenCalled();
    expect(useWorkspaceStore.getState().candidateSelectionByWorkspace['workspace-selection']).toEqual([
      { candidateId: '7', title: 'Pregão 7/2026' },
    ]);
  });

  it('Ctrl/Cmd-click on the candidate title selects instead of opening detail', () => {
    const openCandidateDetail = vi.fn();
    useWorkspaceStore.setState({ openCandidateDetail });
    render(<CandidateCard candidate={candidate} />);

    fireEvent.click(screen.getByRole('button', { name: 'Pregão 7/2026' }), { ctrlKey: true });

    expect(openCandidateDetail).not.toHaveBeenCalled();
    expect(useWorkspaceStore.getState().candidateSelectionByWorkspace['workspace-selection']).toEqual([
      { candidateId: '7', title: 'Pregão 7/2026' },
    ]);
  });

  it('exposes an accessible toggle and selected state without changing detail state', () => {
    const openCandidateDetail = vi.fn();
    useWorkspaceStore.setState({ openCandidateDetail });
    render(<CandidateCard candidate={candidate} />);

    fireEvent.click(screen.getByRole('button', { name: 'Mais opções' }));
    const toggle = screen.getByRole('button', { name: 'Selecionar contratação Pregão 7/2026' });
    expect(toggle.getAttribute('aria-pressed')).toBe('false');

    fireEvent.click(toggle);

    expect(screen.getByRole('button', { name: 'Remover contratação Pregão 7/2026 da seleção' }).getAttribute('aria-pressed')).toBe('true');
    expect(screen.getByTestId('single-card-container').dataset.multiselected).toBe('true');
    expect(openCandidateDetail).not.toHaveBeenCalled();
  });

  it('uses the Ata parent candidate id as the same canonical selection identity', () => {
    render(
      <>
        <CandidateCard candidate={candidate} />
        <AtaCard
          ata={{
            candidate_id: 7,
            ata_pncp_id: '12345678000199-1-000007/2026-000001',
            numero_controle_pncp: '12345678000199-1-000007/2026',
            numero_ata: 'Ata 12/2026',
            parent_summary: { title: 'Pregão 7/2026' },
            resource_state: 'fresh',
          }}
        />
      </>,
    );

    const more = screen.getAllByRole('button', { name: 'Mais opções' });
    fireEvent.click(more[0]);
    fireEvent.click(screen.getByRole('button', { name: 'Selecionar contratação Pregão 7/2026' }));
    expect(screen.getByTestId('single-card-container').dataset.multiselected).toBe('true');
    expect(screen.getByTestId('ata-card').dataset.multiselected).toBe('true');
    expect(useWorkspaceStore.getState().candidateSelectionByWorkspace['workspace-selection']).toEqual([
      { candidateId: '7', title: 'Pregão 7/2026' },
    ]);

    fireEvent.click(more[1]);
    const selectedToggle = screen.getByRole('button', { name: 'Remover contratação Pregão 7/2026 da seleção' });
    expect(selectedToggle.getAttribute('aria-pressed')).toBe('true');
    fireEvent.click(selectedToggle);
    expect(useWorkspaceStore.getState().candidateSelectionByWorkspace['workspace-selection']).toEqual([]);
  });

  it('Ctrl/Cmd-click on an Ata selects its parent without expanding Ata detail', () => {
    const setExpandedAta = vi.fn();
    useWorkspaceStore.setState({ setExpandedAta });
    render(
      <AtaCard
        ata={{
          candidate_id: 7,
          ata_pncp_id: 'ata-7',
          numero_controle_pncp: 'PNCP-7',
          numero_ata: 'Ata 12/2026',
          parent_summary: { title: 'Pregão 7/2026' },
          resource_state: 'fresh',
        }}
      />,
    );

    const summary = screen.getByTestId('ata-card').querySelector('.workspace-browser-summary');
    fireEvent.click(summary, { metaKey: true });

    expect(setExpandedAta).not.toHaveBeenCalled();
    expect(useWorkspaceStore.getState().candidateSelectionByWorkspace['workspace-selection']).toEqual([
      { candidateId: '7', title: 'Pregão 7/2026' },
    ]);
  });

  it('Ctrl/Cmd-click on an Ata title selects the parent instead of expanding it', () => {
    const setExpandedAta = vi.fn();
    useWorkspaceStore.setState({ setExpandedAta });
    render(
      <AtaCard
        ata={{
          candidate_id: 7,
          ata_pncp_id: 'ata-7',
          numero_controle_pncp: 'PNCP-7',
          numero_ata: 'Ata 12/2026',
          parent_summary: { title: 'Pregão 7/2026' },
          resource_state: 'fresh',
        }}
      />,
    );

    fireEvent.click(screen.getByRole('button', { name: 'Ata 12/2026' }), { metaKey: true });

    expect(setExpandedAta).not.toHaveBeenCalled();
    expect(useWorkspaceStore.getState().candidateSelectionByWorkspace['workspace-selection']).toEqual([
      { candidateId: '7', title: 'Pregão 7/2026' },
    ]);
  });

  it('long-press on an Ata selects its parent without expanding Ata detail on release', () => {
    vi.useFakeTimers();
    const setExpandedAta = vi.fn();
    useWorkspaceStore.setState({ setExpandedAta });
    render(
      <AtaCard
        ata={{
          candidate_id: 7,
          ata_pncp_id: 'ata-7',
          numero_controle_pncp: 'PNCP-7',
          numero_ata: 'Ata 12/2026',
          parent_summary: { title: 'Pregão 7/2026' },
          resource_state: 'fresh',
        }}
      />,
    );

    const summary = screen.getByTestId('ata-card').querySelector('.workspace-browser-summary');
    fireEvent.pointerDown(summary, { pointerType: 'touch', clientX: 10, clientY: 10 });
    act(() => vi.advanceTimersByTime(520));
    fireEvent.pointerUp(summary, { pointerType: 'touch', clientX: 10, clientY: 10 });
    fireEvent.click(summary);

    expect(useWorkspaceStore.getState().candidateSelectionByWorkspace['workspace-selection']).toEqual([
      { candidateId: '7', title: 'Pregão 7/2026' },
    ]);
    expect(setExpandedAta).not.toHaveBeenCalled();
  });

  it('selects on touch long-press without turning the release into a detail-open action', () => {
    vi.useFakeTimers();
    const openCandidateDetail = vi.fn();
    useWorkspaceStore.setState({ openCandidateDetail });
    render(<CandidateCard candidate={candidate} />);

    const summary = screen.getByTestId('single-card-container').querySelector('.candidate-card-layout');
    fireEvent.pointerDown(summary, { pointerType: 'touch', clientX: 10, clientY: 10 });
    act(() => vi.advanceTimersByTime(520));

    expect(useWorkspaceStore.getState().candidateSelectionByWorkspace['workspace-selection']).toEqual([
      { candidateId: '7', title: 'Pregão 7/2026' },
    ]);

    fireEvent.pointerUp(summary, { pointerType: 'touch', clientX: 10, clientY: 10 });
    fireEvent.click(summary);
    expect(openCandidateDetail).not.toHaveBeenCalled();
  });

  it('suppresses the synthetic title click when a long-press ends on the title', () => {
    vi.useFakeTimers();
    const openCandidateDetail = vi.fn();
    useWorkspaceStore.setState({ openCandidateDetail });
    render(<CandidateCard candidate={candidate} />);

    const summary = screen.getByTestId('single-card-container').querySelector('.candidate-card-layout');
    const title = summary.querySelector('[data-candidate-title-control="true"]');
    fireEvent.pointerDown(summary, { pointerType: 'touch', clientX: 10, clientY: 10 });
    act(() => vi.advanceTimersByTime(520));
    fireEvent.pointerUp(title, { pointerType: 'touch', clientX: 10, clientY: 10 });
    fireEvent.click(title);

    expect(useWorkspaceStore.getState().candidateSelectionByWorkspace['workspace-selection']).toEqual([
      { candidateId: '7', title: 'Pregão 7/2026' },
    ]);
    expect(openCandidateDetail).not.toHaveBeenCalled();
  });

  it('suppresses the synthetic Ata-title click when a long-press ends on its title', () => {
    vi.useFakeTimers();
    const setExpandedAta = vi.fn();
    useWorkspaceStore.setState({ setExpandedAta });
    render(<AtaCard ata={{
      candidate_id: 7,
      ata_pncp_id: 'ata-7',
      numero_controle_pncp: 'PNCP-7',
      numero_ata: 'Ata 12/2026',
      parent_summary: { title: 'Pregão 7/2026' },
      resource_state: 'fresh',
    }} />);

    const summary = screen.getByTestId('ata-card').querySelector('.workspace-browser-summary');
    const title = summary.querySelector('.workspace-browser-title-button');
    fireEvent.pointerDown(summary, { pointerType: 'touch', clientX: 10, clientY: 10 });
    act(() => vi.advanceTimersByTime(520));
    fireEvent.pointerUp(title, { pointerType: 'touch', clientX: 10, clientY: 10 });
    fireEvent.click(title);

    expect(useWorkspaceStore.getState().candidateSelectionByWorkspace['workspace-selection']).toEqual([
      { candidateId: '7', title: 'Pregão 7/2026' },
    ]);
    expect(setExpandedAta).not.toHaveBeenCalled();
  });

  it.each([
    ['movement beyond 10px', (summary) => fireEvent.pointerMove(summary, { pointerType: 'touch', clientX: 21, clientY: 10 })],
    ['pointer cancellation', (summary) => fireEvent.pointerCancel(summary, { pointerType: 'touch' })],
    ['pointer leaving the card', (summary) => fireEvent.pointerLeave(summary, { pointerType: 'touch' })],
  ])('cancels touch long-press on %s', (_caseName, cancelGesture) => {
    vi.useFakeTimers();
    render(<CandidateCard candidate={candidate} />);
    const summary = screen.getByTestId('single-card-container').querySelector('.candidate-card-layout');

    fireEvent.pointerDown(summary, { pointerType: 'touch', clientX: 10, clientY: 10 });
    cancelGesture(summary);
    act(() => vi.advanceTimersByTime(600));

    expect(useWorkspaceStore.getState().candidateSelectionByWorkspace['workspace-selection']).toBeUndefined();
  });

  it('shows the selected count and a removable candidate panel once selection reaches two', () => {
    const downloadSelectedFilesZip = vi.fn();
    useWorkspaceStore.setState({
      currentWorkspace: {
        id: 'workspace-selection',
        modo_operacao: 'pesquisa_precos',
        total_candidates: 2,
      },
      candidates: [
        candidate,
        { ...candidate, id: 9, title: 'Pregão 9/2026' },
      ],
      browserView: 'editais',
      browserRows: [],
      browserQuery: '',
      browserOffset: 0,
      browserPageSize: 50,
      browserTotals: { editais: 2, atas: 0, filtered: 2 },
      browserScrollPositions: { editais: 0, atas: 0 },
      isLoadingBrowser: false,
      hydrationLifecycle: 'idle_complete',
      isDownloadingSelectedZip: false,
      selectedZipDownloadError: null,
      downloadSelectedFilesZip,
      candidateSelectionByWorkspace: {
        'workspace-selection': [
          { candidateId: '7', title: 'Pregão 7/2026' },
          { candidateId: '9', title: 'Pregão 9/2026' },
        ],
      },
    });

    render(<CandidateQueue />);

    expect(screen.getByText('2 selecionadas')).toBeDefined();
    const panel = screen.getByRole('region', { name: 'Candidatos selecionados' });
    expect(within(panel).getByText('Pregão 7/2026')).toBeDefined();
    expect(within(panel).getByText('Pregão 9/2026')).toBeDefined();
    expect(screen.getByRole('button', { name: 'Usar seleção no Maestro' }).disabled).toBe(true);
    const downloadSelection = screen.getByRole('button', { name: 'Baixar documentos selecionados' });
    expect(downloadSelection.disabled).toBe(false);
    expect(screen.getByText(/não é enviada ao Maestro automaticamente/i)).toBeDefined();

    fireEvent.click(downloadSelection);
    expect(downloadSelectedFilesZip).toHaveBeenCalledWith(['7', '9']);

    const removeFromPanel = screen.getByRole('button', { name: 'Remover Pregão 7/2026 da seleção' });
    removeFromPanel.focus();
    fireEvent.click(removeFromPanel);

    expect(screen.queryByRole('region', { name: 'Candidatos selecionados' })).toBeNull();
    expect(screen.getByText('1 selecionada')).toBeDefined();
    expect(document.activeElement).toBe(
      within(screen.getByText('Pregão 9/2026').closest('article')).getByRole('button', { name: 'Mais opções' }),
    );
    expect(useWorkspaceStore.getState().candidateSelectionByWorkspace['workspace-selection']).toEqual([
      { candidateId: '9', title: 'Pregão 9/2026' },
    ]);
  });

  it('clears the whole selection from the contextual panel', () => {
    useWorkspaceStore.setState({
      currentWorkspace: {
        id: 'workspace-selection',
        modo_operacao: 'pesquisa_precos',
        total_candidates: 2,
      },
      candidates: [candidate, { ...candidate, id: 9, title: 'Pregão 9/2026' }],
      browserView: 'editais',
      browserRows: [],
      browserQuery: '',
      browserOffset: 0,
      browserPageSize: 50,
      browserTotals: { editais: 2, atas: 0, filtered: 2 },
      browserScrollPositions: { editais: 0, atas: 0 },
      isLoadingBrowser: false,
      hydrationLifecycle: 'idle_complete',
      candidateSelectionByWorkspace: {
        'workspace-selection': [
          { candidateId: '7', title: 'Pregão 7/2026' },
          { candidateId: '9', title: 'Pregão 9/2026' },
        ],
      },
    });
    render(<CandidateQueue />);

    const clearSelection = screen.getByRole('button', { name: 'Limpar seleção' });
    clearSelection.focus();
    fireEvent.click(clearSelection);

    expect(screen.queryByRole('region', { name: 'Candidatos selecionados' })).toBeNull();
    expect(screen.queryByText(/selecionadas?$/)).toBeNull();
    expect(document.activeElement).toBe(
      within(screen.getByText('Pregão 7/2026').closest('article')).getByRole('button', { name: 'Mais opções' }),
    );
    expect(useWorkspaceStore.getState().candidateSelectionByWorkspace['workspace-selection']).toEqual([]);
  });
});
