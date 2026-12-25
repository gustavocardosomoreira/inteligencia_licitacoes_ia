import React from 'react';
import { Button, Stack, TextField } from '@mui/material';
import { ReferentialSourcesEditor } from './ReferentialSourcesEditor';
import { ReferentialItemsEditor } from './ReferentialItemsEditor';
import { baseItems, completeDescription, structuredConflicts } from '../../store/referentialEditItems';
import { useReferentialEditStore } from '../../store/referentialEditStore';

export function WorkspaceReferentialEdit({ workspaceId, session, onConfirmed }) {
  const { begin, cancel, setDescription, confirm, retryRefresh, readLatest, adoptLatest } = useReferentialEditStore.getState();
  if (session.status === 'loading') return <p role="status">Carregando base de edição…</p>;
  if (session.status === 'load-error') return <section>
    <p role="alert">{session.error}</p>
    <Button onClick={() => { cancel(workspaceId); void begin(workspaceId); }}>Tentar novamente</Button>
    <Button onClick={() => cancel(workspaceId)}>Cancelar edição</Button>
  </section>;
  if (session.status === 'confirmed') return <section>
    <p role="status">Revisão {session.result.revision_id} {session.result.changed ? 'confirmada' : 'mantida'}.</p>
    {session.error && <><p role="alert">{session.error}</p>
      <Button onClick={() => retryRefresh(workspaceId, onConfirmed)}>Atualizar consulta</Button></>}
  </section>;
  const saving = session.status === 'saving';
  const conflicts = structuredConflicts(session);
  const overlapping = conflicts.items || conflicts.sources;
  const conflict = session.status === 'conflict';
  return <Stack component="form" spacing={2} onSubmit={event => { event.preventDefault(); void confirm(workspaceId, onConfirmed); }}>
    <p>Base de edição: {session.base.base_revision}</p>
    <small>As alterações ficam apenas nesta sessão. Fechar ou recarregar a página descarta as edições não confirmadas.</small>
    {session.base.legacy_pending && <p role="alert">Há uma edição legada pendente. A confirmação está bloqueada até sua resolução explícita.</p>}
    <TextField label="Objeto / necessidade" multiline minRows={3} fullWidth autoFocus
      value={session.description} disabled={saving || session.loadingLatest} onChange={event => setDescription(workspaceId, event.target.value)} />
    {session.description !== session.base.descricao_necessidade && <p>Objeto anterior: {session.base.descricao_necessidade}</p>}
    {session.base.criterios.entry_reference?.source_hashes && <ReferentialSourcesEditor workspaceId={workspaceId} session={session} disabled={saving || conflict} />}
    {Array.isArray(baseItems(session.base)) && <ReferentialItemsEditor workspaceId={workspaceId} rows={session.items ?? baseItems(session.base)} disabled={saving || conflict} />}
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
          <ul>{(baseItems(session.latest) || []).map(row => <li key={row.item_key}>{row.numero} — {completeDescription(row)} · {row.unidade || '—'} · {row.quantidade ?? '—'}{row.incluir_na_pesquisa === false ? ' · Fora da pesquisa' : ''}</li>)}</ul>
          {session.latest.criterios.entry_reference?.selected_source_ids && <p>Fontes vigentes: {session.latest.criterios.entry_reference.selected_source_ids.map(id => session.sourceCatalog?.sources?.find(source => source.source_id === id)?.name || id).join(', ') || 'Nenhuma'}</p>}
          {conflicts.items && !conflicts.sources && session.selectedSources !== undefined && <Button type="button" onClick={() => adoptLatest(workspaceId, 'items')}>Descartar apenas alterações locais de itens</Button>}
          {conflicts.sources && !conflicts.items && session.items && <Button type="button" onClick={() => adoptLatest(workspaceId, 'sources')}>Descartar apenas alterações locais de fontes</Button>}
          <Button type="button" onClick={() => adoptLatest(workspaceId, true)}>Descartar alterações locais de itens e fontes e usar base vigente</Button>
        </>}
        <Button disabled={overlapping} onClick={() => adoptLatest(workspaceId)}>Usar revisão vigente como base</Button>
      </>}
    </section>}
    <Stack direction="row" spacing={1} justifyContent="flex-end">
      <Button disabled={saving} onClick={() => cancel(workspaceId)}>Cancelar edição</Button>
      <Button type="submit" variant="contained" disabled={saving || conflict || session.sourceCatalog?.status === 'loading' || !session.description.trim() || Boolean(session.base.legacy_pending)}>
        {saving ? 'Confirmando…' : 'Confirmar revisão'}
      </Button>
    </Stack>
  </Stack>;
}
