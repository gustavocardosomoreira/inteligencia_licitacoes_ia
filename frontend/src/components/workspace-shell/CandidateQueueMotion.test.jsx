// @vitest-environment jsdom
import React from 'react';
import { act, cleanup, fireEvent, render } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { CandidateQueue } from '../CandidateQueue';
import { useWorkspaceStore } from '../../store/workspaceStore';

vi.mock('../CandidateCard', () => ({
  CandidateCard: ({ candidate }) => <article>{candidate.title}</article>,
}));
vi.mock('../AtaCard', () => ({ AtaCard: () => <article>Ata</article> }));
vi.mock('../PreviewPanel', () => ({ PreviewPanel: () => null }));

describe('CandidateQueue toolbar motion', () => {
  beforeEach(() => {
    useWorkspaceStore.setState({
      currentWorkspace: { id: 'workspace-motion', total_candidates: 1 },
      candidates: [{ id: 1, title: 'Edital 1' }],
      browserView: 'editais',
      browserRows: [],
      browserQuery: '',
      browserOffset: 0,
      browserPageSize: 50,
      browserTotals: { editais: 1, atas: 0, filtered: 1 },
      browserRevealLens: null,
      browserScrollTarget: null,
      browserScrollPositions: { editais: 0, atas: 0 },
      isLoadingBrowser: false,
      hydrationLifecycle: 'idle_complete',
      isPreviewOpen: false,
      workspaceBrowserAppearance: 'clean',
      workspaceDetailPlacement: 'below',
      isDownloadingZip: false,
      loadBrowserPage: vi.fn(),
      switchBrowserView: vi.fn(),
      searchBrowser: vi.fn(),
      revealCandidate: vi.fn(),
      restoreBrowserFilter: vi.fn(),
      refreshHydrationLifecycle: vi.fn(),
      setBrowserScrollPosition: vi.fn(),
      consumeBrowserScrollTarget: vi.fn(),
      downloadAllFilesZip: vi.fn(),
    });
  });

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

  it('hides the candidate toolbar while scrolling down and reveals it when scrolling up or reaching the top', () => {
    const { container } = render(<CandidateQueue />);
    const toolbar = container.querySelector('.candidate-queue-toolbar');
    const list = container.querySelector('.workspace-browser-list');

    expect(toolbar.dataset.scrollHidden).toBe('false');

    fireEvent.scroll(list, { target: { scrollTop: 120 } });
    expect(toolbar.dataset.scrollHidden).toBe('true');

    fireEvent.scroll(list, { target: { scrollTop: 70 } });
    expect(toolbar.dataset.scrollHidden).toBe('false');

    fireEvent.scroll(list, { target: { scrollTop: 160 } });
    expect(toolbar.dataset.scrollHidden).toBe('true');
    fireEvent.scroll(list, { target: { scrollTop: 0 } });
    expect(toolbar.dataset.scrollHidden).toBe('false');
  });

  it('keeps the toolbar visible while a keyboard user is focused inside it', () => {
    const { container } = render(<CandidateQueue />);
    const toolbar = container.querySelector('.candidate-queue-toolbar');
    const list = container.querySelector('.workspace-browser-list');
    const search = container.querySelector('[aria-label="Buscar no Workspace"]');

    search.focus();
    fireEvent.scroll(list, { target: { scrollTop: 120 } });

    expect(toolbar.dataset.scrollHidden).toBe('false');
  });

  it('reveals a loaded Editais/Atas projection with motion and skips it for reduced motion', () => {
    vi.useFakeTimers();
    vi.stubGlobal('matchMedia', vi.fn(() => ({ matches: false })));
    const { container, rerender } = render(<CandidateQueue />);
    const list = container.querySelector('.workspace-browser-list');

    act(() => useWorkspaceStore.setState({ browserView: 'atas', isLoadingBrowser: true }));
    expect(list.dataset.viewTransition).toBe('false');
    act(() => useWorkspaceStore.setState({ browserRows: [{ ata_pncp_id: 'ata-1' }], isLoadingBrowser: false }));
    expect(list.dataset.viewTransition).toBe('true');
    act(() => vi.advanceTimersByTime(160));
    expect(list.dataset.viewTransition).toBe('false');

    window.matchMedia = vi.fn(() => ({ matches: true }));
    act(() => useWorkspaceStore.setState({ browserView: 'editais', isLoadingBrowser: true }));
    act(() => useWorkspaceStore.setState({ isLoadingBrowser: false }));
    expect(list.dataset.viewTransition).toBe('false');
    rerender(<CandidateQueue />);
  });

  it('waits for the target card, including reveals that do not open a detail', () => {
    const originalScrollIntoView = Element.prototype.scrollIntoView;
    const scrollIntoView = vi.fn();
    Element.prototype.scrollIntoView = scrollIntoView;
    const consumeBrowserScrollTarget = vi.fn();
    useWorkspaceStore.setState({
      browserScrollTarget: 2,
      consumeBrowserScrollTarget,
      candidates: [{ id: 1, title: 'Edital 1' }],
      browserTotals: { editais: 2, atas: 0, filtered: 2 },
      isPreviewOpen: false,
      selectedCandidateDetail: null,
    });

    try {
      const { container } = render(<CandidateQueue />);
      const list = container.querySelector('.workspace-browser-list');
      Object.defineProperty(list, 'clientHeight', { value: 600 });
      list.getBoundingClientRect = () => ({ top: 100 });
      expect(scrollIntoView).not.toHaveBeenCalled();
      expect(consumeBrowserScrollTarget).not.toHaveBeenCalled();

      const bounds = vi.spyOn(Element.prototype, 'getBoundingClientRect')
        .mockReturnValue({ top: 1400, height: 200 });
      try {
        act(() => useWorkspaceStore.setState({
          candidates: [{ id: 1, title: 'Edital 1' }, { id: 2, title: 'Edital 2' }],
        }));
        expect(list.scrollTop).toBe(1100);
        fireEvent.scroll(list);
        expect(container.querySelector('.candidate-queue-toolbar').dataset.scrollHidden).toBe('false');
      } finally {
        bounds.mockRestore();
      }
      expect(scrollIntoView).not.toHaveBeenCalled();
      expect(consumeBrowserScrollTarget).toHaveBeenCalledTimes(1);
    } finally {
      Element.prototype.scrollIntoView = originalScrollIntoView;
    }
  });
});
