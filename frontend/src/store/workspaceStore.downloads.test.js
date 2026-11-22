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

describe('selected candidate ZIP download', () => {
  beforeEach(() => {
    useWorkspaceStore.setState({
      ...initialState,
      currentWorkspace: { id: 'workspace-12345678' },
      isDownloadingSelectedZip: false,
      selectedZipDownloadError: null,
    });
    vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {});
  });

  afterEach(() => {
    useWorkspaceStore.setState(initialState, true);
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it('prepares the package, then hands the bounded result to the native browser download', async () => {
    const fetch = vi.fn().mockResolvedValue(jsonResponse({
      token: '0123456789abcdef0123456789abcdef',
      filename: 'selecionadas.zip',
    }));
    vi.stubGlobal('fetch', fetch);
    window.URL.createObjectURL = vi.fn();

    const result = await useWorkspaceStore.getState().downloadSelectedFilesZip(['11', 22, 11]);

    expect(result).toBe(true);
    expect(fetch).toHaveBeenCalledTimes(1);
    expect(fetch.mock.calls[0][0]).toContain('/download-selected-files/prepare');
    expect(JSON.parse(fetch.mock.calls[0][1].body)).toEqual({ candidate_ids: [11, 22] });
    expect(window.URL.createObjectURL).not.toHaveBeenCalled();
    const anchor = HTMLAnchorElement.prototype.click.mock.instances[0];
    expect(anchor.href).toContain('/download-selected-files/0123456789abcdef0123456789abcdef');
    expect(anchor.download).toBe('selecionadas.zip');
    expect(useWorkspaceStore.getState().isDownloadingSelectedZip).toBe(false);
  });

  it('blocks a repeated click while preparation is still running', async () => {
    const pending = deferred();
    const fetch = vi.fn().mockReturnValue(pending.promise);
    vi.stubGlobal('fetch', fetch);

    const first = useWorkspaceStore.getState().downloadSelectedFilesZip([11, 22]);
    const second = await useWorkspaceStore.getState().downloadSelectedFilesZip([11, 22]);

    expect(second).toBe(false);
    expect(fetch).toHaveBeenCalledTimes(1);
    pending.resolve(jsonResponse({
      token: '0123456789abcdef0123456789abcdef',
      filename: 'selecionadas.zip',
    }));
    expect(await first).toBe(true);
  });

  it('surfaces preparation failures without starting a browser download', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(jsonResponse(
      { detail: 'O pacote excede o limite permitido.' }, false, 413,
    )));

    expect(await useWorkspaceStore.getState().downloadSelectedFilesZip([11, 22])).toBe(false);
    expect(useWorkspaceStore.getState().selectedZipDownloadError).toBe('O pacote excede o limite permitido.');
    expect(HTMLAnchorElement.prototype.click).not.toHaveBeenCalled();
    expect(useWorkspaceStore.getState().isDownloadingSelectedZip).toBe(false);
  });

  it('does nothing when there is no valid selection', async () => {
    const fetch = vi.fn();
    vi.stubGlobal('fetch', fetch);

    expect(await useWorkspaceStore.getState().downloadSelectedFilesZip([])).toBe(false);
    expect(await useWorkspaceStore.getState().downloadSelectedFilesZip(['invalid'])).toBe(false);
    expect(fetch).not.toHaveBeenCalled();
  });
});
