import { API_BASE } from '../config/api';

export function homeNotice(tone, message) {
  window.dispatchEvent(new CustomEvent('app:status-notice', {
    detail: { tone, message, duration: tone === 'error' ? 6000 : 4500 },
  }));
}

async function request(path, { session, method = 'GET', body, key } = {}) {
  const headers = {};
  const multipart = typeof FormData !== 'undefined' && body instanceof FormData;
  if (body !== undefined && !multipart) headers['Content-Type'] = 'application/json';
  if (session) headers['X-Preparation-Token'] = session.token;
  if (key) headers['Idempotency-Key'] = key;
  const response = await fetch(`${API_BASE}/entry-preparations${path}`, {
    method, headers, ...(body === undefined ? {} : { body: multipart ? body : JSON.stringify(body) }),
  });
  if (!response.ok) {
    const payload = await response.json().catch(() => ({}));
    const detail = payload.detail;
    const error = new Error(typeof detail === 'string'
      ? detail
      : detail?.message || (response.status === 413
        ? 'O arquivo ou a requisição excede o limite de tamanho. Envie um arquivo de até 25 MiB por vez.'
        : 'Não foi possível concluir a operação. Tente novamente.'));
    Object.assign(error, {
      status: response.status,
      code: detail?.code || (response.status === 413 ? 'file_too_large' : undefined),
      fields: detail?.field_errors || [],
      retryable: detail?.retryable !== false,
    });
    throw error;
  }
  if (response.status === 204) return null;
  return response;
}

async function readTurn(response) {
  if (!response.body?.getReader) throw new Error('A resposta da interpretação não pôde ser lida. Tente novamente.');
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';
  let proposal;
  let version;
  let terminal;
  let failure;
  let tableRequired = false;
  let termsNeedReview;

  const consume = frame => {
    const normalized = frame.replace(/\r\n/g, '\n');
    const lines = normalized.split('\n');
    const event = lines.find(line => line.startsWith('event:'))?.slice(6).trim();
    const data = lines.filter(line => line.startsWith('data:'))
      .map(line => line.slice(5).trimStart()).join('\n');
    if (!data) return;
    let payload;
    try { payload = JSON.parse(data); } catch { return; }
    if (event === 'proposal') {
      proposal = payload.proposal;
      version = payload.version;
      termsNeedReview = payload.terms_need_review;
    }
    if (event === 'error') failure = payload.message;
    if (event === 'terminal') terminal = payload.status;
    if (event === 'table_required') { tableRequired = true; version = payload.version; }
  };

  try {
    while (true) {
      const { value, done } = await reader.read();
      buffer += decoder.decode(value, { stream: !done });
      let boundary;
      while ((boundary = /\r?\n\r?\n/.exec(buffer)) !== null) {
        consume(buffer.slice(0, boundary.index));
        buffer = buffer.slice(boundary.index + boundary[0].length);
      }
      if (done) break;
    }
    if (buffer.trim()) consume(buffer);
  } finally {
    reader.releaseLock();
  }

  if (terminal !== 'completed' || (!proposal && !tableRequired) || !Number.isInteger(version)) {
    throw new Error(failure || 'A interpretação foi interrompida. Sua entrada foi preservada. Tente novamente.');
  }
  return { proposal, version, tableRequired, termsNeedReview };
}

const clone = value => structuredClone(value);
const withoutSource = (draft, sourceId, removeTableRows = false) => {
  const next = clone(draft);
  next.fontes = (next.fontes || []).filter(ref => ref !== sourceId);
  next.itens = (next.itens || []).filter(item => !removeTableRows || !item.source_refs?.includes(sourceId)).map(item => {
    item.source_refs = (item.source_refs || []).filter(ref => ref !== sourceId);
    if (item.base_oficial?.source_ref === sourceId) {
      Object.assign(item, { base_oficial: null, confirmacao_excepcional: false, incluir_na_pesquisa: false });
    }
    return item;
  });
  return next;
};
const normalize = value => String(value || '').trim().replace(/\s+/g, ' ').toLocaleLowerCase('pt-BR');
const searchBasis = draft => JSON.stringify([normalize(draft?.objeto),
  (draft?.itens || []).filter(item => item.incluir_na_pesquisa).map(item => normalize(item.descricao)).sort(),
]);
const searchTerms = draft => JSON.stringify([...new Set((draft?.termos_busca || []).map(normalize).filter(Boolean))].sort());

// Preparation state stays in memory only. The API's possession token is never persisted.
export function createHomePreparation() {
  let state = {
    text: '', mode: '', phase: 'entry', session: null, draft: null, error: null,
    fieldErrors: [], scope: 'ampla', confirmed: null, dirty: false,
    inputDirty: false, termsReviewed: false, iterationMessage: '', files: [], fileBusy: false,
    tableRequired: false, tableError: null, tableFieldErrors: [], tableUploadingName: null,
    interpretationAttempted: false, hasInterpreted: false,
    termsNeedReview: false, termsOpen: false, termsAttention: false, entryObject: null,
  };
  const listeners = new Set();
  let busy = false;
  let idempotencyKey = null;
  let fileSequence = 0;
  let pendingDraft = null;
  let reviewedTermsBasis = null;

  const set = patch => {
    state = { ...state, ...patch };
    listeners.forEach(listener => listener());
  };
  // Invalidation hides the stale draft; it must not erase human edits.
  const preserveDraft = () => {
    if (state.draft) pendingDraft = clone(state.draft);
  };
  const publishedTermsNeedReview = (result, previous) => {
    if (result.tableRequired) {
      reviewedTermsBasis = null;
      return Boolean(previous);
    }
    // The server owns the state after publication; the fallback supports old
    // responses. Local comparisons remain useful only for unsent edits.
    const needed = result.termsNeedReview ?? Boolean(result.proposal && previous
      && searchBasis(result.proposal) !== reviewedTermsBasis
      && searchTerms(result.proposal) === searchTerms(previous));
    reviewedTermsBasis = needed ? null : searchBasis(result.proposal);
    return needed;
  };
  const ensureSession = async () => {
    if (state.session) return state.session;
    const response = await request('', {
      method: 'POST',
      body: { texto: state.text.trim(), modo_operacao: state.mode || 'pesquisa_precos' },
    });
    const session = await response.json();
    set({ session, inputDirty: false });
    return session;
  };
  const publishTurn = async (session, message, proposal, searchTermsOnly = false) => {
    const response = await request(`/${session.preparation_id}/turns`, {
      session,
      method: 'POST',
      body: { expected_version: session.version, mensagem: message,
        ...(proposal === undefined ? {} : { proposal }),
        ...(searchTermsOnly ? { search_terms_only: true } : {}) },
    });
    return readTurn(response);
  };
  const uploadQueuedFiles = async initialSession => {
    let session = initialSession;
    const queuedIds = state.files.filter(item => item.state === 'queued').map(item => item.client_id);
    for (const clientId of queuedIds) {
      const queued = state.files.find(item => item.client_id === clientId);
      if (!queued) continue;
      set({ files: state.files.map(item => item.client_id === clientId ? { ...item, state: 'uploading', error: null } : item) });
      try {
        const form = new FormData();
        form.append('files', queued.file, queued.name);
        if (queued.role === 'items') form.append('role', 'items');
        const response = await request(`/${session.preparation_id}/files`, {
          session,
          method: 'POST',
          body: form,
        });
        const payload = await response.json();
        const source = payload.sources?.[0];
        session = { ...session, version: payload.version };
        set({
          session,
          files: state.files.map(item => item.client_id === clientId ? {
            ...item,
            ...source,
            source_id: source?.source_id || null,
            state: source?.state || 'failed',
            error: source?.error || null,
            previous_source_id: null,
          } : item),
          draft: null,
          dirty: false,
          termsReviewed: false,
        });
      } catch (error) {
        set({
          ...(queued.role === 'items' ? { tableError: error.message, tableFieldErrors: error.fields || [] } : {}),
          files: state.files.map(item => item.client_id === clientId ? {
            ...item,
            state: 'failed',
            error: error.message,
            retryable: error.retryable,
          } : item),
        });
      }
    }
    return session;
  };

  const persistDraft = async () => {
    if (!state.dirty) return state.draft;
    const proposal = clone(state.draft);
    delete proposal.version;
    const response = await request(`/${state.session.preparation_id}/proposal`, {
      session: state.session,
      method: 'PUT',
      body: {
        expected_version: state.session.version,
        proposal,
        termos_busca_revisados: state.termsReviewed,
      },
    });
    const snapshot = await response.json();
    idempotencyKey = null;
    const needsReview = snapshot.terms_need_review ?? state.termsNeedReview;
    reviewedTermsBasis = needsReview ? null : searchBasis(snapshot.proposal);
    set({
      session: { ...state.session, version: snapshot.version },
      draft: snapshot.proposal,
      dirty: false,
      termsReviewed: false,
      termsNeedReview: needsReview,
      error: null,
      fieldErrors: [],
    });
    return snapshot.proposal;
  };

  return {
    getSnapshot: () => state,
    async setMode(mode) {
      if (busy || mode === state.mode || !['pesquisa_precos', 'benchmarking'].includes(mode)) return;
      if (!state.session || !state.draft || state.inputDirty || state.phase === 'entry') {
        this.update({ mode, scope: 'ampla' });
        return;
      }
      busy = true;
      set({ phase: 'switching_mode' });
      try {
        const response = await request(`/${state.session.preparation_id}`, {
          session: state.session, method: 'PATCH',
          body: { expected_version: state.session.version, modo_operacao: mode },
        });
        const snapshot = await response.json();
        idempotencyKey = null;
        if (pendingDraft) pendingDraft = { ...pendingDraft, modo_operacao: mode };
        set({ mode, session: { ...state.session, version: snapshot.version },
          draft: { ...state.draft, modo_operacao: mode }, inputDirty: false, phase: 'review',
          scope: 'ampla', error: null, fieldErrors: [] });
      } catch (error) {
        set({ phase: 'review', error: error.message, fieldErrors: error.fields || [] });
        homeNotice('error', error.message);
      } finally {
        busy = false;
      }
    },
    subscribe: listener => { listeners.add(listener); return () => listeners.delete(listener); },
    update(patch) {
      if (busy) return;
      const inputChanged = Object.hasOwn(patch, 'text') || Object.hasOwn(patch, 'mode');
      if (inputChanged && state.session) preserveDraft();
      if (Object.hasOwn(patch, 'mode') && patch.mode !== state.mode && pendingDraft) {
        pendingDraft = { ...pendingDraft, modo_operacao: patch.mode };
      }
      idempotencyKey = inputChanged ? null : idempotencyKey;
      set({
        ...patch,
        ...(inputChanged && state.session ? { inputDirty: true, phase: 'entry', draft: null, dirty: false, termsReviewed: false } : {}),
        error: null,
        fieldErrors: [],
      });
    },
    updateDraft(updater, { termsReviewed = state.termsReviewed } = {}) {
      if (busy || !state.draft) return;
      const next = typeof updater === 'function' ? updater(clone(state.draft)) : updater;
      const basisChanged = searchBasis(next) !== searchBasis(state.draft);
      const termsChanged = searchTerms(next) !== searchTerms(state.draft);
      const reviewed = termsChanged || (!basisChanged && termsReviewed);
      if (reviewed) reviewedTermsBasis = searchBasis(next);
      if (state.files.some(file => file.role === 'items')) {
        pendingDraft = clone(next);
      }
      idempotencyKey = null;
      set({ draft: next, dirty: true, termsReviewed: reviewed,
        termsNeedReview: searchBasis(next) !== reviewedTermsBasis,
        entryObject: next.objeto, termsAttention: false, error: null, fieldErrors: [] });
    },
    addFiles(files) {
      if (busy) return;
      const additions = Array.from(files || []).map(file => ({
        client_id: `local-${++fileSequence}`,
        file,
        name: file.name || 'arquivo',
        size_bytes: file.size || 0,
        state: 'queued',
        source_id: null,
        coverage: null,
        warning: null,
        error: null,
      }));
      if (!additions.length) return;
      preserveDraft();
      idempotencyKey = null;
      set({
        files: [...state.files, ...additions],
        phase: 'entry',
        ...(state.session ? { draft: null, dirty: false, termsReviewed: false } : {}),
        error: null,
        fieldErrors: [],
      });
    },
    async setItemTable(selection) {
      if (busy || !selection) return false;
      const files = selection instanceof File ? [selection] : Array.from(selection);
      if (!files.length) return false;
      const file = files[0];
      const validationError = files.length !== 1 ? 'Envie uma única tabela de itens por vez.'
        : !/\.(xlsx|csv)$/i.test(file.name) ? 'Este espaço aceita CSV ou XLSX. Para PDF, use Anexar.'
          : file.size > 25 * 1024 * 1024 ? 'Envie um arquivo de até 25 MiB.' : null;
      if (validationError) {
        set({ tableError: validationError, tableFieldErrors: [] });
        return false;
      }
      const previous = state.files.find(item => item.role === 'items');
      busy = true;
      set({ fileBusy: true, tableUploadingName: file.name, tableError: null, tableFieldErrors: [] });
      const candidate = {
        client_id: `local-${++fileSequence}`, file, name: file.name, size_bytes: file.size,
        role: 'items', source_id: null,
      };
      try {
        const session = await ensureSession();
        const form = new FormData();
        form.append('files', file, file.name);
        form.append('role', 'items');
        const response = await request(`/${session.preparation_id}/files`, {
          session, method: 'POST', body: form,
        });
        const payload = await response.json();
        const source = payload.sources?.[0];
        if (!source?.source_id || source.state !== 'ready') {
          throw new Error(source?.error || 'Não foi possível validar a tabela de itens. Tente novamente.');
        }
        const previousDraft = state.draft || pendingDraft;
        const importedRows = payload.proposal?.itens ?? payload.table_items;
        pendingDraft = previousDraft && Array.isArray(importedRows) ? {
          ...clone(previousDraft), itens: clone(importedRows),
          fontes: [...new Set([...(previousDraft.fontes || []).filter(ref => ref !== previous?.source_id), source.source_id])],
        } : null;
        idempotencyKey = null;
        set({
          session: { ...session, version: payload.version },
          files: [...state.files.filter(item => item.role !== 'items'), { ...candidate, ...source, state: 'ready', error: null }],
          phase: 'entry', draft: null, dirty: false, termsReviewed: false,
          error: null, tableRequired: false,
        });
        return true;
      } catch (error) {
        set({
          tableError: error.message, tableFieldErrors: error.fields || [],
          ...(previous?.state !== 'ready' ? { files: [...state.files.filter(item => item.role !== 'items'),
            { ...candidate, state: 'failed', error: error.message, retryable: false }] } : {}),
        });
        return false;
      } finally {
        busy = false;
        set({ fileBusy: false, tableUploadingName: null });
      }
    },
    async removeFile(clientId) {
      if (busy) return false;
      const file = state.files.find(item => item.client_id === clientId);
      if (!file) return false;
      const sourceId = file.source_id || file.previous_source_id;
      if (!sourceId) {
        set({ files: state.files.filter(item => item.client_id !== clientId), error: null, fieldErrors: [],
          ...(file.role === 'items' ? { tableError: null, tableFieldErrors: [] } : {}) });
        return true;
      }
      if (!state.session) return false;
      busy = true;
      set({ fileBusy: true, error: null, fieldErrors: [] });
      try {
        const response = await request(`/${state.session.preparation_id}/files/${sourceId}`, {
          session: state.session,
          method: 'DELETE',
        });
        const snapshot = await response.json();
        const serverSources = new Map((snapshot.sources || []).map(source => [source.source_id, source]));
        const files = state.files
          .filter(item => item.client_id !== clientId)
          .filter(item => !item.source_id || serverSources.has(item.source_id))
          .map(item => item.source_id ? { ...item, ...serverSources.get(item.source_id) } : item);
        const proposalInvalidated = file.role === 'items' || !snapshot.proposal || snapshot.proposal_confirmable === false
          || state.inputDirty || state.phase === 'entry' || files.some(item => item.state === 'queued');
        if (proposalInvalidated) {
          const previous = state.draft || pendingDraft;
          if (previous) pendingDraft = withoutSource(previous, sourceId, file.role === 'items');
        }
        set({
          files,
          session: { ...state.session, version: snapshot.version },
          draft: proposalInvalidated ? null : (state.draft || snapshot.proposal),
          dirty: proposalInvalidated ? false : state.dirty,
          termsReviewed: proposalInvalidated ? false : state.termsReviewed,
          phase: proposalInvalidated ? 'entry' : state.phase,
          error: null,
          fieldErrors: [],
          ...(file.role === 'items' ? { tableError: null, tableFieldErrors: [] } : {}),
        });
        idempotencyKey = null;
        return true;
      } catch (error) {
        set({ error: error.message, fieldErrors: error.fields || [] });
        homeNotice('error', error.message);
        return false;
      } finally {
        busy = false;
        set({ fileBusy: false });
      }
    },
    async retryFile(clientId) {
      if (busy) return false;
      const file = state.files.find(item => item.client_id === clientId);
      if (!file || file.state !== 'failed') return false;
      if (!file.source_id) {
        if (file.retryable === false) return false;
        preserveDraft();
        set({
          files: state.files.map(item => item.client_id === clientId ? { ...item, state: 'queued', error: null } : item),
          ...(state.session ? { phase: 'entry', draft: null, dirty: false, termsReviewed: false } : {}),
          error: null,
          fieldErrors: [],
        });
        return true;
      }
      if (!state.session) return false;
      busy = true;
      set({ fileBusy: true, error: null, fieldErrors: [] });
      try {
        const response = await request(`/${state.session.preparation_id}/files/${file.source_id}/retry`, {
          session: state.session,
          method: 'POST',
        });
        const payload = await response.json();
        const source = payload.source;
        const becameReady = source?.state === 'ready';
        if (becameReady) preserveDraft();
        set({
          files: state.files.map(item => item.client_id === clientId ? { ...item, ...source } : item),
          session: { ...state.session, version: payload.version },
          draft: becameReady ? null : state.draft,
          dirty: becameReady ? false : state.dirty,
          termsReviewed: becameReady ? false : state.termsReviewed,
          phase: becameReady ? 'entry' : state.phase,
          error: null,
          fieldErrors: [],
        });
        idempotencyKey = null;
        return true;
      } catch (error) {
        set({ error: error.message, fieldErrors: error.fields || [] });
        homeNotice('error', error.message);
        return false;
      } finally {
        busy = false;
        set({ fileBusy: false });
      }
    },
    setTermsReviewed(value) {
      if (busy || !state.draft) return;
      if (value) reviewedTermsBasis = searchBasis(state.draft);
      set({ dirty: true, termsReviewed: Boolean(value), termsNeedReview: !value && searchBasis(state.draft) !== reviewedTermsBasis,
        termsAttention: false });
    },
    setScope(scope) {
      if (!['ampla', 'economicidade_atas'].includes(scope)) return;
      idempotencyKey = null;
      set({ scope, error: null });
    },
    async interpret() {
      if (busy || (!state.text.trim() && !state.files.some(item => item.state !== 'failed')) || !state.mode) return;
      busy = true;
      set({ phase: 'interpreting', interpretationAttempted: true, error: null, fieldErrors: [] });
      try {
        let session = await ensureSession();
        if (state.inputDirty) {
          const response = await request(`/${session.preparation_id}`, {
            session,
            method: 'PATCH',
            body: { expected_version: session.version, texto: state.text.trim(), modo_operacao: state.mode },
          });
          session = { ...session, ...(await response.json()) };
          set({ session, draft: null, dirty: false, inputDirty: false });
        }
        session = await uploadQueuedFiles(session);
        if (state.mode === 'pesquisa_precos' && state.files.some(item => item.role === 'items' && item.state !== 'ready')) {
          set({ phase: 'entry' });
          return;
        }
        const usableFile = state.files.some(item => item.state === 'ready');
        if (!state.text.trim() && !usableFile) {
          throw new Error('Nenhum documento pôde ser usado na interpretação. Remova o arquivo com falha ou tente novamente.');
        }
        const previous = pendingDraft;
        const editedProposal = previous ? clone(previous) : undefined;
        if (editedProposal) delete editedProposal.version;
        const result = await publishTurn(session, state.iterationMessage, editedProposal);
        pendingDraft = result.tableRequired ? previous : null;
        const nextSession = { ...session, version: result.version };
        const needsReview = publishedTermsNeedReview(result, previous);
        set({ session: nextSession, draft: result.proposal, phase: 'review', dirty: false,
          inputDirty: false, iterationMessage: '', termsReviewed: false, error: null, fieldErrors: [],
          tableRequired: false, tableError: null, tableFieldErrors: [],
          termsNeedReview: needsReview, termsAttention: false, termsOpen: false,
          ...(result.proposal ? { entryObject: result.proposal.objeto, hasInterpreted: true } : {}) });
        if (result.tableRequired) set({ phase: 'entry', draft: null, tableRequired: true });
        idempotencyKey = null;
      } catch (error) {
        set({ phase: state.draft && !state.inputDirty ? 'review' : 'entry', error: error.message, fieldErrors: error.fields || [] });
        homeNotice('error', error.message);
      } finally {
        busy = false;
      }
    },
    async iterate(message) {
      const instruction = String(message || '').trim();
      if (busy || !state.session || !instruction) return;
      busy = true;
      set({ phase: 'iterating', error: null, fieldErrors: [], iterationMessage: instruction });
      try {
        const editedProposal = state.dirty ? clone(state.draft) : undefined;
        if (editedProposal) delete editedProposal.version;
        const result = await publishTurn(state.session, instruction, editedProposal);
        const needsReview = publishedTermsNeedReview(result, state.draft);
        if (result.tableRequired) preserveDraft();
        else pendingDraft = null;
        set({ session: { ...state.session, version: result.version }, draft: result.proposal,
          phase: 'review', dirty: false, iterationMessage: '', termsReviewed: false,
          termsNeedReview: needsReview, termsAttention: false,
          ...(result.proposal ? { entryObject: result.proposal.objeto } : {}) });
        if (result.tableRequired) set({ phase: 'entry', draft: null, tableRequired: true });
        idempotencyKey = null;
      } catch (error) {
        set({ phase: 'review', error: error.message, fieldErrors: error.fields || [], iterationMessage: instruction });
        homeNotice('error', error.message);
      } finally {
        busy = false;
      }
    },
    async saveDraft() {
      if (busy || !state.session || !state.draft) return false;
      busy = true;
      set({ phase: 'saving', error: null, fieldErrors: [] });
      try {
        await persistDraft();
        set({ phase: 'review' });
        return true;
      } catch (error) {
        set({ phase: 'review', error: error.message, fieldErrors: error.fields || [] });
        homeNotice('error', error.message);
        return false;
      } finally { busy = false; }
    },
    async refreshSearchTerms() {
      if (busy || !state.session || !state.draft || state.inputDirty) return false;
      busy = true;
      const proposal = clone(state.draft);
      delete proposal.version;
      set({ phase: 'updating_terms', error: null, fieldErrors: [] });
      try {
        const result = await publishTurn(state.session,
          'Atualize somente os termos de busca com base no objeto e nos itens atuais. Preserve os demais campos.',
          proposal, true);
        if (!result.proposal || result.tableRequired) throw new Error('Não foi possível atualizar os termos. Tente novamente ou revise-os manualmente.');
        reviewedTermsBasis = searchBasis(result.proposal);
        set({ session: { ...state.session, version: result.version }, draft: result.proposal,
          phase: 'review', dirty: false, termsReviewed: false, termsNeedReview: false, termsAttention: false });
        pendingDraft = null;
        idempotencyKey = null;
        return true;
      } catch (error) {
        set({ phase: 'review', termsNeedReview: true, termsOpen: true, error: error.message, fieldErrors: error.fields || [] });
        return false;
      } finally { busy = false; }
    },
    async confirm() {
      if (busy || !state.session || !state.draft || state.inputDirty || state.phase === 'entry'
        || state.files.some(file => file.state !== 'ready')) return null;
      if (state.termsNeedReview) {
        set({ termsOpen: true, termsAttention: true });
        return null;
      }
      busy = true;
      set({ phase: 'creating', error: null, fieldErrors: [] });
      try {
        await persistDraft();
        if (state.termsNeedReview) {
          set({ phase: 'review', termsOpen: true, termsAttention: true });
          return null;
        }
        if (!idempotencyKey) idempotencyKey = crypto.randomUUID();
        const response = await request(`/${state.session.preparation_id}/confirm`, {
          session: state.session,
          method: 'POST',
          key: idempotencyKey,
          body: { expected_version: state.session.version, escopo_pesquisa: state.scope },
        });
        const result = await response.json();
        set({ confirmed: result, phase: 'confirmed', session: null, error: null, fieldErrors: [] });
        homeNotice('success', 'Workspace criado. A descoberta no PNCP continuará no Workspace.');
        return result;
      } catch (error) {
        if (error.code === 'stale_search_terms') reviewedTermsBasis = null;
        set({ phase: 'review', error: error.message, fieldErrors: error.fields || [],
          ...(error.code === 'stale_search_terms' ? { termsNeedReview: true, termsReviewed: false, termsOpen: true, termsAttention: true } : {}) });
        homeNotice('error', error.message);
        return null;
      } finally { busy = false; }
    },
    setError(message) { set({ error: message, phase: 'confirmed' }); },
    reset() {
      if (busy) return;
      pendingDraft = null;
      idempotencyKey = null;
      reviewedTermsBasis = null;
      set({ text: '', mode: '', phase: 'entry', session: null, draft: null, error: null,
        fieldErrors: [], scope: 'ampla', confirmed: null, dirty: false, inputDirty: false,
        termsReviewed: false, iterationMessage: '', files: [], fileBusy: false,
        termsNeedReview: false, termsOpen: false, termsAttention: false, entryObject: null });
      set({ tableRequired: false, tableError: null, tableFieldErrors: [], tableUploadingName: null,
        interpretationAttempted: false, hasInterpreted: false });
    },
  };
}

export const homePreparation = createHomePreparation();
