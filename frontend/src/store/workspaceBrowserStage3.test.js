// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { useWorkspaceStore } from './workspaceStore';

function response(data, status = 200) {
  return new Response(JSON.stringify(data), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

function browserPage(candidateId, { view = 'editais', target = null, rows = null } = {}) {
  const resolvedRows = rows || [{
    kind: 'edital',
    candidate_id: candidateId,
    numero_controle_pncp: `00394411000109-1-${String(candidateId).padStart(6, '0')}/2026`,
    title: `Edital ${candidateId}`,
    objeto: 'Objeto',
    orgao_nome: 'Órgão',
    local: 'Maricá/RJ',
    position: candidateId,
    base_state: 'fresh',
  }];
  return {
    view,
    rows: resolvedRows,
    total: resolvedRows.length,
    total_candidates: 120,
    total_atas: 14,
    offset: 50,
    limit: 50,
    next_offset: 100,
    target: target || {
      found: true,
      hidden_by_filter: false,
      position: candidateId,
      page_offset: 50,
    },
  };
}

function resetBrowserState() {
  useWorkspaceStore.getState().cancelBrowserNavigation?.();
  useWorkspaceStore.setState({
    currentWorkspace: { id: 'workspace-162', total_candidates: 120 },
    candidates: [],
    browserView: 'atas',
    browserRows: [{
      kind: 'ata',
      candidate_id: 7,
      ata_pncp_id: '00394411000109-1-000007/2026-000001',
      parent_summary: { candidate_id: 7, base_state: 'fresh' },
    }],
    browserQuery: '',
    browserOffset: 0,
    browserTotals: { editais: 120, atas: 14, filtered: 14 },
    browserRevealLens: null,
    pendingNavigation: null,
    expandedCandidateId: null,
    isPreviewOpen: false,
    selectedCandidateDetail: null,
  });
}

beforeEach(() => {
  window.localStorage.clear();
  resetBrowserState();
});

afterEach(() => {
  useWorkspaceStore.getState().cancelBrowserNavigation?.();
  useWorkspaceStore.getState().closeCandidateDetail();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe('workspace browser parent navigation', () => {
  it('loads the off-page Editais target before switching when the parent base is ready', async () => {
    const fetchMock = vi.fn(url => Promise.resolve(response(
      String(url).includes('/browser?') ? browserPage(7) : { candidate: { id: 7 } },
    )));
    vi.stubGlobal('fetch', fetchMock);

    await useWorkspaceStore.getState().navigateToParent(7);

    await vi.waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(3));
    expect(String(fetchMock.mock.calls[0][0])).toContain('/browser?');
    expect(String(fetchMock.mock.calls[0][0])).toContain('target_candidate_id=7');
    expect(fetchMock.mock.calls.some(([url]) => String(url).includes('/prepare-base'))).toBe(false);
    expect(useWorkspaceStore.getState()).toMatchObject({
      browserView: 'editais',
      browserOffset: 50,
      expandedCandidateId: null,
      isPreviewOpen: true,
      selectedCandidateDetail: { candidate: { id: 7 } },
      pendingNavigation: null,
    });
  });

  it('stays in Atas while prepare-base is pending and switches only after the destination page loads', async () => {
    useWorkspaceStore.setState({
      browserRows: [{
        kind: 'ata', candidate_id: 7, ata_pncp_id: 'ata-7',
        parent_summary: { candidate_id: 7, base_state: 'not_available' },
      }],
    });
    let resolvePrepare;
    const prepare = new Promise((resolve) => { resolvePrepare = resolve; });
    const fetchMock = vi.fn()
      .mockImplementationOnce(() => prepare)
      .mockResolvedValueOnce(response(browserPage(7)))
      .mockImplementation(() => Promise.resolve(response({ candidate: { id: 7 } })));
    vi.stubGlobal('fetch', fetchMock);

    const navigation = useWorkspaceStore.getState().navigateToParent(7);
    await Promise.resolve();

    expect(useWorkspaceStore.getState().browserView).toBe('atas');
    expect(useWorkspaceStore.getState().pendingNavigation).toMatchObject({
      candidateId: 7,
      status: 'preparing',
    });

    resolvePrepare(response({
      candidate_id: 7,
      ready: true,
      base_state: 'fresh',
      candidate_summary: { candidate_id: 7 },
      error: null,
    }));
    await navigation;

    await vi.waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(4));
    expect(String(fetchMock.mock.calls[0][0])).toContain('/prepare-base');
    expect(useWorkspaceStore.getState().browserView).toBe('editais');
  });

  it('keeps Atas visible with a retryable local reason when prepare-base fails', async () => {
    useWorkspaceStore.setState({
      browserRows: [{
        kind: 'ata', candidate_id: 7, ata_pncp_id: 'ata-7',
        parent_summary: { candidate_id: 7, base_state: 'not_available' },
      }],
    });
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(response({
      candidate_id: 7,
      ready: false,
      base_state: 'failed',
      candidate_summary: { candidate_id: 7 },
      error: { reason: 'pncp_metadata_failed', retryable: true },
    })));
    const notice = vi.fn();
    window.addEventListener('app:status-notice', notice);

    const result = await useWorkspaceStore.getState().navigateToParent(7);

    expect(result).toBe(false);
    expect(useWorkspaceStore.getState().browserView).toBe('atas');
    expect(useWorkspaceStore.getState().pendingNavigation).toMatchObject({
      candidateId: 7,
      status: 'failed',
      retryable: true,
      reason: 'pncp_metadata_failed',
    });
    expect(notice).toHaveBeenCalledTimes(1);
    expect(notice.mock.calls[0][0].detail).toMatchObject({
      tone: 'error',
      message: expect.stringContaining('Consulte o motivo e tente novamente na Ata.'),
      duration: 6000,
    });
    window.removeEventListener('app:status-notice', notice);
  });

  it('ignores an aborted stale navigation after a newer target succeeds', async () => {
    useWorkspaceStore.setState({
      browserRows: [
        { kind: 'ata', candidate_id: 7, ata_pncp_id: 'ata-7', parent_summary: { base_state: 'not_available' } },
        { kind: 'ata', candidate_id: 8, ata_pncp_id: 'ata-8', parent_summary: { base_state: 'fresh' } },
      ],
    });
    const fetchMock = vi.fn((url, init = {}) => {
      if (String(url).includes('/candidate/7/prepare-base')) {
        return new Promise((_resolve, reject) => {
          init.signal?.addEventListener('abort', () => reject(new DOMException('aborted', 'AbortError')));
        });
      }
      if (String(url).includes('target_candidate_id=8')) return Promise.resolve(response(browserPage(8)));
      if (String(url).includes('/candidate/8')) return Promise.resolve(response({ candidate: { id: 8 } }));
      throw new Error(`Unexpected fetch ${url}`);
    });
    vi.stubGlobal('fetch', fetchMock);

    const stale = useWorkspaceStore.getState().navigateToParent(7);
    const current = useWorkspaceStore.getState().navigateToParent(8);
    await current;
    await stale;

    expect(useWorkspaceStore.getState().browserView).toBe('editais');
    expect(useWorkspaceStore.getState().expandedCandidateId).toBeNull();
    expect(useWorkspaceStore.getState().isPreviewOpen).toBe(true);
    expect(useWorkspaceStore.getState().selectedCandidateDetail.candidate.id).toBe(8);
    expect(useWorkspaceStore.getState().pendingNavigation).toBeNull();
  });
});

describe('workspace browser search, reveal lens, view switching and preferences', () => {
  it('uses backend full-population search and temporarily reveals a target hidden by the filter', async () => {
    useWorkspaceStore.setState({ browserQuery: 'notebook' });
    const hidden = browserPage(7, {
      target: { found: true, hidden_by_filter: true, position: 72, page_offset: null },
      rows: [],
    });
    const revealed = browserPage(7);
    const filteredAgain = browserPage(9, { rows: [] });
    const fetchMock = vi.fn()
      .mockResolvedValueOnce(response(hidden))
      .mockResolvedValueOnce(response(revealed))
      .mockResolvedValueOnce(response(filteredAgain));
    vi.stubGlobal('fetch', fetchMock);

    await useWorkspaceStore.getState().revealCandidate(7);

    expect(String(fetchMock.mock.calls[0][0])).toContain('q=notebook');
    expect(String(fetchMock.mock.calls[1][0])).not.toContain('q=notebook');
    expect(useWorkspaceStore.getState().browserRevealLens).toEqual({
      query: 'notebook',
      candidateId: 7,
    });
    expect(useWorkspaceStore.getState().browserQuery).toBe('notebook');
    expect(useWorkspaceStore.getState().expandedCandidateId).toBe(7);

    await useWorkspaceStore.getState().restoreBrowserFilter();
    expect(String(fetchMock.mock.calls[2][0])).toContain('q=notebook');
    expect(useWorkspaceStore.getState().browserRevealLens).toBeNull();
  });

  it('manual Editais/Atas switching performs only the local browser read', async () => {
    const page = browserPage(7, { view: 'atas', rows: [] });
    const fetchMock = vi.fn().mockResolvedValue(response(page));
    vi.stubGlobal('fetch', fetchMock);

    await useWorkspaceStore.getState().switchBrowserView('atas');

    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(String(fetchMock.mock.calls[0][0])).toContain('/browser?');
    expect(fetchMock.mock.calls.some(([url]) => String(url).includes('prepare-base'))).toBe(false);
    expect(fetchMock.mock.calls.some(([url]) => String(url).includes('/hydration/wake'))).toBe(false);
  });

  it('persists Workspace appearance and detail placement separately from operational settings', () => {
    useWorkspaceStore.getState().setWorkspaceBrowserAppearance('normal');
    useWorkspaceStore.getState().setWorkspaceDetailPlacement('side');

    expect(useWorkspaceStore.getState().workspaceBrowserAppearance).toBe('normal');
    expect(useWorkspaceStore.getState().workspaceDetailPlacement).toBe('side');
    expect(window.localStorage.getItem('workspace_browser_appearance')).toBe('normal');
    expect(window.localStorage.getItem('workspace_detail_placement')).toBe('side');
  });

  it('does not poll or wake hydration while hidden or after a terminal idle lifecycle', async () => {
    const fetchMock = vi.fn();
    vi.stubGlobal('fetch', fetchMock);

    useWorkspaceStore.setState({ hydrationLifecycle: 'draining' });
    await useWorkspaceStore.getState().refreshHydrationLifecycle({ visible: false, refreshPage: true });
    expect(fetchMock).not.toHaveBeenCalled();

    useWorkspaceStore.setState({ hydrationLifecycle: 'idle_complete' });
    await useWorkspaceStore.getState().refreshHydrationLifecycle({ visible: true, refreshPage: true });
    expect(fetchMock).not.toHaveBeenCalled();
    expect(fetchMock.mock.calls.some(([url]) => String(url).includes('/hydration/wake'))).toBe(false);
  });
});
