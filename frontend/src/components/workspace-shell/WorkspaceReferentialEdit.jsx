import React, { useState } from 'react';
import { Button, TextareaAutosize } from '@mui/material';
import { ReferentialSourcesEditor } from './ReferentialSourcesEditor';
import { ReferentialItemsEditor } from './ReferentialItemsEditor';
import { baseItems, completeDescription, itemParticipates, structuredConflicts } from '../../store/referentialEditItems';
import { compareItems, compareSources } from './referentialDiff.js';
import { InlineDiff } from './ReferentialDiffView.jsx';
import { ReferentialTitle } from './ReferentialPresentation';
import { useReferentialEditStore } from '../../store/referentialEditStore';

export function WorkspaceReferentialEdit({ workspaceId, session, onConfirmed, titleTarget, fallbackTitle, mode }) {
  const [shownBase, setShownBase] = useState(() => session.maestroOrigin ? session.base?.base_revision : null);
  const { begin, cancel, setDescription, confirm, retryRefresh, readLatest, adoptLatest } = useReferentialEditStore.getState();
  if (session.status === 'loading') return <><ReferentialTitle target={titleTarget}><h2 className="workspace-reference-heading-text">{fallbackTitle}</h2></ReferentialTitle><p role="status">Carregando base de edição…</p></>;
  if (session.status === 'load-error') return <section><ReferentialTitle target={titleTarget}><h2 className="workspace-reference-heading-text">{fallbackTitle}</h2></ReferentialTitle>
    <p role="alert">{session.error}</p>
    <Button onClick={() => { cancel(workspaceId); void begin(workspaceId); }}>Tentar novamente</Button>
    <Button onClick={() => cancel(workspaceId)}>Cancelar edição</Button>
  </section>;
  if (session.status === 'confirmed') return <section><ReferentialTitle target={titleTarget}><h2 className="workspace-reference-heading-text">{session.description || fallbackTitle}</h2></ReferentialTitle>
    <p role="status">{session.result.changed ? 'Revisão confirmada.' : 'Referencial mantido.'}</p>
    {session.error && <><p role="alert">{session.error}</p>
      <Button onClick={() => retryRefresh(workspaceId, onConfirmed)}>Atualizar consulta</Button></>}
  </section>;
  const saving = session.status === 'saving';
  const conflicts = structuredConflicts(session);
  const overlapping = conflicts.items || conflicts.sources;
  const conflict = session.status === 'conflict';
  const items = baseItems(session.base);
  const itemDiff = compareItems(items, session.items ?? items);
  const sourceDiff = compareSources(session.sourceCatalog?.sources, session.selectedSources);
  const count = itemDiff.count + sourceDiff.count + Number(session.description.trim() !== session.base.descricao_necessidade.trim());
  const comparing = shownBase === session.base.base_revision && count > 0 && !conflict;
  // After rebasing, a retained source selection must be compared against the new
  // authorized catalog, not silently sent while the new catalog is unavailable.
  const sourceReviewPending = session.selectedSources !== undefined && session.sourceCatalog?.status !== 'ready';
  const proposedItems = session.items ?? items;
  const noActiveItems = mode !== 'benchmarking' && Boolean((items?.length || proposedItems?.length)
    && !proposedItems.some(itemParticipates));
  const missingUnit = mode !== 'benchmarking' && Boolean(session.items?.some(row => itemParticipates(row) && !row.unidade?.trim()));
  const blocked = saving || conflict || sourceReviewPending || session.sourceCatalog?.status === 'loading'
    || !session.description.trim() || Boolean(session.base.projection_conflict) || noActiveItems || missingUnit;
  const reviewRequired = count > 0 && !comparing && !conflict && !session.base.projection_conflict;
  const submit = async event => {
    event.preventDefault();
    if (blocked) return;
    if (reviewRequired) {
      setShownBase(session.base.base_revision);
      return;
    }
    await confirm(workspaceId, onConfirmed);
    const current = useReferentialEditStore.getState().sessions[workspaceId];
    // Show editable fields again if validation or a network error requires correction.
    if (current?.status === 'editing' && current.error) setShownBase(null);
  };
  const actions = <>
    <button type="button" className="workspace-reference-button" disabled={saving} onClick={() => comparing ? setShownBase(null) : cancel(workspaceId)}>{comparing ? 'Voltar à edição' : 'Cancelar'}</button>
    <button type="submit" className="workspace-reference-button workspace-reference-button-primary" disabled={blocked}>
      {saving ? 'Salvando…' : comparing ? 'Confirmar' : 'Salvar'}
    </button>
  </>;
  const heading = comparing ? <section aria-label="Objeto / necessidade — alterações" className="workspace-reference-heading-text"><InlineDiff before={session.base.descricao_necessidade} after={session.description.trim()} words /></section>
    : <TextareaAutosize className="workspace-reference-heading-input" aria-label="Objeto / necessidade" minRows={1} maxRows={6} autoFocus
      value={session.description} disabled={saving || session.loadingLatest} onChange={event => setDescription(workspaceId, event.target.value)} />;
  return <form className="workspace-research workspace-reference-edit" onSubmit={submit}>
    <ReferentialTitle target={titleTarget}>{heading}</ReferentialTitle>
    {session.base.projection_conflict && <p role="alert">O referencial confirmado e a projeção do Workspace estão divergentes. A confirmação está bloqueada. Solicite a verificação da integridade dos dados.</p>}
    {noActiveItems && <p role="alert">Mantenha pelo menos um item ativo.</p>}
    {missingUnit && <p role="alert">Informe a unidade dos itens ativos em Pesquisa de Preços.</p>}
    {session.base.criterios.entry_reference?.source_hashes && <ReferentialSourcesEditor workspaceId={workspaceId} session={session} comparison={comparing ? sourceDiff : null} disabled={saving || conflict} />}
    {Array.isArray(items) ? <ReferentialItemsEditor workspaceId={workspaceId} rows={session.items ?? items} baseRows={items} comparison={comparing ? itemDiff : null} disabled={saving || conflict} actions={actions} />
      : <div className="workspace-reference-toolbar-actions workspace-reference-toolbar-standalone">{actions}</div>}
    {session.error && <p role="alert">{session.error}</p>}
    {conflict && <section aria-label="Conflito de revisão">
      {session.loadingLatest && <p role="status">Consultando revisão vigente…</p>}
      {session.latestError && <><p role="alert">{session.latestError}</p>
        <Button onClick={() => readLatest(workspaceId)}>Consultar revisão vigente</Button></>}
      {session.latest && <>
        <p>Objeto vigente ({session.latest.base_revision}): {session.latest.descricao_necessidade}</p>
        <p>Confira sua proposta antes de escolher a nova base. A revisão vigente não será alterada nesta etapa.</p>
        {overlapping && <>
          <p>Os itens ou as fontes também mudaram na revisão vigente. Suas alterações continuam preservadas.</p>
          <h4>Itens vigentes</h4>
          <ul>{(baseItems(session.latest) || []).map(row => <li key={row.item_key}>{row.numero} — {completeDescription(row)} · {row.unidade || '—'} · {row.quantidade ?? '—'}{!itemParticipates(row) ? ' · Fora da pesquisa' : ''}</li>)}</ul>
          {session.latest.criterios.entry_reference?.selected_source_ids && <p>Fontes vigentes: {session.latest.criterios.entry_reference.selected_source_ids.map(id => session.sourceCatalog?.sources?.find(source => source.source_id === id)?.name || id).join(', ') || 'Nenhuma'}</p>}
          {conflicts.items && !conflicts.sources && session.selectedSources !== undefined && <Button type="button" onClick={() => adoptLatest(workspaceId, 'items')}>Descartar apenas alterações locais de itens</Button>}
          {conflicts.sources && !conflicts.items && session.items && <Button type="button" onClick={() => adoptLatest(workspaceId, 'sources')}>Descartar apenas alterações locais de fontes</Button>}
          <Button type="button" onClick={() => adoptLatest(workspaceId, true)}>Descartar alterações locais de itens e fontes e usar base vigente</Button>
        </>}
        <Button disabled={overlapping} onClick={() => adoptLatest(workspaceId)}>Usar revisão vigente como base</Button>
      </>}
    </section>}
  </form>;
}
