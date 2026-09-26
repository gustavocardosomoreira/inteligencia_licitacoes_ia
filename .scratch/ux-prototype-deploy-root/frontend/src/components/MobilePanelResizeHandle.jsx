import { useEffect, useRef } from 'react';

const MOBILE_PANEL_HEIGHT_LIMITS = Object.freeze({
  min: 55,
  max: 100
});

function clampHeight(value) {
  return Math.min(
    Math.max(value, MOBILE_PANEL_HEIGHT_LIMITS.min),
    MOBILE_PANEL_HEIGHT_LIMITS.max
  );
}

function getViewportHeight() {
  if (typeof window === 'undefined') return 800;
  return window.visualViewport?.height || window.innerHeight || 800;
}

export function MobilePanelResizeHandle({ height, onResize, panelRef }) {
  const pointerRef = useRef(null);
  const pendingPointerRef = useRef(null);
  const animationFrameRef = useRef(null);
  const previewHeightRef = useRef(height);

  useEffect(() => {
    const applyPointerResize = (event) => {
      const pointer = pointerRef.current;
      if (!pointer) return;
      if (pointer.pointerId !== undefined && event.pointerId !== undefined && pointer.pointerId !== event.pointerId) return;

      const nextHeight = clampHeight(
        pointer.startHeight - (((event.clientY - pointer.startY) / getViewportHeight()) * 100)
      );
      previewHeightRef.current = nextHeight;
      // Keep the live preview outside React's render path; commit once on release.
      if (panelRef?.current) {
        panelRef.current.style.minHeight = `${nextHeight}dvh`;
        panelRef.current.style.height = `${nextHeight}dvh`;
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
      onResize(previewHeightRef.current);
      pointerRef.current = null;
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
        panelRef.current.style.minHeight = `${pointer.startHeight}dvh`;
        panelRef.current.style.height = `${pointer.startHeight}dvh`;
      }
      previewHeightRef.current = pointer.startHeight;
      pointerRef.current = null;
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
  }, [onResize, panelRef]);

  const handlePointerDown = (event) => {
    if (event.button !== undefined && event.button !== 0) return;

    event.preventDefault();
    pointerRef.current = {
      pointerId: event.pointerId,
      startY: event.clientY,
      startHeight: height
    };
    previewHeightRef.current = height;
    event.currentTarget.setPointerCapture?.(event.pointerId);
  };

  const handleKeyDown = (event) => {
    const step = event.shiftKey ? 8 : 2;
    let nextHeight = height;
    if (event.key === 'ArrowUp') nextHeight += step;
    if (event.key === 'ArrowDown') nextHeight -= step;
    if (event.key === 'Home') nextHeight = MOBILE_PANEL_HEIGHT_LIMITS.min;
    if (event.key === 'End') nextHeight = MOBILE_PANEL_HEIGHT_LIMITS.max;
    if (!['ArrowUp', 'ArrowDown', 'Home', 'End'].includes(event.key)) return;

    event.preventDefault();
    onResize(clampHeight(nextHeight));
  };

  return (
    <div
      className="agent-mobile-resize-handle"
      data-testid="mobile-resize-handle"
      role="separator"
      aria-label="Redimensionar altura da janela do Agente Maestro"
      aria-orientation="vertical"
      aria-valuemin={MOBILE_PANEL_HEIGHT_LIMITS.min}
      aria-valuemax={MOBILE_PANEL_HEIGHT_LIMITS.max}
      aria-valuenow={Math.round(height)}
      aria-valuetext={`${Math.round(height)}% da altura da tela`}
      tabIndex={0}
      onPointerDown={handlePointerDown}
      onKeyDown={handleKeyDown}
      style={{
        position: 'absolute',
        right: 0,
        top: '50%',
        width: '24px',
        height: '72px',
        transform: 'translateY(-50%)',
        zIndex: 2,
        cursor: 'ns-resize',
        touchAction: 'none',
        background: 'linear-gradient(to left, rgba(56, 189, 248, 0.3), transparent)',
        borderRadius: '8px 0 0 8px'
      }}
    />
  );
}
