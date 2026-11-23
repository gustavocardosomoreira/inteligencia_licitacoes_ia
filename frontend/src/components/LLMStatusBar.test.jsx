// @vitest-environment jsdom
import React from 'react';
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { LLMStatusBar } from './LLMStatusBar';

const statusPayload = {
  providers: [{
    id: 1,
    name: 'Provider teste',
    model: 'openai/test-model',
    enabled: true,
    priority: 1,
    circuit_state: 'closed',
    rate_limited: false,
  }],
};

describe('LLMStatusBar idle traffic', () => {
  beforeEach(() => {
    vi.useFakeTimers();
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({
      ok: true,
      json: async () => statusPayload,
    }));
  });

  afterEach(() => {
    cleanup();
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  it('fetches once on mount without periodic polling and refreshes when opened', async () => {
    render(<LLMStatusBar />);

    await act(async () => {
      await Promise.resolve();
      await Promise.resolve();
    });
    expect(fetch).toHaveBeenCalledTimes(1);

    act(() => vi.advanceTimersByTime(120_000));
    expect(fetch).toHaveBeenCalledTimes(1);

    fireEvent.mouseEnter(screen.getByTestId('llm-status-bar'));
    await act(async () => {
      await Promise.resolve();
      await Promise.resolve();
    });
    expect(fetch).toHaveBeenCalledTimes(2);
  });
});
