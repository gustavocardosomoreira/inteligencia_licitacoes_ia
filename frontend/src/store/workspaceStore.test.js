// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from 'vitest';
import { useWorkspaceStore } from './workspaceStore';

describe('workspace trash', () => {
  const initialState = useWorkspaceStore.getState();
  afterEach(() => useWorkspaceStore.setState(initialState));

  it('removes a workspace from history and closes its active cache after deletion', async () => {
    useWorkspaceStore.setState({ currentWorkspace: { id: 'a' }, workspacesHistory: [{ id: 'a' }, { id: 'b' }] });
    vi.stubGlobal('fetch', vi.fn()
      .mockResolvedValueOnce({ ok: true, status: 204 })
      .mockResolvedValueOnce({ ok: true, json: async () => [{ id: 'a' }] }));
    await useWorkspaceStore.getState().moveWorkspaceToTrash('a');
    expect(fetch).toHaveBeenCalledWith('/api/workspace/a', { method: 'DELETE' });
    expect(useWorkspaceStore.getState().currentWorkspace).toBeNull();
    expect(useWorkspaceStore.getState().workspacesHistory).toEqual([{ id: 'b' }]);
    expect(useWorkspaceStore.getState().workspaceTrash).toEqual([{ id: 'a' }]);
  });

  it('preserves active and trash state when restoration is blocked', async () => {
    useWorkspaceStore.setState({ workspaceTrash: [{ id: 'a' }] });
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({
      ok: false, json: async () => ({ detail: { code: 'expired', message: 'Prazo encerrado.' } }),
    }));
    await expect(useWorkspaceStore.getState().restoreWorkspace('a')).rejects.toThrow('Prazo encerrado.');
    expect(useWorkspaceStore.getState().workspaceTrash).toEqual([{ id: 'a' }]);
  });

  it('ignores an older trash response after restoration even if history refresh fails', async () => {
    let finishTrash;
    const oldTrash = new Promise(resolve => { finishTrash = resolve; });
    useWorkspaceStore.setState({ workspaceTrash: [{ id: 'a', display_title: 'Notebooks' }], workspacesHistory: [] });
    vi.stubGlobal('fetch', vi.fn(async (url, options) => {
      if (String(url).endsWith('/workspaces/trash')) return oldTrash;
      if (options?.method === 'POST') return { ok: true, status: 204 };
      return { ok: false, status: 503 };
    }));
    const loading = useWorkspaceStore.getState().fetchWorkspaceTrash();
    await useWorkspaceStore.getState().restoreWorkspace('a');
    finishTrash({ ok: true, json: async () => [{ id: 'a', display_title: 'Notebooks' }] });
    await loading;
    expect(useWorkspaceStore.getState()).toMatchObject({
      workspaceTrash: [], workspacesHistory: [{ id: 'a', display_title: 'Notebooks' }], isLoadingWorkspaceTrash: false,
    });
  });

  it('ignores an older history response after moving a workspace to trash', async () => {
    let finishHistory;
    const oldHistory = new Promise(resolve => { finishHistory = resolve; });
    useWorkspaceStore.setState({ workspacesHistory: [{ id: 'a' }] });
    vi.stubGlobal('fetch', vi.fn(async (url, options) => {
      if (String(url).endsWith('/workspaces')) return oldHistory;
      if (options?.method === 'DELETE') return { ok: true, status: 204 };
      return { ok: true, json: async () => [{ id: 'a' }] };
    }));
    const loading = useWorkspaceStore.getState().fetchWorkspacesHistory();
    await useWorkspaceStore.getState().moveWorkspaceToTrash('a');
    finishHistory({ ok: true, json: async () => [{ id: 'a' }] });
    await loading;
    expect(useWorkspaceStore.getState().workspacesHistory).toEqual([]);
  });
});

afterEach(() => {
  useWorkspaceStore.getState().pncpQueueEngine.reset();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe('returning to a candidate card', () => {
  const initialState = useWorkspaceStore.getState();
  afterEach(() => useWorkspaceStore.setState(initialState));

  it.each([true, false])('preserves the preview and scroll target with expandItems=%s', async (expandItems) => {
    const candidate = { id: 42, title: 'Edital de teste' };
    useWorkspaceStore.setState({
      currentWorkspace: { id: 'reveal-fixture' }, candidates: [candidate],
      browserQuery: '', expandedCandidateId: 7, isPreviewOpen: true,
      selectedCandidateDetail: { candidate },
    });
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ ok: true, json: async () => ({
      rows: [{ candidate_id: 42, title: candidate.title }], offset: 0,
      total: 1, total_candidates: 1, total_atas: 0, target: { found: true },
    }) }));

    const reveal = useWorkspaceStore.getState().revealCandidate;
    expect(await (expandItems ? reveal(42) : reveal(42, { expandItems: false }))).toBe(true);
    expect(useWorkspaceStore.getState()).toMatchObject({
      expandedCandidateId: expandItems ? 42 : null, browserScrollTarget: 42,
      isPreviewOpen: true, selectedCandidateDetail: { candidate },
    });
  });
});

describe('workspace navigation concurrency', () => {
  it('retains the same candidate facts and failure if retrying detail fails', async () => {
    const detail = { candidate: { id: 2 }, items: [{ descricao: 'Já adquirido' }],
      sections: { items: { state: 'stale', errors: ['PNCP indisponível'], total_count: 1 } } };
    useWorkspaceStore.setState({ currentWorkspace: { id: 'ws' }, candidates: [detail.candidate],
      selectedCandidateDetail: detail, isPreviewOpen: true });
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new Error('offline')));
    await useWorkspaceStore.getState().openCandidateDetail(2);
    expect(useWorkspaceStore.getState().selectedCandidateDetail).toMatchObject(detail);
    expect(useWorkspaceStore.getState().isFetchingDetail).toBe(false);
  });

  it('retains documents and exposes a retryable failure when the second detail request fails', async () => {
    const previous = { candidate: { id: 2 }, arquivos: [{ id: 'doc-1', titulo: 'edital.pdf' }],
      sections: { files: { state: 'fresh', total_count: 1 } } };
    useWorkspaceStore.setState({ currentWorkspace: { id: 'ws' }, candidates: [previous.candidate],
      selectedCandidateDetail: previous, isPreviewOpen: true });
    vi.stubGlobal('fetch', vi.fn()
      .mockResolvedValueOnce({ ok: true, json: async () => ({ ...previous, arquivos: [] }) })
      .mockRejectedValueOnce(new Error('offline')));
    await useWorkspaceStore.getState().openCandidateDetail(2);
    const detail = useWorkspaceStore.getState().selectedCandidateDetail;
    expect(detail.arquivos).toEqual(previous.arquivos);
    expect(detail.request_error).toBe('Não foi possível atualizar os documentos do PNCP. Tente novamente.');
    expect(detail.sections.files.state).toBe('stale');
    expect(useWorkspaceStore.getState().isFetchingFiles).toBe(false);
  });

  it('keeps the latest loadWorkspace request authoritative when an older request resolves first', async () => {
    let resolveOld;
    let resolveFresh;
    const oldResponse = new Promise(resolve => { resolveOld = resolve; });
    const freshResponse = new Promise(resolve => { resolveFresh = resolve; });

    useWorkspaceStore.setState({
      currentWorkspace: { id: 'existing' },
      activeTab: 'home',
      isLoadingWorkspace: false,
      threads: [],
      candidates: [],
      browserRows: [],
      candidateDecisionStates: {},
      isPreviewOpen: true,
      selectedCandidateDetail: { candidate: { id: 91 } },
      expandedAtaPncpId: 'previous-ata',
    });

    vi.stubGlobal('fetch', vi.fn((url) => {
      const requestUrl = String(url);
      if (requestUrl === '/api/workspace/old') return oldResponse;
      if (requestUrl === '/api/workspace/fresh') return freshResponse;
      if (requestUrl === '/api/workspace/fresh/conversations') {
        return Promise.resolve({ ok: true, json: async () => [] });
      }
      if (requestUrl.startsWith('/api/workspace/fresh/browser?')) {
        return Promise.resolve({
          ok: true,
          json: async () => ({
            rows: [],
            total: 0,
            total_candidates: 0,
            total_atas: 0,
            offset: 0,
          }),
        });
      }
      if (requestUrl === '/api/workspace/fresh/candidate-decisions') {
        return Promise.resolve({ ok: true, json: async () => [] });
      }
      throw new Error(`Unexpected fetch in loadWorkspace race test: ${requestUrl}`);
    }));

    const oldLoad = useWorkspaceStore.getState().loadWorkspace('old');
    const freshLoad = useWorkspaceStore.getState().loadWorkspace('fresh');

    expect(useWorkspaceStore.getState()).toMatchObject({
      isPreviewOpen: false,
      selectedCandidateDetail: null,
      expandedAtaPncpId: null,
    });

    resolveOld({ ok: true, json: async () => ({ id: 'old' }) });
    await oldLoad;

    expect(useWorkspaceStore.getState()).toMatchObject({
      currentWorkspace: { id: 'existing' },
      activeTab: 'home',
      isLoadingWorkspace: true,
    });

    resolveFresh({ ok: true, json: async () => ({ id: 'fresh' }) });
    await freshLoad;

    expect(useWorkspaceStore.getState()).toMatchObject({
      currentWorkspace: { id: 'fresh' },
      activeTab: 'workspace',
      isLoadingWorkspace: false,
    });
  });
});

describe('workspace candidate detail switching', () => {
  it('closes an open detail before expanding an inline item disclosure', () => {
    useWorkspaceStore.setState({
      expandedCandidateId: null,
      detailRequestId: 20,
      isPreviewOpen: true,
      isFetchingDetail: false,
      isFetchingFiles: false,
      selectedCandidateDetail: { candidate: { id: 1, title: 'Edital A' } },
    });

    useWorkspaceStore.getState().toggleCandidateExpansion(2);

    expect(useWorkspaceStore.getState()).toMatchObject({
      expandedCandidateId: 2,
      detailRequestId: 21,
      isPreviewOpen: false,
      isFetchingDetail: false,
      isFetchingFiles: false,
      selectedCandidateDetail: null,
    });
  });

  it('collapses an older inline item disclosure before opening candidate details', () => {
    useWorkspaceStore.setState({
      currentWorkspace: { id: 'workspace-detail-switch' },
      candidates: [
        { id: 1, title: 'Edital A' },
        { id: 2, title: 'Edital B' },
      ],
      expandedCandidateId: 1,
      isPreviewOpen: false,
      selectedCandidateDetail: null,
    });

    vi.stubGlobal('fetch', vi.fn(() => new Promise(() => {})));

    void useWorkspaceStore.getState().openCandidateDetail(2);

    expect(useWorkspaceStore.getState().expandedCandidateId).toBeNull();
  });

  it('does not leave the previously opened candidate selected while a new detail request is pending', async () => {
    let resolveNextDetail;
    const nextDetail = new Promise(resolve => { resolveNextDetail = resolve; });

    useWorkspaceStore.setState({
      currentWorkspace: { id: 'workspace-detail-switch' },
      candidates: [
        { id: 1, title: 'Edital A' },
        { id: 2, title: 'Edital B' },
      ],
      isPreviewOpen: true,
      isFetchingDetail: false,
      isFetchingFiles: false,
      detailRequestId: 10,
      selectedCandidateDetail: { candidate: { id: 1, title: 'Edital A' } },
    });

    vi.stubGlobal('fetch', vi.fn((url) => {
      const requestUrl = String(url);
      if (requestUrl === '/api/workspace/workspace-detail-switch/candidate/2') return nextDetail;
      if (requestUrl === '/api/workspace/workspace-detail-switch/candidate/2?fetch_files=true') {
        return Promise.resolve({
          ok: true,
          json: async () => ({ candidate: { id: 2, title: 'Edital B' }, arquivos: [] }),
        });
      }
      throw new Error(`Unexpected fetch in detail switching test: ${requestUrl}`);
    }));

    const opening = useWorkspaceStore.getState().openCandidateDetail(2);

    expect(useWorkspaceStore.getState()).toMatchObject({
      isPreviewOpen: true,
      isFetchingDetail: true,
      selectedCandidateDetail: { candidate: { id: 2, title: 'Edital B' } },
    });

    resolveNextDetail({
      ok: true,
      json: async () => ({ candidate: { id: 2, title: 'Edital B' } }),
    });
    await opening;

    expect(useWorkspaceStore.getState()).toMatchObject({
      isPreviewOpen: true,
      isFetchingDetail: false,
      selectedCandidateDetail: { candidate: { id: 2, title: 'Edital B' } },
    });
  });
});

describe('recovering only the open candidate', () => {
  const initialState = useWorkspaceStore.getState();
  afterEach(() => useWorkspaceStore.setState(initialState));

  it('retries a failed open detail through foreground without waking the workspace backlog', async () => {
    const recovered = { candidate: { id: 7 }, items: [{ numeroItem: 1 }],
      sections: { items: { state: 'fresh', errors: [] } } };
    useWorkspaceStore.setState({
      currentWorkspace: { id: 'recovery' }, candidates: [recovered.candidate],
      isPreviewOpen: true, isFetchingDetail: false, isFetchingFiles: false,
      selectedCandidateDetail: { candidate: recovered.candidate,
        sections: { items: { state: 'failed', errors: ['HTTP 503'] } } },
    });
    const fetchMock = vi.fn().mockResolvedValue({ ok: true, json: async () => recovered });
    vi.stubGlobal('fetch', fetchMock);

    const recovery = useWorkspaceStore.getState().retryOpenCandidateDetail();
    await useWorkspaceStore.getState().retryOpenCandidateDetail();
    await recovery;

    expect(fetchMock.mock.calls.map(([url]) => url)).toEqual([
      '/api/workspace/recovery/candidate/7',
      '/api/workspace/recovery/candidate/7?fetch_files=true',
    ]);
    expect(useWorkspaceStore.getState().selectedCandidateDetail.items).toEqual(recovered.items);
    await useWorkspaceStore.getState().retryOpenCandidateDetail();
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it('does not retry an authoritative empty or a closed detail', async () => {
    const fetchMock = vi.fn();
    vi.stubGlobal('fetch', fetchMock);
    useWorkspaceStore.setState({
      currentWorkspace: { id: 'recovery' }, isPreviewOpen: true,
      isFetchingDetail: false, isFetchingFiles: false,
      selectedCandidateDetail: { candidate: { id: 7 }, sections: { items: { state: 'empty' } } },
    });
    await useWorkspaceStore.getState().retryOpenCandidateDetail();
    useWorkspaceStore.setState({ isPreviewOpen: false,
      selectedCandidateDetail: { candidate: { id: 7 }, request_error: 'offline' } });
    await useWorkspaceStore.getState().retryOpenCandidateDetail();
    expect(fetchMock).not.toHaveBeenCalled();
  });
});

describe('workspace candidate metadata hydration', () => {
  it('uses values in metadata when the candidate projection is blank', async () => {
    useWorkspaceStore.setState({
      currentWorkspace: { id: 'workspace-1' },
      candidates: [{ id: 1, metadata_json: null, valor_estimado: null, valor_homologado: null }],
    });
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({
        candidate: { id: 1, valor_estimado: null, valor_homologado: null, sigiloso: false },
        metadata: {
          valorTotalEstimado: null,
          valorTotalHomologado: 8798,
          itens: [{ descricao: 'Item hidratado' }],
        },
      }),
    }));

    await useWorkspaceStore.getState().pncpQueueEngine.fetchOnDemand(1);

    const candidate = useWorkspaceStore.getState().candidates[0];
    expect(candidate.valor_estimado).toBeNull();
    expect(candidate.valor_homologado).toBe(8798);
    expect(candidate.metadata_json).toEqual({
      valorTotalEstimado: null,
      valorTotalHomologado: 8798,
      itens: [{ descricao: 'Item hidratado' }],
    });
  });

  it('hydrates independent candidate decision dimensions without replacing card data', async () => {
    useWorkspaceStore.setState({
      candidates: [
        { id: 1, title: 'Mantido', semantic_triage: 'MATCH' },
        { id: 2, title: 'Sem projeção', semantic_triage: null },
      ],
    });
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({
      ok: true,
      json: async () => [{
        candidate_id: 1,
        semantic_triage: 'PARTIAL',
        user_disposition: 'prioritized',
        analysis_lifecycle: 'completed',
        evidence_eligibility: 'eligible',
      }],
    }));

    const states = await useWorkspaceStore.getState().loadCandidateDecisionStates('workspace-1');
    const candidates = useWorkspaceStore.getState().candidates;
    expect(states[1].semantic_triage).toBe('PARTIAL');
    expect(candidates[0]).toMatchObject({
      id: 1,
      title: 'Mantido',
      user_disposition: 'prioritized',
      analysis_lifecycle: 'completed',
      evidence_eligibility: 'eligible',
    });
    expect(candidates[1]).toMatchObject({
      id: 2,
      title: 'Sem projeção',
      user_disposition: 'neutral',
      analysis_lifecycle: 'not_started',
      evidence_eligibility: 'unknown',
    });
  });

  it('updates only user disposition through the modern candidate-decisions endpoint', async () => {
    useWorkspaceStore.setState({
      currentWorkspace: { id: 'workspace-1' },
      candidateDecisionStates: {
        1: {
          candidate_id: 1,
          semantic_triage: 'MATCH',
          user_disposition: 'neutral',
          evidence_eligibility: 'eligible',
          current_referential_revision: 'rev-7',
        },
      },
      candidates: [{
        id: 1,
        title: 'Servidor A',
        semantic_triage: 'MATCH',
        user_disposition: 'neutral',
        evidence_eligibility: 'eligible',
      }],
    });
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({
        candidate_id: 1,
        semantic_triage: 'MATCH',
        user_disposition: 'excluded',
        disposition_reason: 'Fora do escopo confirmado',
        disposition_actor: 'user',
        evidence_eligibility: 'eligible',
        current_referential_revision: 'rev-7',
      }),
    }));

    await useWorkspaceStore.getState().setCandidateDisposition(
      1,
      'excluded',
      'Fora do escopo confirmado',
    );

    expect(fetch).toHaveBeenCalledWith(
      '/api/workspace/workspace-1/candidate-decisions/disposition',
      expect.objectContaining({
        method: 'POST',
        body: JSON.stringify({
          candidate_id: 1,
          disposition: 'excluded',
          reason: 'Fora do escopo confirmado',
          actor: 'user',
          referential_revision: 'rev-7',
        }),
      }),
    );
    expect(useWorkspaceStore.getState().candidates[0]).toMatchObject({
      semantic_triage: 'MATCH',
      user_disposition: 'excluded',
      evidence_eligibility: 'eligible',
    });
  });

  it('uses the workspace active referential revision for a candidate without prior decision state', async () => {
    useWorkspaceStore.setState({
      currentWorkspace: { id: 'workspace-1' },
      candidateDecisionStates: {
        1: {
          candidate_id: 1,
          current_referential_revision: 'rev-shared',
          user_disposition: 'neutral',
        },
      },
      candidates: [
        { id: 1, title: 'Com estado', user_disposition: 'neutral' },
        { id: 2, title: 'Sem estado', user_disposition: 'neutral' },
      ],
    });
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({
        candidate_id: 2,
        user_disposition: 'prioritized',
        current_referential_revision: 'rev-shared',
      }),
    }));

    await useWorkspaceStore.getState().setCandidateDisposition(
      2,
      'prioritized',
      'Selecionado para revisão prioritária',
    );

    expect(JSON.parse(fetch.mock.calls[0][1].body)).toMatchObject({
      candidate_id: 2,
      disposition: 'prioritized',
      referential_revision: 'rev-shared',
    });
  });

  it('never reactivates retired automatic triage from persisted workspace flags', async () => {
    useWorkspaceStore.setState({
      currentWorkspace: {
        id: 'workspace-1',
        llm_batch_enabled: true,
        llm_batch_size: 10,
      },
      candidates: [],
      evaluatingCandidateIds: [],
    });
    vi.stubGlobal('fetch', vi.fn()
      .mockResolvedValueOnce({
        ok: true,
        json: async () => [{
          id: 1,
          metadata_json: {},
          valor_estimado: 100,
          user_disposition: 'neutral',
        }],
      })
      .mockResolvedValueOnce({
        ok: true,
        json: async () => [],
      }));

    await useWorkspaceStore.getState().loadCandidates('workspace-1');

    expect(fetch).toHaveBeenCalledTimes(2);
    expect(fetch.mock.calls.map(([url]) => String(url))).not.toEqual(
      expect.arrayContaining([expect.stringContaining('/evaluate-batch')]),
    );
    expect(useWorkspaceStore.getState().evaluateBatch).toBeUndefined();
    expect(useWorkspaceStore.getState().toggleAutoTriage).toBeUndefined();
    expect(useWorkspaceStore.getState().toggleLlmBatch).toBeUndefined();
  });

  it('pages the local candidate directory beyond 200 without shrinking the workspace total or eager dossier prefetch', async () => {
    useWorkspaceStore.setState({
      currentWorkspace: { id: 'workspace-161', total_candidates: 225 },
      candidates: [],
      candidatePageOffset: 0,
      candidatePageSize: 25,
    });
    const enqueueSpy = vi.spyOn(
      useWorkspaceStore.getState().pncpQueueEngine,
      'enqueueCandidates',
    );
    vi.stubGlobal('fetch', vi.fn()
      .mockResolvedValueOnce({
        ok: true,
        json: async () => Array.from({ length: 25 }, (_, index) => ({
          id: 201 + index,
          metadata_json: null,
          valor_estimado: null,
          sigiloso: false,
        })),
      })
      .mockResolvedValueOnce({
        ok: true,
        json: async () => [],
      }));

    await useWorkspaceStore.getState().loadCandidates('workspace-161', 200);

    expect(fetch.mock.calls[0][0]).toBe(
      '/api/workspace/workspace-161/candidates?limit=25&offset=200',
    );
    expect(useWorkspaceStore.getState().candidates).toHaveLength(25);
    expect(useWorkspaceStore.getState().candidates[0].id).toBe(201);
    expect(useWorkspaceStore.getState().candidatePageOffset).toBe(200);
    expect(useWorkspaceStore.getState().currentWorkspace.total_candidates).toBe(225);
    expect(enqueueSpy).not.toHaveBeenCalled();
    expect(fetch).toHaveBeenCalledTimes(2);
  });
});

describe('workspace capability shell state', () => {
  it('resets capability switching across Workspace lifecycle and ignores the stale response', async () => {
    let resolveWorkspaceAResponse;
    let resolveWorkspaceBResponse;
    const pendingWorkspaceAResponse = new Promise(resolve => { resolveWorkspaceAResponse = resolve; });
    const pendingWorkspaceBResponse = new Promise(resolve => { resolveWorkspaceBResponse = resolve; });
    useWorkspaceStore.setState({
      currentWorkspace: {
        id: 'workspace-a',
        modo_operacao: 'pesquisa_precos',
      },
      candidates: [{ id: 1, title: 'Candidato A' }],
      activeThreadId: 'thread-a',
      workspaceCapabilityError: null,
      isSwitchingWorkspaceCapability: false,
    });
    vi.stubGlobal('fetch', vi.fn((url) => {
      const requestUrl = String(url);
      if (requestUrl === '/api/workspace/workspace-a/capability') return pendingWorkspaceAResponse;
      if (requestUrl === '/api/workspace/workspace-b/capability') return pendingWorkspaceBResponse;
      if (requestUrl === '/api/workspace/workspace-b') {
        return Promise.resolve({
          ok: true,
          json: async () => ({ id: 'workspace-b', modo_operacao: 'pesquisa_precos' }),
        });
      }
      if (requestUrl === '/api/workspace/workspace-b/conversations') {
        return Promise.resolve({ ok: true, json: async () => [] });
      }
      if (requestUrl.startsWith('/api/workspace/workspace-b/browser?')) {
        return Promise.resolve({
          ok: true,
          json: async () => ({
            view: 'editais',
            rows: [],
            total: 0,
            total_candidates: 0,
            total_atas: 0,
            offset: 0,
            limit: 50,
            next_offset: null,
            target: null,
          }),
        });
      }
      if (requestUrl === '/api/workspace/workspace-b/candidate-decisions') {
        return Promise.resolve({ ok: true, json: async () => [] });
      }
      throw new Error(`Unexpected fetch in capability lifecycle test: ${requestUrl}`);
    }));

    const workspaceASwitch = useWorkspaceStore.getState().switchWorkspaceCapability('benchmarking');
    expect(useWorkspaceStore.getState().isSwitchingWorkspaceCapability).toBe(true);

    useWorkspaceStore.getState().closeWorkspace();
    expect(useWorkspaceStore.getState()).toMatchObject({
      currentWorkspace: null,
      isSwitchingWorkspaceCapability: false,
      workspaceCapabilityError: null,
    });

    await useWorkspaceStore.getState().loadWorkspace('workspace-b');
    expect(useWorkspaceStore.getState()).toMatchObject({
      currentWorkspace: { id: 'workspace-b', modo_operacao: 'pesquisa_precos' },
      isSwitchingWorkspaceCapability: false,
      workspaceCapabilityError: null,
    });

    const workspaceBSwitch = useWorkspaceStore.getState().switchWorkspaceCapability('benchmarking');
    expect(useWorkspaceStore.getState().isSwitchingWorkspaceCapability).toBe(true);

    resolveWorkspaceAResponse({
      ok: true,
      json: async () => ({ id: 'workspace-a', modo_operacao: 'benchmarking' }),
    });
    await workspaceASwitch;

    expect(useWorkspaceStore.getState()).toMatchObject({
      currentWorkspace: { id: 'workspace-b', modo_operacao: 'pesquisa_precos' },
      workspaceCapabilityError: null,
      isSwitchingWorkspaceCapability: true,
    });

    resolveWorkspaceBResponse({
      ok: true,
      json: async () => ({ id: 'workspace-b', modo_operacao: 'benchmarking' }),
    });
    await workspaceBSwitch;

    expect(useWorkspaceStore.getState()).toMatchObject({
      currentWorkspace: { id: 'workspace-b', modo_operacao: 'benchmarking' },
      workspaceCapabilityError: null,
      isSwitchingWorkspaceCapability: false,
    });
  });

  it('switches capability in place without disturbing browser, selection, scroll, or Maestro focus state', async () => {
    const selectedCandidateDetail = { candidate: { id: 7, title: 'Edital 7' } };
    const pendingMaestroIntent = { id: 'intent-1', message: 'Mantenha o foco atual.' };
    useWorkspaceStore.setState({
      currentWorkspace: {
        id: 'workspace-172',
        modo_operacao: 'pesquisa_precos',
        descricao_necessidade: 'Notebooks',
      },
      candidates: [{ id: 7, title: 'Edital 7' }],
      browserView: 'atas',
      browserRows: [{ kind: 'ata', candidate_id: 7, ata_pncp_id: 'ata-7' }],
      browserQuery: 'notebook',
      browserOffset: 50,
      browserScrollPositions: { editais: 320, atas: 640 },
      selectedCandidateDetail,
      isPreviewOpen: true,
      activeThreadId: 'thread-7',
      pendingMaestroIntent,
    });
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({
        id: 'workspace-172',
        modo_operacao: 'benchmarking',
        descricao_necessidade: 'Notebooks',
      }),
    }));

    const result = await useWorkspaceStore.getState().switchWorkspaceCapability('benchmarking');

    expect(fetch).toHaveBeenCalledWith(
      '/api/workspace/workspace-172/capability',
      expect.objectContaining({
        method: 'PATCH',
        body: JSON.stringify({ modo_operacao: 'benchmarking' }),
      }),
    );
    expect(result?.modo_operacao).toBe('benchmarking');
    expect(useWorkspaceStore.getState()).toMatchObject({
      currentWorkspace: expect.objectContaining({
        id: 'workspace-172',
        modo_operacao: 'benchmarking',
      }),
      candidates: [{ id: 7, title: 'Edital 7' }],
      browserView: 'atas',
      browserQuery: 'notebook',
      browserOffset: 50,
      browserScrollPositions: { editais: 320, atas: 640 },
      selectedCandidateDetail,
      isPreviewOpen: true,
      activeThreadId: 'thread-7',
      pendingMaestroIntent,
    });
  });

  it('does not restore an obsolete referential when a delayed capability response follows confirmation refresh', async () => {
    const id = 'workspace-referential-race';
    const before = { id, modo_operacao: 'pesquisa_precos', active_referential_revision: 'rev-1',
      descricao_necessidade: 'Objeto anterior', criterios_json: '{"objeto":"Objeto anterior"}' };
    const confirmed = { ...before, active_referential_revision: 'rev-2',
      descricao_necessidade: 'Objeto confirmado', criterios_json: '{"objeto":"Objeto confirmado"}' };
    useWorkspaceStore.setState({ currentWorkspace: before, activeThreadId: 'thread-1', browserQuery: 'água' });
    let finishCapability;
    const capabilityResponse = new Promise(resolve => { finishCapability = resolve; });
    vi.stubGlobal('fetch', vi.fn(async url => {
      if (url.endsWith('/capability')) return capabilityResponse;
      if (url.endsWith('/candidate-decisions')) return { ok: true, json: async () => [] };
      if (url.endsWith(id)) return { ok: true, json: async () => confirmed };
      throw new Error(`Unexpected request ${url}`);
    }));
    const switching = useWorkspaceStore.getState().switchWorkspaceCapability('benchmarking');
    expect(await useWorkspaceStore.getState().refreshReferentialWorkspace(id)).toBe(true);
    finishCapability({ ok: true, json: async () => ({ ...before, modo_operacao: 'benchmarking' }) });
    await switching;
    expect(useWorkspaceStore.getState()).toMatchObject({
      currentWorkspace: { ...confirmed, modo_operacao: 'benchmarking' },
      activeThreadId: 'thread-1', browserQuery: 'água', isSwitchingWorkspaceCapability: false,
    });
  });

  it('does not restore an obsolete referential when an earlier refresh follows the capability response', async () => {
    const id = 'workspace-refresh-race';
    const before = { id, modo_operacao: 'pesquisa_precos', active_referential_revision: 'rev-1',
      descricao_necessidade: 'Objeto anterior', criterios_json: '{"objeto":"Objeto anterior"}' };
    const confirmed = { ...before, modo_operacao: 'benchmarking', active_referential_revision: 'rev-2',
      descricao_necessidade: 'Objeto confirmado', criterios_json: '{"objeto":"Objeto confirmado"}' };
    useWorkspaceStore.setState({ currentWorkspace: before });
    let finishRefresh;
    const refreshResponse = new Promise(resolve => { finishRefresh = resolve; });
    vi.stubGlobal('fetch', vi.fn(async url => {
      if (url.endsWith('/capability')) return { ok: true, json: async () => confirmed };
      if (url.endsWith(id)) return refreshResponse;
      throw new Error(`Unexpected request ${url}`);
    }));
    const refreshing = useWorkspaceStore.getState().refreshReferentialWorkspace(id);
    await useWorkspaceStore.getState().switchWorkspaceCapability('benchmarking');
    finishRefresh({ ok: true, json: async () => before });
    expect(await refreshing).toBe(false);
    expect(useWorkspaceStore.getState().currentWorkspace).toEqual(confirmed);
  });

  it('keeps the current capability and browser state when the capability PATCH fails', async () => {
    useWorkspaceStore.setState({
      currentWorkspace: {
        id: 'workspace-172-error',
        modo_operacao: 'pesquisa_precos',
        descricao_necessidade: 'Notebooks',
      },
      candidates: [{ id: 11, title: 'Edital 11' }],
      browserView: 'atas',
      browserQuery: 'computador',
      browserOffset: 100,
      browserScrollPositions: { editais: 44, atas: 880 },
      selectedCandidateDetail: { candidate: { id: 11 } },
      isPreviewOpen: true,
      workspaceCapabilityError: null,
      isSwitchingWorkspaceCapability: false,
    });
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({
      ok: false,
      status: 409,
      json: async () => ({ detail: 'Capacidade indisponível para este Workspace.' }),
    }));

    const result = await useWorkspaceStore.getState().switchWorkspaceCapability('benchmarking');

    expect(result).toBeNull();
    expect(useWorkspaceStore.getState()).toMatchObject({
      currentWorkspace: expect.objectContaining({
        id: 'workspace-172-error',
        modo_operacao: 'pesquisa_precos',
      }),
      candidates: [{ id: 11, title: 'Edital 11' }],
      browserView: 'atas',
      browserQuery: 'computador',
      browserOffset: 100,
      browserScrollPositions: { editais: 44, atas: 880 },
      isPreviewOpen: true,
      isSwitchingWorkspaceCapability: false,
      workspaceCapabilityError: 'Capacidade indisponível para este Workspace.',
    });
  });
});

describe('consolidated Deep Analysis intent', () => {
  it('routes a candidate action into the normal Maestro composer contract without a legacy request', () => {
    const fetchSpy = vi.fn();
    vi.stubGlobal('fetch', fetchSpy);
    useWorkspaceStore.setState({
      currentWorkspace: { id: 'workspace-deep-151' },
      pendingMaestroIntent: null,
    });

    useWorkspaceStore.getState().startDeepAnalysis([37, 37], 'Qual candidato atende melhor?');

    const intent = useWorkspaceStore.getState().pendingMaestroIntent;
    expect(intent.question).toBe('Qual candidato atende melhor?');
    expect(intent.message).toContain('Qual candidato atende melhor?');
    expect(intent.message).toContain('@candidate-37');
    expect(intent.message.match(/@candidate-37/g)).toHaveLength(1);
    expect(fetchSpy).not.toHaveBeenCalled();
    expect(useWorkspaceStore.getState().consumeMaestroIntent()).toEqual(intent);
    expect(useWorkspaceStore.getState().consumeMaestroIntent()).toBeNull();
  });

  it('expresses wide analysis as batch-first Maestro work instead of a fixed child fan-out', () => {
    useWorkspaceStore.setState({
      currentWorkspace: { id: 'workspace-wide-151' },
      pendingMaestroIntent: null,
    });

    useWorkspaceStore.getState().startDeepAnalysis(null, 'Quais riscos existem no Workspace?');

    const intent = useWorkspaceStore.getState().pendingMaestroIntent;
    expect(intent.question).toBe('Quais riscos existem no Workspace?');
    expect(intent.message).toContain('cobertura em lote');
    expect(intent.message).toContain('fan-out seletivo');
    expect(intent.message).toContain('uma única síntese do Maestro');
  });

  it('does not create a Deep Analysis intent without a human question', () => {
    useWorkspaceStore.setState({
      currentWorkspace: { id: 'workspace-required-question' },
      pendingMaestroIntent: null,
    });

    expect(useWorkspaceStore.getState().startDeepAnalysis([37], '   ')).toBeNull();
    expect(useWorkspaceStore.getState().pendingMaestroIntent).toBeNull();
  });
});

describe('durable workspace conversation lifecycle', () => {
  afterEach(() => {
    window.localStorage.clear();
    useWorkspaceStore.setState({
      currentWorkspace: null,
      threads: [],
      activeThreadId: null,
      error: null,
    });
  });

  it('keeps only operational state when selecting a conversation', () => {
    useWorkspaceStore.setState({
      currentWorkspace: { id: 'workspace-1' },
      threads: [],
      activeThreadId: null,
    });

    useWorkspaceStore.getState().switchThread('conversation-2', {
      id: 'conversation-2',
      title: 'Catálogo remoto',
      created_at: '2026-11-26T12:00:00Z',
      updated_at: '2026-11-26T13:00:00Z',
    });

    expect(useWorkspaceStore.getState().activeThreadId).toBe('conversation-2');
    expect(useWorkspaceStore.getState().threads).toEqual([{
      id: 'conversation-2',
      activity: [],
      turns: [],
    }]);
    expect(window.localStorage.getItem('maestro_active_conversation:workspace-1')).toBe('conversation-2');
  });

  it('removes only the operational cache and clears persisted selection', () => {
    useWorkspaceStore.setState({
      currentWorkspace: { id: 'workspace-1' },
      threads: [{ id: 'conversation-1', activity: [], turns: [] }],
      activeThreadId: 'conversation-1',
    });
    window.localStorage.setItem('maestro_active_conversation:workspace-1', 'conversation-1');

    useWorkspaceStore.getState().removeConversationRuntime('conversation-1');

    expect(useWorkspaceStore.getState().threads).toEqual([]);
    expect(useWorkspaceStore.getState().activeThreadId).toBeNull();
    expect(window.localStorage.getItem('maestro_active_conversation:workspace-1')).toBeNull();
  });

  it('leaves catalog hydration to the remote adapter when creating a workspace', async () => {
    useWorkspaceStore.setState({
      currentWorkspace: null,
      candidates: [],
      candidatePageOffset: 200,
      threads: [],
      activeThreadId: null,
      conversationsLoadedForWorkspace: null,
    });
    vi.stubGlobal('fetch', vi.fn()
      .mockResolvedValueOnce({
        ok: true,
        json: async () => ({ id: 'workspace-1' }),
      })
      .mockResolvedValueOnce({
        ok: true,
        json: async () => ({
          view: 'editais',
          rows: [],
          total: 0,
          total_candidates: 0,
          total_atas: 0,
          offset: 0,
          limit: 50,
          next_offset: null,
          target: null,
        }),
      })
      .mockResolvedValueOnce({
        ok: true,
        json: async () => ([]),
      })
      .mockResolvedValueOnce({
        ok: true,
        json: async () => ([]),
      }));

    const workspace = await useWorkspaceStore.getState().createWorkspace(
      'Água mineral',
      { objeto: 'água mineral' },
      10,
      'editais',
    );

    expect(workspace.id).toBe('workspace-1');
    expect(useWorkspaceStore.getState().threads).toEqual([]);
    expect(useWorkspaceStore.getState().activeThreadId).toBeNull();
    expect(fetch.mock.calls.some(([url]) => String(url).endsWith('/workspace/workspace-1/conversations'))).toBe(false);
    expect(fetch.mock.calls[1][0]).toBe(
      '/api/workspace/workspace-1/browser?view=editais&limit=50&offset=0',
    );
    expect(useWorkspaceStore.getState().candidatePageOffset).toBe(0);
  });

  it('restores the saved conversation id without reading the remote catalog in the store', async () => {
    window.localStorage.setItem('maestro_active_conversation:workspace-1', 'conversation-2');
    useWorkspaceStore.setState({
      currentWorkspace: null,
      threads: [],
      activeThreadId: null,
      conversationsLoadedForWorkspace: null,
    });
    vi.stubGlobal('fetch', vi.fn(async (url) => {
      const value = String(url);
      if (value === '/api/workspace/workspace-1') {
        return { ok: true, json: async () => ({ id: 'workspace-1' }) };
      }
      if (value.includes('/browser?')) {
        return {
          ok: true,
          json: async () => ({
            view: 'editais', rows: [], total: 0, total_candidates: 0, total_atas: 0,
            offset: 0, limit: 50, next_offset: null, target: null,
          }),
        };
      }
      if (value.endsWith('/candidate-decisions')) {
        return { ok: true, json: async () => [] };
      }
      throw new Error(`Unexpected fetch: ${value}`);
    }));

    await useWorkspaceStore.getState().loadWorkspace('workspace-1');

    expect(useWorkspaceStore.getState().activeThreadId).toBe('conversation-2');
    expect(useWorkspaceStore.getState().threads).toEqual([]);
    expect(fetch.mock.calls.some(([url]) => String(url).endsWith('/conversations'))).toBe(false);
  });
});
