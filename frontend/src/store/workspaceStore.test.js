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
});
