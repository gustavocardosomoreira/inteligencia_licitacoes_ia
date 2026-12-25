import React, { useEffect } from 'react';
import { Button } from '@mui/material';
import { useReferentialEditStore } from '../../store/referentialEditStore';

export function ReferentialSourcesEditor({ workspaceId, session, disabled }) {
  const readSources = useReferentialEditStore(state => state.readSources);
  const toggleSource = useReferentialEditStore(state => state.toggleSource);
  const catalog = session.sourceCatalog;
  useEffect(() => {
    if (!catalog && !disabled) void readSources(workspaceId);
  }, [catalog, disabled, readSources, workspaceId]);
  return <section aria-label="Editar fontes referenciais">
    <h3>Arquivos referenciais</h3>
    {(!catalog || catalog.status === 'loading') && <p role="status">Consultando fontes disponíveis…</p>}
    {catalog?.status === 'error' && <div role="alert">{catalog.error} <Button type="button" disabled={disabled} onClick={() => readSources(workspaceId)}>Tentar consultar fontes novamente</Button></div>}
    {catalog?.status === 'ready' && (catalog.sources.length ? <div className="workspace-reference-source-edit">
      {catalog.sources.map(source => <label key={source.source_id}>
        <input type="checkbox" checked={session.selectedSources?.includes(source.source_id) ?? source.selected} disabled={disabled}
          onChange={() => toggleSource(workspaceId, source.source_id)} /> {source.name}
      </label>)}
    </div> : <p>Nenhuma fonte referencial disponível para seleção.</p>)}
  </section>;
}
