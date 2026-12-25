import React from 'react';
import { itemText, wordDiff } from './referentialDiff.js';

export function InlineDiff({ before, after, words = false }) {
  if (before === after) return <span className="referential-diff-same">{after}</span>;
  const parts = words ? wordDiff(before, after) : [{ kind: 'old', text: before }, { kind: 'new', text: after }].filter(part => part.text);
  return <span role="group" aria-label={`Anterior: ${before || 'ausente'}. Atual: ${after || 'ausente'}.`}
    className={`referential-diff-inline${words ? ' referential-diff-words' : ''}`}>
    {parts.map((part, index) => part.kind === 'old' ? <del key={index}>{part.text}</del>
      : part.kind === 'new' ? <ins key={index}>{part.text}</ins> : <span key={index}>{part.text}</span>)}
  </span>;
}

export function ItemDiff({ row, field }) {
  return <InlineDiff before={itemText(row.before, field)} after={itemText(row.after, field)} words={field === 'descricao'} />;
}

export function DiffToggle({ count, shown, onToggle }) {
  if (!count) return null;
  const title = `${count} ${count === 1 ? 'alteração' : 'alterações'}`;
  return <button type="button" className="referential-diff-toggle" aria-pressed={shown} aria-label={`${title} · ${shown ? 'Ocultar' : 'Mostrar'} alterações`} onClick={onToggle}>
    {shown ? <><span className="referential-diff-minus" aria-hidden="true">−</span><span className="referential-diff-plus" aria-hidden="true">+ {title}</span></> : <span>{title}</span>}
    <span className="referential-diff-toggle-action">· {shown ? 'Ocultar' : 'Mostrar'}</span>
  </button>;
}

export function ItemDescriptionDiff({ row }) {
  const item = row.after || row.before;
  return <div className="workspace-reference-grid-description">
    <ItemDiff row={row} field="descricao" />
    {!row.before && <small>Item incluído</small>}
    {!row.after && <small>Item removido</small>}
    {item.base_oficial?.sistema && <small>Base oficial: {item.base_oficial.sistema} · {item.base_oficial.codigo}</small>}
    {item.confirmacao_excepcional && <small>Inclusão excepcional confirmada</small>}
  </div>;
}
