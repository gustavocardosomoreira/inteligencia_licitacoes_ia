// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { useWorkspaceStore } from './workspaceStore';


describe('selected candidate ZIP download', () => {
  beforeEach(() => {
    useWorkspaceStore.setState({
      currentWorkspace: { id: 'workspace-12345678' },
      isDownloadingZip: false,
    });
    vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {});
  });

  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it('uses a native browser download URL without buffering a Blob', () => {
    const fetch = vi.fn();
    vi.stubGlobal('fetch', fetch);

    const result = useWorkspaceStore.getState().downloadSelectedFilesZip([11, 22, 11]);

    expect(result).toBe(true);
    expect(fetch).not.toHaveBeenCalled();
    const anchor = HTMLAnchorElement.prototype.click.mock.instances[0];
    expect(anchor.href).toContain('/api/workspace/workspace-12345678/download-selected-files?');
    expect(anchor.href).toContain('candidate_ids=11');
    expect(anchor.href).toContain('candidate_ids=22');
    expect(anchor.href.match(/candidate_ids=11/g)).toHaveLength(1);
    expect(HTMLAnchorElement.prototype.click).toHaveBeenCalledTimes(1);
  });

  it('does nothing when there is no selection', () => {
    const fetch = vi.fn();
    vi.stubGlobal('fetch', fetch);

    expect(useWorkspaceStore.getState().downloadSelectedFilesZip([])).toBe(false);
    expect(fetch).not.toHaveBeenCalled();
  });
});
