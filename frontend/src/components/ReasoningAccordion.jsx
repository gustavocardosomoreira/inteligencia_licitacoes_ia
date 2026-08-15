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

  // Auto-expand on first thought
  useEffect(() => {
    if (filteredThoughts.length > 0 && prevThoughtCountRef.current === 0) {
      // Don't auto-expand, just show the badge
    }
    prevThoughtCountRef.current = filteredThoughts.length;
  }, [filteredThoughts.length]);

  if (filteredThoughts.length === 0) return null;

  const label = subagentId
    ? `[${subagentId}] (${filteredThoughts.length} pensamentos)`
    : `Raciocínio do agente (${filteredThoughts.length} pensamentos)`;

  return (
    <div className="reasoning-accordion">
      <button
        className="reasoning-accordion__trigger"
        onClick={() => setIsExpanded(!isExpanded)}
        aria-expanded={isExpanded}
      >
        <span className="reasoning-accordion__icon">
          {isExpanded ? '▼' : '▶'}
        </span>
        <span className="reasoning-accordion__label">{label}</span>
        {unreadCount > 0 && (
          <span className="reasoning-accordion__badge">{unreadCount}</span>
        )}
        {!isExpanded && filteredThoughts.length > 0 && (
          <span className="reasoning-accordion__new-indicator">
            Novos pensamentos
          </span>
        )}
      </button>

      {isExpanded && (
        <div className="reasoning-accordion__content" ref={contentRef}>
          {filteredThoughts.map((thought, index) => (
            <ThoughtBubble
              key={thought.id || index}
              thought={thought}
              onCitationClick={onCitationClick}
            />
          ))}
        </div>
      )}
    </div>
  );
}

/**
 * GroupedReasoning — Renders all subagent groups + main agent thoughts.
 */
export function GroupedReasoning({ thoughts = [], onCitationClick }) {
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
      />

      {/* Subagent groups */}
      {subagentIds.map((id) => (
        <ReasoningAccordion
          key={id}
          thoughts={thoughts}
          subagentId={id}
          onCitationClick={onCitationClick}
        />
      ))}
    </div>
  );
}