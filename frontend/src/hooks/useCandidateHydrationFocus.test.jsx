// @vitest-environment jsdom
import React from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, cleanup, render } from '@testing-library/react';
import { useWorkspaceStore } from '../store/workspaceStore';
import { useCandidateHydrationFocus } from './useCandidateHydrationFocus';

const initialState = useWorkspaceStore.getState();
const detail = (id, state = 'failed') => ({
  candidate: { id }, items: state === 'fresh' ? [{ numeroItem: 1 }] : [],
  sections: { items: { state, errors: state === 'failed' ? ['HTTP 503'] : [] } },
});

function Host() {
  useCandidateHydrationFocus();
  return null;
}

describe('open candidate hydration on return to the window', () => {
  let fetchMock;
  beforeEach(() => {
    vi.useFakeTimers();
    vi.spyOn(document, 'hidden', 'get').mockReturnValue(false);
    useWorkspaceStore.setState({ ...initialState,
      currentWorkspace: { id: 'focus' }, candidates: [{ id: 7 }, { id: 8 }],
      isPreviewOpen: true, isFetchingDetail: false, isFetchingFiles: false,
      selectedCandidateDetail: detail(7),
    });
    fetchMock = vi.fn(async (url) => ({ ok: true,
      json: async () => String(url).includes('/candidate/8') ? detail(8, 'fresh') : detail(7, 'fresh'),
    }));
    vi.stubGlobal('fetch', fetchMock);
  });
  afterEach(async () => {
    cleanup();
    await act(async () => { await Promise.resolve(); });
    useWorkspaceStore.setState(initialState);
    vi.useRealTimers();
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it('coalesces focus and visibility into one recovery of the open candidate without a global wake', async () => {
    render(<Host />);
    await act(async () => {
      window.dispatchEvent(new Event('focus'));
      document.dispatchEvent(new Event('visibilitychange'));
      await vi.advanceTimersByTimeAsync(200);
    });
    expect(fetchMock.mock.calls.filter(([url]) => !String(url).endsWith('/hydration-focus'))
      .map(([url]) => url)).toEqual([
      '/api/workspace/focus/candidate/7',
      '/api/workspace/focus/candidate/7?fetch_files=true',
    ]);
    expect(useWorkspaceStore.getState().selectedCandidateDetail.items).toEqual([{ numeroItem: 1 }]);
    await act(async () => {
      window.dispatchEvent(new Event('focus'));
      await vi.advanceTimersByTimeAsync(200);
    });
    expect(fetchMock.mock.calls.filter(([url]) => !String(url).endsWith('/hydration-focus'))).toHaveLength(2);
  });

  it('does not retry on hidden events or while a foreground read is running', async () => {
    render(<Host />);
    vi.spyOn(document, 'hidden', 'get').mockReturnValue(true);
    await act(async () => {
      document.dispatchEvent(new Event('visibilitychange'));
      await vi.advanceTimersByTimeAsync(200);
    });
    vi.spyOn(document, 'hidden', 'get').mockReturnValue(false);
    act(() => useWorkspaceStore.setState({ isFetchingDetail: true }));
    await act(async () => {
      window.dispatchEvent(new Event('focus'));
      await vi.advanceTimersByTimeAsync(200);
    });
    expect(fetchMock.mock.calls.every(([url]) => String(url).endsWith('/hydration-focus'))).toBe(true);
  });

  it('cancels a pending return when the card closes and clears its preference', async () => {
    render(<Host />);
    await act(async () => { await Promise.resolve(); });
    await act(async () => {
      window.dispatchEvent(new Event('focus'));
      useWorkspaceStore.getState().closeCandidateDetail();
      await vi.advanceTimersByTimeAsync(200);
    });
    expect(fetchMock.mock.calls.every(([url]) => String(url).endsWith('/hydration-focus'))).toBe(true);
    expect(JSON.parse(fetchMock.mock.calls.at(-1)[1].body)).toEqual({ active: false });
  });

  it('switches to the latest card even when the old focus write is delayed', async () => {
    let releaseFirst;
    fetchMock.mockImplementationOnce(() => new Promise(resolve => { releaseFirst = resolve; }));
    render(<Host />);
    await act(async () => { await Promise.resolve(); });
    act(() => {
      window.dispatchEvent(new Event('focus'));
      useWorkspaceStore.setState({ selectedCandidateDetail: detail(8) });
    });
    await act(async () => {
      releaseFirst({ ok: true });
      await Promise.resolve();
      await vi.advanceTimersByTimeAsync(200);
    });
    const focusWrites = fetchMock.mock.calls.filter(([url]) => String(url).endsWith('/hydration-focus'));
    expect(focusWrites.map(([url]) => url)).toEqual([
      '/api/workspace/focus/candidate/7/hydration-focus',
      '/api/workspace/focus/candidate/8/hydration-focus',
    ]);
    expect(focusWrites.every(([, options]) => JSON.parse(options.body).active)).toBe(true);
    expect(fetchMock.mock.calls.every(([url]) => String(url).endsWith('/hydration-focus'))).toBe(true);
  });
});
