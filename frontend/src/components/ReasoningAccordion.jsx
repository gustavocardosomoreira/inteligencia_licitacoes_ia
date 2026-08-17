import React, { useState, useRef, useEffect, useMemo } from 'react';
import ThoughtBubble from './ThoughtBubble';

/**
 * ReasoningAccordion — Collapsible accordion for agent Chain-of-Thought.
 *
 * Features:
 * - Groups thoughts by subagent
 * - Collapsible with unread count badge
 * - Auto-scroll to latest thought when expanded
 * - Debounced updates for rapid thought streams
 * - Mobile-responsive layout
 */
export default function ReasoningAccordion({
  thoughts = [],
  subagentId = null,
  defaultExpanded = false,
  onCitationClick,
  onInspectSubagent
}) {
  const [isExpanded, setIsExpanded] = useState(defaultExpanded);
  const [lastSeenCount, setLastSeenCount] = useState(0);
  const contentRef = useRef(null);
  const prevThoughtCountRef = useRef(thoughts.length);

  // Filter thoughts for this subagent (or main agent if null)
  const filteredThoughts = useMemo(() => {
    if (!subagentId) {
      return thoughts.filter((t) => !t.subagent_id);
    }
    return thoughts.filter((t) => t.subagent_id === subagentId);
  }, [thoughts, subagentId]);

  const unreadCount = useMemo(() => {
    if (isExpanded) return 0;
    return Math.max(0, filteredThoughts.length - lastSeenCount);
  }, [isExpanded, filteredThoughts.length, lastSeenCount]);

  // Auto-scroll to bottom when expanded and new thoughts arrive
  useEffect(() => {
    if (isExpanded && contentRef.current) {
      const el = contentRef.current;
      el.scrollTop = el.scrollHeight;
    }
  }, [isExpanded, filteredThoughts.length]);

  // Mark as read when expanded
  useEffect(() => {
    if (isExpanded) {
      setLastSeenCount(filteredThoughts.length);
    }
  }, [isExpanded, filteredThoughts.length]);

  useEffect(() => {
    prevThoughtCountRef.current = filteredThoughts.length;
  }, [filteredThoughts.length]);

  if (filteredThoughts.length === 0) return null;

  return (
    <div className="reasoning-accordion">
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', width: '100%' }}>
        <button
          className="reasoning-accordion__trigger"
          onClick={() => setIsExpanded(!isExpanded)}
          aria-expanded={isExpanded}
          style={{ flex: 1 }}
        >
          <span className="reasoning-accordion__icon">
            {isExpanded ? '▼' : '▶'}
          </span>
          <span className="reasoning-accordion__label">
            {subagentId ? `Subagente ${subagentId} (${filteredThoughts.length} pensamentos)` : `Raciocínio do agente (${filteredThoughts.length} pensamentos)`}
          </span>
          {unreadCount > 0 && (
            <span className="reasoning-accordion__badge">{unreadCount}</span>
          )}
        </button>

        {subagentId && onInspectSubagent && (
          <button
            type="button"
            onClick={(e) => {
              e.stopPropagation();
              onInspectSubagent({
                subagent_id: subagentId,
                name: `Subagente ${subagentId}`,
                thoughts: filteredThoughts,
                text: filteredThoughts.map((t) => t.text || JSON.stringify(t)).join('\n')
              });
            }}
            className="interactive-chip"
            style={{
              padding: '2px 8px',
              fontSize: '10px',
              fontWeight: '700',
              fontFamily: 'var(--font-mono)',
              borderRadius: '4px',
              backgroundColor: 'rgba(56, 189, 248, 0.15)',
              border: '1px solid rgba(56, 189, 248, 0.4)',
              color: '#38bdf8',
              cursor: 'pointer',
              marginRight: '8px',
              display: 'flex',
              alignItems: 'center',
              gap: '4px'
            }}
            title="Abrir detalhes e transcript do subagente"
          >
            <span>Inspecionar</span>
          </button>
        )}
      </div>

      <div className={`reasoning-accordion__collapse ${isExpanded ? 'reasoning-accordion__collapse--expanded' : ''}`}>
        <div className="reasoning-accordion__inner" ref={contentRef}>
          {filteredThoughts.map((thought, index) => (
            <ThoughtBubble
              key={thought.id || index}
              thought={thought}
              onCitationClick={onCitationClick}
            />
          ))}
        </div>
      </div>
    </div>
  );
}

/**
 * GroupedReasoning — Renders all subagent groups + main agent thoughts.
 */
export function GroupedReasoning({ thoughts = [], onCitationClick, onInspectSubagent }) {
  const subagentIds = useMemo(() => {
    const ids = new Set();
    thoughts.forEach((t) => {
      if (t.subagent_id) ids.add(t.subagent_id);
    });
    return Array.from(ids);
  }, [thoughts]);

  if (thoughts.length === 0) return null;

  return (
    <div className="grouped-reasoning">
      {/* Main agent thoughts */}
      <ReasoningAccordion
        thoughts={thoughts}
        subagentId={null}
        onCitationClick={onCitationClick}
        onInspectSubagent={onInspectSubagent}
      />

      {/* Subagent groups */}
      {subagentIds.map((id) => (
        <ReasoningAccordion
          key={id}
          thoughts={thoughts}
          subagentId={id}
          onCitationClick={onCitationClick}
          onInspectSubagent={onInspectSubagent}
        />
      ))}
    </div>
  );
}