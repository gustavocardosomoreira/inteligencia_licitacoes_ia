import { useEffect, useRef, useState } from 'react';
import { AGENT_PANEL_LIMITS, getViewportSize } from './desktopPanelBounds';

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
    next.width = Math.floor(viewport.width * (
      isDrawer
        ? AGENT_PANEL_LIMITS.drawerMaxWidthRatio
        : AGENT_PANEL_LIMITS.floatingMaxWidthRatio
    ));
    if (!isDrawer) next.height = Math.max(
      AGENT_PANEL_LIMITS.minHeight,
      Math.floor(viewport.height - AGENT_PANEL_LIMITS.viewportPadding)
    );
  }

  return next;
}

export function DesktopPanelResizeHandle({ layoutMode, bounds, onResize }) {
  const pointerRef = useRef(null);
  const [isResizing, setIsResizing] = useState(false);
  const isDrawer = layoutMode === 'drawer';

  useEffect(() => {
    const handlePointerMove = (event) => {
      const pointer = pointerRef.current;
      if (!pointer) return;
      if (pointer.pointerId !== undefined && event.pointerId !== undefined && pointer.pointerId !== event.pointerId) return;

      onResize({
        width: isDrawer
          ? pointer.bounds.width + pointer.startX - event.clientX
          : pointer.bounds.width + event.clientX - pointer.startX,
        height: isDrawer
          ? null
          : pointer.bounds.height + event.clientY - pointer.startY
      });
    };

    const handlePointerUp = (event) => {
      if (!pointerRef.current) return;
      if (pointerRef.current.pointerId !== undefined && event.pointerId !== undefined && pointerRef.current.pointerId !== event.pointerId) return;

      pointerRef.current = null;
      setIsResizing(false);
    };

    window.addEventListener('pointermove', handlePointerMove);
    window.addEventListener('pointerup', handlePointerUp);
    window.addEventListener('pointercancel', handlePointerUp);

    return () => {
      window.removeEventListener('pointermove', handlePointerMove);
      window.removeEventListener('pointerup', handlePointerUp);
      window.removeEventListener('pointercancel', handlePointerUp);
    };
  }, [isDrawer, onResize]);

  const handlePointerDown = (event) => {
    if (event.button !== undefined && event.button !== 0) return;

    event.preventDefault();
    pointerRef.current = {
      pointerId: event.pointerId,
      startX: event.clientX,
      startY: event.clientY,
      bounds
    };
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
        Math.floor(getViewportSize().width * (isDrawer ? AGENT_PANEL_LIMITS.drawerMaxWidthRatio : AGENT_PANEL_LIMITS.floatingMaxWidthRatio))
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
