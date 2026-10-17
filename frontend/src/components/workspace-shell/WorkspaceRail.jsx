import React, { useCallback, useEffect, useRef, useState } from 'react';
import { ChevronLeft, ChevronRight, Pin, PinOff, X } from 'lucide-react';

export function WorkspaceRail({
  side = 'left',
  title,
  open,
  pinned,
  onOpenChange,
  onPinnedChange,
  children,
}) {
  const [peeking, setPeeking] = useState(false);
  const [isExiting, setIsExiting] = useState(false);
  const exitTimeoutRef = useRef(null);
  const railRef = useRef(null);
  const spineRef = useRef(null);
  const swipeRef = useRef(null);
  const suppressClickRef = useRef(false);
  const expanded = open || peeking;
  const visuallyExpanded = expanded || isExiting;
  const isLeft = side === 'left';

  const clearExitTimeout = useCallback(() => {
    if (exitTimeoutRef.current !== null) {
      window.clearTimeout(exitTimeoutRef.current);
      exitTimeoutRef.current = null;
    }
  }, []);

  const closeRail = useCallback(({ restoreFocus = false } = {}) => {
    if (!open && !peeking) return;
    if (restoreFocus) spineRef.current?.focus({ preventScroll: true });
    setPeeking(false);
    clearExitTimeout();
    if (window.matchMedia?.('(prefers-reduced-motion: reduce)').matches) {
      setIsExiting(false);
    } else {
      setIsExiting(true);
      exitTimeoutRef.current = window.setTimeout(() => {
        exitTimeoutRef.current = null;
        setIsExiting(false);
      }, 140);
    }
    if (open) onOpenChange(false);
  }, [clearExitTimeout, onOpenChange, open, peeking]);

  const beginExit = () => {
    if (!expanded) return;
    clearExitTimeout();
    if (window.matchMedia?.('(prefers-reduced-motion: reduce)').matches) {
      setIsExiting(false);
      return;
    }
    setIsExiting(true);
    exitTimeoutRef.current = window.setTimeout(() => {
      exitTimeoutRef.current = null;
      setIsExiting(false);
    }, 140);
  };

  const beginPeek = () => {
    clearExitTimeout();
    setIsExiting(false);
    setPeeking(true);
  };

  const closePeek = (event) => {
    if (event?.currentTarget?.contains?.(event.relatedTarget)) return;
    setPeeking(false);
    if (!open) beginExit();
  };

  const setRailOpen = (nextOpen) => {
    if (!nextOpen) {
      setPeeking(false);
      beginExit();
    } else {
      clearExitTimeout();
      setIsExiting(false);
    }
    onOpenChange(nextOpen);
  };

  const togglePinned = () => {
    const nextPinned = !pinned;
    if (nextPinned && !open) setRailOpen(true);
    onPinnedChange(nextPinned);
  };

  const handlePointerDown = event => {
    suppressClickRef.current = false;
    if (!open || !['touch', 'pen'].includes(event.pointerType)) return;
    if (event.target?.closest?.('button, a, input, textarea, select, summary, [role="button"], [role="link"], [contenteditable="true"]')) return;
    swipeRef.current = {
      pointerId: event.pointerId,
      startX: event.clientX,
      startY: event.clientY,
    };
    event.currentTarget.setPointerCapture?.(event.pointerId);
  };

  const clearPointerGesture = event => {
    if (!swipeRef.current || swipeRef.current.pointerId !== event.pointerId) return null;
    const gesture = swipeRef.current;
    swipeRef.current = null;
    event.currentTarget.releasePointerCapture?.(event.pointerId);
    return gesture;
  };

  const handlePointerUp = event => {
    const gesture = clearPointerGesture(event);
    if (!gesture) return;
    const deltaX = event.clientX - gesture.startX;
    const deltaY = event.clientY - gesture.startY;
    const outwardDistance = isLeft ? -deltaX : deltaX;
    if (outwardDistance < 56 || Math.abs(deltaX) <= Math.abs(deltaY) * 1.25) return;
    suppressClickRef.current = true;
    event.preventDefault();
    event.stopPropagation();
    closeRail();
  };

  const handleClickCapture = event => {
    if (!suppressClickRef.current) return;
    suppressClickRef.current = false;
    event.preventDefault();
    event.stopPropagation();
  };

  useEffect(() => () => clearExitTimeout(), [clearExitTimeout]);

  useEffect(() => {
    if (!expanded) return undefined;
    const handleKeyDown = event => {
      if (event.key !== 'Escape' || event.defaultPrevented) return;
      const focusedTarget = event.target instanceof Node && event.target !== window
        ? event.target
        : document.activeElement;
      if (!railRef.current?.contains(focusedTarget)) return;
      event.preventDefault();
      closeRail({ restoreFocus: true });
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [closeRail, expanded]);

  return (
    <>
      {open && (
        <button
          type="button"
          className="workspace-rail-scrim"
          aria-label={`Fechar painel ${title} ao clicar fora`}
          onClick={() => {
            if (!pinned) setRailOpen(false);
          }}
        />
      )}
      <aside
        ref={railRef}
        className={`workspace-rail workspace-rail-${side} ${visuallyExpanded ? 'is-expanded' : 'is-collapsed'} ${pinned ? 'is-pinned' : ''}`}
        data-side={side}
        onMouseEnter={() => window.innerWidth > 560 && !open && beginPeek()}
        onMouseLeave={() => {
          setPeeking(false);
          if (!open) beginExit();
        }}
        onFocus={() => window.innerWidth > 560 && !open && beginPeek()}
        onBlur={closePeek}
        onPointerDown={handlePointerDown}
        onPointerUp={handlePointerUp}
        onPointerCancel={clearPointerGesture}
        onClickCapture={handleClickCapture}
      >
        <button
          ref={spineRef}
          type="button"
          className="workspace-rail-spine"
          aria-label={`${open ? 'Fechar' : 'Abrir'} painel ${title}`}
          aria-expanded={expanded}
          title={`${expanded ? 'Ocultar' : 'Mostrar'} ${title}`}
          onClick={() => setRailOpen(!open)}
        >
          <span className="workspace-rail-chevron" aria-hidden="true">
            {isLeft === !visuallyExpanded ? <ChevronRight size={12} /> : <ChevronLeft size={12} />}
          </span>
        </button>

        {visuallyExpanded && (
          <div className={`workspace-rail-panel${isExiting ? ' is-closing' : ''}`} data-phase={isExiting ? 'exiting' : 'open'}>
            <div className="workspace-rail-header">
              <span className="workspace-rail-swipe-handle" aria-hidden="true" />
              <strong>{title}</strong>
              <div className="workspace-rail-header-actions">
                <button
                  type="button"
                  className="workspace-icon-button"
                  aria-label={`${pinned ? 'Desafixar' : 'Fixar'} painel ${title}`}
                  aria-pressed={pinned}
                  onClick={togglePinned}
                >
                  {pinned ? <PinOff size={14} aria-hidden="true" /> : <Pin size={14} aria-hidden="true" />}
                </button>
                <button
                  type="button"
                  className="workspace-icon-button"
                  aria-label={`Fechar painel ${title}`}
                  onClick={() => closeRail({ restoreFocus: true })}
                >
                  <X size={14} aria-hidden="true" />
                </button>
              </div>
            </div>
            <div className="workspace-rail-content">{children}</div>
          </div>
        )}
      </aside>
    </>
  );
}
