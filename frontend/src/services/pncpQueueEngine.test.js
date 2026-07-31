// @vitest-environment jsdom
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { PNCPQueueEngine } from './pncpQueueEngine';

describe('PNCPQueueEngine (Hybrid Pre-fetcher & Throttler TDD)', () => {
  beforeEach(() => {
    vi.useFakeTimers();
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('should process top 3 candidates with 1s interval, then subsequent with 4s interval', async () => {
    const fetchFn = vi.fn().mockResolvedValue({ status: 'ok' });
    const engine = new PNCPQueueEngine(fetchFn);

    engine.enqueueCandidates([101, 102, 103, 104, 105]);

    // 1st candidate processed immediately
    expect(fetchFn).toHaveBeenCalledTimes(1);
    expect(fetchFn).toHaveBeenLastCalledWith(101);

    // Fast-forward 1s -> 2nd candidate
    await vi.advanceTimersByTimeAsync(1000);
    expect(fetchFn).toHaveBeenCalledTimes(2);
    expect(fetchFn).toHaveBeenLastCalledWith(102);

    // Fast-forward 1s -> 3rd candidate (last of top 3)
    await vi.advanceTimersByTimeAsync(1000);
    expect(fetchFn).toHaveBeenCalledTimes(3);
    expect(fetchFn).toHaveBeenLastCalledWith(103);

    // Fast-forward 1s -> 4th candidate should NOT be called yet (needs 4s throttle!)
    await vi.advanceTimersByTimeAsync(1000);
    expect(fetchFn).toHaveBeenCalledTimes(3);

    // Fast-forward remaining 3s (total 4s) -> 4th candidate called!
    await vi.advanceTimersByTimeAsync(3000);
    expect(fetchFn).toHaveBeenCalledTimes(4);
    expect(fetchFn).toHaveBeenLastCalledWith(104);

    // Fast-forward 4s -> 5th candidate called!
    await vi.advanceTimersByTimeAsync(4000);
    expect(fetchFn).toHaveBeenCalledTimes(5);
    expect(fetchFn).toHaveBeenLastCalledWith(105);
  });

  it('should trigger immediate fetch on-demand when user clicks a candidate card', async () => {
    const fetchFn = vi.fn().mockResolvedValue({ status: 'ok' });
    const engine = new PNCPQueueEngine(fetchFn);

    engine.enqueueCandidates([101, 102, 103, 104, 105]);
    expect(fetchFn).toHaveBeenCalledTimes(1);

    // User clicks candidate 105 immediately
    await engine.fetchOnDemand(105);

    // Should fetch 105 immediately without waiting 4s
    expect(fetchFn).toHaveBeenLastCalledWith(105);
  });
});
