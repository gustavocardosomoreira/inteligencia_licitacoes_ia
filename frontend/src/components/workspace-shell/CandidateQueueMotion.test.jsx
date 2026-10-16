// @vitest-environment jsdom
import React from 'react';
import { cleanup, fireEvent, render } from '@testing-library/react';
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

  afterEach(cleanup);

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
});
