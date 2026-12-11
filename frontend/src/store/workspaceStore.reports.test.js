// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { useWorkspaceStore } from './workspaceStore';

const initialState = useWorkspaceStore.getState();
const response = data => ({ ok: true, json: async () => data });
const deferred = () => {
  let resolve;
  const promise = new Promise(done => { resolve = done; });
  return { promise, resolve };
};

describe('report HTTP actions', () => {
  beforeEach(() => {
    useWorkspaceStore.setState({ ...initialState, currentWorkspace: { id: 'workspace-1' }, isReportModalOpen: true });
    window.URL.createObjectURL = vi.fn(() => 'blob:report');
    window.URL.revokeObjectURL = vi.fn();
    vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {});
  });
  afterEach(() => {
    useWorkspaceStore.getState().clearReportState();
    useWorkspaceStore.setState(initialState);
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it('cancels an export download if a new report selection supersedes its preview', async () => {
    const pendingExport = deferred();
    vi.stubGlobal('fetch', vi.fn(async (url, options) => {
      if (url.endsWith('/export')) return pendingExport.promise;
      const body = JSON.parse(options.body);
      return response({ reference_target_key: body.reference_target_key });
    }));
    await useWorkspaceStore.getState().fetchReportPreview('mediana', '', 'rev:item:1');
    const exporting = useWorkspaceStore.getState().exportReport('mediana', '', 'json', 'rev:item:1');
    await useWorkspaceStore.getState().fetchReportPreview('mediana', '', 'rev:item:2');
    pendingExport.resolve({ ok: true, blob: async () => new Blob(['old sample']) });
    expect(await exporting).toBe(false);
    expect(window.URL.createObjectURL).not.toHaveBeenCalled();
  });

  it('sends the same confirmed target in preview and export without caller-supplied quantity', async () => {
    const fetch = vi.fn(async (url, options) => url.endsWith('/export')
      ? { ok: true, blob: async () => new Blob(['report']) }
      : response({ reference_target_key: JSON.parse(options.body).reference_target_key }));
    vi.stubGlobal('fetch', fetch);
    await useWorkspaceStore.getState().fetchReportPreview('media', 'notas', 'rev:item:1');
    expect(JSON.parse(fetch.mock.calls[0][1].body)).toEqual({
      metrica_referencia: 'media', observacoes_usuario: 'notas',
      reference_target_key: 'rev:item:1',
    });
    await useWorkspaceStore.getState().fetchReportPreview('mediana', '', 'rev:item:1');
    expect(await useWorkspaceStore.getState().exportReport('mediana', '', 'pdf', 'rev:item:1')).toBe(true);
    expect(JSON.parse(fetch.mock.calls[1][1].body)).toMatchObject({ reference_target_key: 'rev:item:1' });
    expect(JSON.parse(fetch.mock.calls[1][1].body)).not.toHaveProperty('research_quantity');
    expect(JSON.parse(fetch.mock.calls[2][1].body)).toMatchObject({ reference_target_key: 'rev:item:1', format: 'pdf' });
    expect(JSON.parse(fetch.mock.calls[2][1].body)).not.toHaveProperty('research_quantity');
  });

  it.each([false, true])('ignores an older response or failure after a target change (failure=%s)', async fail => {
    const old = deferred();
    vi.stubGlobal('fetch', vi.fn().mockReturnValueOnce(old.promise)
      .mockResolvedValueOnce(response({ reference_target_key: 'rev:item:2', estatisticas: { mediana: 12 } })));
    const previous = useWorkspaceStore.getState().fetchReportPreview('mediana', '', 'rev:item:1');
    await useWorkspaceStore.getState().fetchReportPreview('mediana', '', 'rev:item:2');
    old.resolve(fail ? { ok: false, json: async () => ({ detail: 'erro antigo' }) }
      : response({ reference_target_key: 'rev:item:1', estatisticas: { mediana: 3200 } }));
    expect(await previous).toBeNull();
    expect(useWorkspaceStore.getState()).toMatchObject({
      reportPreviewData: { reference_target_key: 'rev:item:2', estatisticas: { mediana: 12 } },
      reportPreviewError: null, isFetchingReportPreview: false,
    });
  });

  it('invalidates a closed session even when reopened in the same workspace and target', async () => {
    const old = deferred();
    vi.stubGlobal('fetch', vi.fn().mockReturnValueOnce(old.promise)
      .mockResolvedValueOnce(response({ reference_target_key: 'rev:item:1', estatisticas: { mediana: 6400 } })));
    const previous = useWorkspaceStore.getState().fetchReportPreview('mediana', '', 'rev:item:1');
    useWorkspaceStore.getState().setReportModalOpen(false);
    useWorkspaceStore.getState().setReportModalOpen(true);
    await useWorkspaceStore.getState().fetchReportPreview('mediana', '', 'rev:item:1');
    old.resolve(response({ reference_target_key: 'rev:item:1', estatisticas: { mediana: 3200 } }));
    await previous;
    expect(useWorkspaceStore.getState().reportPreviewData.estatisticas.mediana).toBe(6400);
  });

  it('clears a successful preview and exposes server errors when the next request fails', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValueOnce(response({ reference_target_key: 'rev:item:1' }))
      .mockResolvedValueOnce({ ok: false, json: async () => ({ detail: 'Referencial alterado' }) }));
    await useWorkspaceStore.getState().fetchReportPreview('mediana', '', 'rev:item:1');
    await useWorkspaceStore.getState().fetchReportPreview('mediana', '', 'rev:item:2');
    expect(useWorkspaceStore.getState()).toMatchObject({
      reportPreviewData: null, reportPreviewError: 'Referencial alterado', isFetchingReportPreview: false,
    });
  });

  it('ignores a target list from a previous workspace after a newer one loads', async () => {
    const old = deferred();
    vi.stubGlobal('fetch', vi.fn().mockReturnValueOnce(old.promise)
      .mockResolvedValueOnce(response({ status: 'sucesso', targets: [{ key: 'rev2:item:1' }] })));
    const previous = useWorkspaceStore.getState().fetchReportTargets();
    useWorkspaceStore.setState({ currentWorkspace: { id: 'workspace-2' } });
    await useWorkspaceStore.getState().fetchReportTargets();
    old.resolve(response({ status: 'sucesso', targets: [{ key: 'rev1:item:1' }] }));
    await previous;
    expect(useWorkspaceStore.getState()).toMatchObject({
      reportTargetsWorkspaceId: 'workspace-2', reportTargets: [{ key: 'rev2:item:1' }], isFetchingReportTargets: false,
    });
  });

  it('rejects a preview for a different target and exposes export failures', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValueOnce(response({ reference_target_key: 'rev:item:1' }))
      .mockResolvedValueOnce({ ok: false, json: async () => ({ detail: 'Exportação indisponível' }) }));
    expect(await useWorkspaceStore.getState().fetchReportPreview('mediana', '', 'rev:item:2')).toBeNull();
    expect(useWorkspaceStore.getState().reportPreviewData).toBeNull();
    expect(useWorkspaceStore.getState().reportPreviewError).toMatch(/não corresponde ao alvo/);
    expect(await useWorkspaceStore.getState().exportReport('mediana', '', 'json', 'rev:item:2')).toBe(false);
    expect(useWorkspaceStore.getState().reportExportError).toMatch(/Exportação indisponível/);
  });

  it('keeps download errors separate from history loading errors and successful downloads', async () => {
    const notice = vi.fn();
    window.addEventListener('app:status-notice', notice);
    try {
      useWorkspaceStore.setState({ currentWorkspace: { id: 'workspace-1', nome: 'Pesquisa A' } });
      vi.stubGlobal('fetch', vi.fn()
        .mockResolvedValueOnce({ ok: false, json: async () => ({ detail: 'Lista indisponível' }) })
        .mockResolvedValueOnce({ ok: false, json: async () => ({ detail: 'PDF indisponível' }) })
        .mockResolvedValueOnce({ ok: true, blob: async () => new Blob(['PDF original']) }));
      expect(await useWorkspaceStore.getState().fetchIssuedReportHistory()).toBeNull();
      expect(notice).not.toHaveBeenCalled();
      expect(await useWorkspaceStore.getState().downloadIssuedReport('r1', 'Pesquisa.pdf')).toBe(false);
      expect(notice).toHaveBeenCalledTimes(1);
      expect(notice.mock.calls[0][0].detail).toMatchObject({
        tone: 'error', message: 'Falha ao baixar “Pesquisa.pdf”: PDF indisponível',
      });
      expect(useWorkspaceStore.getState().issuedReportHistoryError).toBe('Lista indisponível');
      expect(await useWorkspaceStore.getState().downloadIssuedReport('r1', 'Pesquisa.pdf')).toBe(true);
      expect(window.URL.createObjectURL).toHaveBeenCalledTimes(1);
      expect(notice).toHaveBeenCalledTimes(1);
    } finally {
      window.removeEventListener('app:status-notice', notice);
    }
  });
});
