import React, { useState } from 'react';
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
  const expanded = open || peeking;
  const isLeft = side === 'left';

  const closePeek = (event) => {
    if (event?.currentTarget?.contains?.(event.relatedTarget)) return;
    setPeeking(false);
  };

  const setRailOpen = (nextOpen) => {
    if (!nextOpen) setPeeking(false);
    onOpenChange(nextOpen);
  };

  const togglePinned = () => {
    const nextPinned = !pinned;
    if (nextPinned && !open) setRailOpen(true);
    onPinnedChange(nextPinned);
  };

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
        className={`workspace-rail workspace-rail-${side} ${expanded ? 'is-expanded' : 'is-collapsed'} ${pinned ? 'is-pinned' : ''}`}
        data-side={side}
        onMouseEnter={() => !open && setPeeking(true)}
        onMouseLeave={() => setPeeking(false)}
        onFocus={() => !open && setPeeking(true)}
        onBlur={closePeek}
      >
        <button
          type="button"
          className="workspace-rail-spine"
          aria-label={`${open ? 'Fechar' : 'Abrir'} painel ${title}`}
          aria-expanded={open}
          onClick={() => setRailOpen(!open)}
        >
          {isLeft ? <ChevronRight size={15} aria-hidden="true" /> : <ChevronLeft size={15} aria-hidden="true" />}
          <span>{title}</span>
        </button>

        {expanded && (
          <div className="workspace-rail-panel">
            <div className="workspace-rail-header">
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
                  onClick={() => setRailOpen(false)}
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
