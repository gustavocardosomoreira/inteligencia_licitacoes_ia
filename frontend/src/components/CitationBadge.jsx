import React from 'react';

/**
 * CitationBadge — Clickable source citation badge.
 *
 * Renders citation references like [edital.pdf, p.12] or [ata__101]
 * as clickable badges that can open the referenced document.
 */
export default function CitationBadge({ citation, onClick }) {
  if (!citation) return null;

  const handleClick = (e) => {
    e.preventDefault();
    if (onClick) onClick(citation);
  };

  return (
    <span
      className="citation-badge"
      onClick={handleClick}
      role="button"
      tabIndex={0}
      onKeyDown={(e) => e.key === 'Enter' && handleClick(e)}
      title={`Abrir: ${citation}`}
    >
      <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
        <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" />
        <polyline points="14 2 14 8 20 8" />
      </svg>
      <span>{citation}</span>
    </span>
  );
}