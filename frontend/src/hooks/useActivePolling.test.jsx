// @vitest-environment jsdom
import React from 'react';
import { act, cleanup, render } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { useActivePolling, useTabActivity } from './useActivePolling';
import { resetCrossTabPollingForTests } from '../services/crossTabPolling';


function PollHarness({ poll }) {
  const active = useTabActivity(120000);
  useActivePolling({
    resourceKey: 'hydration:test',
    enabled: true,
    intervalMs: 10000,
    active,
    poll,
  });
  return <div data-active={String(active)} />;
}


describe('active polling', () => {
  beforeEach(() => {
    vi.useFakeTimers();
    vi.stubGlobal('BroadcastChannel', undefined);
    Object.defineProperty(navigator, 'locks', { configurable: true, value: undefined });
    Object.defineProperty(document, 'hidden', { configurable: true, value: false });
    window.localStorage.clear();
    resetCrossTabPollingForTests();
  });

  afterEach(() => {
    cleanup();
    resetCrossTabPollingForTests();
    window.localStorage.clear();
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  it('polls while active, stops after 120s idle, and resumes on interaction', async () => {
    const poll = vi.fn(async () => {});
    render(<PollHarness poll={poll} />);
    await act(async () => vi.advanceTimersByTimeAsync(1));
    expect(poll).toHaveBeenCalledTimes(1);

    await act(async () => vi.advanceTimersByTimeAsync(10000));
    expect(poll).toHaveBeenCalledTimes(2);

    await act(async () => vi.advanceTimersByTimeAsync(120000));
    const countAtIdle = poll.mock.calls.length;
    await act(async () => vi.advanceTimersByTimeAsync(30000));
    expect(poll).toHaveBeenCalledTimes(countAtIdle);

    act(() => window.dispatchEvent(new KeyboardEvent('keydown', { key: 'a' })));
    await act(async () => vi.advanceTimersByTimeAsync(1));
    expect(poll.mock.calls.length).toBeGreaterThan(countAtIdle);
  });

  it('suspends immediately while the document is hidden', async () => {
    const poll = vi.fn(async () => {});
    render(<PollHarness poll={poll} />);
    await act(async () => vi.advanceTimersByTimeAsync(1));
    const initial = poll.mock.calls.length;

    Object.defineProperty(document, 'hidden', { configurable: true, value: true });
    act(() => document.dispatchEvent(new Event('visibilitychange')));
    await act(async () => vi.advanceTimersByTimeAsync(30000));

    expect(poll).toHaveBeenCalledTimes(initial);
  });
});
