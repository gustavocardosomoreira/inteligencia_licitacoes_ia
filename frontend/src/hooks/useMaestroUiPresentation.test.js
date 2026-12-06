// @vitest-environment jsdom
import React from 'react';
import { act, renderHook } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import {
  measureVisualViewport,
  resolveMaestroUiVariant,
  useVisualViewportKeyboard,
} from './useMaestroUiPresentation';

afterEach(() => {
  vi.restoreAllMocks();
});

describe('Maestro UI presentation helpers', () => {
  it('uses the assistant variant by default with an explicit legacy recovery URL', () => {
    expect(resolveMaestroUiVariant('')).toBe('assistant');
    expect(resolveMaestroUiVariant('?foo=bar')).toBe('assistant');
    expect(resolveMaestroUiVariant('?maestro-ui=current')).toBe('current');
    expect(resolveMaestroUiVariant('?maestro-ui=assistant')).toBe('assistant');
    expect(resolveMaestroUiVariant('?maestro-prototype=D')).toBe('assistant');
  });

  it('derives keyboard occlusion from VisualViewport without requiring it', () => {
    expect(measureVisualViewport({ innerHeight: 900 }, true)).toEqual({
      keyboardOpen: false,
      keyboardInset: 0,
      visualHeight: null,
    });
    expect(measureVisualViewport({
      innerHeight: 900,
      visualViewport: { height: 560, offsetTop: 20 },
    }, true)).toEqual({
      keyboardOpen: true,
      keyboardInset: 320,
      visualHeight: 560,
    });
  });

  it('subscribes to VisualViewport changes and removes every listener on unmount', () => {
    const listeners = new Map();
    const viewport = {
      height: 900,
      offsetTop: 0,
      addEventListener: vi.fn((type, handler) => listeners.set(type, handler)),
      removeEventListener: vi.fn((type, handler) => {
        if (listeners.get(type) === handler) listeners.delete(type);
      }),
    };
    Object.defineProperty(window, 'visualViewport', { configurable: true, value: viewport });
    Object.defineProperty(window, 'innerHeight', { configurable: true, value: 900 });
    vi.spyOn(window, 'requestAnimationFrame').mockImplementation((callback) => {
      callback();
      return 1;
    });
    vi.spyOn(window, 'cancelAnimationFrame').mockImplementation(() => {});

    const { result, unmount } = renderHook(() => useVisualViewportKeyboard(true));
    expect(result.current.keyboardOpen).toBe(false);

    act(() => {
      viewport.height = 540;
      listeners.get('resize')?.();
    });
    expect(result.current).toMatchObject({ keyboardOpen: true, keyboardInset: 360, visualHeight: 540 });

    unmount();
    expect(viewport.removeEventListener).toHaveBeenCalledWith('resize', expect.any(Function));
    expect(viewport.removeEventListener).toHaveBeenCalledWith('scroll', expect.any(Function));
    expect(listeners.size).toBe(0);
  });
});
