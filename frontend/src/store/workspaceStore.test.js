// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from 'vitest';
import { useWorkspaceStore } from './workspaceStore';

afterEach(() => {
  useWorkspaceStore.getState().pncpQueueEngine.reset();
  vi.unstubAllGlobals();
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
        { id: 1, title: 'Mantido', triagem_resultado: 'MATCH' },
        { id: 2, title: 'Sem projeção', triagem_resultado: null },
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
});

describe('durable workspace conversation lifecycle', () => {
  afterEach(() => {
    useWorkspaceStore.setState({
      currentWorkspace: null,
      threads: [{ id: 'default', title: 'Conversa Principal', messages: [], thoughts: [], sdkConversationId: null }],
      activeThreadId: 'default',
      error: null,
    });
  });

  it('creates and renames a server conversation before selecting it', async () => {
    useWorkspaceStore.setState({
      currentWorkspace: { id: 'workspace-1' },
      threads: [{ id: 'default', title: 'Conversa Principal', messages: [], thoughts: [], sdkConversationId: null }],
      activeThreadId: 'default',
    });
    vi.stubGlobal('fetch', vi.fn()
      .mockResolvedValueOnce({
        ok: true,
        json: async () => ({ id: 'conversation-2', title: 'Nova', created_at: null, sdk_conversation_id: null }),
      })
      .mockResolvedValueOnce({
        ok: true,
        json: async () => ({ id: 'conversation-2', title: 'Renomeada', updated_at: null }),
      }));

    const created = await useWorkspaceStore.getState().createThread('Nova');
    expect(created.id).toBe('conversation-2');
    expect(useWorkspaceStore.getState().activeThreadId).toBe('conversation-2');
    await useWorkspaceStore.getState().renameThread('conversation-2', 'Renomeada');
    expect(useWorkspaceStore.getState().threads[1].title).toBe('Renomeada');
    expect(fetch).toHaveBeenNthCalledWith(1, '/api/workspace/workspace-1/conversations', expect.objectContaining({ method: 'POST' }));
    expect(fetch).toHaveBeenNthCalledWith(2, '/api/workspace/workspace-1/conversations/conversation-2', expect.objectContaining({ method: 'PATCH' }));
  });

  it('uses the server replacement when deleting the final conversation', async () => {
    useWorkspaceStore.setState({
      currentWorkspace: { id: 'workspace-1' },
      threads: [{ id: 'conversation-1', title: 'Última', messages: [], thoughts: [], sdkConversationId: null }],
      activeThreadId: 'conversation-1',
    });
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({
        deleted_conversation_id: 'conversation-1',
        replacement_conversation: {
          id: 'conversation-2', title: 'Conversa Principal', created_at: null, sdk_conversation_id: null,
        },
      }),
    }));

    await useWorkspaceStore.getState().deleteThread('conversation-1');
    expect(useWorkspaceStore.getState().threads).toHaveLength(1);
    expect(useWorkspaceStore.getState().threads[0].id).toBe('conversation-2');
    expect(useWorkspaceStore.getState().activeThreadId).toBe('conversation-2');
  });

  it('hydrates the durable default conversation when creating a workspace', async () => {
    useWorkspaceStore.setState({
      currentWorkspace: null,
      candidates: [],
      threads: [{ id: 'default', title: 'Conversa Principal', messages: [], thoughts: [], sdkConversationId: null }],
      activeThreadId: 'default',
      conversationsLoadedForWorkspace: null,
    });
    vi.stubGlobal('fetch', vi.fn()
      .mockResolvedValueOnce({
        ok: true,
        json: async () => ({ id: 'workspace-1' }),
      })
      .mockResolvedValueOnce({
        ok: true,
        json: async () => ([
          {
            id: 'conversation-1',
            title: 'Conversa Principal',
            created_at: null,
            updated_at: null,
            sdk_conversation_id: null,
          },
        ]),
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
    expect(useWorkspaceStore.getState().threads).toEqual([
      expect.objectContaining({ id: 'conversation-1', title: 'Conversa Principal' }),
    ]);
    expect(useWorkspaceStore.getState().activeThreadId).toBe('conversation-1');
    expect(fetch).toHaveBeenNthCalledWith(2, '/api/workspace/workspace-1/conversations');
  });
});
