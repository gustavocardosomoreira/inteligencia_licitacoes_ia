// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { useWorkspaceStore } from './workspaceStore';

const initialState = useWorkspaceStore.getState();

const jsonResponse = (data, ok = true, status = 200) => ({
  ok,
  status,
  json: async () => data,
});

const deferred = () => {
  let resolve;
  const promise = new Promise(done => { resolve = done; });
  return { promise, resolve };
};

describe('collective Workspace document exports', () => {
  beforeEach(() => {
    localStorage.clear();
    useWorkspaceStore.setState({
      ...initialState,
      currentWorkspace: { id: 'workspace-12345678' },
      isDownloadingAnalyzedZip: false,
      isDownloadingSelectedZip: false,
      analyzedZipDownloadError: null,
      selectedZipDownloadError: null,
      documentExportProgress: { analyzed: null, selected: null },
    });
    vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {});
  });

  afterEach(() => {
    localStorage.clear();
    useWorkspaceStore.setState(initialState, true);
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it('exports selected candidates through a durable job and native browser download', async () => {
    const fetch = vi.fn()
      .mockResolvedValueOnce(jsonResponse({
        id: 'job-selected', scope: 'selected', status: 'queued', filename: null,
      }, true, 202))
      .mockResolvedValueOnce(jsonResponse({
        id: 'job-selected', scope: 'selected', status: 'completed',
        filename: 'selecionadas.zip', omitted_count: 0,
      }));
    vi.stubGlobal('fetch', fetch);
    window.URL.createObjectURL = vi.fn();

    const result = await useWorkspaceStore.getState().downloadSelectedFilesZip(['11', 22, 11]);

    expect(result).toBe(true);
    expect(fetch).toHaveBeenCalledTimes(2);
    expect(fetch.mock.calls[0][0]).toContain('/document-exports');
    expect(JSON.parse(fetch.mock.calls[0][1].body)).toEqual({
      scope: 'selected', candidate_ids: [11, 22],
    });
    expect(fetch.mock.calls[1][0]).toContain('/document-exports/job-selected');
    expect(window.URL.createObjectURL).not.toHaveBeenCalled();
    const anchor = HTMLAnchorElement.prototype.click.mock.instances[0];
    expect(anchor.href).toContain('/document-exports/job-selected/download');
    expect(anchor.download).toBe('selecionadas.zip');
    expect(useWorkspaceStore.getState().isDownloadingSelectedZip).toBe(false);
  });

  it('does not apply a poll response or auto-download after switching Workspaces', async () => {
    const pending = deferred();
    vi.stubGlobal('fetch', vi.fn().mockReturnValue(pending.promise));
    const monitor = useWorkspaceStore.getState().monitorDocumentExport(
      'workspace-12345678', { id: 'job-old', scope: 'selected' }, 'selected', { autoDownload: true },
    );
    useWorkspaceStore.setState({
      currentWorkspace: { id: 'workspace-new' },
      documentExportProgress: { analyzed: null, selected: null },
      isDownloadingSelectedZip: false,
    });
    pending.resolve(jsonResponse({ id: 'job-old', status: 'completed', filename: 'old.zip' }));
    expect(await monitor).toBe(false);
    expect(useWorkspaceStore.getState().documentExportProgress.selected).toBeNull();
    expect(HTMLAnchorElement.prototype.click).not.toHaveBeenCalled();
  });

  it('can resume a job created after leaving its Workspace', async () => {
    const pending = deferred();
    const fetch = vi.fn().mockReturnValueOnce(pending.promise)
      .mockResolvedValueOnce(jsonResponse({ id: 'job-late', status: 'completed', filename: 'late.zip' }));
    vi.stubGlobal('fetch', fetch);
    const request = useWorkspaceStore.getState().downloadSelectedFilesZip([11]);
    useWorkspaceStore.setState({ currentWorkspace: { id: 'workspace-new' }, isDownloadingSelectedZip: false });
    pending.resolve(jsonResponse({ id: 'job-late', status: 'queued', scope: 'selected' }, true, 202));
    expect(await request).toBe(false);
    expect(fetch).toHaveBeenCalledTimes(1);
    useWorkspaceStore.setState({ currentWorkspace: { id: 'workspace-12345678' } });
    useWorkspaceStore.getState().resumeDocumentExports('workspace-12345678');
    await vi.waitFor(() => {
      expect(useWorkspaceStore.getState().documentExportProgress.selected?.status).toBe('completed');
    });
    expect(fetch).toHaveBeenCalledTimes(2);
    expect(HTMLAnchorElement.prototype.click).not.toHaveBeenCalled();
  });

  it('uses the analyzed scope for the Workspace action', async () => {
    const fetch = vi.fn()
      .mockResolvedValueOnce(jsonResponse({
        id: 'job-analyzed', scope: 'analyzed', status: 'queued',
      }, true, 202))
      .mockResolvedValueOnce(jsonResponse({
        id: 'job-analyzed', scope: 'analyzed', status: 'completed',
        filename: 'analisados.zip', omitted_count: 0,
      }));
    vi.stubGlobal('fetch', fetch);

    expect(await useWorkspaceStore.getState().downloadAnalyzedFilesZip()).toBe(true);
    expect(JSON.parse(fetch.mock.calls[0][1].body)).toEqual({
      scope: 'analyzed', candidate_ids: [],
    });
    expect(HTMLAnchorElement.prototype.click.mock.instances[0].download).toBe('analisados.zip');
    expect(useWorkspaceStore.getState().isDownloadingAnalyzedZip).toBe(false);
  });

  it('blocks a repeated click while the job is being created', async () => {
    const pending = deferred();
    const fetch = vi.fn()
      .mockReturnValueOnce(pending.promise)
      .mockResolvedValueOnce(jsonResponse({
        id: 'job-selected', scope: 'selected', status: 'completed', filename: 'selecionadas.zip',
      }));
    vi.stubGlobal('fetch', fetch);

    const first = useWorkspaceStore.getState().downloadSelectedFilesZip([11, 22]);
    const second = await useWorkspaceStore.getState().downloadSelectedFilesZip([11, 22]);

    expect(second).toBe(false);
    expect(fetch).toHaveBeenCalledTimes(1);
    pending.resolve(jsonResponse({ id: 'job-selected', scope: 'selected', status: 'queued' }, true, 202));
    expect(await first).toBe(true);
    expect(fetch).toHaveBeenCalledTimes(2);
  });

  it('surfaces job-creation failures without starting a browser download', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(jsonResponse(
      { detail: 'O pacote excede o limite permitido.' }, false, 413,
    )));

    expect(await useWorkspaceStore.getState().downloadSelectedFilesZip([11, 22])).toBe(false);
    expect(useWorkspaceStore.getState().selectedZipDownloadError).toBe('O pacote excede o limite permitido.');
    expect(HTMLAnchorElement.prototype.click).not.toHaveBeenCalled();
    expect(useWorkspaceStore.getState().isDownloadingSelectedZip).toBe(false);
  });

  it('resumes a queued export persisted before a page reload', async () => {
    localStorage.setItem(
      'workspace_document_export:workspace-12345678:selected',
      JSON.stringify({ id: 'job-restored', scope: 'selected' }),
    );
    const fetch = vi.fn().mockResolvedValue(jsonResponse({
      id: 'job-restored', scope: 'selected', status: 'completed', filename: 'restaurado.zip',
    }));
    vi.stubGlobal('fetch', fetch);

    useWorkspaceStore.getState().resumeDocumentExports('workspace-12345678');
    await vi.waitFor(() => {
      expect(useWorkspaceStore.getState().documentExportProgress.selected?.status).toBe('completed');
    });

    expect(fetch.mock.calls[0][0]).toContain('/document-exports/job-restored');
    expect(HTMLAnchorElement.prototype.click).not.toHaveBeenCalled();
    expect(localStorage.getItem('workspace_document_export:workspace-12345678:selected')).toContain('job-restored');
    expect(useWorkspaceStore.getState().documentExportProgress.selected.status).toBe('completed');
  });

  it('keeps a ready job recoverable after the automatic native download', async () => {
    const fetch = vi.fn()
      .mockResolvedValueOnce(jsonResponse({ id: 'job-ready', scope: 'selected', status: 'queued' }, true, 202))
      .mockResolvedValueOnce(jsonResponse({
        id: 'job-ready', scope: 'selected', status: 'completed', filename: 'ready.zip',
      }));
    vi.stubGlobal('fetch', fetch);

    expect(await useWorkspaceStore.getState().downloadSelectedFilesZip([11])).toBe(true);
    expect(HTMLAnchorElement.prototype.click).toHaveBeenCalledTimes(1);
    expect(localStorage.getItem('workspace_document_export:workspace-12345678:selected')).toContain('job-ready');
    expect(useWorkspaceStore.getState().documentExportProgress.selected.status).toBe('completed');
  });

  it('projects one reused server job into both requested scopes without duplicate auto-download', async () => {
    const fetch = vi.fn()
      .mockResolvedValueOnce(jsonResponse({ id: 'job-shared', scope: 'selected', status: 'queued' }, true, 202))
      .mockResolvedValueOnce(jsonResponse({ id: 'job-shared', scope: 'selected', status: 'completed', filename: 'shared.zip' }))
      .mockResolvedValueOnce(jsonResponse({ id: 'job-shared', scope: 'selected', status: 'queued' }, true, 202))
      .mockResolvedValueOnce(jsonResponse({ id: 'job-shared', scope: 'selected', status: 'completed', filename: 'shared.zip' }));
    vi.stubGlobal('fetch', fetch);

    await useWorkspaceStore.getState().downloadSelectedFilesZip([11]);
    await useWorkspaceStore.getState().downloadAnalyzedFilesZip();

    expect(HTMLAnchorElement.prototype.click).toHaveBeenCalledTimes(1);
    expect(useWorkspaceStore.getState().documentExportProgress.selected.requestedScope).toBe('selected');
    expect(useWorkspaceStore.getState().documentExportProgress.analyzed.requestedScope).toBe('analyzed');
  });

  it('preserves a ready job when manual revalidation fails so it can be retried', async () => {
    const ready = {
      id: 'job-retry', scope: 'selected', requestedScope: 'selected',
      status: 'completed', filename: 'retry.zip',
    };
    localStorage.setItem(
      'workspace_document_export:workspace-12345678:selected',
      JSON.stringify(ready),
    );
    useWorkspaceStore.setState({
      documentExportProgress: { analyzed: null, selected: ready },
    });
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(jsonResponse(
      { detail: 'Worker temporariamente indisponível.' }, false, 503,
    )));

    expect(await useWorkspaceStore.getState().downloadReadyDocumentExport('selected')).toBe(false);
    expect(localStorage.getItem('workspace_document_export:workspace-12345678:selected')).toContain('job-retry');
    expect(useWorkspaceStore.getState().documentExportProgress.selected.id).toBe('job-retry');
    expect(HTMLAnchorElement.prototype.click).not.toHaveBeenCalled();
  });

  it('does nothing when there is no valid selection', async () => {
    const fetch = vi.fn();
    vi.stubGlobal('fetch', fetch);

    expect(await useWorkspaceStore.getState().downloadSelectedFilesZip([])).toBe(false);
    expect(await useWorkspaceStore.getState().downloadSelectedFilesZip(['invalid'])).toBe(false);
    expect(fetch).not.toHaveBeenCalled();
  });
});
