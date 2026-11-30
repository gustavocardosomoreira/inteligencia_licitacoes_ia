import { useEffect, useState } from 'react';

const KEYBOARD_THRESHOLD_PX = 80;

export function resolveMaestroUiVariant(search = '') {
  const params = new URLSearchParams(search);
  return params.get('maestro-ui') === 'assistant' ? 'assistant' : 'current';
}

export function measureVisualViewport(win, enabled = true) {
  const target = win ?? (typeof window === 'undefined' ? null : window);
  if (!enabled || !target?.visualViewport) {
    return { keyboardOpen: false, keyboardInset: 0, visualHeight: null };
  }

  const viewport = target.visualViewport;
  const keyboardInset = Math.max(
    0,
    Math.round(target.innerHeight - viewport.height - viewport.offsetTop),
  );

  return {
    keyboardOpen: keyboardInset >= KEYBOARD_THRESHOLD_PX,
    keyboardInset,
    visualHeight: Math.max(0, Math.round(viewport.height)),
  };
}

export function useMaestroUiVariant() {
  const [variant] = useState(() => resolveMaestroUiVariant(
    typeof window === 'undefined' ? '' : window.location.search,
  ));
  return variant;
}

export function useVisualViewportKeyboard(enabled) {
  const [state, setState] = useState(() => measureVisualViewport(undefined, enabled));

  useEffect(() => {
    if (!enabled || !window.visualViewport) {
      setState({ keyboardOpen: false, keyboardInset: 0, visualHeight: null });
      return undefined;
    }

    const viewport = window.visualViewport;
    let frame = null;
    const update = () => {
      if (frame !== null) window.cancelAnimationFrame(frame);
      frame = window.requestAnimationFrame(() => {
        frame = null;
        setState(measureVisualViewport(window, true));
      });
    };

    update();
    viewport.addEventListener('resize', update);
    viewport.addEventListener('scroll', update);
    window.addEventListener('orientationchange', update);
    return () => {
      if (frame !== null) window.cancelAnimationFrame(frame);
      viewport.removeEventListener('resize', update);
      viewport.removeEventListener('scroll', update);
      window.removeEventListener('orientationchange', update);
    };
  }, [enabled]);

  return state;
}
