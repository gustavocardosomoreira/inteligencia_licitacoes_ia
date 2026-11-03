import { useEffect } from 'react';
import { useWorkspaceStore } from '../store/workspaceStore';
import { syncCandidateHydrationFocus } from '../services/candidateHydrationFocus';

export function useCandidateHydrationFocus() {
  const workspaceId = useWorkspaceStore(state => state.currentWorkspace?.id);
  const candidateId = useWorkspaceStore(state => state.selectedCandidateDetail?.candidate?.id);
  const isOpen = useWorkspaceStore(state => state.isPreviewOpen);

  useEffect(() => {
    if (!workspaceId || !candidateId || !isOpen) return undefined;
    void syncCandidateHydrationFocus(workspaceId, candidateId, true);
    let resumeTimer;
    const resume = () => {
      if (document.hidden) return;
      // focus and visibilitychange commonly describe the same return.
      window.clearTimeout(resumeTimer);
      resumeTimer = window.setTimeout(() => {
        const state = useWorkspaceStore.getState();
        if (document.hidden || !state.isPreviewOpen
          || state.currentWorkspace?.id !== workspaceId
          || state.selectedCandidateDetail?.candidate?.id !== candidateId) return;
        void syncCandidateHydrationFocus(workspaceId, candidateId, true);
        void state.retryOpenCandidateDetail();
      }, 200);
    };
    window.addEventListener('focus', resume);
    document.addEventListener('visibilitychange', resume);
    return () => {
      window.clearTimeout(resumeTimer);
      window.removeEventListener('focus', resume);
      document.removeEventListener('visibilitychange', resume);
      void syncCandidateHydrationFocus(workspaceId, candidateId, false);
    };
  }, [workspaceId, candidateId, isOpen]);
}
