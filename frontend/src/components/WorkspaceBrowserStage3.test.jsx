// @vitest-environment jsdom
import React from 'react';
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { useWorkspaceStore } from '../store/workspaceStore';
import { CandidateQueue } from './CandidateQueue';
import { AtaCard } from './AtaCard';

vi.mock('./CandidateCard', async (importOriginal) => ({
  ...await importOriginal(),
  CandidateCard: ({ candidate, appearance }) => (
    <article data-testid={`edital-${candidate.id}`} data-appearance={appearance}>
      {candidate.title}
    </article>
  ),
}));

vi.mock('./PreviewPanel', () => ({
  PreviewPanel: ({ embedded }) => <aside data-testid="browser-preview" data-embedded={String(embedded)} />,
}));

function baseState(overrides = {}) {
  return {
    currentWorkspace: { id: 'workspace-162', total_candidates: 1 },
    candidates: [{ id: 7, title: 'Edital canônico 7' }],
    browserView: 'editais',
    browserRows: [{ kind: 'edital', candidate_id: 7, title: 'Edital canônico 7' }],
    browserQuery: '',
    browserOffset: 0,
    browserPageSize: 50,
    browserTotals: { editais: 1, atas: 1, filtered: 1 },
    browserRevealLens: null,
    browserScrollTarget: null,
    browserScrollPositions: { editais: 0, atas: 0 },
    browserNavigationRequestId: 0,
    pendingNavigation: null,
    isLoadingBrowser: false,
    hydrationLifecycle: 'idle_complete',
    workspaceBrowserAppearance: 'clean',
    workspaceDetailPlacement: 'below',
    ataFilesByKey: {},
    expandedAtaPncpId: null,
    isFetchingAtaFiles: false,
    isDownloadingZip: false,
    switchBrowserView: vi.fn(),
    searchBrowser: vi.fn(),
    loadBrowserPage: vi.fn(),
    revealCandidate: vi.fn(),
    restoreBrowserFilter: vi.fn(),
    refreshHydrationLifecycle: vi.fn().mockResolvedValue('idle_complete'),
    setBrowserScrollPosition: vi.fn(),
    consumeBrowserScrollTarget: vi.fn(),
    downloadAllFilesZip: vi.fn(),
    ...overrides,
  };
}

describe('WorkspaceBrowser Stage 3 shell', () => {
  beforeEach(() => {
    useWorkspaceStore.setState(baseState());
  });

  afterEach(() => {
    cleanup();
    vi.useRealTimers();
  });

  it('uses one shell for Editais and Atas and sends search to the backend population', () => {
    const switchBrowserView = vi.fn();
    const searchBrowser = vi.fn();
    useWorkspaceStore.setState(baseState({ switchBrowserView, searchBrowser }));

    render(<CandidateQueue />);

    const shell = screen.getByTestId('workspace-browser');
    expect(shell.dataset.appearance).toBe('clean');
    expect(shell.dataset.detailPlacement).toBe('below');
    expect(screen.getByRole('tab', { name: /Editais 1/ })).toBeDefined();
    expect(screen.getByRole('tab', { name: /Atas 1/ })).toBeDefined();
    expect(screen.getByTestId('edital-7').dataset.appearance).toBe('clean');
    expect(screen.getByTestId('browser-preview').dataset.embedded).toBe('true');

    fireEvent.click(screen.getByRole('tab', { name: /Atas 1/ }));
    expect(switchBrowserView).toHaveBeenCalledWith('atas');

    const search = screen.getByRole('searchbox', { name: /Buscar no Workspace/i });
    fireEvent.change(search, { target: { value: 'notebook' } });
    fireEvent.keyDown(search, { key: 'Enter', code: 'Enter' });
    expect(searchBrowser).toHaveBeenCalledWith('notebook');
  });

  it('keeps the below detail next to its selected card before the following result', () => {
    useWorkspaceStore.setState(baseState({
      candidates: [{ id: 7, title: 'Primeiro edital' }, { id: 8, title: 'Segundo edital' }],
      selectedCandidateDetail: { candidate: { id: 7 } },
      isPreviewOpen: true,
    }));
    render(<CandidateQueue />);
    const first = screen.getByTestId('edital-7').parentElement;
    expect(first.nextElementSibling.querySelector('[data-testid="browser-preview"]')).toBeDefined();
    expect(first.nextElementSibling.nextElementSibling.dataset.candidateId).toBe('8');
  });

  it('removes the previous procurement panel from Atas so its lateral files and parent link remain accessible', () => {
    useWorkspaceStore.setState(baseState({
      workspaceDetailPlacement: 'side',
      selectedCandidateDetail: { candidate: { id: 7 } },
      isPreviewOpen: true,
    }));
    const { container } = render(<CandidateQueue />);
    expect(screen.getByTestId('browser-preview')).toBeDefined();

    act(() => useWorkspaceStore.setState({
      browserView: 'atas',
      browserRows: [{ kind: 'ata', candidate_id: 7, ata_pncp_id: 'ata-7', numero_ata: 'Ata 7' }],
    }));
    expect(screen.queryByTestId('browser-preview')).toBeNull();
    expect(container.querySelector('.workspace-browser-body').classList.contains('has-detail')).toBe(false);

    act(() => useWorkspaceStore.setState({ browserView: 'editais' }));
    expect(screen.getByTestId('browser-preview')).toBeDefined();
    expect(container.querySelector('.workspace-browser-body').classList.contains('has-detail')).toBe(true);
  });

  it('routes Maestro reveal events through the same off-page resolver', () => {
    const revealCandidate = vi.fn();
    useWorkspaceStore.setState(baseState({ revealCandidate }));
    render(<CandidateQueue />);

    act(() => {
      window.dispatchEvent(new CustomEvent('maestro:rolar_para_card', {
        detail: { candidate_id: 77 },
      }));
    });

    expect(revealCandidate).toHaveBeenCalledWith('77');
  });

  it('polls only while hydration is draining and stops after the lifecycle becomes idle', async () => {
    vi.useFakeTimers();
    const refreshHydrationLifecycle = vi.fn().mockResolvedValue('draining');
    useWorkspaceStore.setState(baseState({
      hydrationLifecycle: 'draining',
      refreshHydrationLifecycle,
    }));

    render(<CandidateQueue />);
    expect(refreshHydrationLifecycle).toHaveBeenCalled();

    await act(async () => {
      vi.advanceTimersByTime(10000);
      await Promise.resolve();
    });
    const drainingCalls = refreshHydrationLifecycle.mock.calls.length;
    expect(drainingCalls).toBeGreaterThanOrEqual(2);

    act(() => {
      useWorkspaceStore.setState({ hydrationLifecycle: 'idle_complete' });
    });
    await act(async () => {
      vi.advanceTimersByTime(20000);
      await Promise.resolve();
    });
    expect(refreshHydrationLifecycle).toHaveBeenCalledTimes(drainingCalls);
  });

  it('reserves the lateral detail column only while a focal detail is open', () => {
    useWorkspaceStore.setState(baseState({
      workspaceDetailPlacement: 'side',
      isPreviewOpen: false,
    }));
    const { rerender } = render(<CandidateQueue />);

    expect(document.querySelector('.workspace-browser-body').classList.contains('has-detail')).toBe(false);

    act(() => useWorkspaceStore.setState({ isPreviewOpen: true }));
    rerender(<CandidateQueue />);
    expect(document.querySelector('.workspace-browser-body').classList.contains('has-detail')).toBe(true);
  });
});

describe('ATA card Stage 3 projection', () => {
  const ata = {
    kind: 'ata',
    candidate_id: 7,
    ata_pncp_id: '00394411000109-1-000042/2026-000017',
    numero_controle_pncp: '00394411000109-1-000042/2026',
    numero_ata: 'Ata 17/2026',
    data_atualizacao: '2026-09-21T12:00:00',
    modalidade: 'Pregão - Eletrônico',
    orgao_nome: 'Município de Maricá',
    local: 'Maricá/RJ',
    permite_adesao: true,
    objeto: 'Registro de preços para equipamentos',
    resource_state: 'fresh',
    source_url: 'https://origem.example/ata/17',
    parent_summary: { title: 'Pregão 42/2026' },
  };

  beforeEach(() => {
    useWorkspaceStore.setState(baseState({
      browserView: 'atas',
      browserRows: [ata],
      setExpandedAta: vi.fn(),
      navigateToParent: vi.fn(),
      retryParentNavigation: vi.fn(),
    }));
  });

  afterEach(() => cleanup());

  it('shows the approved seven summary fields and keeps PNCP separate from source-system URL', () => {
    render(<AtaCard ata={ata} />);

    expect(screen.getByText('Ata 17/2026')).toBeDefined();
    expect(screen.getByText(/Id ata PNCP:/)).toBeDefined();
    expect(screen.getAllByText(/21\/09\/2026/)[0]).toBeDefined();
    expect(screen.getByText(/Modalidade da Contratação:/).parentElement.textContent).toContain('Pregão - Eletrônico');
    expect(screen.getAllByText(/Município de Maricá/)[0]).toBeDefined();
    expect(screen.getAllByText(/Maricá\/RJ/)[0]).toBeDefined();
    const orgaoRow = screen.getByText('Órgão:').closest('.candidate-card-meta-row');
    const localRow = screen.getByText('Local:').closest('.candidate-card-meta-row');
    expect(orgaoRow).toBe(localRow);
    expect(screen.getByText(/Permite Adesão:/)).toBeDefined();
    expect(screen.getByText(/Registro de preços para equipamentos/)).toBeDefined();

    fireEvent.click(screen.getByRole('button', { name: 'Mais opções' }));
    expect(screen.getByRole('link', { name: /Abrir no PNCP/i }).getAttribute('href'))
      .toBe('https://pncp.gov.br/atas/00394411000109/2026/42/17');
    expect(screen.getByRole('link', { name: /Sistema de origem/i }).getAttribute('href'))
      .toBe('https://origem.example/ata/17');
  });

  it('renders scoped files and localized parent preparation/failure state', () => {
    const key = `${ata.candidate_id}:${ata.ata_pncp_id}`;
    useWorkspaceStore.setState({
      expandedAtaPncpId: ata.ata_pncp_id,
      ataFilesByKey: {
        [key]: {
          state: 'fresh',
          files: [{ id: 'ata__7', titulo: 'Termo da ata', url: 'https://files.example/ata.pdf' }],
        },
      },
      pendingNavigation: {
        candidateId: 7,
        ataPncpId: ata.ata_pncp_id,
        status: 'preparing',
      },
    });
    const { rerender } = render(<AtaCard ata={ata} />);

    expect(screen.getByText('Termo da ata')).toBeDefined();
    expect(screen.getByText(/Preparando contratação/)).toBeDefined();

    act(() => {
      useWorkspaceStore.setState({
        pendingNavigation: {
          candidateId: 7,
          ataPncpId: ata.ata_pncp_id,
          status: 'failed',
          reason: 'pncp_metadata_failed',
          retryable: true,
        },
      });
    });
    rerender(<AtaCard ata={ata} />);

    expect(screen.getByText(/pncp_metadata_failed/)).toBeDefined();
    expect(screen.getByRole('button', { name: /Tentar novamente/i })).toBeDefined();
  });

  it.each([
    [1440, 'side'],
    [1080, 'below'],
    [390, 'below'],
  ])('applies the ATA detail preference responsively at %ipx', (width, expected) => {
    Object.defineProperty(window, 'innerWidth', { configurable: true, writable: true, value: width });
    useWorkspaceStore.setState({ expandedAtaPncpId: ata.ata_pncp_id });

    render(<AtaCard ata={ata} detailPlacement="side" />);

    expect(screen.getByTestId('ata-card').dataset.detailPlacement).toBe(expected);
  });
});
