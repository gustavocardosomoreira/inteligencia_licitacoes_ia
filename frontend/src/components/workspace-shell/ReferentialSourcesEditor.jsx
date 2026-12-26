import React, { useEffect, useRef, useState } from 'react';
import { Plus } from 'lucide-react';
import { InlineDiff } from './ReferentialDiffView.jsx';
import { ReferentialFileChip } from './ReferentialPresentation';
import { useReferentialEditStore } from '../../store/referentialEditStore';

export function ReferentialSourcesEditor({ workspaceId, session, disabled, comparison }) {
  const readSources = useReferentialEditStore(state => state.readSources);
  const toggleSource = useReferentialEditStore(state => state.toggleSource);
  const catalog = session.sourceCatalog;
  const [open, setOpen] = useState(false);
  const picker = useRef(null);
  const trigger = useRef(null);
  useEffect(() => {
    if (!catalog && !disabled) void readSources(workspaceId);
  }, [catalog, disabled, readSources, workspaceId]);
  useEffect(() => {
    if (!open) return;
    const outside = event => { if (!picker.current?.contains(event.target)) setOpen(false); };
    document.addEventListener('click', outside);
    return () => document.removeEventListener('click', outside);
  }, [open]);
  useEffect(() => { if (comparison || disabled || catalog?.status !== 'ready') setOpen(false); }, [comparison, disabled, catalog?.status]);
  const selected = source => session.selectedSources?.includes(source.source_id) ?? source.selected;
  return <section className="workspace-research-files" aria-label={comparison ? 'Alterações das fontes referenciais' : 'Editar fontes referenciais'}>
    <h3 className="workspace-reference-label">Arquivos referenciais</h3>
    {(!catalog || catalog.status === 'loading') && <small role="status">Consultando fontes disponíveis…</small>}
    {catalog?.status === 'error' && <div role="alert">{catalog.error} <button type="button" className="workspace-reference-button" disabled={disabled} onClick={() => readSources(workspaceId)}>Tentar consultar fontes novamente</button></div>}
    {catalog?.status === 'ready' && comparison && (comparison.rows.length ? <ul className="workspace-research-sources">
      {comparison.rows.map(source => <li key={source.source_id}>
        <ReferentialFileChip name={source.name}><InlineDiff before={source.before ? source.name : ''} after={source.after ? source.name : ''} /></ReferentialFileChip>
        {source.before !== source.after && <small className="workspace-reference-sr-only">{source.after ? 'Fonte incluída' : 'Fonte retirada'}</small>}
      </li>)}
    </ul> : <small>Nenhuma fonte selecionada.</small>)}
    {catalog?.status === 'ready' && !comparison && (catalog.sources.length ? <>
      <ul className="workspace-research-sources">{catalog.sources.filter(selected).map(source => <li key={source.source_id}>
        <ReferentialFileChip name={source.name} disabled={disabled} onRemove={() => toggleSource(workspaceId, source.source_id)} />
      </li>)}</ul>
      <div className="workspace-reference-source-picker" ref={picker} onKeyDown={event => {
        if (event.key === 'Escape' && open) { event.stopPropagation(); setOpen(false); trigger.current?.focus(); }
      }}>
        <button ref={trigger} type="button" className="workspace-reference-button" aria-label="Adicionar fontes referenciais" aria-expanded={open} disabled={disabled} onClick={() => setOpen(value => !value)}><Plus size={14} aria-hidden="true" /> Adicionar</button>
        {open && <div className="workspace-reference-source-menu" role="group" aria-label="Selecionar arquivos referenciais">
          {catalog.sources.map(source => <label key={source.source_id}>
            <input type="checkbox" checked={selected(source)} disabled={disabled} onChange={() => toggleSource(workspaceId, source.source_id)} /> {source.name}
          </label>)}
        </div>}
      </div>
    </> : <small>Nenhuma fonte referencial disponível para seleção.</small>)}
  </section>;
}
