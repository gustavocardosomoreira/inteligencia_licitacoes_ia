// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import {
  resetCrossTabPollingForTests,
  runAsResourcePollingLeader,
} from './crossTabPolling';


describe('cross-tab polling coordination', () => {
  beforeEach(() => {
    window.localStorage.clear();
    resetCrossTabPollingForTests();
    vi.stubGlobal('BroadcastChannel', undefined);
  });

  afterEach(() => {
    window.localStorage.clear();
    resetCrossTabPollingForTests();
    vi.unstubAllGlobals();
  });

  it('falls back to a local lease when Web Locks are unavailable', async () => {
    Object.defineProperty(navigator, 'locks', { configurable: true, value: undefined });
    window.localStorage.setItem('licinexus:poll-lease:hydration', JSON.stringify({
      owner: 'other-tab',
      expiresAt: Date.now() + 10000,
    }));
    const task = vi.fn();

    expect(await runAsResourcePollingLeader('hydration', task)).toBe(false);
    expect(task).not.toHaveBeenCalled();

    window.localStorage.setItem('licinexus:poll-lease:hydration', JSON.stringify({
      owner: 'other-tab',
      expiresAt: Date.now() - 1,
    }));
    expect(await runAsResourcePollingLeader('hydration', task)).toBe(true);
    expect(task).toHaveBeenCalledTimes(1);
  });

  it('uses an available Web Lock as the single execution owner', async () => {
    const request = vi.fn(async (_name, _options, callback) => callback({ name: 'lock' }));
    Object.defineProperty(navigator, 'locks', {
      configurable: true,
      value: { request },
    });
    const task = vi.fn();

    expect(await runAsResourcePollingLeader('router-status', task)).toBe(true);

    expect(request).toHaveBeenCalledTimes(1);
    expect(request.mock.calls[0][1]).toMatchObject({ mode: 'exclusive', ifAvailable: true });
    expect(task).toHaveBeenCalledTimes(1);
  });
});
