// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import { vi } from 'vitest';
import { useWorkspaceStore } from './workspaceStore';

const initialState = useWorkspaceStore.getState();

describe('workspace candidate multi-selection', () => {
  beforeEach(() => {
    useWorkspaceStore.setState({
      ...initialState,
      currentWorkspace: { id: 'workspace-selection', modo_operacao: 'pesquisa_precos' },
      candidateSelectionByWorkspace: {},
    });
  });

  afterEach(() => {
    useWorkspaceStore.setState(initialState, true);
  });

  it('toggles, removes, and clears canonical candidate ids inside one Workspace', () => {
    const store = useWorkspaceStore.getState();

    store.toggleCandidateSelection('workspace-selection', {
      candidateId: 7,
      title: 'Pregão 7/2026',
    });
    store.toggleCandidateSelection('workspace-selection', {
      candidateId: 9,
      title: 'Pregão 9/2026',
    });

    expect(useWorkspaceStore.getState().candidateSelectionByWorkspace['workspace-selection']).toEqual([
      { candidateId: '7', title: 'Pregão 7/2026' },
      { candidateId: '9', title: 'Pregão 9/2026' },
    ]);

    useWorkspaceStore.getState().removeCandidateSelection('workspace-selection', 7);
    expect(useWorkspaceStore.getState().candidateSelectionByWorkspace['workspace-selection']).toEqual([
      { candidateId: '9', title: 'Pregão 9/2026' },
    ]);

    useWorkspaceStore.getState().clearCandidateSelection('workspace-selection');
    expect(useWorkspaceStore.getState().candidateSelectionByWorkspace['workspace-selection']).toEqual([]);
  });

  it('preserves selection through capability, projection, and paging changes', async () => {
    useWorkspaceStore.getState().toggleCandidateSelection('workspace-selection', {
      candidateId: 7,
      title: 'Pregão 7/2026',
    });
    useWorkspaceStore.setState({
      currentWorkspace: {
        id: 'workspace-selection',
        modo_operacao: 'pesquisa_precos',
        total_candidates: 120,
      },
      browserView: 'editais',
      browserQuery: '',
      browserPageSize: 50,
      browserOffset: 0,
    });
    vi.stubGlobal('fetch', vi.fn(async (url) => {
      if (String(url).includes('/capability')) {
        return {
          ok: true,
          json: async () => ({
            id: 'workspace-selection',
            modo_operacao: 'benchmarking',
            total_candidates: 120,
          }),
        };
      }
      return {
        ok: true,
        json: async () => ({
          view: 'atas',
          rows: [],
          total: 120,
          total_candidates: 120,
          total_atas: 12,
          offset: String(url).includes('offset=50') ? 50 : 0,
          limit: 50,
          next_offset: null,
          target: null,
        }),
      };
    }));

    await useWorkspaceStore.getState().switchWorkspaceCapability('benchmarking');
    await useWorkspaceStore.getState().switchBrowserView('atas');
    await useWorkspaceStore.getState().loadBrowserPage('workspace-selection', {
      view: 'atas',
      offset: 50,
    });

    expect(useWorkspaceStore.getState()).toMatchObject({
      currentWorkspace: expect.objectContaining({ modo_operacao: 'benchmarking' }),
      browserView: 'atas',
      browserOffset: 50,
      candidateSelectionByWorkspace: {
        'workspace-selection': [{ candidateId: '7', title: 'Pregão 7/2026' }],
      },
    });
  });
});
