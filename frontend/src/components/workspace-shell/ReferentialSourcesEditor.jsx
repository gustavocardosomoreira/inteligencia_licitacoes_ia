import React, { useEffect } from 'react';
import { Button } from '@mui/material';
import { InlineDiff } from './ReferentialDiffView.jsx';
import { useReferentialEditStore } from '../../store/referentialEditStore';

export function ReferentialSourcesEditor({ workspaceId, session, disabled, comparison }) {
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
    {catalog?.status === 'ready' && comparison && <div role="region" aria-label="Alterações das fontes referenciais">
      {comparison.rows.length ? <ul className="referential-diff-sources">
        {comparison.rows.map(source => <li key={source.source_id}>
          <InlineDiff before={source.before ? source.name : ''} after={source.after ? source.name : ''} />
          {source.before !== source.after && <small> · {source.after ? 'Fonte incluída' : 'Fonte retirada'}</small>}
        </li>)}
      </ul> : <p>Nenhuma fonte selecionada.</p>}
    </div>}
    {catalog?.status === 'ready' && !comparison && (catalog.sources.length ? <div className="workspace-reference-source-edit">
      {catalog.sources.map(source => <label key={source.source_id}>
        <input type="checkbox" checked={session.selectedSources?.includes(source.source_id) ?? source.selected} disabled={disabled}
          onChange={() => toggleSource(workspaceId, source.source_id)} /> {source.name}
      </label>)}
    </div> : <p>Nenhuma fonte referencial disponível para seleção.</p>)}
  </section>;
}
