import { create } from 'zustand';
import { API_BASE } from '../config/api';
import { baseItems, editItem, itemParticipates, prepareMaestroItems, proposalItems, structuredConflicts, rebaseItems } from './referentialEditItems';

const url = (id, path) => `${API_BASE}/workspace/${encodeURIComponent(id)}/${path}`;
const newCommand = () => Array.from(crypto.getRandomValues(new Uint8Array(16)), byte => byte.toString(16).padStart(2, '0')).join('');

async function readContext(id) {
  const response = await fetch(url(id, 'referential-edit'), { cache: 'no-store' });
  if (!response.ok) throw new Error('Não foi possível carregar a base de edição.');
  const context = await response.json();
  if (typeof context?.base_revision !== 'string' || typeof context.descricao_necessidade !== 'string'
      || !context.criterios || typeof context.criterios !== 'object' || Array.isArray(context.criterios)) {
    throw new Error('Base de edição inválida.');
  }
  return context;
}

async function readSourceCatalog(id, baseRevision) {
  const response = await fetch(url(id, 'referential-edit/sources'), { cache: 'no-store' });
  if (!response.ok) throw new Error('Não foi possível consultar as fontes disponíveis.');
  const catalog = await response.json();
  if (catalog.referential_revision !== baseRevision || !Array.isArray(catalog.sources)
    || catalog.sources.some(source => typeof source.source_id !== 'string' || typeof source.name !== 'string' || typeof source.selected !== 'boolean')
    || new Set(catalog.sources.map(source => source.source_id)).size !== catalog.sources.length) {
    throw new Error('As fontes recebidas não correspondem à revisão-base.');
  }
  return catalog.sources;
}

// No persist middleware or browser storage: one local session per Workspace.
export const useReferentialEditStore = create((set, get) => {
  const current = id => get().sessions[id];
  const put = (id, session) => set(state => ({ sessions: { ...state.sessions, [id]: session } }));
  const clear = id => set(state => {
    const sessions = { ...state.sessions };
    delete sessions[id];
    return { sessions };
  });
  const finishRefresh = async (id, session, refresh) => {
    try {
      if (refresh && !await refresh(id)) throw new Error();
      if (current(id) === session) clear(id);
    } catch {
      if (current(id) === session) put(id, { ...session, error: 'Revisão confirmada. Não foi possível atualizar a consulta.' });
    }
  };
  return {
    sessions: {},
    begin: async id => {
      if (current(id)) return;
      const loading = { status: 'loading' };
      put(id, loading);
      try {
        const base = await readContext(id);
        if (current(id) !== loading) return;
        put(id, { status: 'editing', base, description: base.descricao_necessidade, request: null, error: '' });
      } catch (error) {
        if (current(id) === loading) put(id, { status: 'load-error', error: error.message });
      }
    },
    prepareMaestroProposal: async (id, proposal, origin, isCurrent) => {
      // A proposal arriving during another edit may never replace it, even if
      // that edit is still loading. Do not reserve or persist a backend draft.
      if (current(id) || !isCurrent()) return false;
      const base = await readContext(id);
      if (current(id) || !isCurrent() || base.projection_conflict || base.base_revision !== proposal.base_revision) return false;
      if (proposal.descricao_necessidade === undefined && proposal.itens === undefined && proposal.selected_source_ids === undefined) return false;
      const description = proposal.descricao_necessidade?.trim() ?? base.descricao_necessidade;
      if (!description) return false;
      const items = proposal.itens === undefined ? undefined : prepareMaestroItems(baseItems(base), proposal.itens, () => `manual-${newCommand()}`);
      let sourceCatalog, selectedSources;
      if (proposal.selected_source_ids !== undefined) {
        if (!base.criterios.entry_reference?.source_hashes) return false;
        const sources = await readSourceCatalog(id, base.base_revision);
        if (current(id) || !isCurrent()) return false;
        const requested = new Set(proposal.selected_source_ids);
        if (requested.size !== proposal.selected_source_ids.length || [...requested].some(sourceId => !sources.some(source => source.source_id === sourceId))) return false;
        const initial = sources.filter(source => source.selected).map(source => source.source_id);
        const selected = sources.filter(source => requested.has(source.source_id)).map(source => source.source_id);
        sourceCatalog = { status: 'ready', sources };
        if (JSON.stringify(initial) !== JSON.stringify(selected)) selectedSources = selected;
      }
      put(id, { status: 'editing', base, description, items, sourceCatalog, selectedSources, request: null, error: '', maestroOrigin: origin });
      return true;
    },
    setDescription: (id, description) => {
      const session = current(id);
      if (!['editing', 'conflict'].includes(session?.status) || session.loadingLatest || session.description === description) return;
      put(id, { ...session, description, request: null, error: session.status === 'conflict' ? session.error : '' });
    },
    readSources: async id => {
      const session = current(id);
      if (session?.status !== 'editing' || session.sourceCatalog?.status === 'loading') return;
      const loading = { status: 'loading' };
      put(id, { ...session, sourceCatalog: loading });
      try {
        const sources = await readSourceCatalog(id, session.base.base_revision);
        const active = current(id);
        if (active?.sourceCatalog === loading) put(id, { ...active, sourceCatalog: { status: 'ready', sources } });
      } catch (error) {
        const active = current(id);
        if (active?.sourceCatalog === loading) put(id, { ...active, sourceCatalog: { status: 'error', error: error.message } });
      }
    },
    toggleSource: (id, sourceId) => {
      const session = current(id);
      const catalog = session?.sourceCatalog;
      if (session?.status !== 'editing' || catalog?.status !== 'ready' || !catalog.sources.some(source => source.source_id === sourceId)) return;
      const initial = catalog.sources.filter(source => source.selected).map(source => source.source_id);
      const selected = new Set(session.selectedSources ?? initial);
      if (selected.has(sourceId)) selected.delete(sourceId); else selected.add(sourceId);
      const ids = catalog.sources.filter(source => selected.has(source.source_id)).map(source => source.source_id);
      put(id, { ...session, selectedSources: JSON.stringify(ids) === JSON.stringify(initial) ? undefined : ids, request: null, error: '' });
    },
    setItemField: (id, itemKey, field, value) => {
      if (!['numero', 'descricao', 'unidade', 'quantidade'].includes(field)) return;
      const session = current(id);
      const rows = session?.items ?? baseItems(session?.base);
      if (session?.status !== 'editing' || !Array.isArray(rows)) return;
      put(id, { ...session, items: rows.map(row => row.item_key === itemKey ? editItem(row, field, value) : row), request: null, error: '' });
    },
    setItemParticipation: (id, itemKey, included) => {
      const session = current(id);
      const rows = session?.items ?? baseItems(session?.base);
      if (session?.status !== 'editing' || !Array.isArray(rows) || typeof included !== 'boolean') return;
      const row = rows.find(item => item.item_key === itemKey);
      if (!row || itemParticipates(row) === included) return;
      const items = rows.map(item => item === row ? {
        ...item, incluir_na_pesquisa: included, confirmacao_excepcional: included && item.base_oficial != null,
      } : item);
      put(id, { ...session, items, request: null, error: '' });
    },
    addItem: id => {
      const session = current(id);
      const rows = session?.items ?? baseItems(session?.base);
      if (session?.status !== 'editing' || !Array.isArray(rows)) return;
      const numbers = new Set(rows.map(row => String(row.numero)));
      let number = 1;
      while (numbers.has(String(number))) number++;
      const item = { item_key: `manual-${newCommand()}`, numero: String(number), descricao: '', unidade: null,
        quantidade: null, incluir_na_pesquisa: true, source_refs: [], base_oficial: null, confirmacao_excepcional: false };
      put(id, { ...session, items: [...rows, item], request: null, error: '' });
    },
    removeItem: (id, itemKey) => {
      const session = current(id);
      const rows = session?.items ?? baseItems(session?.base);
      if (session?.status !== 'editing' || !Array.isArray(rows)) return;
      put(id, { ...session, items: rows.filter(row => row.item_key !== itemKey), request: null, error: '' });
    },
    moveItem: (id, itemKey, direction, { visibleOnly = false } = {}) => {
      const session = current(id);
      const rows = session?.items ?? baseItems(session?.base);
      if (session?.status !== 'editing' || !Array.isArray(rows)) return;
      const positions = rows.flatMap((row, index) => !visibleOnly || itemParticipates(row) ? [index] : []);
      const position = positions.findIndex(index => rows[index].item_key === itemKey);
      const index = positions[position];
      const next = positions[position + direction];
      if (index === undefined || next === undefined) return;
      const items = [...rows];
      [items[index], items[next]] = [items[next], items[index]];
      put(id, { ...session, items, request: null, error: '' });
    },
    cancel: id => {
      if (!['saving', 'confirmed'].includes(current(id)?.status)) clear(id);
    },
    confirm: async (id, refresh) => {
      const session = current(id);
      if (session?.status !== 'editing' || !session.description.trim() || session.base.projection_conflict || session.sourceCatalog?.status === 'loading') return;
      const description = session.description.trim();
      const criteria = { ...session.base.criterios };
      if ('objeto' in criteria && description !== session.base.descricao_necessidade) criteria.objeto = description;
      if (session.items) {
        try {
          criteria.entry_reference = { ...criteria.entry_reference, itens: proposalItems(session.items, baseItems(session.base)) };
        } catch (error) {
          put(id, { ...session, error: error.message });
          return;
        }
      }
      if (session.selectedSources !== undefined) {
        criteria.entry_reference = { ...criteria.entry_reference, selected_source_ids: session.selectedSources };
      }
      const request = session.request || {
        base_revision: session.base.base_revision, command_id: newCommand(),
        descricao_necessidade: description, criterios: criteria,
      };
      const saving = { ...session, status: 'saving', request, error: '' };
      put(id, saving);
      try {
        const response = await fetch(url(id, 'referential-revisions/confirm'), {
          method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(request),
        });
        const result = await response.json();
        if (current(id) !== saving) return;
        if (response.status === 409) {
          put(id, { ...saving, status: 'conflict', latest: null, error: 'A confirmação entrou em conflito com o referencial vigente. Suas edições foram mantidas.' });
          await get().readLatest(id);
          return;
        }
        if (!response.ok) throw new Error(typeof result?.detail === 'string' ? result.detail : 'Não foi possível confirmar a revisão.');
        if (typeof result?.revision_id !== 'string' || typeof result.changed !== 'boolean') throw new Error('Resposta de confirmação inválida.');
        const confirmed = { ...saving, status: 'confirmed', result };
        put(id, confirmed);
        await finishRefresh(id, confirmed, refresh);
      } catch (error) {
        if (current(id) === saving) put(id, { ...saving, status: 'editing', error: error.message || 'Não foi possível confirmar a revisão.' });
      }
    },
    readLatest: async id => {
      const session = current(id);
      if (session?.status !== 'conflict' || session.loadingLatest) return;
      const reading = { ...session, loadingLatest: true, latestError: '' };
      put(id, reading);
      try {
        const latest = await readContext(id);
        if (current(id) === reading) put(id, { ...reading, latest, loadingLatest: false });
      } catch (error) {
        if (current(id) === reading) put(id, { ...reading, latest: null, loadingLatest: false, latestError: error.message });
      }
    },
    adoptLatest: (id, discardStructured = false) => {
      const session = current(id);
      if (session?.status !== 'conflict' || !session.latest || session.loadingLatest) return;
      const conflicts = structuredConflicts(session);
      const discardItems = discardStructured === true || discardStructured === 'items';
      const discardSources = discardStructured === true || discardStructured === 'sources';
      if ((conflicts.items && !discardItems) || (conflicts.sources && !discardSources)) return;
      // A locally unchanged object must not overwrite a newer one.
      const description = session.description === session.base.descricao_necessidade
        ? session.latest.descricao_necessidade : session.description;
      const items = discardItems ? undefined : rebaseItems(session.items, baseItems(session.base), baseItems(session.latest));
      put(id, { status: 'editing', base: session.latest, description, items,
        selectedSources: discardSources ? undefined : session.selectedSources, request: null, error: '', maestroOrigin: session.maestroOrigin });
    },
    retryRefresh: async (id, refresh) => {
      const session = current(id);
      if (session?.status !== 'confirmed') return;
      const refreshing = { ...session, error: '' };
      put(id, refreshing);
      await finishRefresh(id, refreshing, refresh);
    },
  };
});
