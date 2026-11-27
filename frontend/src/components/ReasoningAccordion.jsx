import React, { useState, useRef, useEffect, useMemo } from 'react';
import ThoughtBubble from './ThoughtBubble';
import { Brain, ChevronDown, ChevronRight, LoaderCircle } from 'lucide-react';

function formatElapsed(milliseconds) {
  const seconds = Math.max(1, Math.round(milliseconds / 1000));
  return seconds < 60 ? `${seconds}s` : `${Math.floor(seconds / 60)}m ${seconds % 60}s`;
}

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
  turnId = null,
  defaultExpanded = false,
  isStreaming = false,
  outcomeStatus = null,
  runningLabel = null,
  forceVisible = false,
  startedAt = null,
  completedAt = null,
  onCitationClick,
  onInspectSubagent
}) {
  const [isExpanded, setIsExpanded] = useState(defaultExpanded);
  const [lastSeenCount, setLastSeenCount] = useState(0);
  const [now, setNow] = useState(Date.now());
  const contentRef = useRef(null);
  const prevThoughtCountRef = useRef(thoughts.length);
  const wasStreamingRef = useRef(isStreaming);
  const completedAtRef = useRef(null);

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

  // Thoughts are live progress, not a permanently expanded transcript. Keep
  // the pill collapsed until the user opens it, then close it on completion.
  useEffect(() => {
    if (isStreaming && filteredThoughts.length > 0) {
      completedAtRef.current = null;
    }
    if (wasStreamingRef.current && !isStreaming) {
      completedAtRef.current = Date.now();
      setIsExpanded(false);
    }
    wasStreamingRef.current = isStreaming;
  }, [isStreaming, filteredThoughts.length]);

  useEffect(() => {
    if (!isStreaming) return undefined;
    const interval = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(interval);
  }, [isStreaming]);

  if (filteredThoughts.length === 0 && !forceVisible) return null;

  // The live pill starts when the first displayable activity reaches the UI.
  // Keep that same clock origin after hydration; the durable turn itself can
  // start earlier while the provider is still preparing its first activity.
  const firstThoughtAt = new Date(filteredThoughts[0]?.timestamp || startedAt || Date.now()).getTime();
  const completedAtValue = completedAt ? new Date(completedAt).getTime() : completedAtRef.current;
  const elapsed = formatElapsed(Math.max(0, (isStreaming ? now : (completedAtValue || now)) - firstThoughtAt));
  const defaultRunningLabel = `Pensando · ${filteredThoughts.length} passo${filteredThoughts.length === 1 ? '' : 's'}`;
  const statusLabel = outcomeStatus === 'awaiting_input'
    ? `Needs your input · ${elapsed}`
    : outcomeStatus === 'cancelled' || outcomeStatus === 'stopped'
      ? `Stopped · ${elapsed}`
      : outcomeStatus === 'failed'
        ? `Failed · ${elapsed}`
        : isStreaming || outcomeStatus === 'running'
          ? (runningLabel || defaultRunningLabel)
          : `Trabalhou por ${elapsed}`;
  const trajectory = filteredThoughts.find((thought) => thought.trajectory_id) || {};
  const displayLabel = trajectory.trajectory_label
    || (trajectory.trajectory_id ? 'Trajetória filha' : (subagentId ? `Subagente ${subagentId}` : 'Agente'));

  return (
    <section
      className="reasoning-accordion"
      aria-label={subagentId ? `Raciocínio de ${displayLabel}` : 'Raciocínio do agente'}
      data-testid={subagentId ? 'subagent-trajectory' : 'reasoning-accordion'}
      data-turn-id={turnId || undefined}
      data-trajectory-id={trajectory.trajectory_id || undefined}
      data-parent-turn-id={trajectory.parent_turn_id || undefined}
      data-trajectory-kind={trajectory.trajectory_kind || undefined}
      data-attribution={trajectory.trajectory_attribution || undefined}
    >
      <div className="reasoning-accordion__header">
        <button
          className="reasoning-accordion__trigger"
          onClick={() => setIsExpanded(!isExpanded)}
          aria-expanded={isExpanded}
        >
          {isExpanded ? <ChevronDown size={14} aria-hidden="true" /> : <ChevronRight size={14} aria-hidden="true" />}
          {isStreaming ? <LoaderCircle size={13} className="reasoning-accordion__spinner" aria-hidden="true" /> : <Brain size={13} aria-hidden="true" />}
          <span className="reasoning-accordion__label">
            {subagentId ? `${displayLabel} · ` : ''}{statusLabel}
          </span>
          {!isStreaming && unreadCount > 0 && (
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
                trajectory_id: trajectory.trajectory_id,
                parent_turn_id: trajectory.parent_turn_id,
                trajectory_kind: trajectory.trajectory_kind,
                trajectory_label: trajectory.trajectory_label,
                status: trajectory.status,
                thoughts: filteredThoughts,
                text: filteredThoughts.map((t) => t.text || '').filter(Boolean).join('\n')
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
    </section>
  );
}

export function deriveRunningReasoningLabel(activity = []) {
  const latest = [...(Array.isArray(activity) ? activity : [])].reverse().find((item) => (
    item?.event_type === 'reasoning'
    || item?.event_type === 'tool'
    || item?.event_type === 'message'
  ));
  if (!latest) return 'Pensando…';
  if (latest.event_type === 'message') return 'Respondendo…';
  if (latest.event_type === 'reasoning') return 'Pensando…';
  if (latest.event_type === 'tool' && latest.status === 'started') {
    return `Usando ${latest.metadata?.tool_name || 'ferramenta'}…`;
  }
  return 'Executando…';
}

/**
 * GroupedReasoning — Renders all subagent groups + main agent thoughts.
 */
export function GroupedReasoning({
  thoughts = [],
  activity,
  turn = null,
  showReasoning = true,
  isStreaming = false,
  onCitationClick,
  onInspectSubagent,
}) {
  const hasActivityProjection = Array.isArray(activity);
  const providerMainThoughts = showReasoning
    ? thoughts.filter((thought) => !thought.subagent_id)
    : [];
  const normalizedActivity = useMemo(() => (hasActivityProjection ? activity : [])
    .filter((item) => showReasoning || item.event_type !== 'reasoning')
    .filter((item) => !(
      showReasoning
      && providerMainThoughts.length > 0
      && item.event_type === 'reasoning'
      && !(item.trajectory_kind === 'child' && item.trajectory_attribution === 'verified')
    ))
    .filter((item) => item.event_type !== 'message' || (
      item.trajectory_kind === 'child'
      && item.trajectory_attribution === 'verified'
    ))
    .filter((item) => !(
      item.event_type === 'progress'
      && item.metadata?.step === 'agent_run'
      && item.status === 'completed'
    ))
    .map((item) => ({
      id: `activity-${item.id}`,
      text: item.summary,
      timestamp: item.created_at,
      turn_id: item.turn_id,
      subagent_id: item.trajectory_kind === 'child'
        && item.trajectory_attribution === 'verified'
        ? item.trajectory_id
        : item.subagent_id,
      trajectory_id: item.trajectory_id,
      parent_turn_id: item.parent_turn_id,
      trajectory_kind: item.trajectory_kind,
      trajectory_attribution: item.trajectory_attribution,
      trajectory_label: item.trajectory_label,
      status: item.status,
      tool_name: item.metadata?.tool_name,
      error: item.event_type === 'error',
    })), [activity, hasActivityProjection, providerMainThoughts.length, showReasoning]);
  // Activity is the source for the shared pill whenever the adapter supplies
  // a projection (including an empty one). The omitted prop preserves the
  // standalone component's legacy thoughts-only behavior.
  const visibleThoughts = hasActivityProjection
    ? [...normalizedActivity, ...(showReasoning ? thoughts : [])]
    : thoughts;

  const outcomeStatus = turn?.outcome_status || (() => {
    const latest = [...(Array.isArray(activity) ? activity : [])].reverse().find((item) => item);
    if (!latest) return null;
    if (latest.event_type === 'checkpoint' || latest.status === 'awaiting_input') return 'awaiting_input';
    if (latest.event_type === 'error' || latest.status === 'failed') return 'failed';
    if (latest.status === 'cancelled' || latest.status === 'stopped') return 'stopped';
    if (latest.event_type === 'progress' && latest.metadata?.step === 'agent_run' && latest.status === 'completed') return 'completed';
    return null;
  })();

  const subagentIds = useMemo(() => {
    const ids = new Set();
    visibleThoughts.forEach((t) => {
      if (t.subagent_id) ids.add(t.subagent_id);
    });
    return Array.from(ids);
  }, [visibleThoughts]);

  const hasConciseMainReasoningState = hasActivityProjection
    && !showReasoning
    && activity.some((item) => (
      item.event_type === 'reasoning'
      && !(item.trajectory_kind === 'child' && item.trajectory_attribution === 'verified')
    ));
  if (visibleThoughts.length === 0 && !hasConciseMainReasoningState) return null;

  const mainThoughts = visibleThoughts.filter((thought) => !thought.subagent_id);
  const mainTrajectory = mainThoughts.find((thought) => thought.trajectory_id) || {};
  const mainActivity = (Array.isArray(activity) ? activity : []).filter((item) => !(
    item.trajectory_kind === 'child' && item.trajectory_attribution === 'verified'
  ));
  const mainRunningLabel = deriveRunningReasoningLabel(mainActivity);
  const mainTurnId = mainThoughts[0]?.turn_id || mainActivity[0]?.turn_id || turn?.id;
  const showMainPill = mainThoughts.length > 0 || hasConciseMainReasoningState;

  return (
    <div className="grouped-reasoning">
      {/* Main agent thoughts */}
      {showMainPill && (
        <div
          data-testid="reasoning-pill"
          data-turn-id={mainTurnId || undefined}
          data-streaming={isStreaming ? 'true' : 'false'}
          data-trajectory-id={mainTrajectory.trajectory_id || undefined}
          data-parent-turn-id={mainTrajectory.parent_turn_id || undefined}
          data-trajectory-kind={mainTrajectory.trajectory_kind || undefined}
          data-attribution={mainTrajectory.trajectory_attribution || undefined}
        >
          <ReasoningAccordion
            thoughts={visibleThoughts}
            subagentId={null}
            turnId={mainTurnId}
            isStreaming={isStreaming}
            outcomeStatus={outcomeStatus}
            runningLabel={mainRunningLabel}
            forceVisible={hasConciseMainReasoningState}
            startedAt={turn?.started_at}
            completedAt={turn?.completed_at}
            onCitationClick={onCitationClick}
            onInspectSubagent={onInspectSubagent}
          />
        </div>
      )}

      {/* Subagent groups */}
      {subagentIds.map((id) => {
        const childThoughts = visibleThoughts.filter((thought) => thought.subagent_id === id);
        const trajectory = childThoughts.find((thought) => thought.trajectory_id) || {};
        const childTurnId = childThoughts[0]?.turn_id || turn?.id;
        return (
          <div
            key={id}
            data-testid="reasoning-pill"
            data-turn-id={childTurnId || undefined}
            data-streaming={isStreaming ? 'true' : 'false'}
            data-trajectory-id={trajectory.trajectory_id || undefined}
            data-parent-turn-id={trajectory.parent_turn_id || undefined}
            data-trajectory-kind={trajectory.trajectory_kind || undefined}
            data-attribution={trajectory.trajectory_attribution || undefined}
          >
            <ReasoningAccordion
              thoughts={visibleThoughts}
              subagentId={id}
              turnId={childTurnId}
              isStreaming={isStreaming}
              outcomeStatus={outcomeStatus}
              startedAt={turn?.started_at}
              completedAt={turn?.completed_at}
              onCitationClick={onCitationClick}
              onInspectSubagent={onInspectSubagent}
            />
          </div>
        );
      })}
    </div>
  );
}
