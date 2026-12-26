import { useEffect, useRef, useState } from 'react';
import { API_BASE } from '../../config/api';
import { compareItems, compareSources } from './referentialDiff.js';

function validItems(rows) {
  return Array.isArray(rows) && rows.every(row => typeof row?.item_key === 'string' && row.item_key.length > 0)
    && new Set(rows.map(row => row.item_key)).size === rows.length;
}

// Load history only on explicit request. The visible projection is the anchor;
// a newer revision returned while loading must not change the compared pair.
export function useConfirmedReferentialDiff(workspaceId, projection, requestedRevision = null) {
  const key = projection && String(projection.workspace_id) === String(workspaceId) ? JSON.stringify([workspaceId, projection.referential_revision]) : null;
  const [state, setState] = useState(null);
  const request = useRef(null);
  useEffect(() => () => request.current?.abort(), [key]);
  const current = key && state?.key === key ? state : null;
  const toggle = async () => {
    if (!key || current?.status === 'loading') return;
    if (current?.status === 'ready') {
      setState({ ...current, shown: !current.shown });
      return;
    }
    request.current?.abort();
    const controller = new AbortController();
    request.current = controller;
    setState({ key, status: 'loading' });
    const prefix = `${API_BASE}/workspace/${encodeURIComponent(workspaceId)}`;
    try {
      const response = await fetch(`${prefix}/referential-revisions`, { signal: controller.signal, cache: 'no-store' });
      if (!response.ok) throw new Error();
      const history = await response.json();
      if (!Array.isArray(history) || history.some(row => !Number.isInteger(row?.sequence) || typeof row.revision_id !== 'string' || !row.criterios)) throw new Error();
      if (new Set(history.map(row => row.sequence)).size !== history.length || new Set(history.map(row => row.revision_id)).size !== history.length) throw new Error();
      const active = history.find(row => row.revision_id === projection.referential_revision);
      if (!active) throw new Error();
      const previous = history.filter(row => row.sequence < active.sequence).sort((a, b) => b.sequence - a.sequence)[0];
      if (!previous) {
        if (!controller.signal.aborted) setState({ key, status: 'empty' });
        return;
      }
      const oldReference = previous.criterios.entry_reference;
      const newReference = projection.entry_reference;
      const sourceBinding = active.criterios.entry_reference || {};
      const oldRows = oldReference == null ? [] : oldReference.itens;
      if (!validItems(oldRows) || !validItems(newReference.itens)) throw new Error();
      const items = compareItems(oldRows, newReference.itens);
      const before = previous.descricao_necessidade || previous.criterios.objeto || '';
      const after = projection.descricao_necessidade || active.descricao_necessidade || projection.objeto || '';
      let sources = null;
      let sourcesUnavailable = false;
      // Only selections backed by the same archived, hash-bound sources are
      // comparable. Never infer a historical selection from an import file.
      if (oldReference?.source_hashes && sourceBinding.source_hashes) {
        try {
          const catalogResponse = await fetch(`${prefix}/referential-edit/sources${requestedRevision ? `?referential_revision=${encodeURIComponent(requestedRevision)}` : ''}`, { signal: controller.signal, cache: 'no-store' });
          if (!catalogResponse.ok) throw new Error();
          const catalog = await catalogResponse.json();
          if (catalog.referential_revision !== projection.referential_revision || !Array.isArray(catalog.sources)
            || new Set(catalog.sources.map(source => source?.source_id)).size !== catalog.sources.length
            || catalog.sources.some(source => typeof source.source_id !== 'string' || typeof source.name !== 'string'
              || typeof source.selected !== 'boolean' || sourceBinding.source_hashes[source.source_id] !== source.sha256
              || oldReference.source_hashes[source.source_id] !== source.sha256)) throw new Error();
          const priorIds = oldReference.selected_source_ids ?? catalog.sources.map(source => source.source_id);
          if (!Array.isArray(priorIds) || priorIds.some(id => !catalog.sources.some(source => source.source_id === id))) throw new Error();
          const currentIds = catalog.sources.filter(source => source.selected).map(source => source.source_id);
          const expectedIds = sourceBinding.selected_source_ids ?? catalog.sources.map(source => source.source_id);
          if (!Array.isArray(expectedIds) || expectedIds.length !== currentIds.length || expectedIds.some(id => !currentIds.includes(id))) throw new Error();
          const projectedIds = (projection.sources || []).map(source => source.source_id);
          if (currentIds.length !== projectedIds.length || currentIds.some(id => !projectedIds.includes(id))) throw new Error();
          const oldCatalog = catalog.sources.map(source => ({ ...source, selected: priorIds.includes(source.source_id) }));
          sources = compareSources(oldCatalog, currentIds);
        } catch {
          sourcesUnavailable = true;
        }
      } else if (oldReference?.source_hashes || sourceBinding.source_hashes || oldReference?.selected_source_ids || sourceBinding.selected_source_ids) {
        sourcesUnavailable = true;
      }
      if (!controller.signal.aborted) setState({ key, status: 'ready', shown: true, previousRevision: previous.revision_id,
        before, after, items, sources, sourcesUnavailable, count: items.count + (sources?.count || 0) + Number(before !== after) });
    } catch {
      if (!controller.signal.aborted) setState({ key, status: 'error' });
    }
  };
  return { comparison: current, toggle };
}
