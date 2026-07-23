import { create } from 'zustand';

const API_BASE = 'http://localhost:8000/api';

export const useWorkspaceStore = create((set, get) => ({
  currentWorkspace: null,
  candidates: [],
  selectedCandidateDetail: null,
  isPreviewOpen: false,
  activeTab: 'home',
  workspacesHistory: [],
  evaluatingCandidateIds: [],

  isLoadingWorkspace: false,
  isLoadingCandidates: false,
  isEvaluatingBatch: false,
  isFetchingDetail: false,
  error: null,


  setActiveTab: (tab) => set({ activeTab: tab }),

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
      set({ currentWorkspace: ws, isLoadingWorkspace: false, activeTab: 'workspace' });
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


  loadWorkspace: async (workspaceId) => {
    set({ isLoadingWorkspace: true, error: null });
    try {
      const res = await fetch(`${API_BASE}/workspace/${workspaceId}`);
      if (!res.ok) throw new Error("Workspace não encontrado");
      const ws = await res.json();
      set({ currentWorkspace: ws, isLoadingWorkspace: false, activeTab: 'workspace' });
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
        set({ candidates: data });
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
        set({ candidates: data, isLoadingCandidates: false });

        // Lazy Auto-Triagem Trigger: Strictly 1 candidate at a time when idle
        const ws = get().currentWorkspace;
        const isEvaluating = get().isEvaluatingBatch;
        if (ws && ws.auto_triage_enabled && !isEvaluating) {
          const pending = data.filter(c => (c.triagem_resultado ?? c.slm_tier) === null || (c.triagem_resultado ?? c.slm_tier) === undefined);
          if (pending.length > 0) {
            get().evaluateBatch(1);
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

  evaluateBatch: async (limit = 20, candidateIds = null) => {
    const ws = get().currentWorkspace;
    if (!ws) return;

    let targetIds = candidateIds;
    if (!targetIds) {
      const candidates = get().candidates;
      targetIds = candidates
        .filter((c) => c.slm_tier === null || c.slm_tier === undefined)
        .slice(0, limit)
        .map((c) => c.id);
    }

    if (!targetIds || targetIds.length === 0) return;

    set({ isEvaluatingBatch: true });
    let hasError = false;
    try {
      // Process 1 candidate at a time sequentially so the visual accent highlights strictly 1 card at a time
      for (const candId of targetIds) {
        set({ evaluatingCandidateIds: [candId] });
        const res = await fetch(`${API_BASE}/workspace/${ws.id}/evaluate-batch`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ limit: 1, candidate_ids: [candId] })
        });
        if (!res.ok) {
          hasError = true;
          break;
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

    set({ isFetchingDetail: true, isPreviewOpen: true });
    try {
      const res = await fetch(`${API_BASE}/workspace/${ws.id}/candidate/${candidateId}`);
      if (res.ok) {
        const detail = await res.json();
        set({ selectedCandidateDetail: detail, isFetchingDetail: false });
      }
    } catch (err) {
      console.error("Error fetching candidate detail:", err);
      set({ isFetchingDetail: false });
    }
  },

  closeCandidateDetail: () => set({ isPreviewOpen: false, selectedCandidateDetail: null }),

  isDownloadingZip: false,
  downloadAllFilesZip: async () => {
    const ws = get().currentWorkspace;
    if (!ws) return;

    set({ isDownloadingZip: true });
    try {
      const res = await fetch(`${API_BASE}/workspace/${ws.id}/download-all-files`);
      if (res.ok) {
        const blob = await res.blob();
        const url = window.URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = `workspace_${ws.id.slice(0, 8)}_arquivos.zip`;
        document.body.appendChild(a);
        a.click();
        a.remove();
        window.URL.revokeObjectURL(url);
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
        const url = window.URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = `contratacao_${candidateId}_arquivos.zip`;
        document.body.appendChild(a);
        a.click();
        a.remove();
        window.URL.revokeObjectURL(url);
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
  }
}));
