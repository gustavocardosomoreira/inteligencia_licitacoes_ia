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

  it('should retry failed candidate fetches with exponential backoff (1s, 2s, 4s, 7s)', async () => {
    // Candidate 101 fails 3 times, then succeeds on 4th call
    const fetchFn = vi.fn()
      .mockResolvedValueOnce(false)
      .mockResolvedValueOnce(false)
      .mockResolvedValueOnce(false)
      .mockResolvedValue(true);

    const engine = new PNCPQueueEngine(fetchFn, 3);
    engine.enqueueCandidates([101]);

    // 1st attempt immediately
    expect(fetchFn).toHaveBeenCalledTimes(1);

    // 1st retry: waits 1s (1000ms)
    await vi.advanceTimersByTimeAsync(1000);
    expect(fetchFn).toHaveBeenCalledTimes(2);

    // 2nd retry: waits 2s (2000ms)
    await vi.advanceTimersByTimeAsync(2000);
    expect(fetchFn).toHaveBeenCalledTimes(3);

    // 3rd retry: waits 4s (4000ms)
    await vi.advanceTimersByTimeAsync(4000);
    expect(fetchFn).toHaveBeenCalledTimes(4);

    expect(engine.fetchedSet.has(101)).toBe(true);
  });

  it('should clear queue and cancel pending timer on workspace exit reset()', async () => {
    const fetchFn = vi.fn().mockResolvedValue(true);
    const engine = new PNCPQueueEngine(fetchFn);

    engine.enqueueCandidates([101, 102, 103]);
    expect(fetchFn).toHaveBeenCalledTimes(1);

    // User exits workspace -> call reset()
    engine.reset();

    expect(engine.queue.length).toBe(0);
    expect(engine.isProcessing).toBe(false);

    // Fast-forward time -> fetchFn should NOT be called again
    await vi.advanceTimersByTimeAsync(5000);
    expect(fetchFn).toHaveBeenCalledTimes(1);
  });

  it('should support 3-Tier timers: 1s for top 3, 4s for candidates 4-15, and 7s for candidates 16+ until the last entry', async () => {
    const fetchFn = vi.fn().mockResolvedValue(true);
    const engine = new PNCPQueueEngine(fetchFn);

    // Create 18 candidate IDs
    const ids = Array.from({ length: 18 }, (_, i) => i + 1);
    engine.enqueueCandidates(ids);

    // 1st candidate processed immediately
    expect(fetchFn).toHaveBeenCalledTimes(1);

    // Fast forward top 3 (1s intervals) -> 3 candidates processed
    await vi.advanceTimersByTimeAsync(2000); // at t=2000ms: items 1, 2, 3 processed
    expect(fetchFn).toHaveBeenCalledTimes(3);

    // Candidates 4 to 15 (4s intervals):
    // Item 4 at t = 2000 + 4000 = 6000ms
    await vi.advanceTimersByTimeAsync(4000);
    expect(fetchFn).toHaveBeenCalledTimes(4);

    // Fast-forward through candidate 15 (11 more items @ 4s = 44000ms)
    await vi.advanceTimersByTimeAsync(44000);
    expect(fetchFn).toHaveBeenCalledTimes(15); // candidate 15 processed!

    // Candidate 16 (Tier 3: 7s interval!):
    // Should NOT be called at 4s
    await vi.advanceTimersByTimeAsync(4000);
    expect(fetchFn).toHaveBeenCalledTimes(15);

    // Fast-forward remaining 3s (total 7s) -> candidate 16 called!
    await vi.advanceTimersByTimeAsync(3000);
    expect(fetchFn).toHaveBeenCalledTimes(16);
    expect(fetchFn).toHaveBeenLastCalledWith(16);
  });
});
