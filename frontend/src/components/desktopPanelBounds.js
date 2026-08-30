import { useCallback, useEffect, useState } from 'react';

export const AGENT_PANEL_BOUNDS_STORAGE_KEY = 'maestro_agent_panel_bounds_v1';

export const DEFAULT_AGENT_PANEL_BOUNDS = Object.freeze({
  floating: Object.freeze({ width: 620, height: 440 }),
  drawer: Object.freeze({ width: 420, height: null })
});

export const AGENT_PANEL_LIMITS = Object.freeze({
  minWidth: 360,
  minHeight: 320,
  floatingMaxWidthRatio: 0.94,
  drawerMaxWidthRatio: 0.9,
  viewportPadding: 32
});

export function getViewportSize() {
  if (typeof window === 'undefined') {
    return { width: 1024, height: 768 };
  }

  return {
    width: window.innerWidth || 1024,
    height: window.innerHeight || 768
  };
}

export function getMaxPanelWidth(layoutMode, viewport = getViewportSize()) {
  const normalizedLayoutMode = normalizeLayoutMode(layoutMode);
  return Math.max(
    AGENT_PANEL_LIMITS.minWidth,
    Math.floor(viewport.width * (
      normalizedLayoutMode === 'drawer'
        ? AGENT_PANEL_LIMITS.drawerMaxWidthRatio
        : AGENT_PANEL_LIMITS.floatingMaxWidthRatio
    ))
  );
}

function clamp(value, min, max) {
  return Math.min(Math.max(value, min), max);
}

function isFinitePositiveNumber(value) {
  return typeof value === 'number' && Number.isFinite(value) && value > 0;
}

function normalizeLayoutMode(layoutMode) {
  return layoutMode === 'drawer' ? 'drawer' : 'floating';
}

export function clampAgentPanelBounds(layoutMode, bounds, viewport = getViewportSize()) {
  const normalizedLayoutMode = normalizeLayoutMode(layoutMode);
  const maxWidth = getMaxPanelWidth(normalizedLayoutMode, viewport);

  const nextBounds = {
    width: clamp(
      isFinitePositiveNumber(bounds?.width) ? bounds.width : DEFAULT_AGENT_PANEL_BOUNDS[normalizedLayoutMode].width,
      AGENT_PANEL_LIMITS.minWidth,
      maxWidth
    ),
    height: null
  };

  if (normalizedLayoutMode === 'floating') {
    const maxHeight = Math.max(
      AGENT_PANEL_LIMITS.minHeight,
      Math.floor(viewport.height - AGENT_PANEL_LIMITS.viewportPadding)
    );
    nextBounds.height = clamp(
      isFinitePositiveNumber(bounds?.height) ? bounds.height : DEFAULT_AGENT_PANEL_BOUNDS.floating.height,
      AGENT_PANEL_LIMITS.minHeight,
      maxHeight
    );
  }

  return nextBounds;
}

function readStoredBounds() {
  if (typeof window === 'undefined') return {};

  try {
    const stored = window.localStorage.getItem(AGENT_PANEL_BOUNDS_STORAGE_KEY);
    if (!stored) return {};

    const parsed = JSON.parse(stored);
    if (!parsed || typeof parsed !== 'object') return {};

    return parsed;
  } catch {
    return {};
  }
}

function getInitialBoundsByLayout() {
  const stored = readStoredBounds();
  const viewport = getViewportSize();
  // Mobile uses a bottom sheet and must not rewrite a desktop preference using
  // the narrow mobile viewport. Desktop bounds are clamped when the viewport
  // returns to desktop, while valid stored values remain intact in the interim.
  const preferenceViewport = viewport.width < 768
    ? { width: Number.MAX_SAFE_INTEGER, height: Number.MAX_SAFE_INTEGER }
    : viewport;

  return {
    floating: clampAgentPanelBounds('floating', {
      ...DEFAULT_AGENT_PANEL_BOUNDS.floating,
      ...(stored.floating || {})
    }, preferenceViewport),
    drawer: clampAgentPanelBounds('drawer', {
      ...DEFAULT_AGENT_PANEL_BOUNDS.drawer,
      ...(stored.drawer || {})
    }, preferenceViewport)
  };
}

function boundsAreEqual(left, right) {
  return left?.width === right?.width && left?.height === right?.height;
}

export function useDesktopPanelBounds(layoutMode) {
  const normalizedLayoutMode = normalizeLayoutMode(layoutMode);
  const [boundsByLayout, setBoundsByLayout] = useState(getInitialBoundsByLayout);

  useEffect(() => {
    if (typeof window === 'undefined') return undefined;

    try {
      window.localStorage.setItem(AGENT_PANEL_BOUNDS_STORAGE_KEY, JSON.stringify(boundsByLayout));
    } catch {
      // Persistence is a convenience; private browsing or storage quotas must not break chat.
    }
  }, [boundsByLayout]);

  useEffect(() => {
    if (typeof window === 'undefined') return undefined;

    const handleViewportResize = () => {
      // Mobile uses its own bottom-sheet dimensions. Keep desktop preferences intact
      // while crossing the responsive breakpoint so they are restored on desktop.
      if (window.innerWidth < 768) return;

      const viewport = getViewportSize();
      setBoundsByLayout((current) => {
        const next = {
          floating: clampAgentPanelBounds('floating', current.floating, viewport),
          drawer: clampAgentPanelBounds('drawer', current.drawer, viewport)
        };

        if (
          boundsAreEqual(current.floating, next.floating) &&
          boundsAreEqual(current.drawer, next.drawer)
        ) {
          return current;
        }

        return next;
      });
    };

    window.addEventListener('resize', handleViewportResize);
    return () => window.removeEventListener('resize', handleViewportResize);
  }, []);

  const resizePanel = useCallback((nextBounds) => {
    setBoundsByLayout((current) => {
      const next = clampAgentPanelBounds(normalizedLayoutMode, nextBounds);
      if (boundsAreEqual(current[normalizedLayoutMode], next)) return current;

      return {
        ...current,
        [normalizedLayoutMode]: next
      };
    });
  }, [normalizedLayoutMode]);

  return {
    bounds: boundsByLayout[normalizedLayoutMode],
    resizePanel
  };
}
