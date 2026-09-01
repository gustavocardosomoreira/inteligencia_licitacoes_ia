import React, { useMemo } from 'react';
import CitationBadge from './CitationBadge';

/**
 * ThoughtBubble — Renders a single agent thought.
 *
 * Features:
 * - Relative timestamp
 * - Subagent attribution
 * - Markdown content (basic rendering without react-markdown dependency)
 * - Source citations as clickable badges
 * - Tool call context
 */
export default function ThoughtBubble({ thought, onCitationClick }) {
  // Hooks must be called before the empty-state return, otherwise a later
  // thought for this component changes the hook order.
  const { text, timestamp, subagent_id, tool_name, error } = thought || {};

  const relativeTime = useMemo(() => {
    if (!timestamp) return '';
    const now = Date.now();
    const diff = now - new Date(timestamp).getTime();
    if (diff < 1000) return 'agora';
    if (diff < 60_000) return `${Math.floor(diff / 1000)}s atrás`;
    if (diff < 3_600_000) return `${Math.floor(diff / 60_000)}m atrás`;
    return `${Math.floor(diff / 3_600_000)}h atrás`;
  }, [timestamp]);

  // Extract citations from text: [filename, p.N] or [source__id]
  const citations = useMemo(() => {
    if (!text) return [];
    const regex = /\[([^\]]+(?:,\s*p\.?\d+)?)\]/g;
    const matches = [];
    let m;
    while ((m = regex.exec(text)) !== null) {
      matches.push(m[1]);
    }
    return matches;
  }, [text]);

  if (!thought) return null;

  // Basic markdown rendering (no dependency)
  const renderMarkdown = (content) => {
    if (!content) return null;

    const lines = content.split('\n');
    return lines.map((line, i) => {
      // Bold
      let processed = line.replace(/\*\*(.*?)\*\*/g, '<strong>$1</strong>');
      // Inline code
      processed = processed.replace(/`([^`]+)`/g, '<code>$1</code>');
      // Blockquote
      if (processed.startsWith('> ')) {
        return <blockquote key={i} dangerouslySetInnerHTML={{ __html: processed.slice(2) }} />;
      }
      // List items
      if (processed.match(/^[-*]\s/)) {
        return <li key={i} dangerouslySetInnerHTML={{ __html: processed.replace(/^[-*]\s/, '') }} />;
      }
      // Regular paragraph
      return <p key={i} dangerouslySetInnerHTML={{ __html: processed }} />;
    });
  };

  const bubbleClass = error ? 'thought-bubble thought-bubble--error' : 'thought-bubble';

  return (
    <div
      className={bubbleClass}
      data-testid="activity-step"
      data-activity-id={thought.id}
      data-tool-name={tool_name || undefined}
    >
      <div className="thought-bubble__header">
        {subagent_id && (
          <span className="thought-bubble__subagent">
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
              <circle cx="12" cy="7" r="4" />
              <path d="M5.5 21a6.5 6.5 0 0 1 13 0" />
            </svg>
            [{subagent_id}]
          </span>
        )}
        {tool_name && (
          <span className="thought-bubble__tool">
            <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
              <path d="M14.7 6.3a1 1 0 0 0 0 1.4l1.6 1.6a1 1 0 0 0 1.4 0l3.77-3.77a6 6 0 0 1-7.94 7.94l-6.91 6.91a2.12 2.12 0 0 1-3-3l6.91-6.91a6 6 0 0 1 7.94-7.94l-3.76 3.76z" />
            </svg>
            {tool_name}
          </span>
        )}
        {relativeTime && (
          <span className="thought-bubble__time">{relativeTime}</span>
        )}
      </div>

      <div className="thought-bubble__content">
        {renderMarkdown(text)}
      </div>

      {citations.length > 0 && (
        <div className="thought-bubble__citations">
          {citations.map((cite, i) => (
            <CitationBadge key={i} citation={cite} onClick={onCitationClick} />
          ))}
        </div>
      )}
    </div>
  );
}
