// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { useWorkspaceStore } from './workspaceStore';

const initialState = useWorkspaceStore.getState();
const candidate = { id: 7, title: 'Edital original', numero_controle_pncp: '00394411000109-1-000007/2026' };
const page = {
  rows: [{ kind: 'edital', candidate_id: 7, title: candidate.title }],
  offset: 50, total: 1, total_candidates: 60, total_atas: 1,
  target: { found: true, hidden_by_filter: false },
};
const detail = { candidate, items: [{ numeroItem: 1, descricao: 'Notebook original' }], arquivos: [] };
const response = (data) => ({ ok: true, json: async () => data });

beforeEach(() => {
  useWorkspaceStore.setState({ ...initialState,
    currentWorkspace: { id: 'parent-detail-178' }, browserView: 'atas',
    browserRows: [{ kind: 'ata', candidate_id: 7, ata_pncp_id: 'ata-7',
      parent_summary: { base_state: 'fresh' } }],
    candidates: [], browserQuery: '', isPreviewOpen: false, selectedCandidateDetail: null,
  });
});

afterEach(() => {
  useWorkspaceStore.getState().cancelBrowserNavigation();
  useWorkspaceStore.setState(initialState);
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe('ata → original procurement detail (#178)', () => {
  it.each(['before', 'during'])('ignores an Atas refresh started %s parent navigation that finishes after it', async (phase) => {
    let releaseAtas;
    const pendingAtas = new Promise(resolve => { releaseAtas = resolve; });
    vi.stubGlobal('fetch', vi.fn(url => {
      if (String(url).includes('/browser?')) {
        return String(url).includes('view=atas') ? pendingAtas : Promise.resolve(response(page));
      }
      return Promise.resolve(response(detail));
    }));
    const refresh = () => useWorkspaceStore.getState().loadBrowserPage('parent-detail-178', {
      view: 'atas', loading: false,
    });
    let refreshRequest;
    if (phase === 'before') refreshRequest = refresh();
    const navigation = useWorkspaceStore.getState().navigateToParent(7);
    if (phase === 'during') refreshRequest = refresh();
    await navigation;
    releaseAtas(response({ rows: [{ kind: 'ata', candidate_id: 7 }], offset: 0 }));
    await refreshRequest;

    expect(useWorkspaceStore.getState()).toMatchObject({
      browserView: 'editais', browserOffset: 50,
      isPreviewOpen: true, selectedCandidateDetail: { candidate: { id: 7 } },
      browserRows: page.rows,
    });
  });

  it.each(['below', 'side'])('opens the actual %s detail immediately while the detail request is pending', async (placement) => {
    let resolveDetail;
    const pendingDetail = new Promise(resolve => { resolveDetail = resolve; });
    useWorkspaceStore.setState({ workspaceDetailPlacement: placement,
      isPreviewOpen: true, selectedCandidateDetail: { candidate: { id: 99, title: 'Outro edital' } } });
    const fetchMock = vi.fn(url => {
      if (String(url).includes('/browser?')) return Promise.resolve(response(page));
      if (String(url).endsWith('/candidate/7')) return pendingDetail;
      if (String(url).endsWith('/candidate/7?fetch_files=true')) return Promise.resolve(response(detail));
      throw new Error(`Unexpected request: ${url}`);
    });
    vi.stubGlobal('fetch', fetchMock);

    const navigation = useWorkspaceStore.getState().navigateToParent(7);
    await vi.waitFor(() => expect(useWorkspaceStore.getState()).toMatchObject({
      browserView: 'editais', browserOffset: 50, browserScrollTarget: 7,
      isPreviewOpen: true, isFetchingDetail: true,
      selectedCandidateDetail: { candidate: { id: 7, title: candidate.title } },
      expandedCandidateId: null, workspaceDetailPlacement: placement,
    }));
    resolveDetail(response(detail));
    await navigation;
    await vi.waitFor(() => expect(useWorkspaceStore.getState().isFetchingFiles).toBe(false));
    expect(useWorkspaceStore.getState().selectedCandidateDetail).toEqual(detail);
  });

  it('opens a visible retryable detail if loading the Dossier fails after successful navigation', async () => {
    vi.spyOn(console, 'error').mockImplementation(() => {});
    vi.stubGlobal('fetch', vi.fn(url => String(url).includes('/browser?')
      ? Promise.resolve(response(page)) : Promise.reject(new Error('offline'))));

    await useWorkspaceStore.getState().navigateToParent(7);
    await vi.waitFor(() => expect(useWorkspaceStore.getState().isFetchingDetail).toBe(false));
    expect(useWorkspaceStore.getState()).toMatchObject({
      browserView: 'editais', isPreviewOpen: true, pendingNavigation: null,
      selectedCandidateDetail: { candidate: { id: 7 }, request_error: expect.any(String) },
    });
  });
});
