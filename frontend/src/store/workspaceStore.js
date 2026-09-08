import { create } from 'zustand';
import { PNCPQueueEngine } from '../services/pncpQueueEngine';
import { API_BASE } from '../config/api';

const ACTIVE_CONVERSATION_STORAGE_PREFIX = 'maestro_active_conversation:';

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
  if (!workspaceId || !conversationId || typeof window === 'undefined' || !window.localStorage) return;
  try {
    window.localStorage.setItem(activeConversationStorageKey(workspaceId), conversationId);
  } catch {
    // Browser storage is a convenience for restoring UI focus. Durable chat
    // data remains server-owned, so storage failures must not block the app.
  }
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

function createThreadStateFromConversation(conversation) {
  return {
    id: conversation.id,
    title: conversation.title,
    createdAt: conversation.created_at ? new Date(conversation.created_at).getTime() : Date.now(),
    updatedAt: conversation.updated_at ? new Date(conversation.updated_at).getTime() : undefined,
    messages: [],
    thoughts: [],
    sdkConversationId: conversation.sdk_conversation_id || null,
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
  candidates: [],
  candidateDecisionStates: {},
  selectedCandidateDetail: null,
  isPreviewOpen: false,
  activeTab: 'home',
  workspacesHistory: [],
  evaluatingCandidateIds: [],

  // Multi-Thread State
  threads: [{ id: 'default', title: 'Conversa Principal', createdAt: Date.now(), messages: [], thoughts: [], activity: [], sdkConversationId: null }],
  activeThreadId: 'default',
  conversationsLoadedForWorkspace: null,

  isLoadingWorkspace: false,
  isLoadingCandidates: false,
  isEvaluatingBatch: false,
  isFetchingDetail: false,
  isFetchingFiles: false,
  detailRequestId: 0,
  expandedCandidateId: null,
  error: null,

  // Deep Analysis SSE State
  analysisStatus: 'idle',
  analysisProgress: { atual: 0, total: 0 },
  analysisMessage: '',
  checkpointData: null,
  activeEventSource: null,
  activeTurnId: null,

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

    // Auto-continuation rule: When queue becomes empty, auto-scan candidates state for remaining unhydrated entries
    engine.onQueueEmpty = () => {
      const state = get();
      if (!state.candidates || state.candidates.length === 0) return;
      const unCachedIds = state.candidates
        .filter(c => !c.metadata_json && !engine.fetchedSet.has(c.id))
        .map(c => c.id);
      if (unCachedIds.length > 0) {
        engine.enqueueCandidates(unCachedIds);
      }
    };

    return engine;
  })(),

  // Relatório Consolidado (Fase 3 - Art. 23)
  isReportModalOpen: false,
  isFetchingReportPreview: false,
  reportPreviewData: null,

  setReportModalOpen: (open) => set({ isReportModalOpen: open }),
  toggleCandidateExpansion: (candidateId) => set(state => ({
    expandedCandidateId: state.expandedCandidateId === candidateId ? null : candidateId,
  })),
  setActiveTab: (tab) => {
    if (tab === 'home') {
      get().pncpQueueEngine.reset();
    }
    set({ activeTab: tab });
  },
  closeWorkspace: () => {
    get().pncpQueueEngine.reset();
    set({
      currentWorkspace: null,
      candidates: [],
      candidateDecisionStates: {},
      activeTab: 'home',
      selectedCandidateDetail: null,
      isPreviewOpen: false,
      expandedCandidateId: null,
      threads: [{ id: 'default', title: 'Conversa Principal', createdAt: Date.now(), messages: [], thoughts: [], activity: [], sdkConversationId: null }],
      activeThreadId: 'default',
      conversationsLoadedForWorkspace: null,
    });
  },

  // Thread Actions
  loadConversations: async (workspaceId) => {
    if (!workspaceId) return [];
    try {
      const res = await fetch(`${API_BASE}/workspace/${workspaceId}/conversations`);
      if (!res.ok) throw new Error(`Erro ao carregar conversas: ${res.status}`);
      const data = await res.json();
      const threads = (Array.isArray(data) ? data : []).map(createThreadStateFromConversation);
      if (threads.length > 0) {
        const currentActiveThreadId = get().activeThreadId;
        const storedActiveThreadId = readStoredActiveConversation(workspaceId);
        const nextActiveThreadId = threads.some(t => t.id === storedActiveThreadId)
          ? storedActiveThreadId
          : threads.some(t => t.id === currentActiveThreadId)
            ? currentActiveThreadId
            : threads[0].id;
        set({
          threads,
          activeThreadId: nextActiveThreadId,
          conversationsLoadedForWorkspace: workspaceId,
        });
        persistActiveConversation(workspaceId, nextActiveThreadId);
      }
      return threads;
    } catch (err) {
      console.error('Error loading workspace conversations:', err);
      set({ error: err.message });
      return [];
    }
  },
  loadCandidateDecisionStates: async (workspaceId) => {
    if (!workspaceId) return {};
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
      set(current => ({
        candidateDecisionStates: states,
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
      return {};
    }
  },
  createThread: async (title) => {
    const workspaceId = get().currentWorkspace?.id;
    if (!workspaceId) return null;
    try {
      const res = await fetch(`${API_BASE}/workspace/${workspaceId}/conversations`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ title: title || 'Nova Conversa' }),
      });
      if (!res.ok) throw new Error(`Erro ao criar conversa: ${res.status}`);
      const conversation = await res.json();
      const newThread = createThreadStateFromConversation(conversation);
      set(state => ({
        threads: [...state.threads, newThread],
        activeThreadId: newThread.id,
      }));
      persistActiveConversation(workspaceId, newThread.id);
      return newThread;
    } catch (err) {
      console.error('Error creating workspace conversation:', err);
      set({ error: err.message });
      return null;
    }
  },
  switchThread: (threadId) => {
    const state = get();
    if (!state.threads.some(t => t.id === threadId)) return;
    set({ activeThreadId: threadId });
    persistActiveConversation(state.currentWorkspace?.id, threadId);
  },
  deleteThread: async (threadId) => {
    const workspaceId = get().currentWorkspace?.id;
    if (!workspaceId || !threadId) return false;
    try {
      const res = await fetch(`${API_BASE}/workspace/${workspaceId}/conversations/${threadId}`, {
        method: 'DELETE',
      });
      if (!res.ok) {
        const detail = await res.json().catch(() => ({}));
        throw new Error(detail.detail || `Erro ao excluir conversa: ${res.status}`);
      }
      const data = await res.json();
      const replacement = data.replacement_conversation;
      set(state => {
        const remaining = state.threads.filter(t => t.id !== threadId);
        if (replacement && !remaining.some(t => t.id === replacement.id)) {
          remaining.push(createThreadStateFromConversation(replacement));
        }
        return {
          threads: remaining,
          activeThreadId: state.activeThreadId === threadId
            ? (replacement?.id || remaining[0]?.id || null)
            : state.activeThreadId,
        };
      });
      persistActiveConversation(workspaceId, get().activeThreadId);
      return true;
    } catch (err) {
      console.error('Error deleting workspace conversation:', err);
      set({ error: err.message });
      return false;
    }
  },
  renameThread: async (threadId, newTitle) => {
    const workspaceId = get().currentWorkspace?.id;
    if (!workspaceId || !threadId) return false;
    try {
      const res = await fetch(`${API_BASE}/workspace/${workspaceId}/conversations/${threadId}`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ title: newTitle }),
      });
      if (!res.ok) {
        const detail = await res.json().catch(() => ({}));
        throw new Error(detail.detail || `Erro ao renomear conversa: ${res.status}`);
      }
      const conversation = await res.json();
      set(state => ({
        threads: state.threads.map(t => t.id === threadId ? {
          ...t,
          title: conversation.title,
          updatedAt: conversation.updated_at ? new Date(conversation.updated_at).getTime() : t.updatedAt,
        } : t),
      }));
      return true;
    } catch (err) {
      console.error('Error renaming workspace conversation:', err);
      set({ error: err.message });
      return false;
    }
  },
  updateThreadState: (threadId, updates) => set(state => ({
    threads: state.threads.map(t => t.id === threadId ? { ...t, ...updates } : t)
  })),

  fetchWorkspacesHistory: async () => {
    try {
      const res = await fetch(`${API_BASE}/workspaces`);
      if (res.ok) {
        const data = await res.json();
        set({ workspacesHistory: data });
      }
    } catch (err) {
      console.error("Error fetching workspace history:", err);
    }
  },

  createWorkspace: async (descricaoNecessidade, criterios, maxResults = 200, tipoBusca = 'editais') => {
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
      set({
        currentWorkspace: ws,
        isLoadingWorkspace: false,
        activeTab: 'workspace',
        threads: [],
        activeThreadId: null,
        conversationsLoadedForWorkspace: null,
      });
      await get().loadConversations(ws.id);
      await get().loadCandidates(ws.id);
      get().fetchWorkspacesHistory();
      return ws;
    } catch (err) {
      set({ error: err.message, isLoadingWorkspace: false });
      return null;
    }
  },

  toggleAutoTriage: async (enabled) => {
    const ws = get().currentWorkspace;
    if (!ws) return;

    try {
      const res = await fetch(`${API_BASE}/workspace/${ws.id}/auto-triage`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ enabled })
      });

      if (res.ok) {
        const data = await res.json();
        set(state => ({
          currentWorkspace: state.currentWorkspace ? { ...state.currentWorkspace, auto_triage_enabled: data.auto_triage_enabled } : null
        }));

        if (enabled) {
          get().loadCandidates(ws.id);
        }
      }
    } catch (err) {
      console.error("Error toggling auto-triage:", err);
    }
  },

  toggleLlmBatch: async (enabled, batchSize = null) => {
    const ws = get().currentWorkspace;
    if (!ws) return;

    try {
      const res = await fetch(`${API_BASE}/workspace/${ws.id}/llm-batch`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ enabled, batch_size: batchSize })
      });

      if (res.ok) {
        const data = await res.json();
        set(state => ({
          currentWorkspace: state.currentWorkspace ? {
            ...state.currentWorkspace,
            llm_batch_enabled: data.llm_batch_enabled,
            llm_batch_size: data.llm_batch_size
          } : null
        }));
      }
    } catch (err) {
      console.error("Error toggling LLM batch mode:", err);
    }
  },


  loadWorkspace: async (workspaceId) => {
    set({ isLoadingWorkspace: true, error: null });
    try {
      const res = await fetch(`${API_BASE}/workspace/${workspaceId}`);
      if (!res.ok) throw new Error("Workspace não encontrado");
      const ws = await res.json();
      set({
        currentWorkspace: ws,
        candidateDecisionStates: {},
        isLoadingWorkspace: false,
        activeTab: 'workspace',
        threads: [],
        activeThreadId: null,
        conversationsLoadedForWorkspace: null,
      });
      await get().loadConversations(workspaceId);
      await get().loadCandidates(workspaceId);
    } catch (err) {
      set({ error: err.message, isLoadingWorkspace: false });
    }
  },




  silentReloadCandidates: async (workspaceId) => {
    try {
      const res = await fetch(`${API_BASE}/workspace/${workspaceId}/candidates?limit=200`);
      if (res.ok) {
        const data = await res.json();
        set(state => ({
          candidates: data,
          currentWorkspace: state.currentWorkspace
            ? { ...state.currentWorkspace, total_candidates: data.length }
            : null
        }));
        await get().loadCandidateDecisionStates(workspaceId);

        if (Array.isArray(data) && data.length > 0) {
          const unCachedIds = data.filter(c => !c.metadata_json || (c.valor_estimado === null && !c.sigiloso)).map(c => c.id);
          if (unCachedIds.length > 0) {
            get().pncpQueueEngine.enqueueCandidates(unCachedIds);
          }
        }
      }
    } catch (err) {
      console.error("Error silently reloading candidates:", err);
    }
  },

  loadCandidates: async (workspaceId, triagemResultado = null, userFlag = null) => {
    if (get().candidates.length === 0) {
      set({ isLoadingCandidates: true });
    }
    try {
      let url = `${API_BASE}/workspace/${workspaceId}/candidates?limit=200`;
      if (triagemResultado) url += `&triagem_resultado=${triagemResultado}`;
      if (userFlag) url += `&user_flag=${userFlag}`;

      const res = await fetch(url);
      if (res.ok) {
        const data = await res.json();
        set(state => ({
          candidates: data,
          isLoadingCandidates: false,
          currentWorkspace: (!triagemResultado && !userFlag && state.currentWorkspace)
            ? { ...state.currentWorkspace, total_candidates: data.length }
            : state.currentWorkspace
        }));
        await get().loadCandidateDecisionStates(workspaceId);

        // Reset queue engine on new load to clear stale candidate IDs from previous views
        get().pncpQueueEngine.reset();

        // Auto-start pre-fetch for any candidate missing metadata or estimated values
        if (Array.isArray(data) && data.length > 0) {
          const unCachedIds = data.filter(c => !c.metadata_json || (c.valor_estimado === null && !c.sigiloso)).map(c => c.id);
          if (unCachedIds.length > 0) {
            get().pncpQueueEngine.enqueueCandidates(unCachedIds);
          }
        }

        // Lazy Auto-Triagem Trigger: respeita as configurações de Prompt Lote LLM se ativadas
        const ws = get().currentWorkspace;
        const isEvaluating = get().isEvaluatingBatch;
        if (ws && ws.auto_triage_enabled && !isEvaluating) {
          const pending = data.filter(c => (c.triagem_resultado ?? c.slm_tier) === null || (c.triagem_resultado ?? c.slm_tier) === undefined);
          if (pending.length > 0) {
            const autoBatchSize = ws.llm_batch_enabled ? (ws.llm_batch_size || 10) : 1;
            get().evaluateBatch(autoBatchSize);
          }
        }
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

  flagCandidate: async (candidateId, flag) => {
    const ws = get().currentWorkspace;
    if (!ws) return;

    // Optimistic UI update
    set(state => ({
      candidates: state.candidates.map(c => 
        c.id === candidateId ? { ...c, user_flag: flag } : c
      )
    }));

    try {
      const res = await fetch(`${API_BASE}/workspace/${ws.id}/flag`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ candidate_id: candidateId, user_flag: flag })
      });

      if (res.ok) {
        // Trigger active learning re-ranking load
        await get().loadCandidates(ws.id);
      }
    } catch (err) {
      console.error("Error flagging candidate:", err);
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
        [candidateId]: updatedState,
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

  evaluateBatch: async (limit = 20, candidateIds = null) => {
    const ws = get().currentWorkspace;
    if (!ws) return;

    let targetIds = candidateIds;
    if (!targetIds) {
      const candidates = get().candidates;
      targetIds = candidates
        .filter((c) => (
          c.user_disposition !== 'excluded'
          && ((c.triagem_resultado ?? c.slm_tier) === null || (c.triagem_resultado ?? c.slm_tier) === undefined)
        ))
        .slice(0, limit)
        .map((c) => c.id);
    }

    if (!targetIds || targetIds.length === 0) return;

    set({ isEvaluatingBatch: true });
    let hasError = false;
    try {
      const isLlmBatchOn = !!ws.llm_batch_enabled;
      const stepSize = isLlmBatchOn ? (ws.llm_batch_size || 10) : 1;

      // Agrupa targetIds em sublotes de tamanho stepSize (1 por 1 se Lote LLM DESLIGADO, ou N por N se LIGADO)
      for (let i = 0; i < targetIds.length; i += stepSize) {
        const chunkIds = targetIds.slice(i, i + stepSize);
        set({ evaluatingCandidateIds: chunkIds });

        const res = await fetch(`${API_BASE}/workspace/${ws.id}/evaluate-batch`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ limit: chunkIds.length, candidate_ids: chunkIds })
        });

        if (!res.ok) {
          hasError = true;
          break;
        }

        const evaluatedChunk = await res.json();

        // Atualiza otimisticamente os candidatos na interface assim que o sublote retorna
        if (Array.isArray(evaluatedChunk) && evaluatedChunk.length > 0) {
          set(state => {
            const evalMap = new Map(evaluatedChunk.map(c => [c.id, c]));
            return {
              candidates: state.candidates.map(c => evalMap.get(c.id) || c)
            };
          });
        }
      }
    } catch (err) {
      console.error("Error evaluating batch:", err);
      hasError = true;
    } finally {
      set({ isEvaluatingBatch: false, evaluatingCandidateIds: [] });
    }

    if (!hasError) {
      await get().loadCandidates(ws.id);
    }
  },


  openCandidateDetail: async (candidateId) => {
    const ws = get().currentWorkspace;
    if (!ws) return;

    const requestId = get().detailRequestId + 1;
    set({ detailRequestId: requestId, isFetchingDetail: true, isFetchingFiles: false, isPreviewOpen: true });
    try {
      const detailResponse = await fetch(`${API_BASE}/workspace/${ws.id}/candidate/${candidateId}`);
      if (!detailResponse.ok) {
        throw new Error(`Erro ao buscar detalhes: ${detailResponse.statusText}`);
      }
      const detail = await detailResponse.json();
      if (get().detailRequestId !== requestId) return;
      set(state => ({
        selectedCandidateDetail: detail,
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
      console.error("Error fetching candidate detail:", err);
      set({ isFetchingDetail: false, isFetchingFiles: false });
    }
  },

  closeCandidateDetail: () => set(state => ({
    detailRequestId: state.detailRequestId + 1,
    isPreviewOpen: false,
    selectedCandidateDetail: null,
    isFetchingFiles: false,
  })),

  isDownloadingZip: false,
  downloadAllFilesZip: async () => {
    const ws = get().currentWorkspace;
    if (!ws) return;

    set({ isDownloadingZip: true });
    try {
      const res = await fetch(`${API_BASE}/workspace/${ws.id}/download-all-files`);
      if (res.ok) {
        const blob = await res.blob();
        triggerBlobDownload(blob, `workspace_${ws.id.slice(0, 8)}_arquivos.zip`);
      } else {
        alert("Nenhum arquivo encontrado para baixar ou erro ao gerar pacote ZIP.");
      }
    } catch (err) {
      console.error("Erro ao baixar arquivos do workspace:", err);
      alert("Erro ao realizar o download dos arquivos.");
    } finally {
      set({ isDownloadingZip: false });
    }
  },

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

  startDeepAnalysis: async (candidateIds = null) => {
    const ws = get().currentWorkspace;
    if (!ws) return;

    // Close any previous EventSource
    if (get().activeEventSource) {
      get().activeEventSource.close();
    }

    set({
      analysisStatus: 'iniciando',
      analysisProgress: { atual: 0, total: 0 },
      analysisMessage: 'Conectando ao agente de análise profunda...',
      checkpointData: null
    });

    try {
      const res = await fetch(`${API_BASE}/workspace/${ws.id}/deep_analysis/iniciar`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ candidate_ids: candidateIds })
      });

      if (!res.ok) throw new Error('Falha ao iniciar análise profunda');

      const data = await res.json();
      const sseUrl = `${API_BASE.replace('/api', '')}${data.stream_url}`;
      const es = new EventSource(sseUrl);

      set({ activeEventSource: es });

      const rememberTurn = (payload) => {
        if (payload?.turn_id) set({ activeTurnId: payload.turn_id });
      };

      es.addEventListener('iniciando', (e) => {
        if (get().activeEventSource !== es) return;
        const payload = JSON.parse(e.data);
        rememberTurn(payload);
        set({ analysisStatus: 'iniciando', analysisMessage: payload.mensagem });
      });

      es.addEventListener('varredura', (e) => {
        if (get().activeEventSource !== es) return;
        const payload = JSON.parse(e.data);
        rememberTurn(payload);
        set({ analysisStatus: 'varredura', analysisMessage: payload.mensagem });
        get().loadCandidates(ws.id);
      });

      es.addEventListener('checkpoint', (e) => {
        if (get().activeEventSource !== es) return;
        const payload = JSON.parse(e.data);
        rememberTurn(payload);
        set({
          analysisStatus: 'checkpoint',
          checkpointData: payload,
          analysisMessage: payload.mensagem
        });
      });

      es.addEventListener('analisando', (e) => {
        if (get().activeEventSource !== es) return;
        const payload = JSON.parse(e.data);
        rememberTurn(payload);
        set({
          analysisStatus: 'analisando',
          analysisProgress: payload.progresso,
          analysisMessage: `Analisando PDFs de: ${payload.orgao_nome}...`
        });
      });

      es.addEventListener('candidato', (e) => {
        if (get().activeEventSource !== es) return;
        const payload = JSON.parse(e.data);
        rememberTurn(payload);
        set(state => ({
          analysisProgress: payload.progresso,
          candidates: state.candidates.map(c =>
            c.id === payload.candidato_id
              ? {
                  ...c,
                  analise_profunda_json: payload.analise ? JSON.stringify(payload.analise) : c.analise_profunda_json,
                  analise_profunda_status: payload.status
                }
              : c
          )
        }));
      });

      es.addEventListener('pipeline_step', (e) => {
        if (get().activeEventSource !== es) return;
        const payload = JSON.parse(e.data);
        rememberTurn(payload);
        if (payload.status === 'cancelled' || payload.status === 'stopped') {
          set({ analysisStatus: 'parado', analysisMessage: 'Stopped', activeEventSource: null, activeTurnId: null });
          es.close();
        }
      });

      es.addEventListener('concluido', (e) => {
        if (get().activeEventSource !== es) return;
        const payload = JSON.parse(e.data);
        set({
          analysisStatus: 'concluido',
          analysisMessage: payload.mensagem,
          activeEventSource: null,
          activeTurnId: null,
        });
        es.close();
        get().loadCandidates(ws.id);
      });

      es.addEventListener('erro', (e) => {
        if (get().activeEventSource !== es) return;
        const payload = JSON.parse(e.data);
        set({
          analysisStatus: 'erro',
          analysisMessage: `Erro na análise: ${payload.mensagem}`,
          activeEventSource: null,
          activeTurnId: null,
        });
        es.close();
      });

      es.onerror = (err) => {
        if (get().activeEventSource !== es) return;
        console.error('SSE Error:', err);
        set({ activeEventSource: null });
        es.close();
      };
    } catch (err) {
      console.error('Erro ao conectar SSE:', err);
      set({ analysisStatus: 'erro', analysisMessage: err.message, activeEventSource: null, activeTurnId: null });
    }
  },

  respondCheckpoint: async (payload) => {
    const ws = get().currentWorkspace;
    if (!ws) return;

    try {
      set({ analysisStatus: 'analisando', analysisMessage: 'Processando sua decisão...' });
      const activeThread = get().threads.find((thread) => thread.id === get().activeThreadId);
      const checkpointData = activeThread?.checkpointData || get().checkpointData;
      const activeTurn = activeThread?.turns?.find((turn) => ['awaiting_input', 'waiting_for_input'].includes(turn.outcome_status));
      const endpoint = activeTurn
        ? `${API_BASE}/workspace/${ws.id}/turns/${activeTurn.id}/input`
        : `${API_BASE}/workspace/${ws.id}/deep_analysis/checkpoint`;
      const body = activeTurn
        ? {
            checkpoint_id: payload?.checkpoint_id || checkpointData?.checkpoint_id || '',
            resposta: payload?.resposta || payload?.mensagem_livre || payload?.answer || '',
            selected_option_ids: payload?.selected_option_ids || (payload?.acao ? [payload.acao] : undefined),
          }
        : payload;
      const response = await fetch(endpoint, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body)
      });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      if (activeThread?.id) {
        set((state) => ({
          threads: state.threads.map((thread) => thread.id === activeThread.id
            ? { ...thread, checkpointData: null, analysisStatus: 'analisando' }
            : thread),
        }));
      }
    } catch (err) {
      console.error('Erro ao responder checkpoint:', err);
      set({ analysisStatus: 'erro', analysisMessage: 'Não foi possível enviar sua resposta.' });
    }
  },

  cancelDeepAnalysis: async () => {
    const ws = get().currentWorkspace;
    const activeThread = get().threads.find((thread) => thread.id === get().activeThreadId);
    const activeTurn = activeThread?.turns?.find((turn) => ['running', 'awaiting_input', 'waiting_for_input'].includes(turn.outcome_status));
    const turnId = activeTurn?.id || get().activeTurnId;
    if (ws && turnId) {
      try {
        const response = await fetch(`${API_BASE}/workspace/${ws.id}/turns/${turnId}/cancel`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
        });
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
      } catch (err) {
        console.error('Erro ao cancelar turno:', err);
        return;
      }
    }
    const es = get().activeEventSource;
    if (es) {
      es.close();
    }
    set({ analysisStatus: 'parado', analysisMessage: 'Stopped', activeEventSource: null, activeTurnId: null });
  },

  fetchReportPreview: async (candidateIds = null, metricaReferencia = 'mediana', observacoesUsuario = '') => {
    const ws = get().currentWorkspace;
    if (!ws) return null;

    set({ isFetchingReportPreview: true });
    try {
      const res = await fetch(`${API_BASE}/workspace/${ws.id}/relatorio/preview`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          candidate_ids: candidateIds,
          metrica_referencia: metricaReferencia,
          observacoes_usuario: observacoesUsuario
        })
      });

      if (!res.ok) {
        throw new Error(`Erro ao gerar prévia do relatório: ${res.statusText}`);
      }

      const data = await res.json();
      set({ reportPreviewData: data, isFetchingReportPreview: false });
      return data;
    } catch (err) {
      console.error('Erro no preview do relatório:', err);
      set({ isFetchingReportPreview: false });
      return null;
    }
  },

  exportReport: async (candidateIds = null, metricaReferencia = 'mediana', observacoesUsuario = '', format = 'excel') => {
    const ws = get().currentWorkspace;
    if (!ws) return false;

    try {
      const res = await fetch(`${API_BASE}/workspace/${ws.id}/relatorio/export`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          candidate_ids: candidateIds,
          metrica_referencia: metricaReferencia,
          observacoes_usuario: observacoesUsuario,
          format: format
        })
      });

      if (!res.ok) {
        throw new Error(`Erro ao exportar relatório: ${res.statusText}`);
      }

      const blob = await res.blob();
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
      return true;
    } catch (err) {
      console.error('Erro na exportação do relatório:', err);
      alert(`Falha ao exportar relatório: ${err.message}`);
      return false;
    }
  },

  // ── Preferências do Usuário (Chat & Raciocínio) ──────────────────────────
  showThinking: (() => {
    try {
      return localStorage.getItem('maestro_show_thinking') === 'true';
    } catch {
      return false;
    }
  })(),

  defaultChatLayout: (() => {
    try {
      return localStorage.getItem('maestro_default_chat_layout') || 'floating';
    } catch {
      return 'floating';
    }
  })(),

  setShowThinking: (show) => {
    try {
      localStorage.setItem('maestro_show_thinking', String(show));
    } catch {}
    set({ showThinking: show });
  },

  setDefaultChatLayout: (layout) => {
    try {
      localStorage.setItem('maestro_default_chat_layout', layout);
    } catch {}
    set({ defaultChatLayout: layout });
  }
}));

