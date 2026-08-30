import { useEffect, useRef, useState } from 'react';
import {
  AGENT_PANEL_LIMITS,
  clampAgentPanelBounds,
  getMaxPanelWidth,
  getViewportSize
} from './desktopPanelBounds';

function getKeyboardBounds(layoutMode, bounds, key, step) {
  const next = { ...bounds };
  const isDrawer = layoutMode === 'drawer';

  if (key === 'ArrowLeft') next.width += isDrawer ? step : -step;
  if (key === 'ArrowRight') next.width += isDrawer ? -step : step;

  if (!isDrawer && key === 'ArrowUp') next.height -= step;
  if (!isDrawer && key === 'ArrowDown') next.height += step;

  if (key === 'Home') {
    next.width = AGENT_PANEL_LIMITS.minWidth;
    if (!isDrawer) next.height = AGENT_PANEL_LIMITS.minHeight;
  }

  if (key === 'End') {
    const viewport = getViewportSize();
    next.width = getMaxPanelWidth(layoutMode, viewport);
    if (!isDrawer) next.height = Math.max(
      AGENT_PANEL_LIMITS.minHeight,
      Math.floor(viewport.height - AGENT_PANEL_LIMITS.viewportPadding)
    );
  }

  return next;
}

export function DesktopPanelResizeHandle({ layoutMode, bounds, onResize, panelRef }) {
  const pointerRef = useRef(null);
  const pendingPointerRef = useRef(null);
  const animationFrameRef = useRef(null);
  const previewBoundsRef = useRef(bounds);
  const [isResizing, setIsResizing] = useState(false);
  const isDrawer = layoutMode === 'drawer';

  useEffect(() => {
    const applyPointerResize = (event) => {
      const pointer = pointerRef.current;
      if (!pointer) return;
      if (pointer.pointerId !== undefined && event.pointerId !== undefined && pointer.pointerId !== event.pointerId) return;

      const nextBounds = clampAgentPanelBounds(layoutMode, {
        width: isDrawer
          ? pointer.bounds.width + pointer.startX - event.clientX
          : pointer.bounds.width + event.clientX - pointer.startX,
        height: isDrawer
          ? null
          : pointer.bounds.height + event.clientY - pointer.startY
      });

      previewBoundsRef.current = nextBounds;
      // Pointer movement uses an imperative preview to avoid rerendering the
      // full chat tree for every event; React state is committed on pointerup.
      if (panelRef?.current) {
        panelRef.current.style.width = `${nextBounds.width}px`;
        if (!isDrawer) {
          panelRef.current.style.left = `calc(50% - ${nextBounds.width / 2}px)`;
          panelRef.current.style.height = `${nextBounds.height}px`;
        }
      }
    };

    const flushPointerResize = () => {
      if (pendingPointerRef.current) {
        applyPointerResize(pendingPointerRef.current);
        pendingPointerRef.current = null;
      }
      if (animationFrameRef.current !== null) {
        window.cancelAnimationFrame(animationFrameRef.current);
        animationFrameRef.current = null;
      }
    };

    const handlePointerMove = (event) => {
      const pointer = pointerRef.current;
      if (!pointer) return;
      if (pointer.pointerId !== undefined && event.pointerId !== undefined && pointer.pointerId !== event.pointerId) return;

      pendingPointerRef.current = event;
      if (animationFrameRef.current === null) {
        animationFrameRef.current = window.requestAnimationFrame(() => {
          animationFrameRef.current = null;
          flushPointerResize();
        });
      }
    };

    const handlePointerUp = (event) => {
      const pointer = pointerRef.current;
      if (!pointer) return;
      if (pointer.pointerId !== undefined && event.pointerId !== undefined && pointer.pointerId !== event.pointerId) return;

      pendingPointerRef.current = event;
      flushPointerResize();
      onResize(previewBoundsRef.current);
      pointerRef.current = null;
      setIsResizing(false);
    };

    const handlePointerCancel = (event) => {
      const pointer = pointerRef.current;
      if (!pointer) return;
      if (pointer.pointerId !== undefined && event.pointerId !== undefined && pointer.pointerId !== event.pointerId) return;

      if (animationFrameRef.current !== null) {
        window.cancelAnimationFrame(animationFrameRef.current);
        animationFrameRef.current = null;
      }
      pendingPointerRef.current = null;
      if (panelRef?.current) {
        panelRef.current.style.width = `${pointer.bounds.width}px`;
        if (!isDrawer) {
          panelRef.current.style.left = `calc(50% - ${pointer.bounds.width / 2}px)`;
          panelRef.current.style.height = `${pointer.bounds.height}px`;
        }
      }
      pointerRef.current = null;
      setIsResizing(false);
    };

    window.addEventListener('pointermove', handlePointerMove);
    window.addEventListener('pointerup', handlePointerUp);
    window.addEventListener('pointercancel', handlePointerCancel);

    return () => {
      if (animationFrameRef.current !== null) {
        window.cancelAnimationFrame(animationFrameRef.current);
      }
      pendingPointerRef.current = null;
      window.removeEventListener('pointermove', handlePointerMove);
      window.removeEventListener('pointerup', handlePointerUp);
      window.removeEventListener('pointercancel', handlePointerCancel);
    };
  }, [isDrawer, layoutMode, onResize, panelRef]);

  const handlePointerDown = (event) => {
    if (event.button !== undefined && event.button !== 0) return;

    event.preventDefault();
    pointerRef.current = {
      pointerId: event.pointerId,
      startX: event.clientX,
      startY: event.clientY,
      bounds
    };
    previewBoundsRef.current = bounds;
    setIsResizing(true);
    event.currentTarget.setPointerCapture?.(event.pointerId);
  };

  const handleKeyDown = (event) => {
    const isResizeKey = [
      'ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown', 'Home', 'End'
    ].includes(event.key);
    if (!isResizeKey) return;

    event.preventDefault();
    const step = event.shiftKey ? 64 : 16;
    onResize(getKeyboardBounds(layoutMode, bounds, event.key, step));
  };

  return (
    <div
      className="agent-resize-handle"
      data-testid="agent-resize-handle"
      role="separator"
      aria-label={isDrawer ? 'Redimensionar painel do Agente Maestro' : 'Redimensionar janela do Agente Maestro'}
      aria-orientation={isDrawer ? 'vertical' : 'horizontal'}
      aria-valuemin={AGENT_PANEL_LIMITS.minWidth}
      aria-valuemax={Math.max(
        AGENT_PANEL_LIMITS.minWidth,
        getMaxPanelWidth(layoutMode)
      )}
      aria-valuenow={Math.round(bounds.width)}
      aria-valuetext={isDrawer ? `${Math.round(bounds.width)} pixels de largura` : `${Math.round(bounds.width)} por ${Math.round(bounds.height)} pixels`}
      tabIndex={0}
      onPointerDown={handlePointerDown}
      onKeyDown={handleKeyDown}
      style={{
        position: 'absolute',
        ...(isDrawer
          ? { left: 0, top: 0, bottom: 0, width: '12px', cursor: isResizing ? 'ew-resize' : 'col-resize' }
          : { right: 0, bottom: 0, width: '28px', height: '28px', cursor: 'nwse-resize' }),
        zIndex: 2,
        touchAction: 'none',
        background: isDrawer
          ? 'linear-gradient(to right, rgba(56, 189, 248, 0.32), transparent)'
          : 'linear-gradient(135deg, transparent 48%, rgba(148, 163, 184, 0.65) 49%, rgba(148, 163, 184, 0.65) 53%, transparent 54%)'
      }}
    />
  );
}
