import React, { useLayoutEffect, useRef } from 'react';
import { Pencil } from 'lucide-react';

export function AnalysisCriteriaList({ text }) {
  const lines = typeof text === 'string' ? text.split(/\r?\n/).filter(line => line.trim()) : [];
  return <ul>{lines.map((line, index) => <li key={index}>{line}</li>)}</ul>;
}

export function WorkspaceAnalysisCriteria({ criteria, activeRevision, focusOnOpen = false }) {
  const { current, draft, conflict, loadError, saveError, saving, reload, edit, save,
    updateDraft, useCurrentVersion, cancel } = criteria;
  const section = useRef(null);
  const input = useRef(null);
  const editButton = useRef(null);
  const wasEditing = useRef(false);
  const editing = draft !== null;
  const needsReview = current?.referential_revision && activeRevision && current.referential_revision !== activeRevision;

  useLayoutEffect(() => {
    if (editing) input.current?.focus();
    if (!editing && wasEditing.current) editButton.current?.focus();
    wasEditing.current = editing;
  }, [editing]);

  useLayoutEffect(() => {
    if (focusOnOpen) section.current?.focus();
  }, [focusOnOpen]);

  return (
    <section ref={section} tabIndex={focusOnOpen ? -1 : undefined} className="workspace-analysis-criteria" aria-label="Critérios de análise">
      {loadError && <p role="alert">{loadError}</p>}
      {!current && (loadError
        ? <button type="button" className="workspace-rail-action" onClick={reload}>Recarregar critérios</button>
        : <p role="status">Carregando critérios…</p>)}
      {current && <>
        {needsReview && <p className="workspace-research-note">Confira estes critérios antes de aplicá-los ao referencial vigente.</p>}
        {(!editing || conflict) && (current.text.trim()
          ? <AnalysisCriteriaList text={current.text} />
          : conflict && <p>Nenhum critério de análise vigente.</p>)}
        {!editing ? (
          <div className="workspace-analysis-criteria-actions">
            <button ref={editButton} type="button" className="workspace-rail-action" onClick={edit}
              data-criteria-focus={current.text.trim() ? undefined : ''}>
              <Pencil size={14} aria-hidden="true" /> {current.text.trim() ? 'Editar critérios' : 'Adicionar critérios de análise'}
            </button>
            {loadError && <button type="button" className="workspace-rail-action" onClick={reload}>Recarregar critérios</button>}
          </div>
        ) : (
          <form className="workspace-analysis-criteria-form" onSubmit={save}>
            {saveError && <p role="alert">{saveError}</p>}
            {conflict && <>
              <p role="alert">Os critérios mudaram. Confira o texto vigente acima antes de salvar seu rascunho.</p>
              <button type="button" className="workspace-rail-action" onClick={useCurrentVersion}>Usar versão vigente como base</button>
            </>}
            <label>
              Texto dos critérios
              <textarea
                ref={input}
                className="workspace-analysis-criteria-input"
                rows={5}
                maxLength={1200}
                value={draft.text}
                disabled={saving}
                onChange={event => updateDraft(event.target.value)}
              />
            </label>
            <div className="workspace-analysis-criteria-actions">
              <button type="submit" className="workspace-rail-action" disabled={saving || conflict}>{saving ? 'Salvando…' : 'Salvar critérios'}</button>
              <button type="button" className="workspace-rail-action" disabled={saving || !draft.text} onClick={() => updateDraft('')}>Limpar texto</button>
              <button type="button" className="workspace-rail-action" disabled={saving} onClick={cancel}>Cancelar</button>
            </div>
          </form>
        )}
      </>}
    </section>
  );
}
