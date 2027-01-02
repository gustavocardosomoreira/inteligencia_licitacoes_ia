import { create } from 'zustand';
import { flushSync } from 'react-dom';
import { PNCPQueueEngine } from '../services/pncpQueueEngine';
import { API_BASE } from '../config/api';

const ACTIVE_CONVERSATION_STORAGE_PREFIX = 'maestro_active_conversation:';
const DOCUMENT_EXPORT_STORAGE_PREFIX = 'workspace_document_export:';
const WORKSPACE_BROWSER_APPEARANCE_KEY = 'workspace_browser_appearance';
const WORKSPACE_DETAIL_PLACEMENT_KEY = 'workspace_detail_placement';

let browserNavigationController = null;
let browserPageRequestSequence = 0;
let workspaceCapabilityRequestSequence = 0;
let workspaceLoadRequestSequence = 0;
let workspaceHistoryRequestSequence = 0;
let workspaceTrashRequestSequence = 0;
const documentExportPollers = new Map();
const documentExportAutoDownloads = new Set();

function invalidateWorkspaceCapabilityRequest() {
  workspaceCapabilityRequestSequence += 1;
}

function invalidateWorkspaceLoadRequest() {
  workspaceLoadRequestSequence += 1;
}

function publishStatusNotice(tone, message, duration = 6000) {
  if (typeof window === 'undefined' || typeof window.dispatchEvent !== 'function') return;
  window.dispatchEvent(new CustomEvent('app:status-notice', { detail: { tone, message, duration } }));
}

function readPreference(key, allowed, fallback) {
  if (typeof window === 'undefined' || !window.localStorage) return fallback;
  try {
    const value = window.localStorage.getItem(key);
    return allowed.includes(value) ? value : fallback;
  } catch {
    return fallback;
  }
}

function persistPreference(key, value) {
  if (typeof window === 'undefined' || !window.localStorage) return;
  try {
    window.localStorage.setItem(key, value);
  } catch {
    // Presentation preferences are best-effort local UI state.
  }
}

function browserUrl(workspaceId, {
  view = 'editais',
  query = '',
  offset = 0,
  limit = 50,
  targetCandidateId = null,
  targetAtaPncpId = null,
} = {}) {
  const params = new URLSearchParams({
    view,
    limit: String(limit),
    offset: String(Math.max(0, Number(offset) || 0)),
  });
  if (String(query || '').trim()) params.set('q', String(query).trim());
  if (targetCandidateId !== null && targetCandidateId !== undefined) {
    params.set('target_candidate_id', String(targetCandidateId));
  }
  if (targetAtaPncpId) params.set('target_ata_pncp_id', String(targetAtaPncpId));
  return `${API_BASE}/workspace/${workspaceId}/browser?${params.toString()}`;
}

async function requestBrowserPage(workspaceId, options, signal) {
  const res = await fetch(browserUrl(workspaceId, options), { signal });
  if (!res.ok) {
    const detail = await res.json().catch(() => ({}));
    throw new Error(detail.detail || `Erro ao carregar navegador: ${res.status}`);
  }
  return res.json();
}

async function requestContractFilterPage(workspaceId, { query, offset, limit, ids }, signal) {
  const pages = await Promise.all(ids.map(targetCandidateId => requestBrowserPage(
    workspaceId, { view: 'editais', query, offset: 0, limit: 1, targetCandidateId }, signal,
  )));
  const rows = pages.flatMap((page, index) => {
    if (!page.target?.found) throw new Error('Contratação indisponível no acervo.');
    if (page.target.hidden_by_filter) return [];
    const row = page.rows?.find(item => String(item.candidate_id) === String(ids[index]));
    if (!row) throw new Error('Contratação indisponível no acervo.');
    return [row];
  }).sort((a, b) => a.position - b.position);
  const effectiveOffset = Math.min(offset, Math.max(0, Math.floor((rows.length - 1) / limit) * limit));
  return { ...pages[0], rows: rows.slice(effectiveOffset, effectiveOffset + limit),
    offset: effectiveOffset, total: rows.length };
}

function editalRowsAsCandidates(rows, currentCandidates = []) {
  const currentById = new Map(currentCandidates.map((candidate) => [String(candidate.id), candidate]));
  return (rows || []).map((row) => ({
    ...(currentById.get(String(row.candidate_id)) || {}),
    id: row.candidate_id,
    numero_controle_pncp: row.numero_controle_pncp,
    title: row.title,
    description: row.objeto,
    orgao_nome: row.orgao_nome,
    local: row.local,
    modalidade_nome: row.modalidade,
    srp: row.srp,
    valor_estimado: row.valor_estimado,
    valor_homologado: row.valor_homologado,
    sigiloso: row.sigiloso,
    data_publicacao: row.data_atualizacao,
    pncp_url: row.pncp_url,
    base_state: row.base_state,
    browser_position: row.position,
  }));
}

function activeConversationStorageKey(workspaceId) {
  return `${ACTIVE_CONVERSATION_STORAGE_PREFIX}${workspaceId}`;
}

function readStoredActiveConversation(workspaceId) {
  if (!workspaceId || typeof window === 'undefined' || !window.localStorage) return null;
  try {
    return window.localStorage.getItem(activeConversationStorageKey(workspaceId));
  } catch {
    return null;
  }
}

function persistActiveConversation(workspaceId, conversationId) {
  if (!workspaceId || typeof window === 'undefined' || !window.localStorage) return;
  try {
    if (conversationId) {
      window.localStorage.setItem(activeConversationStorageKey(workspaceId), conversationId);
    } else {
      window.localStorage.removeItem(activeConversationStorageKey(workspaceId));
    }
  } catch {
    // Browser storage is a convenience for restoring UI focus. Durable chat
    // data remains server-owned, so storage failures must not block the app.
  }
}

function documentExportStorageKey(workspaceId, requestedScope) {
  return `${DOCUMENT_EXPORT_STORAGE_PREFIX}${workspaceId}:${requestedScope}`;
}

function persistDocumentExport(workspaceId, requestedScope, job) {
  if (!workspaceId || !requestedScope || !job?.id || typeof window === 'undefined' || !window.localStorage) return;
  try {
    window.localStorage.setItem(
      documentExportStorageKey(workspaceId, requestedScope),
      JSON.stringify({
        id: job.id,
        requestedScope,
        scope: job.scope || null,
        filename: job.filename || null,
      }),
    );
  } catch {
    // Server state is authoritative; persistence only restores polling after reload.
  }
}

function readDocumentExport(workspaceId, requestedScope) {
  if (!workspaceId || typeof window === 'undefined' || !window.localStorage) return null;
  try {
    const raw = window.localStorage.getItem(documentExportStorageKey(workspaceId, requestedScope));
    if (!raw) return null;
    const parsed = JSON.parse(raw);
    return parsed?.id ? { ...parsed, requestedScope } : null;
  } catch {
    return null;
  }
}

function clearDocumentExport(workspaceId, requestedScope) {
  if (!workspaceId || typeof window === 'undefined' || !window.localStorage) return;
  try {
    window.localStorage.removeItem(documentExportStorageKey(workspaceId, requestedScope));
  } catch {
    // Best-effort local recovery state.
  }
}

function delay(ms) {
  return new Promise(resolve => window.setTimeout(resolve, ms));
}

function triggerNativeDownload(href, filename) {
  const anchor = document.createElement('a');
  anchor.href = href;
  anchor.download = filename || '';
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
}

/**
 * Helper to trigger browser download of a generated blob.
 */
function triggerBlobDownload(blob, filename) {
  const url = window.URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  window.URL.revokeObjectURL(url);
}

/**
 * Keep the card summary consistent with the full PNCP metadata while the
 * backend persists the normalized candidate projection.
 */
function hydrateCandidateFromDetail(candidate, detail) {
  const detailedCandidate = detail.candidate || {};
  const metadata = detailedCandidate.metadata_json || detail.metadata || candidate.metadata_json;

  return {
    ...candidate,
    ...detailedCandidate,
    metadata_json: metadata,
    valor_estimado: detailedCandidate.valor_estimado ?? detail.metadata?.valorTotalEstimado ?? candidate.valor_estimado,
    valor_homologado: detailedCandidate.valor_homologado ?? detail.metadata?.valorTotalHomologado ?? candidate.valor_homologado,
    sigiloso: detailedCandidate.sigiloso ?? detail.metadata?.sigiloso ?? candidate.sigiloso,
  };
}

function createConversationRuntimeState(conversation) {
  return {
    id: conversation.id,
    activity: [],
    turns: [],
  };
}

/**
 * useWorkspaceStore
 * Zustand store managing the global workspace state.
 * Implements Multi-Thread state, Candidate evaluation, and PNCP Queue Engine.
 * Resolves Issue #80 (Multi-Thread Workspace Architecture).
 */
export const useWorkspaceStore = create((set, get) => ({
  currentWorkspace: null,
  candidateFavoriteIdsByWorkspace: {},
  candidateSelectionByWorkspace: {},
  candidates: [],
  candidatePageOffset: 0,
  candidatePageSize: 50,
  browserView: 'editais',
  browserRows: [],
  browserQuery: '',
  browserOffset: 0,
  browserPageSize: 50,
  browserTotals: { editais: 0, atas: 0, filtered: 0 },
  browserRevealLens: null,
  browserContractFilter: null,
  browserScrollTarget: null,
  browserScrollPositions: { editais: 0, atas: 0 },
  browserNavigationRequestId: 0,
  pendingNavigation: null,
  isLoadingBrowser: false,
  hydrationLifecycle: null,
  ataFilesByKey: {},
  expandedAtaPncpId: null,
  isFetchingAtaFiles: false,
  candidateDecisionStates: {},
  candidateDecisionStatesStatus: 'idle',
  candidateDecisionStatesError: null,
  candidateDecisionStatesWorkspaceId: null,
  selectedCandidateDetail: null,
  isPreviewOpen: false,
  activeTab: 'home',
  workspacesHistory: [],
  workspaceTrash: [],
  workspaceTrashError: null,
  isLoadingWorkspaceTrash: false,

  // Multi-Thread State
  threads: [],
  activeThreadId: null,
  conversationsLoadedForWorkspace: null,

  isLoadingWorkspace: false,
  isSwitchingWorkspaceCapability: false,
  workspaceCapabilityError: null,
  isLoadingCandidates: false,
  isFetchingDetail: false,
  isFetchingFiles: false,
  detailRequestId: 0,
  expandedCandidateId: null,
  error: null,

  pendingMaestroIntent: null,

  // PNCP Queue Engine Rate Limiter (3 Tiers: 1s top 3, 4s items 4-15, 7s items 16+ until last entry)
  pncpQueueEngine: (() => {
    const engine = new PNCPQueueEngine(async (candidateId) => {
      const ws = get().currentWorkspace;
      if (!ws || !candidateId) return false;
      try {
        const res = await fetch(`${API_BASE}/workspace/${ws.id}/candidate/${candidateId}`);
        if (res.ok) {
          const detailData = await res.json();
          if (detailData && detailData.candidate) {
            set(state => ({
              candidates: state.candidates.map(c => 
                c.id === candidateId ? hydrateCandidateFromDetail(c, detailData) : c
              )
            }));
            return true;
          }
        }
        return false;
      } catch (e) {
        console.error(`Erro ao buscar detalhes para candidato ${candidateId}:`, e);
        return false;
      }
    });

    return engine;
  })(),

  // Relatório Consolidado (Fase 3 - Art. 23)
  isReportModalOpen: false,
  isFetchingReportPreview: false,
  reportPreviewData: null,
  reportPreviewError: null,
  reportExportError: null,
  reportPreviewRequest: null,
  reportTargetsRequest: null,
  reportTargets: [],
  reportTargetsWorkspaceId: null,
  reportTargetsError: null,
  isFetchingReportTargets: false,
  issuedReportHistory: [],
  issuedReportHistoryError: null,
  isFetchingIssuedReportHistory: false,
  reportSessionId: 0,

  invalidateReportPreview: () => set({
    reportPreviewRequest: null, reportPreviewData: null,
    reportPreviewError: null, reportExportError: null, isFetchingReportPreview: false,
  }),
  clearReportState: () => set(state => ({
    reportSessionId: state.reportSessionId + 1,
    reportPreviewRequest: null, reportPreviewData: null, reportPreviewError: null,
    reportExportError: null, isFetchingReportPreview: false,
    reportTargetsRequest: null, reportTargets: [], reportTargetsWorkspaceId: null,
    reportTargetsError: null, isFetchingReportTargets: false,
    issuedReportHistory: [], issuedReportHistoryError: null,
    isFetchingIssuedReportHistory: false,
  })),
  setReportModalOpen: (open) => {
    get().clearReportState();
    set({ isReportModalOpen: open });
  },
  toggleCandidateExpansion: (candidateId) => set(state => {
    const nextExpandedCandidateId = state.expandedCandidateId === candidateId ? null : candidateId;
    if (nextExpandedCandidateId === null) {
      return { expandedCandidateId: null };
    }
    return {
      expandedCandidateId: nextExpandedCandidateId,
      detailRequestId: state.detailRequestId + 1,
      isPreviewOpen: false,
      selectedCandidateDetail: null,
      isFetchingDetail: false,
      isFetchingFiles: false,
    };
  }),
  setActiveTab: (tab) => {
    if (tab === 'home') {
      get().pncpQueueEngine.reset();
      get().cancelBrowserNavigation();
    }
    let applied = false;
    const applyTab = () => {
      if (applied) return;
      applied = true;
      set({ activeTab: tab });
    };
    const reducedMotion = typeof window !== 'undefined'
      && window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
    if (typeof document !== 'undefined' && document.startViewTransition && !reducedMotion) {
      try {
        document.startViewTransition(() => flushSync(applyTab));
        return;
      } catch {
        // Older browsers and test environments use the same state update without motion.
      }
    }
    applyTab();
  },
  toggleCandidateFavorite: (workspaceId, candidateId) => {
    if (workspaceId === null || workspaceId === undefined || candidateId === null || candidateId === undefined) return;
    const workspaceKey = String(workspaceId);
    const candidateKey = String(candidateId);
    set((state) => {
      const favorites = state.candidateFavoriteIdsByWorkspace?.[workspaceKey] || [];
      const isFavorite = favorites.includes(candidateKey);
      return {
        candidateFavoriteIdsByWorkspace: {
          ...state.candidateFavoriteIdsByWorkspace,
          [workspaceKey]: isFavorite
            ? favorites.filter((id) => id !== candidateKey)
            : [...favorites, candidateKey],
        },
      };
    });
  },
  toggleCandidateSelection: (workspaceId, candidate) => {
    const candidateId = candidate?.candidateId;
    if (workspaceId === null || workspaceId === undefined || candidateId === null || candidateId === undefined) return;
    const workspaceKey = String(workspaceId);
    const candidateKey = String(candidateId);
    set((state) => {
      const selected = state.candidateSelectionByWorkspace?.[workspaceKey] || [];
      const isSelected = selected.some((entry) => entry.candidateId === candidateKey);
      return {
        candidateSelectionByWorkspace: {
          ...state.candidateSelectionByWorkspace,
          [workspaceKey]: isSelected
            ? selected.filter((entry) => entry.candidateId !== candidateKey)
            : [...selected, { candidateId: candidateKey, title: candidate?.title || `Contratação ${candidateKey}` }],
        },
      };
    });
  },
  removeCandidateSelection: (workspaceId, candidateId) => {
    if (workspaceId === null || workspaceId === undefined || candidateId === null || candidateId === undefined) return;
    const workspaceKey = String(workspaceId);
    const candidateKey = String(candidateId);
    set((state) => ({
      candidateSelectionByWorkspace: {
        ...state.candidateSelectionByWorkspace,
        [workspaceKey]: (state.candidateSelectionByWorkspace?.[workspaceKey] || [])
          .filter((entry) => entry.candidateId !== candidateKey),
      },
    }));
  },
  clearCandidateSelection: (workspaceId) => {
    if (workspaceId === null || workspaceId === undefined) return;
    const workspaceKey = String(workspaceId);
    set((state) => ({
      candidateSelectionByWorkspace: {
        ...state.candidateSelectionByWorkspace,
        [workspaceKey]: [],
      },
    }));
  },
  closeWorkspace: () => {
    invalidateWorkspaceLoadRequest();
    invalidateWorkspaceCapabilityRequest();
    get().pncpQueueEngine.reset();
    if (browserNavigationController) {
      browserNavigationController.abort();
      browserNavigationController = null;
    }
    set({
      currentWorkspace: null,
      candidates: [],
      candidatePageOffset: 0,
      browserView: 'editais',
      browserRows: [],
      browserQuery: '',
      browserOffset: 0,
      browserTotals: { editais: 0, atas: 0, filtered: 0 },
      browserRevealLens: null,
      browserContractFilter: null,
      browserScrollTarget: null,
      browserScrollPositions: { editais: 0, atas: 0 },
      pendingNavigation: null,
      hydrationLifecycle: null,
      ataFilesByKey: {},
      expandedAtaPncpId: null,
      candidateDecisionStates: {},
      candidateDecisionStatesStatus: 'idle',
      candidateDecisionStatesError: null,
      candidateDecisionStatesWorkspaceId: null,
      activeTab: 'home',
      selectedCandidateDetail: null,
      isPreviewOpen: false,
      expandedCandidateId: null,
      threads: [],
      activeThreadId: null,
      conversationsLoadedForWorkspace: null,
      pendingMaestroIntent: null,
      isSwitchingWorkspaceCapability: false,
      workspaceCapabilityError: null,
      isDownloadingAnalyzedZip: false,
      isDownloadingSelectedZip: false,
      analyzedZipDownloadError: null,
      selectedZipDownloadError: null,
      documentExportProgress: { analyzed: null, selected: null },
    });
  },

  switchWorkspaceCapability: async (capability) => {
    const workspace = get().currentWorkspace;
    const normalized = String(capability || '').trim().toLowerCase();
    if (!workspace || !['pesquisa_precos', 'benchmarking'].includes(normalized)) {
      return null;
    }
    if (workspace.modo_operacao === normalized) {
      set({ workspaceCapabilityError: null });
      return workspace;
    }

    const requestId = ++workspaceCapabilityRequestSequence;
    const requestWorkspaceId = workspace.id;
    const isCurrentRequest = () => (
      requestId === workspaceCapabilityRequestSequence
      && String(get().currentWorkspace?.id) === String(requestWorkspaceId)
    );
    set({ isSwitchingWorkspaceCapability: true, workspaceCapabilityError: null });
    try {
      const response = await fetch(`${API_BASE}/workspace/${workspace.id}/capability`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ modo_operacao: normalized }),
      });
      if (!response.ok) {
        const payload = await response.json().catch(() => ({}));
        const detail = typeof payload?.detail === 'string'
          ? payload.detail
          : `Não foi possível alterar a capacidade (HTTP ${response.status}).`;
        throw new Error(detail);
      }
      const updatedWorkspace = await response.json();
      if (!isCurrentRequest()) return updatedWorkspace;
      const current = get().currentWorkspace;
      // Capability changes do not edit the referential. A response from a request
      // started before a confirmation refresh must not restore its old projection.
      const projectionAdvanced = current.active_referential_revision !== workspace.active_referential_revision;
      const mergedWorkspace = projectionAdvanced ? {
        ...updatedWorkspace,
        active_referential_revision: current.active_referential_revision,
        descricao_necessidade: current.descricao_necessidade,
        criterios_json: current.criterios_json,
      } : updatedWorkspace;
      set({
        currentWorkspace: mergedWorkspace,
        isSwitchingWorkspaceCapability: false,
        workspaceCapabilityError: null,
      });
      return mergedWorkspace;
    } catch (error) {
      if (!isCurrentRequest()) return null;
      set({
        isSwitchingWorkspaceCapability: false,
        workspaceCapabilityError: error?.message || 'Não foi possível alterar a capacidade.',
      });
      return null;
    }
  },

  // Conversation runtime actions. Catalog metadata belongs to RemoteThreadListAdapter.
  loadCandidateDecisionStates: async (workspaceId, options = {}) => {
    if (!workspaceId) return {};
    const isCurrentRequest = () => !options.isCurrentRequest || options.isCurrentRequest();
    if (isCurrentRequest()) {
      set({
        candidateDecisionStates: {},
        candidateDecisionStatesStatus: 'loading',
        candidateDecisionStatesError: null,
        candidateDecisionStatesWorkspaceId: String(workspaceId),
      });
    }
    try {
      const res = await fetch(`${API_BASE}/workspace/${workspaceId}/candidate-decisions`);
      if (!res.ok) throw new Error(`Erro ao carregar estados dos candidatos: ${res.status}`);
      const data = await res.json();
      const states = (Array.isArray(data) ? data : []).reduce((result, state) => {
        if (state?.candidate_id !== undefined && state?.candidate_id !== null) {
          result[state.candidate_id] = state;
        }
        return result;
      }, {});
      if (!isCurrentRequest()) return states;
      set(current => ({
        candidateDecisionStates: states,
        candidateDecisionStatesStatus: 'ready',
        candidateDecisionStatesError: null,
        candidateDecisionStatesWorkspaceId: String(workspaceId),
        candidates: current.candidates.map(candidate => ({
          ...candidate,
          decision_state: states[candidate.id] || null,
          semantic_triage: states[candidate.id]?.semantic_triage,
          user_disposition: states[candidate.id]?.user_disposition || 'neutral',
          analysis_lifecycle: states[candidate.id]?.analysis_lifecycle || 'not_started',
          evidence_eligibility: states[candidate.id]?.evidence_eligibility || 'unknown',
        })),
      }));
      return states;
    } catch (err) {
      console.error('Error loading candidate decision states:', err);
      if (isCurrentRequest()) {
        set({
          candidateDecisionStates: {},
          candidateDecisionStatesStatus: 'error',
          candidateDecisionStatesError: err instanceof Error ? err.message : 'Erro ao carregar estados dos candidatos.',
          candidateDecisionStatesWorkspaceId: String(workspaceId),
        });
      }
      return {};
    }
  },
  ensureConversationRuntime: (conversation) => {
    const conversationId = typeof conversation === 'string' ? conversation : conversation?.id;
    if (!conversationId) return null;
    set(state => {
      const current = state.threads.find((thread) => thread.id === conversationId);
      if (current) return state;
      const seed = typeof conversation === 'string' ? { id: conversation } : conversation;
      return { threads: [...state.threads, createConversationRuntimeState(seed)] };
    });
    return get().threads.find((thread) => thread.id === conversationId) || null;
  },
  switchThread: (threadId, conversation = null) => {
    const state = get();
    if (!threadId) {
      set({ activeThreadId: null });
      persistActiveConversation(state.currentWorkspace?.id, null);
      return;
    }
    get().ensureConversationRuntime(conversation || threadId);
    set({ activeThreadId: threadId });
    persistActiveConversation(state.currentWorkspace?.id, threadId);
  },
  removeConversationRuntime: (threadId) => {
    if (!threadId) return;
    const workspaceId = get().currentWorkspace?.id;
    set(state => ({
      threads: state.threads.filter((thread) => thread.id !== threadId),
      activeThreadId: state.activeThreadId === threadId ? null : state.activeThreadId,
    }));
    persistActiveConversation(workspaceId, get().activeThreadId);
  },
  updateThreadState: (threadId, updates) => set(state => ({
    threads: state.threads.map(t => t.id === threadId ? { ...t, ...updates } : t)
  })),

  fetchWorkspaceTrash: async () => {
    const request = ++workspaceTrashRequestSequence;
    set({ isLoadingWorkspaceTrash: true, workspaceTrashError: null });
    try {
      const res = await fetch(`${API_BASE}/workspaces/trash`);
      if (!res.ok) throw new Error('Não foi possível carregar a lixeira.');
      const data = await res.json();
      if (request === workspaceTrashRequestSequence) set({ workspaceTrash: data });
    } catch (err) {
      if (request === workspaceTrashRequestSequence) set({ workspaceTrashError: err.message || 'Não foi possível carregar a lixeira.' });
    } finally {
      if (request === workspaceTrashRequestSequence) set({ isLoadingWorkspaceTrash: false });
    }
  },

  moveWorkspaceToTrash: async (id) => {
    const res = await fetch(`${API_BASE}/workspace/${encodeURIComponent(id)}`, { method: 'DELETE' });
    if (!res.ok) {
      const body = await res.json().catch(() => ({}));
      throw new Error(typeof body.detail === 'string' ? body.detail : body.detail?.message || 'Não foi possível mover o Workspace para a lixeira.');
    }
    ++workspaceHistoryRequestSequence;
    ++workspaceTrashRequestSequence;
    if (String(get().currentWorkspace?.id) === String(id)) get().closeWorkspace();
    set(state => ({ workspacesHistory: state.workspacesHistory.filter(item => String(item.id) !== String(id)) }));
    await get().fetchWorkspaceTrash();
  },

  restoreWorkspace: async (id) => {
    const res = await fetch(`${API_BASE}/workspace/${encodeURIComponent(id)}/restore`, { method: 'POST' });
    if (!res.ok) {
      const body = await res.json().catch(() => ({}));
      throw new Error(typeof body.detail === 'string' ? body.detail : body.detail?.message || 'Não foi possível restaurar o Workspace.');
    }
    ++workspaceHistoryRequestSequence;
    ++workspaceTrashRequestSequence;
    set(state => {
      const restored = state.workspaceTrash.find(item => String(item.id) === String(id));
      return {
        workspaceTrash: state.workspaceTrash.filter(item => String(item.id) !== String(id)),
        isLoadingWorkspaceTrash: false,
        workspacesHistory: restored && !state.workspacesHistory.some(item => String(item.id) === String(id))
          ? [restored, ...state.workspacesHistory] : state.workspacesHistory,
      };
    });
    await get().fetchWorkspacesHistory();
  },

  fetchWorkspacesHistory: async () => {
    const request = ++workspaceHistoryRequestSequence;
    try {
      const res = await fetch(`${API_BASE}/workspaces`);
      if (res.ok) {
        const data = await res.json();
        if (request === workspaceHistoryRequestSequence) set({ workspacesHistory: data });
      }
    } catch (err) {
      console.error("Error fetching workspace history:", err);
    }
  },

  createWorkspace: async (descricaoNecessidade, criterios, maxResults = 200, tipoBusca = 'editais') => {
    invalidateWorkspaceLoadRequest();
    get().cancelBrowserNavigation();
    set({ isLoadingWorkspace: true, error: null });
    try {
      const res = await fetch(`${API_BASE}/workspace`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          descricao_necessidade: descricaoNecessidade,
          criterios: criterios,
          max_pncp_results: maxResults,
          tipo_busca: tipoBusca
        })
      });

      if (!res.ok) {
        throw new Error(`Erro ao criar workspace: ${res.statusText}`);
      }

      const ws = await res.json();
      invalidateWorkspaceCapabilityRequest();
      set({
        currentWorkspace: ws,
        candidates: [],
        candidatePageOffset: 0,
        browserView: 'editais',
        browserRows: [],
        browserQuery: '',
        browserOffset: 0,
        browserRevealLens: null,
        browserContractFilter: null,
        pendingNavigation: null,
        hydrationLifecycle: null,
        candidateDecisionStates: {},
        candidateDecisionStatesStatus: 'idle',
        candidateDecisionStatesError: null,
        candidateDecisionStatesWorkspaceId: null,
        isLoadingWorkspace: false,
        activeTab: 'workspace',
        threads: [],
        activeThreadId: readStoredActiveConversation(ws.id),
        conversationsLoadedForWorkspace: null,
        isSwitchingWorkspaceCapability: false,
        workspaceCapabilityError: null,
        isDownloadingAnalyzedZip: false,
        isDownloadingSelectedZip: false,
        analyzedZipDownloadError: null,
        selectedZipDownloadError: null,
        documentExportProgress: { analyzed: null, selected: null },
      });
      await get().loadBrowserPage(ws.id, { view: 'editais', offset: 0, query: '' });
      await get().loadCandidateDecisionStates(ws.id);
      get().fetchWorkspacesHistory();
      return ws;
    } catch (err) {
      set({ error: err.message, isLoadingWorkspace: false });
      return null;
    }
  },

  loadWorkspace: async (workspaceId) => {
    const requestId = ++workspaceLoadRequestSequence;
    const isCurrentRequest = () => requestId === workspaceLoadRequestSequence;
    get().cancelBrowserNavigation();
    if (String(get().currentWorkspace?.id) !== String(workspaceId)) {
      get().closeCandidateDetail();
      set({ expandedAtaPncpId: null, browserScrollPositions: { editais: 0, atas: 0 } });
    }
    set({ isLoadingWorkspace: true, error: null });
    try {
      const res = await fetch(`${API_BASE}/workspace/${workspaceId}`);
      if (!res.ok) throw new Error("Workspace não encontrado");
      const ws = await res.json();
      if (!isCurrentRequest()) return null;
      const isDifferentWorkspace = String(get().currentWorkspace?.id) !== String(ws?.id);
      if (isDifferentWorkspace) invalidateWorkspaceCapabilityRequest();
      set({
        currentWorkspace: ws,
        candidates: [],
        candidatePageOffset: 0,
        browserView: 'editais',
        browserRows: [],
        browserQuery: '',
        browserOffset: 0,
        browserRevealLens: null,
        browserContractFilter: null,
        pendingNavigation: null,
        hydrationLifecycle: null,
        candidateDecisionStates: {},
        candidateDecisionStatesStatus: 'idle',
        candidateDecisionStatesError: null,
        candidateDecisionStatesWorkspaceId: null,
        isLoadingWorkspace: false,
        activeTab: 'workspace',
        threads: [],
        activeThreadId: readStoredActiveConversation(ws.id),
        conversationsLoadedForWorkspace: null,
        ...(isDifferentWorkspace ? {
          isSwitchingWorkspaceCapability: false,
          workspaceCapabilityError: null,
          isDownloadingAnalyzedZip: false,
          isDownloadingSelectedZip: false,
          analyzedZipDownloadError: null,
          selectedZipDownloadError: null,
          documentExportProgress: { analyzed: null, selected: null },
        } : {}),
      });
      await get().loadBrowserPage(workspaceId, { view: 'editais', offset: 0, query: '', isCurrentRequest });
      if (!isCurrentRequest()) return null;
      await get().loadCandidateDecisionStates(workspaceId, { isCurrentRequest });
      if (isCurrentRequest()) void get().resumeDocumentExports(workspaceId);
      return isCurrentRequest() ? ws : null;
    } catch (err) {
      if (isCurrentRequest()) set({ error: err.message, isLoadingWorkspace: false });
      return null;
    }
  },




  // Refresh the confirmed projection without resetting the conversation, filters or queue.
  refreshReferentialWorkspace: async workspaceId => {
    const initial = get().currentWorkspace;
    if (initial?.id !== workspaceId) return true; // A later open reads the persisted revision.
    const loadSequence = workspaceLoadRequestSequence;
    const isCurrent = () => workspaceLoadRequestSequence === loadSequence && get().currentWorkspace?.id === workspaceId;
    try {
      const response = await fetch(`${API_BASE}/workspace/${encodeURIComponent(workspaceId)}`, { cache: 'no-store' });
      if (!response.ok) return false;
      const fresh = await response.json();
      if (!isCurrent()) return true;
      if (fresh?.id !== workspaceId || typeof fresh.active_referential_revision !== 'string') return false;
      // A concurrent refresh/capability switch may have already published another revision.
      if (get().currentWorkspace.active_referential_revision !== initial.active_referential_revision
          && get().currentWorkspace.active_referential_revision !== fresh.active_referential_revision) return false;
      set(state => ({ currentWorkspace: {
        ...state.currentWorkspace,
        active_referential_revision: fresh.active_referential_revision,
        descricao_necessidade: fresh.descricao_necessidade,
        criterios_json: fresh.criterios_json,
      } }));
      await get().loadCandidateDecisionStates(workspaceId, { isCurrentRequest: () => isCurrent()
        && get().currentWorkspace.active_referential_revision === fresh.active_referential_revision });
      return true;
    } catch {
      return !isCurrent();
    }
  },

  silentReloadCandidates: async (workspaceId) => {
    try {
      const { candidatePageOffset, candidatePageSize } = get();
      const res = await fetch(
        `${API_BASE}/workspace/${workspaceId}/candidates?limit=${candidatePageSize}&offset=${candidatePageOffset}`,
      );
      if (res.ok) {
        const data = await res.json();
        set(() => ({
          candidates: data,
        }));
        await get().loadCandidateDecisionStates(workspaceId);
      }
    } catch (err) {
      console.error("Error silently reloading candidates:", err);
    }
  },

  loadBrowserPage: async (workspaceId = get().currentWorkspace?.id, options = {}) => {
    if (!workspaceId) return null;
    const pageRequestId = options.apply === false ? null : ++browserPageRequestSequence;
    const state = get();
    const view = options.view || state.browserView || 'editais';
    const query = options.query !== undefined
      ? options.query
      : (state.browserRevealLens ? '' : state.browserQuery);
    const offset = options.offset !== undefined ? options.offset : state.browserOffset;
    const limit = options.limit || state.browserPageSize || 50;
    const contractFilter = options.contractFilter !== undefined
      ? options.contractFilter : (view === 'editais' ? state.browserContractFilter : null);
    if (options.loading !== false) set({ isLoadingBrowser: true });
    try {
      const data = contractFilter?.length
        ? await requestContractFilterPage(workspaceId, { query, offset, limit, ids: contractFilter }, options.signal)
        : await requestBrowserPage(workspaceId, {
          view,
          query,
          offset,
          limit,
          targetCandidateId: options.targetCandidateId,
          targetAtaPncpId: options.targetAtaPncpId,
        }, options.signal);
      if (options.apply === false) return data;
      if (pageRequestId !== browserPageRequestSequence) return options.presentation ? null : data;
      if (options.isCurrentRequest && !options.isCurrentRequest()) {
        if (options.presentation) set({ isLoadingBrowser: false });
        return options.presentation ? null : data;
      }
      set((current) => ({
        browserView: view,
        ...(options.presentation ? {
          browserQuery: query,
          browserContractFilter: contractFilter,
          browserRevealLens: null,
          browserScrollTarget: null,
          expandedCandidateId: null,
          detailRequestId: current.detailRequestId + 1,
          isPreviewOpen: false,
          selectedCandidateDetail: null,
          isFetchingDetail: false,
          isFetchingFiles: false,
        } : {}),
        browserRows: Array.isArray(data.rows) ? data.rows : [],
        browserOffset: Number(data.offset) || 0,
        candidatePageOffset: view === 'editais' ? (Number(data.offset) || 0) : current.candidatePageOffset,
        browserTotals: {
          editais: Number(data.total_candidates) || 0,
          atas: Number(data.total_atas) || 0,
          filtered: Number(data.total) || 0,
        },
        candidates: view === 'editais'
          ? editalRowsAsCandidates(data.rows, current.candidates)
          : current.candidates,
        isLoadingBrowser: false,
      }));
      return data;
    } catch (err) {
      if (options.apply !== false && pageRequestId !== browserPageRequestSequence) return null;
      if (err?.name === 'AbortError' || (options.isCurrentRequest && !options.isCurrentRequest())) {
        if (options.presentation) set({ isLoadingBrowser: false });
        return null;
      }
      if (options.apply !== false) {
        set({ isLoadingBrowser: false, error: err.message });
      }
      if (options.suppressError) return null;
      throw err;
    }
  },

  cancelBrowserNavigation: () => {
    browserPageRequestSequence += 1;
    if (browserNavigationController) {
      browserNavigationController.abort();
      browserNavigationController = null;
    }
    set((state) => ({
      browserNavigationRequestId: state.browserNavigationRequestId + 1,
      pendingNavigation: null,
      browserScrollTarget: null,
    }));
  },

  setBrowserScrollPosition: (view, scrollTop) => set((state) => ({
    browserScrollPositions: {
      ...state.browserScrollPositions,
      [view]: Math.max(0, Number(scrollTop) || 0),
    },
  })),

  consumeBrowserScrollTarget: () => {
    const target = get().browserScrollTarget;
    if (target !== null && target !== undefined) set({ browserScrollTarget: null });
    return target;
  },

  searchBrowser: async (query) => {
    get().cancelBrowserNavigation();
    const normalized = String(query || '');
    set({ browserQuery: normalized, browserRevealLens: null, browserContractFilter: null, browserOffset: 0 });
    return get().loadBrowserPage(get().currentWorkspace?.id, {
      view: get().browserView,
      query: normalized,
      offset: 0,
    });
  },

  presentBrowserFilter: async (workspaceId, { query, ids, isCurrentRequest }) => {
    if (!isCurrentRequest()) return null;
    get().cancelBrowserNavigation();
    return get().loadBrowserPage(workspaceId, {
      view: 'editais', query, offset: 0, contractFilter: ids.length ? ids : null,
      presentation: true, isCurrentRequest, suppressError: true,
    });
  },

  searchBrowserReferences: async (query) => {
    const workspaceId = get().currentWorkspace?.id;
    if (!workspaceId) return [];
    const params = new URLSearchParams({
      q: String(query || '').trim(),
      limit: '20',
      offset: '0',
    });
    const res = await fetch(
      `${API_BASE}/workspace/${workspaceId}/browser/references?${params.toString()}`,
    );
    if (!res.ok) {
      const detail = await res.json().catch(() => ({}));
      throw new Error(detail.detail || `Erro ao pesquisar referências: ${res.status}`);
    }
    const data = await res.json();
    return Array.isArray(data.results) ? data.results : [];
  },

  switchBrowserView: async (view) => {
    if (!['editais', 'atas'].includes(view)) return null;
    const workspaceId = get().currentWorkspace?.id;
    if (!workspaceId) return null;
    get().cancelBrowserNavigation();
    set({ browserView: view, browserRevealLens: null, browserContractFilter: null, browserOffset: 0, isLoadingBrowser: true });
    return get().loadBrowserPage(workspaceId, {
      view,
      query: get().browserQuery,
      offset: 0,
      loading: false,
    });
  },

  navigateToParent: async (candidateId) => {
    const workspaceId = get().currentWorkspace?.id;
    if (!workspaceId || candidateId === null || candidateId === undefined) return false;
    browserPageRequestSequence += 1;
    if (browserNavigationController) browserNavigationController.abort();
    const controller = new AbortController();
    browserNavigationController = controller;
    const requestId = get().browserNavigationRequestId + 1;
    const sourceRow = get().browserRows.find((row) => (
      row?.kind === 'ata' && String(row.candidate_id) === String(candidateId)
    ));
    let baseState = sourceRow?.parent_summary?.base_state || 'not_available';
    set({
      browserNavigationRequestId: requestId,
      pendingNavigation: {
        candidateId,
        ataPncpId: sourceRow?.ata_pncp_id || null,
        status: 'preparing',
        reason: null,
        retryable: false,
      },
    });

    try {
      if (!['fresh', 'stale'].includes(baseState)) {
        const prepareResponse = await fetch(
          `${API_BASE}/workspace/${workspaceId}/candidate/${candidateId}/prepare-base`,
          { method: 'POST', signal: controller.signal },
        );
        if (!prepareResponse.ok) {
          const detail = await prepareResponse.json().catch(() => ({}));
          throw new Error(detail.detail || `prepare_base_${prepareResponse.status}`);
        }
        const prepared = await prepareResponse.json();
        if (get().browserNavigationRequestId !== requestId || controller.signal.aborted) return false;
        baseState = prepared.base_state;
        if (!prepared.ready) {
          set({
            pendingNavigation: {
              candidateId,
              ataPncpId: sourceRow?.ata_pncp_id || null,
              status: 'failed',
              reason: prepared.error?.reason || 'metadata_unavailable',
              retryable: Boolean(prepared.error?.retryable),
            },
          });
          publishStatusNotice(
            'error',
            'A contratação vinculada não pôde ser carregada. Consulte o motivo e tente novamente na Ata.',
          );
          return false;
        }
      }

      const query = get().browserQuery;
      let destination = await requestBrowserPage(workspaceId, {
        view: 'editais',
        query,
        limit: get().browserPageSize,
        offset: 0,
        targetCandidateId: candidateId,
      }, controller.signal);
      if (get().browserNavigationRequestId !== requestId || controller.signal.aborted) return false;
      let revealLens = null;
      if (destination.target?.hidden_by_filter) {
        destination = await requestBrowserPage(workspaceId, {
          view: 'editais',
          query: '',
          limit: get().browserPageSize,
          offset: 0,
          targetCandidateId: candidateId,
        }, controller.signal);
        revealLens = { query, candidateId };
      }
      if (get().browserNavigationRequestId !== requestId || controller.signal.aborted) return false;
      if (destination.target && destination.target.found === false) {
        throw new Error('contratacao_nao_encontrada_no_workspace');
      }

      // Discard background page refreshes started while preparing this destination.
      browserPageRequestSequence += 1;
      set((current) => ({
        browserView: 'editais',
        browserRows: Array.isArray(destination.rows) ? destination.rows : [],
        browserOffset: Number(destination.offset) || 0,
        candidatePageOffset: Number(destination.offset) || 0,
        browserTotals: {
          editais: Number(destination.total_candidates) || 0,
          atas: Number(destination.total_atas) || 0,
          filtered: Number(destination.total) || 0,
        },
        browserRevealLens: revealLens,
        browserContractFilter: null,
        candidates: editalRowsAsCandidates(destination.rows, current.candidates),
        expandedCandidateId: null,
        browserScrollTarget: candidateId,
        pendingNavigation: null,
        isLoadingBrowser: false,
      }));
      browserNavigationController = null;
      // Open the Dossier, just like the card's detail action. Expanding legacy
      // inline items does not select or open the actual detail panel.
      get().openCandidateDetail(candidateId);
      return true;
    } catch (err) {
      if (err?.name === 'AbortError' || get().browserNavigationRequestId !== requestId) return false;
      set({
        pendingNavigation: {
          candidateId,
          ataPncpId: sourceRow?.ata_pncp_id || null,
          status: 'failed',
          reason: err.message || 'navigation_failed',
          retryable: true,
        },
      });
      publishStatusNotice(
        'error',
        'Não foi possível abrir a contratação vinculada. Consulte o motivo e tente novamente na Ata.',
      );
      browserNavigationController = null;
      return false;
    }
  },

  retryParentNavigation: () => {
    const candidateId = get().pendingNavigation?.candidateId;
    return candidateId === null || candidateId === undefined
      ? Promise.resolve(false)
      : get().navigateToParent(candidateId);
  },

  revealCandidate: async (candidateId, { expandItems = true, isCurrentRequest = () => true } = {}) => {
    const workspaceId = get().currentWorkspace?.id;
    if (!workspaceId || !isCurrentRequest() || candidateId === null || candidateId === undefined) return false;
    browserPageRequestSequence += 1;
    if (browserNavigationController) browserNavigationController.abort();
    const controller = new AbortController();
    browserNavigationController = controller;
    const requestId = get().browserNavigationRequestId + 1;
    set({ browserNavigationRequestId: requestId, pendingNavigation: null });
    try {
      const query = get().browserQuery;
      let page = await requestBrowserPage(workspaceId, {
        view: 'editais',
        query,
        limit: get().browserPageSize,
        offset: 0,
        targetCandidateId: candidateId,
      }, controller.signal);
      if (get().browserNavigationRequestId !== requestId || controller.signal.aborted || !isCurrentRequest()) return false;
      let revealLens = null;
      if (page.target?.hidden_by_filter) {
        page = await requestBrowserPage(workspaceId, {
          view: 'editais',
          query: '',
          limit: get().browserPageSize,
          offset: 0,
          targetCandidateId: candidateId,
        }, controller.signal);
        revealLens = { query, candidateId };
      }
      if (page.target?.found === false || !page.rows?.some(row => String(row.candidate_id) === String(candidateId))) return false;
      if (get().browserNavigationRequestId !== requestId || controller.signal.aborted || !isCurrentRequest()) return false;
      browserPageRequestSequence += 1;
      set((current) => ({
        browserView: 'editais',
        browserRows: Array.isArray(page.rows) ? page.rows : [],
        browserOffset: Number(page.offset) || 0,
        candidatePageOffset: Number(page.offset) || 0,
        browserTotals: {
          editais: Number(page.total_candidates) || 0,
          atas: Number(page.total_atas) || 0,
          filtered: Number(page.total) || 0,
        },
        browserRevealLens: revealLens,
        browserContractFilter: null,
        candidates: editalRowsAsCandidates(page.rows, current.candidates),
        expandedCandidateId: expandItems ? candidateId : null,
        browserScrollTarget: candidateId,
        isLoadingBrowser: false,
      }));
      browserNavigationController = null;
      return true;
    } catch (err) {
      if (err?.name !== 'AbortError' && get().browserNavigationRequestId === requestId) {
        set({ error: err.message });
      }
      return false;
    }
  },

  restoreBrowserFilter: async () => {
    const lens = get().browserRevealLens;
    if (!lens) return null;
    set({ browserRevealLens: null, browserOffset: 0 });
    return get().loadBrowserPage(get().currentWorkspace?.id, {
      view: get().browserView,
      query: lens.query,
      offset: 0,
    });
  },

  loadAtaFiles: async (candidateId, ataPncpId, { cursor = null, limit = 50 } = {}) => {
    const workspaceId = get().currentWorkspace?.id;
    if (!workspaceId || !candidateId || !ataPncpId) return null;
    const key = `${candidateId}:${ataPncpId}`;
    set({ isFetchingAtaFiles: true });
    try {
      const params = new URLSearchParams({
        ata_pncp_id: String(ataPncpId),
        limit: String(limit),
      });
      if (cursor !== null && cursor !== undefined) params.set('cursor', String(cursor));
      const res = await fetch(
        `${API_BASE}/workspace/${workspaceId}/candidate/${candidateId}/ata-files?${params.toString()}`,
      );
      if (!res.ok) {
        const detail = await res.json().catch(() => ({}));
        throw new Error(detail.detail || `Erro ao carregar arquivos da ata: ${res.status}`);
      }
      const page = await res.json();
      set((state) => {
        const previous = state.ataFilesByKey[key];
        const files = cursor && previous
          ? [...(previous.files || []), ...(page.files || [])]
          : (page.files || []);
        return {
          ataFilesByKey: {
            ...state.ataFilesByKey,
            [key]: { ...page, files },
          },
          isFetchingAtaFiles: false,
        };
      });
      return page;
    } catch (err) {
      set((state) => ({
        ataFilesByKey: {
          ...state.ataFilesByKey,
          [key]: {
            ...(state.ataFilesByKey[key] || {}),
            candidate_id: candidateId,
            ata_pncp_id: ataPncpId,
            state: 'failed',
            files: state.ataFilesByKey[key]?.files || [],
            errors: { request: err.message },
          },
        },
        isFetchingAtaFiles: false,
      }));
      return null;
    }
  },

  setExpandedAta: async (candidateId, ataPncpId) => {
    const isClosing = get().expandedAtaPncpId === ataPncpId;
    set({ expandedAtaPncpId: isClosing ? null : ataPncpId });
    if (isClosing) return null;
    const key = `${candidateId}:${ataPncpId}`;
    if (get().ataFilesByKey[key]) return get().ataFilesByKey[key];
    return get().loadAtaFiles(candidateId, ataPncpId);
  },

  refreshHydrationLifecycle: async ({ visible = true, refreshPage = false } = {}) => {
    if (!visible) return null;
    const known = get().hydrationLifecycle;
    if (known && known !== 'draining') return known;
    try {
      const res = await fetch(`${API_BASE}/hydration/status`);
      if (!res.ok) return known;
      const payload = await res.json();
      const lifecycle = payload.lifecycle_state || null;
      set({ hydrationLifecycle: lifecycle });
      if (refreshPage && lifecycle === 'draining' && get().currentWorkspace?.id) {
        await get().loadBrowserPage(get().currentWorkspace.id, {
          view: get().browserView,
          query: get().browserRevealLens ? '' : get().browserQuery,
          offset: get().browserOffset,
          loading: false,
          suppressError: true,
        });
      }
      return lifecycle;
    } catch {
      return known;
    }
  },

  loadCandidates: async (workspaceId, offset = get().candidatePageOffset) => {
    if (get().candidates.length === 0) {
      set({ isLoadingCandidates: true });
    }
    try {
      const pageSize = get().candidatePageSize;
      const pageOffset = Math.max(0, Number(offset) || 0);
      const url = `${API_BASE}/workspace/${workspaceId}/candidates?limit=${pageSize}&offset=${pageOffset}`;

      const res = await fetch(url);
      if (res.ok) {
        const data = await res.json();
        set(() => ({
          candidates: data,
          isLoadingCandidates: false,
          candidatePageOffset: pageOffset,
        }));
        await get().loadCandidateDecisionStates(workspaceId);

        // Focused candidate reads still use Candidate Dossier. Directory paging itself
        // relies on the backend's lightweight Procurement hydration and never queues
        // every visible card for a focused detail fetch.
        get().pncpQueueEngine.reset();
      }
    } catch (err) {
      console.error("Error loading candidates:", err);
      set({ isLoadingCandidates: false });
    }
  },


  updateCriteria: async (newCriterios) => {
    const ws = get().currentWorkspace;
    if (!ws) return;

    try {
      const res = await fetch(`${API_BASE}/workspace/${ws.id}/criteria`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ criterios: newCriterios })
      });

      if (res.ok) {
        const updatedWs = await res.json();
        set({ currentWorkspace: updatedWs });
        await get().loadCandidates(ws.id);
      }
    } catch (err) {
      console.error("Error updating criteria:", err);
    }
  },

  setCandidateDisposition: async (candidateId, disposition, reason) => {
    const ws = get().currentWorkspace;
    if (!ws) return null;

    const currentState = get().candidateDecisionStates?.[candidateId];
    const workspaceRevisions = [...new Set(
      Object.values(get().candidateDecisionStates || {})
        .flatMap(state => [
          state?.current_referential_revision,
          state?.semantic_triage_referential_revision,
          state?.disposition_referential_revision,
        ])
        .filter(Boolean)
    )];
    const referentialRevision = currentState?.current_referential_revision
      || currentState?.semantic_triage_referential_revision
      || currentState?.disposition_referential_revision
      || ws.active_referential_revision
      || (workspaceRevisions.length === 1 ? workspaceRevisions[0] : null);
    if (!referentialRevision) {
      const message = 'Não há revisão referencial ativa para registrar esta decisão.';
      set({ error: message });
      throw new Error(message);
    }

    const res = await fetch(`${API_BASE}/workspace/${ws.id}/candidate-decisions/disposition`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        candidate_id: candidateId,
        disposition,
        reason,
        actor: 'user',
        referential_revision: referentialRevision,
      }),
    });
    if (!res.ok) {
      throw new Error(`Erro ao registrar decisão do candidato: ${res.status}`);
    }

    const updatedState = await res.json();
    set(state => ({
      candidateDecisionStates: {
        ...state.candidateDecisionStates,
        [candidateId]: {
          ...updatedState,
          is_canonical: state.candidateDecisionStates?.[candidateId]?.is_canonical ?? true,
        },
      },
      candidates: state.candidates.map(candidate => (
        candidate.id === candidateId
          ? {
              ...candidate,
              decision_state: updatedState,
              semantic_triage: updatedState.semantic_triage,
              user_disposition: updatedState.user_disposition,
              analysis_lifecycle: updatedState.analysis_lifecycle,
              evidence_eligibility: updatedState.evidence_eligibility,
            }
          : candidate
      )),
    }));
    return updatedState;
  },

  openCandidateDetail: async (candidateId) => {
    const ws = get().currentWorkspace;
    if (!ws) return;

    const previousDetail = get().selectedCandidateDetail;
    const retainedDetail = String(previousDetail?.candidate?.id) === String(candidateId)
      ? previousDetail : null;
    const requestId = get().detailRequestId + 1;
    const candidate = get().candidates.find((entry) => String(entry.id) === String(candidateId))
      || { id: candidateId };
    set({
      detailRequestId: requestId,
      expandedCandidateId: null,
      isFetchingDetail: true,
      isFetchingFiles: false,
      isPreviewOpen: true,
      selectedCandidateDetail: retainedDetail || { candidate },
    });
    try {
      const detailResponse = await fetch(`${API_BASE}/workspace/${ws.id}/candidate/${candidateId}`);
      if (!detailResponse.ok) {
        throw new Error(`Erro ao buscar detalhes: ${detailResponse.statusText}`);
      }
      const detail = await detailResponse.json();
      if (get().detailRequestId !== requestId) return;
      // The first endpoint deliberately omits files; only the second response
      // can replace a previously acquired file list, including with a real empty.
      const pendingFilesDetail = retainedDetail ? {
        ...detail,
        arquivos: retainedDetail.arquivos || [],
        sections: {
          ...detail.sections,
          files: retainedDetail.sections?.files || detail.sections?.files,
        },
      } : detail;
      set(state => ({
        selectedCandidateDetail: pendingFilesDetail,
        isFetchingDetail: false,
        isFetchingFiles: true,
        candidates: state.candidates.map(candidate =>
          candidate.id === candidateId
            ? hydrateCandidateFromDetail(candidate, detail)
            : candidate
        )
      }));

      const filesResponse = await fetch(
        `${API_BASE}/workspace/${ws.id}/candidate/${candidateId}?fetch_files=true`
      );
      if (!filesResponse.ok) {
        throw new Error(`Erro ao buscar anexos: ${filesResponse.statusText}`);
      }
      const withFiles = await filesResponse.json();
      if (get().detailRequestId !== requestId) return;
      set({ selectedCandidateDetail: withFiles, isFetchingFiles: false });
    } catch (err) {
      if (get().detailRequestId !== requestId) return;
      console.error("Error fetching candidate detail:", err);
      set(state => {
        const requestError = state.isFetchingFiles
          ? 'Não foi possível atualizar os documentos do PNCP. Tente novamente.'
          : 'Não foi possível atualizar os detalhes do PNCP. Tente novamente.';
        const detail = { ...state.selectedCandidateDetail, request_error: requestError };
        if (state.isFetchingFiles) {
          const files = detail.sections?.files || {};
          const fileState = detail.arquivos?.length ? 'stale' : 'failed';
          detail.sections = { ...detail.sections, files: {
            ...files, state: fileState, freshness: fileState,
            errors: [...new Set([...(files.errors || []), requestError])],
          } };
        }
        return { selectedCandidateDetail: detail, isFetchingDetail: false, isFetchingFiles: false };
      });
    }
  },

  retryOpenCandidateDetail: async () => {
    const state = get();
    const detail = state.selectedCandidateDetail;
    if (!state.currentWorkspace || !state.isPreviewOpen || !detail?.candidate?.id
      || state.isFetchingDetail || state.isFetchingFiles) return false;
    const needsRecovery = detail.request_error || Object.values(detail.sections || {}).some(
      section => section.state === 'failed' || section.errors?.length > 0
    );
    if (!needsRecovery) return false;
    await get().openCandidateDetail(detail.candidate.id);
    return true;
  },

  closeCandidateDetail: () => set(state => ({
    detailRequestId: state.detailRequestId + 1,
    isPreviewOpen: false,
    selectedCandidateDetail: null,
    isFetchingDetail: false,
    isFetchingFiles: false,
  })),

  isDownloadingAnalyzedZip: false,
  isDownloadingSelectedZip: false,
  analyzedZipDownloadError: null,
  selectedZipDownloadError: null,
  documentExportProgress: { analyzed: null, selected: null },
  monitorDocumentExport: async (workspaceId, initialJob, requestedScope = initialJob?.requestedScope || initialJob?.scope, options = {}) => {
    if (!workspaceId || !initialJob?.id || !requestedScope
      || String(get().currentWorkspace?.id) !== String(workspaceId)) return false;
    const pollerKey = `${workspaceId}:${initialJob.id}:${requestedScope}`;
    if (documentExportPollers.has(pollerKey)) return documentExportPollers.get(pollerKey);

    const poller = (async () => {
      const isSelected = requestedScope === 'selected';
      const activeField = isSelected ? 'isDownloadingSelectedZip' : 'isDownloadingAnalyzedZip';
      const errorField = isSelected ? 'selectedZipDownloadError' : 'analyzedZipDownloadError';
      if (String(get().currentWorkspace?.id) === String(workspaceId)) {
        set({ [activeField]: true, [errorField]: null });
      }
      let job = initialJob;
      try {
        while (String(get().currentWorkspace?.id) === String(workspaceId)) {
          const res = await fetch(
            `${API_BASE}/workspace/${workspaceId}/document-exports/${encodeURIComponent(job.id)}`,
          );
          if (!res.ok) {
            const detail = await res.json().catch(() => ({}));
            throw new Error(detail.detail || `Não foi possível consultar a exportação (${res.status}).`);
          }
          job = await res.json();
          const projectedJob = { ...job, requestedScope };
          persistDocumentExport(workspaceId, requestedScope, projectedJob);
          if (String(get().currentWorkspace?.id) !== String(workspaceId)) return false;
          set(state => ({
            documentExportProgress: {
              ...state.documentExportProgress,
              [requestedScope]: projectedJob,
            },
          }));

          if (job.status === 'completed' || job.status === 'completed_partial') {
            const autoDownloadKey = `${workspaceId}:${job.id}`;
            if (options.autoDownload && !documentExportAutoDownloads.has(autoDownloadKey)) {
              documentExportAutoDownloads.add(autoDownloadKey);
              triggerNativeDownload(
                `${API_BASE}/workspace/${workspaceId}/document-exports/${encodeURIComponent(job.id)}/download`,
                job.filename || `workspace_${workspaceId.slice(0, 8)}_documentos.zip`,
              );
            }
            if (job.status === 'completed_partial') {
              publishStatusNotice(
                'warning',
                `ZIP preparado com ${job.omitted_count || 0} arquivo(s) omitido(s). Consulte omitted_files.json no pacote.`,
                9000,
              );
            } else {
              publishStatusNotice('success', 'Pacote ZIP pronto para download.');
            }
            return true;
          }
          if (job.status === 'failed') {
            clearDocumentExport(workspaceId, requestedScope);
            set(state => ({
              documentExportProgress: { ...state.documentExportProgress, [requestedScope]: null },
            }));
            throw new Error(job.error || 'A exportação de documentos falhou.');
          }
          if (job.status === 'expired') {
            clearDocumentExport(workspaceId, requestedScope);
            set(state => ({
              documentExportProgress: { ...state.documentExportProgress, [requestedScope]: null },
            }));
            throw new Error('O pacote ZIP expirou. Inicie uma nova exportação.');
          }
          await delay(5000);
        }
        return false;
      } catch (err) {
        const message = err instanceof Error ? err.message : 'Não foi possível concluir a exportação de documentos.';
        if (String(get().currentWorkspace?.id) === String(workspaceId)) {
          set({ [errorField]: message });
          publishStatusNotice('error', message, 9000);
        }
        return false;
      } finally {
        if (String(get().currentWorkspace?.id) === String(workspaceId)) {
          set({ [activeField]: false });
        }
        documentExportPollers.delete(pollerKey);
      }
    })();
    documentExportPollers.set(pollerKey, poller);
    return poller;
  },
  resumeDocumentExports: (workspaceId = get().currentWorkspace?.id) => {
    if (!workspaceId) return;
    for (const requestedScope of ['analyzed', 'selected']) {
      const stored = readDocumentExport(workspaceId, requestedScope);
      if (stored) void get().monitorDocumentExport(workspaceId, stored, requestedScope, { autoDownload: false });
    }
  },
  requestDocumentExport: async (requestedScope, candidateIds = []) => {
    const state = get();
    const ws = state.currentWorkspace;
    const isSelected = requestedScope === 'selected';
    const activeField = isSelected ? 'isDownloadingSelectedZip' : 'isDownloadingAnalyzedZip';
    const errorField = isSelected ? 'selectedZipDownloadError' : 'analyzedZipDownloadError';
    if (!ws || state[activeField]) return false;

    set({ [activeField]: true, [errorField]: null });
    try {
      const res = await fetch(`${API_BASE}/workspace/${ws.id}/document-exports`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ scope: requestedScope, candidate_ids: candidateIds }),
      });
      if (!res.ok) {
        const detail = await res.json().catch(() => ({}));
        throw new Error(detail.detail || `Não foi possível iniciar a exportação (${res.status}).`);
      }
      const job = await res.json();
      if (!job?.id) throw new Error('O servidor não retornou uma exportação válida.');
      const projectedJob = { ...job, requestedScope };
      persistDocumentExport(ws.id, requestedScope, projectedJob);
      if (String(get().currentWorkspace?.id) !== String(ws.id)) return false;
      return await get().monitorDocumentExport(ws.id, projectedJob, requestedScope, { autoDownload: true });
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Não foi possível iniciar a exportação de documentos.';
      if (String(get().currentWorkspace?.id) === String(ws.id)) {
        set({ [activeField]: false, [errorField]: message });
        publishStatusNotice('error', message, 9000);
      }
      return false;
    }
  },
  downloadReadyDocumentExport: async (requestedScope) => {
    const state = get();
    const ws = state.currentWorkspace;
    const isSelected = requestedScope === 'selected';
    const errorField = isSelected ? 'selectedZipDownloadError' : 'analyzedZipDownloadError';
    const stored = ws ? readDocumentExport(ws.id, requestedScope) : null;
    const current = state.documentExportProgress?.[requestedScope] || stored;
    if (!ws || !current?.id) return false;
    try {
      const res = await fetch(
        `${API_BASE}/workspace/${ws.id}/document-exports/${encodeURIComponent(current.id)}`,
      );
      if (!res.ok) {
        const detail = await res.json().catch(() => ({}));
        throw new Error(detail.detail || `Não foi possível consultar a exportação (${res.status}).`);
      }
      const job = await res.json();
      if (String(get().currentWorkspace?.id) !== String(ws.id)) return false;
      if (job.status === 'expired' || job.status === 'failed') {
        clearDocumentExport(ws.id, requestedScope);
        set(currentState => ({
          documentExportProgress: {
            ...currentState.documentExportProgress,
            [requestedScope]: null,
          },
          [errorField]: job.status === 'expired'
            ? 'O pacote ZIP expirou. Inicie uma nova exportação.'
            : (job.error || 'A exportação de documentos falhou.'),
        }));
        return false;
      }
      if (job.status !== 'completed' && job.status !== 'completed_partial') return false;
      const projectedJob = { ...job, requestedScope };
      persistDocumentExport(ws.id, requestedScope, projectedJob);
      set(currentState => ({
        documentExportProgress: {
          ...currentState.documentExportProgress,
          [requestedScope]: projectedJob,
        },
        [errorField]: null,
      }));
      triggerNativeDownload(
        `${API_BASE}/workspace/${ws.id}/document-exports/${encodeURIComponent(job.id)}/download`,
        job.filename || `workspace_${String(ws.id).slice(0, 8)}_documentos.zip`,
      );
      return true;
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Não foi possível baixar o pacote ZIP.';
      if (String(get().currentWorkspace?.id) === String(ws.id)) {
        set({ [errorField]: message });
        publishStatusNotice('error', message, 9000);
      }
      return false;
    }
  },
  downloadSelectedFilesZip: async (candidateIds) => {
    const ids = Array.isArray(candidateIds)
      ? [...new Set(candidateIds
        .map((id) => Number(id))
        .filter((id) => Number.isInteger(id) && id > 0))]
      : [];
    if (ids.length === 0) return false;
    return get().requestDocumentExport('selected', ids);
  },
  downloadAnalyzedFilesZip: async () => get().requestDocumentExport('analyzed', []),

  downloadingCandidateZipIds: [],
  downloadCandidateFilesZip: async (candidateId) => {
    const ws = get().currentWorkspace;
    if (!ws || !candidateId) return;

    set(state => ({
      downloadingCandidateZipIds: [...(state.downloadingCandidateZipIds || []), candidateId]
    }));

    try {
      const res = await fetch(`${API_BASE}/workspace/${ws.id}/candidate/${candidateId}/download-files`);
      if (res.ok) {
        const blob = await res.blob();
        triggerBlobDownload(blob, `contratacao_${candidateId}_arquivos.zip`);
      } else {
        alert("Nenhum arquivo encontrado para esta contratação ou erro ao gerar pacote ZIP.");
      }
    } catch (err) {
      console.error("Erro ao baixar arquivos da contratação:", err);
      alert("Erro ao realizar o download dos arquivos da contratação.");
    } finally {
      set(state => ({
        downloadingCandidateZipIds: (state.downloadingCandidateZipIds || []).filter(id => id !== candidateId)
      }));
    }
  },

  startDeepAnalysis: (candidateIds = null, humanQuestion = null) => {
    const ws = get().currentWorkspace;
    const question = typeof humanQuestion === 'string' ? humanQuestion.trim() : '';
    if (!ws || !question) return null;
    const ids = Array.isArray(candidateIds)
      ? [...new Set(candidateIds.filter((id) => id !== null && id !== undefined))]
      : [];
    const focus = ids.length > 0
      ? ids.map((id) => `@candidate-${id}`).join(' ')
      : 'todo o Workspace';
    const message = ids.length > 0
      ? `Pergunta humana: ${question}\n\nFaça uma análise profunda adaptativa de ${focus}. Use leitura direta quando suficiente, preserve evidências e aprofunde em trajetórias filhas somente quando houver motivo.`
      : `Pergunta humana: ${question}\n\nFaça uma análise profunda adaptativa de todo o Workspace. Comece com cobertura em lote, preserve casos não resolvidos e use fan-out seletivo somente quando houver motivo; entregue uma única síntese do Maestro.`;
    const intent = {
      id: `deep-analysis-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
      message,
      question,
      candidateIds: ids,
    };
    set({
      pendingMaestroIntent: {
        ...intent,
      },
    });
    return intent;
  },

  consumeMaestroIntent: () => {
    const intent = get().pendingMaestroIntent;
    if (intent) set({ pendingMaestroIntent: null });
    return intent;
  },

  fetchReportTargets: async () => {
    const ws = get().currentWorkspace;
    if (!ws) return null;
    const request = { workspaceId: ws.id, sessionId: get().reportSessionId };
    const isCurrent = () => get().reportTargetsRequest === request
      && get().currentWorkspace?.id === ws.id && get().reportSessionId === request.sessionId;
    set({ reportTargetsRequest: request, reportTargets: [], reportTargetsWorkspaceId: null,
      reportTargetsError: null, isFetchingReportTargets: true });
    try {
      const res = await fetch(`${API_BASE}/workspace/${ws.id}/price-evidence/targets`);
      if (!res.ok) {
        const error = await res.json().catch(() => ({}));
        throw new Error(error.detail || `Erro ao carregar alvos da pesquisa: ${res.status}`);
      }
      const data = await res.json();
      if (data.status !== 'sucesso' || !Array.isArray(data.targets)) {
        throw new Error('Não foi possível obter os alvos confirmados da pesquisa.');
      }
      if (!isCurrent()) return null;
      set({ reportTargets: data.targets, reportTargetsWorkspaceId: ws.id, isFetchingReportTargets: false });
      return data;
    } catch (err) {
      if (isCurrent()) set({ reportTargetsError: err.message, isFetchingReportTargets: false });
      return null;
    }
  },

  fetchIssuedReportHistory: async () => {
    const ws = get().currentWorkspace;
    if (!ws) return null;
    const sessionId = get().reportSessionId;
    const isCurrent = () => get().currentWorkspace?.id === ws.id
      && get().reportSessionId === sessionId;
    set({ issuedReportHistoryError: null, isFetchingIssuedReportHistory: true });
    try {
      const res = await fetch(`${API_BASE}/workspace/${ws.id}/relatorio/pdfs-emitidos`);
      if (!res.ok) {
        const error = await res.json().catch(() => ({}));
        throw new Error(error.detail || `Erro ao carregar histórico de PDFs: ${res.status}`);
      }
      const data = await res.json();
      if (!Array.isArray(data)) {
        throw new Error('O histórico de PDFs emitidos retornou um formato inválido.');
      }
      if (!isCurrent()) return null;
      set({ issuedReportHistory: data, isFetchingIssuedReportHistory: false });
      return data;
    } catch (err) {
      if (isCurrent()) {
        set({ issuedReportHistoryError: err.message, isFetchingIssuedReportHistory: false });
      }
      return null;
    }
  },

  downloadIssuedReport: async (reportId, filename = 'Relatorio_Pesquisa_Mercado.pdf') => {
    const ws = get().currentWorkspace;
    if (!ws || !reportId) return false;
    const downloadFilename = filename || 'Relatorio_Pesquisa_Mercado.pdf';
    const workspaceName = ws.nome || ws.descricao_necessidade || ws.id;
    try {
      const res = await fetch(
        `${API_BASE}/workspace/${ws.id}/relatorio/pdfs-emitidos/${encodeURIComponent(reportId)}/download`
      );
      if (!res.ok) {
        const error = await res.json().catch(() => ({}));
        throw new Error(error.detail || `Erro ao baixar PDF emitido: ${res.status}`);
      }
      const blob = await res.blob();
      triggerBlobDownload(blob, downloadFilename);
      return true;
    } catch (err) {
      const origin = get().currentWorkspace?.id !== ws.id ? ` (workspace “${workspaceName}”)` : '';
      publishStatusNotice('error', `Falha ao baixar “${downloadFilename}”${origin}: ${err.message}`);
      return false;
    }
  },

  fetchReportPreview: async (metricaReferencia = 'mediana', observacoesUsuario = '', referenceTargetKey = null, reportObservationIds = null) => {
    const ws = get().currentWorkspace;
    if (!ws) return null;
    const body = {
      metrica_referencia: metricaReferencia,
      observacoes_usuario: observacoesUsuario,
      ...(referenceTargetKey ? { reference_target_key: referenceTargetKey } : {}),
      ...(reportObservationIds !== null ? { report_observation_ids: reportObservationIds } : {}),
    };
    const request = { workspaceId: ws.id, sessionId: get().reportSessionId, body };
    const isCurrent = () => get().reportPreviewRequest === request
      && get().currentWorkspace?.id === ws.id && get().reportSessionId === request.sessionId;
    set({ isFetchingReportPreview: true, reportPreviewData: null, reportPreviewError: null,
      reportExportError: null, reportPreviewRequest: request });
    try {
      const res = await fetch(`${API_BASE}/workspace/${ws.id}/relatorio/preview`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body)
      });

      if (!res.ok) {
        const error = await res.json().catch(() => ({}));
        throw new Error(error.detail || `Erro ao gerar prévia do relatório: ${res.status}`);
      }

      const data = await res.json();
      if (!isCurrent()) return null;
      if ((referenceTargetKey && data.reference_target_key !== referenceTargetKey)
        || (data.workspace_id && data.workspace_id !== ws.id)) {
        throw new Error('A prévia recebida não corresponde ao alvo da pesquisa selecionado.');
      }
      set({ reportPreviewData: data, isFetchingReportPreview: false });
      return data;
    } catch (err) {
      if (isCurrent()) set({ reportPreviewData: null, reportPreviewError: err.message, isFetchingReportPreview: false });
      return null;
    }
  },

  exportReport: async (metricaReferencia = 'mediana', observacoesUsuario = '', format = 'excel', referenceTargetKey = null, reportObservationIds = null) => {
    const ws = get().currentWorkspace;
    if (!ws) return false;
    const sessionId = get().reportSessionId;
    const previewRequest = get().reportPreviewRequest;
    const isCurrent = () => get().currentWorkspace?.id === ws.id && get().reportSessionId === sessionId
      && get().reportPreviewRequest === previewRequest;
    set({ reportExportError: null });

    try {
      const res = await fetch(`${API_BASE}/workspace/${ws.id}/relatorio/export`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          metrica_referencia: metricaReferencia,
          observacoes_usuario: observacoesUsuario,
          format: format,
          ...(referenceTargetKey ? { reference_target_key: referenceTargetKey } : {}),
          ...(reportObservationIds !== null ? { report_observation_ids: reportObservationIds } : {}),
        })
      });

      if (!res.ok) {
        const error = await res.json().catch(() => ({}));
        throw new Error(error.detail || `Erro ao exportar relatório: ${res.status}`);
      }

      const blob = await res.blob();
      if (!isCurrent()) return false;
      const url = window.URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;

      let ext = 'xlsx';
      if (format === 'pdf') ext = 'pdf';
      if (format === 'json') ext = 'json';

      a.download = `Relatorio_Pesquisa_Mercado_${ws.id.substring(0, 8)}.${ext}`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      window.URL.revokeObjectURL(url);
      if (format === 'pdf') {
        await get().fetchIssuedReportHistory();
      }
      return true;
    } catch (err) {
      if (isCurrent()) set({ reportExportError: `Falha ao exportar relatório: ${err.message}` });
      return false;
    }
  },

  // ── Preferências do Usuário (Chat) ──────────────────────────────────────
  defaultChatLayout: (() => {
    try {
      return localStorage.getItem('maestro_default_chat_layout') || 'floating';
    } catch {
      return 'floating';
    }
  })(),

  workspaceBrowserAppearance: readPreference(
    WORKSPACE_BROWSER_APPEARANCE_KEY,
    ['clean', 'normal'],
    'clean',
  ),

  workspaceDetailPlacement: readPreference(
    WORKSPACE_DETAIL_PLACEMENT_KEY,
    ['below', 'side'],
    'below',
  ),

  setDefaultChatLayout: (layout) => {
    try {
      localStorage.setItem('maestro_default_chat_layout', layout);
    } catch {}
    set({ defaultChatLayout: layout });
  },

  setWorkspaceBrowserAppearance: (appearance) => {
    if (!['clean', 'normal'].includes(appearance)) return;
    persistPreference(WORKSPACE_BROWSER_APPEARANCE_KEY, appearance);
    set({ workspaceBrowserAppearance: appearance });
  },

  setWorkspaceDetailPlacement: (placement) => {
    if (!['below', 'side'].includes(placement)) return;
    persistPreference(WORKSPACE_DETAIL_PLACEMENT_KEY, placement);
    set({ workspaceDetailPlacement: placement });
  }
}));

