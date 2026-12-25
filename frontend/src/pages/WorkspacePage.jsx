import React, { useCallback, useEffect, useRef, useState } from 'react';
import { useWorkspaceStore } from '../store/workspaceStore';
import { useCandidateHydrationFocus } from '../hooks/useCandidateHydrationFocus';
import { useWorkspaceAnalysisCriteria } from '../hooks/useWorkspaceAnalysisCriteria';
import { CriteriaPanel } from '../components/CriteriaPanel';
import { BatchControls } from '../components/BatchControls';
import { AgentChatWindow } from '../components/AgentChatWindow';
import { CandidateQueue } from '../components/CandidateQueue';
import { ReportModal } from '../components/ReportModal';
import { Archive, MoreHorizontal, RefreshCw, Sparkles, X } from 'lucide-react';
import { WorkspaceRail } from '../components/workspace-shell/WorkspaceRail';
import { WorkspaceStatisticsPanel } from '../components/workspace-shell/WorkspaceStatisticsPanel';
import { EDITAL_PRICE_RANGES, editalPriceRange } from '../components/workspace-shell/workspaceStatistics';
import { WorkspaceResearchPanel } from '../components/workspace-shell/WorkspaceResearchPanel';
import { WorkspaceReferentialDialog } from '../components/workspace-shell/WorkspaceReferentialDialog';
import './WorkspaceShell.css';
import '../styles/workspace-normal.css';




export function WorkspacePage({ referentialOpen = false, referentialTarget, onOpenReferential, onCloseReferential } = {}) {
  useCandidateHydrationFocus();
  const currentWorkspace = useWorkspaceStore((state) => state.currentWorkspace);
  const refreshReferentialWorkspace = useWorkspaceStore(state => state.refreshReferentialWorkspace);
  const loadWorkspace = useWorkspaceStore((state) => state.loadWorkspace);
  const setActiveTab = useWorkspaceStore((state) => state.setActiveTab);
  const setReportModalOpen = useWorkspaceStore((state) => state.setReportModalOpen);
  const switchWorkspaceCapability = useWorkspaceStore((state) => state.switchWorkspaceCapability);
  const isSwitchingWorkspaceCapability = useWorkspaceStore((state) => state.isSwitchingWorkspaceCapability);
  const workspaceCapabilityError = useWorkspaceStore((state) => state.workspaceCapabilityError);
  const browserQuery = useWorkspaceStore((state) => state.browserQuery);
  const browserView = useWorkspaceStore((state) => state.browserView);
  const browserRows = useWorkspaceStore((state) => state.browserRows);
  const browserOffset = useWorkspaceStore((state) => state.browserOffset);
  const browserPageSize = useWorkspaceStore((state) => state.browserPageSize);
  const browserNavigationRequestId = useWorkspaceStore((state) => state.browserNavigationRequestId);
  const isLoadingBrowser = useWorkspaceStore((state) => state.isLoadingBrowser);
  const downloadAnalyzedFilesZip = useWorkspaceStore((state) => state.downloadAnalyzedFilesZip);
  const isDownloadingAnalyzedZip = useWorkspaceStore((state) => state.isDownloadingAnalyzedZip);
  const candidateDecisionStates = useWorkspaceStore((state) => state.candidateDecisionStates);
  const candidateDecisionStatesStatus = useWorkspaceStore((state) => state.candidateDecisionStatesStatus);
  const candidateDecisionStatesError = useWorkspaceStore((state) => state.candidateDecisionStatesError);
  const candidateDecisionStatesWorkspaceId = useWorkspaceStore((state) => state.candidateDecisionStatesWorkspaceId);
  const documentExportProgress = useWorkspaceStore((state) => state.documentExportProgress);
  const downloadReadyDocumentExport = useWorkspaceStore((state) => state.downloadReadyDocumentExport);

  // Deep Analysis Store State & Actions
  const analysisStatus = useWorkspaceStore((state) => state.threads.find((thread) => thread.id === state.activeThreadId)?.analysisStatus);
  const activeThreadId = useWorkspaceStore(state => state.activeThreadId);
  const startDeepAnalysis = useWorkspaceStore((state) => state.startDeepAnalysis);
  const criteriaWorkspace = onOpenReferential && currentWorkspace?.modo_operacao !== 'benchmarking' ? currentWorkspace?.id : null;
  const analysisCriteria = useWorkspaceAnalysisCriteria(criteriaWorkspace, {
    refreshKey: `${referentialOpen}:${activeThreadId}:${currentWorkspace?.active_referential_revision}`,
    poll: true,
  });

  const [isPanelsCollapsed, setIsPanelsCollapsed] = useState(true);
  const [isActionsOpen, setIsActionsOpen] = useState(false);
  const [isActionsClosing, setIsActionsClosing] = useState(false);
  const [visibleEditalIds, setVisibleEditalIds] = useState(null);
  const [priceRangeSelection, setPriceRangeSelection] = useState(null);
  const actionsRef = useRef(null);
  const actionsTriggerRef = useRef(null);
  const filtersRef = useRef(null);
  const getActionsMenuItems = useCallback(() => Array.from(
    actionsRef.current?.querySelectorAll(
      '[role="menuitem"]:not(:disabled), [role="menuitemradio"]:not(:disabled)',
    ) || [],
  ), []);
  const closeActionsMenu = useCallback(({ restoreFocus = false } = {}) => {
    if (!isActionsOpen || isActionsClosing) return;
    if (restoreFocus && actionsRef.current?.contains(document.activeElement)) {
      actionsTriggerRef.current?.focus({ preventScroll: true });
    }
    if (window.matchMedia?.('(prefers-reduced-motion: reduce)').matches) {
      setIsActionsOpen(false);
      return;
    }
    setIsActionsClosing(true);
  }, [isActionsClosing, isActionsOpen]);
  const [capabilityUi, setCapabilityUi] = useState({
    pesquisa_precos: {
      rightOpen: false,
      rightPinned: false,
      readerOpen: false,
    },
    benchmarking: {
      rightOpen: false,
      rightPinned: false,
      readerOpen: false,
    },
  });
  const capability = currentWorkspace?.modo_operacao === 'benchmarking'
    ? 'benchmarking'
    : 'pesquisa_precos';
  const [isCapabilityTransitioning, setIsCapabilityTransitioning] = useState(false);
  const previousCapabilityRef = useRef(capability);

  const handleVisibleCandidateIdsChange = useCallback((ids) => {
    const nextIds = Array.isArray(ids) ? ids.map((id) => String(id)) : [];
    setVisibleEditalIds((currentIds) => {
      if (
        Array.isArray(currentIds)
        && currentIds.length === nextIds.length
        && currentIds.every((id, index) => id === nextIds[index])
      ) {
        return currentIds;
      }
      return nextIds;
    });
  }, []);

  useEffect(() => {
    setVisibleEditalIds(null);
  }, [currentWorkspace?.id]);

  useEffect(() => {
    if (previousCapabilityRef.current === capability) return undefined;
    previousCapabilityRef.current = capability;

    const reducedMotion = window.matchMedia?.('(prefers-reduced-motion: reduce)');
    if (reducedMotion?.matches) {
      setIsCapabilityTransitioning(false);
      return undefined;
    }

    setIsCapabilityTransitioning(true);
    const finish = () => setIsCapabilityTransitioning(false);
    const timeout = window.setTimeout(finish, 180);
    const handleMotionPreference = () => {
      if (!reducedMotion?.matches) return;
      window.clearTimeout(timeout);
      finish();
    };
    reducedMotion?.addEventListener?.('change', handleMotionPreference);
    return () => {
      window.clearTimeout(timeout);
      reducedMotion?.removeEventListener?.('change', handleMotionPreference);
    };
  }, [capability]);

  useEffect(() => {
    if (!isActionsClosing) return undefined;
    const timeout = window.setTimeout(() => {
      setIsActionsOpen(false);
      setIsActionsClosing(false);
    }, 140);
    return () => window.clearTimeout(timeout);
  }, [isActionsClosing]);

  useEffect(() => {
    if (!isActionsOpen) return undefined;

    const handlePointerDown = (event) => {
      if (!actionsRef.current?.contains(event.target)) closeActionsMenu();
    };
    const handleKeyDown = (event) => {
      if (event.key === 'Escape') closeActionsMenu({ restoreFocus: true });
    };

    document.addEventListener('mousedown', handlePointerDown);
    document.addEventListener('keydown', handleKeyDown);
    return () => {
      document.removeEventListener('mousedown', handlePointerDown);
      document.removeEventListener('keydown', handleKeyDown);
    };
  }, [closeActionsMenu, isActionsOpen]);

  useEffect(() => {
    if (!isActionsOpen || isActionsClosing) return;
    getActionsMenuItems()[0]?.focus({ preventScroll: true });
  }, [getActionsMenuItems, isActionsClosing, isActionsOpen]);

  useEffect(() => {
    if (isPanelsCollapsed) return undefined;
    const dismissFilters = (event) => {
      if (event.type === 'keydown') {
        if (event.key !== 'Escape' || !filtersRef.current?.contains(event.target)) return;
        document.querySelector('.workspace-search-filter')?.focus({ preventScroll: true });
      } else if (filtersRef.current?.contains(event.target) || event.target.closest?.('.workspace-search-filter')) return;
      setIsPanelsCollapsed(true);
    };
    document.addEventListener('mousedown', dismissFilters);
    document.addEventListener('keydown', dismissFilters);
    return () => {
      document.removeEventListener('mousedown', dismissFilters);
      document.removeEventListener('keydown', dismissFilters);
    };
  }, [isPanelsCollapsed]);

  const handleActionsMenuKeyDown = (event) => {
    if (!['ArrowDown', 'ArrowUp', 'Home', 'End'].includes(event.key)) return;
    const items = getActionsMenuItems();
    if (items.length === 0) return;
    const currentIndex = Math.max(0, items.indexOf(document.activeElement));
    let nextIndex = currentIndex;
    if (event.key === 'ArrowDown') nextIndex = (currentIndex + 1) % items.length;
    if (event.key === 'ArrowUp') nextIndex = (currentIndex - 1 + items.length) % items.length;
    if (event.key === 'Home') nextIndex = 0;
    if (event.key === 'End') nextIndex = items.length - 1;
    event.preventDefault();
    items[nextIndex]?.focus({ preventScroll: true });
  };

  const statisticsRows = browserView === 'editais' && visibleEditalIds !== null
    ? (browserRows || []).filter((row) => visibleEditalIds.includes(String(row?.candidate_id)))
    : browserRows;
  const statisticsScope = JSON.stringify([
    currentWorkspace?.id, capability, currentWorkspace?.active_referential_revision,
    browserView, browserQuery, browserOffset, browserPageSize, browserNavigationRequestId,
  ]);
  const requestedRange = !isLoadingBrowser && browserView === 'editais' && priceRangeSelection?.scope === statisticsScope
    ? priceRangeSelection.id : null;
  const matchingRows = requestedRange
    ? (statisticsRows || []).filter(row => editalPriceRange(row) === requestedRange)
    : [];
  const activeRange = matchingRows.length ? requestedRange : null;
  useEffect(() => {
    if (priceRangeSelection && !activeRange) setPriceRangeSelection(null);
  }, [priceRangeSelection, activeRange]);
  const changePriceRange = id => setPriceRangeSelection(id && id !== activeRange ? { id, scope: statisticsScope } : null);
  if (!currentWorkspace) {
    return (
      <div style={{ padding: '60px', textAlign: 'center', color: 'var(--color-text-muted)' }}>
        Nenhum workspace selecionado. <button onClick={() => setActiveTab('home')} className="codex-pill-btn" style={{ marginLeft: '12px' }}>Ir para Home</button>
      </div>
    );
  }

  const activeCapabilityUi = capabilityUi[capability];
  const decisionStateIsCurrent = (
    candidateDecisionStatesWorkspaceId !== null
    && String(candidateDecisionStatesWorkspaceId) === String(currentWorkspace.id)
  );
  const decisionStateReady = decisionStateIsCurrent && candidateDecisionStatesStatus === 'ready';
  const hasAnalyzedEligible = decisionStateReady && Object.values(candidateDecisionStates || {}).some(
    (state) => state?.analysis_lifecycle === 'completed' && state?.is_canonical !== false,
  );
  const analyzedExport = documentExportProgress?.analyzed;
  const selectedExport = documentExportProgress?.selected;
  const analyzedReady = analyzedExport?.status === 'completed' || analyzedExport?.status === 'completed_partial';
  const selectedReady = selectedExport?.status === 'completed' || selectedExport?.status === 'completed_partial';
  let analyzedUnavailableReason = null;
  if (!analyzedReady && !isDownloadingAnalyzedZip) {
    if (!decisionStateIsCurrent || candidateDecisionStatesStatus === 'idle' || candidateDecisionStatesStatus === 'loading') {
      analyzedUnavailableReason = 'Verificando análises concluídas…';
    } else if (candidateDecisionStatesStatus === 'error') {
      analyzedUnavailableReason = candidateDecisionStatesError || 'Não foi possível verificar as análises concluídas.';
    } else if (!hasAnalyzedEligible) {
      analyzedUnavailableReason = 'Nenhuma análise concluída.';
    }
  }
  const updateCapabilityUi = (patch) => {
    setCapabilityUi((current) => ({
      ...current,
      [capability]: { ...current[capability], ...patch },
    }));
  };

  const toolbarActions = (
    <div className="workspace-context-actions">
        <select
          className="workspace-capability-select"
          aria-label="Capacidade do Workspace"
          aria-busy={isSwitchingWorkspaceCapability}
          value={capability}
          disabled={isSwitchingWorkspaceCapability}
          onChange={(event) => switchWorkspaceCapability(event.target.value)}
        >
          <option value="pesquisa_precos">Pesquisa de Preços</option>
          <option value="benchmarking">Benchmarking</option>
        </select>
        <button type="button" className="workspace-report-link" aria-label="Relatório Art. 23" onClick={() => setReportModalOpen(true)}>
          Relatório
        </button>
        <div className="workspace-actions" ref={actionsRef}>
          <button
            type="button"
            className="codex-pill-btn codex-pill-btn-secondary workspace-actions-trigger"
            aria-label="Mais ações do Workspace"
            aria-haspopup="menu"
            aria-expanded={isActionsOpen}
            ref={actionsTriggerRef}
            onClick={() => {
              if (isActionsOpen) {
                closeActionsMenu({ restoreFocus: true });
              } else {
                setIsActionsClosing(false);
                setIsActionsOpen(true);
              }
            }}
          >
            <MoreHorizontal size={18} aria-hidden="true" />
          </button>
          {isActionsOpen && (
            <div
              className={`workspace-actions-menu${isActionsClosing ? ' is-closing' : ''}`}
              data-phase={isActionsClosing ? 'exiting' : 'open'}
              inert={isActionsClosing}
              aria-hidden={isActionsClosing ? 'true' : undefined}
              role="menu"
              aria-label="Ações do Workspace"
              onKeyDown={handleActionsMenuKeyDown}
            >
              <button
                type="button"
                role="menuitem"
                onClick={() => {
                  loadWorkspace(currentWorkspace.id);
                  closeActionsMenu({ restoreFocus: true });
                }}
              >
                <RefreshCw size={13} aria-hidden="true" /> Recarregar dados do workspace
              </button>
              <button
                type="button"
                role="menuitem"
                disabled={analysisStatus === 'analisando' || analysisStatus === 'iniciando'}
                onClick={() => {
                  const question = window.prompt(
                    'Qual pergunta o Maestro deve responder sobre todo o Workspace?',
                    '',
                  );
                  if (question && question.trim()) startDeepAnalysis(null, question.trim());
                  closeActionsMenu({ restoreFocus: true });
                }}
              >
                <Sparkles size={13} aria-hidden="true" /> Análise profunda
              </button>
              <div className="workspace-actions-separator" role="separator" />
              <button
                type="button"
                role="menuitem"
                disabled={!analyzedReady && (isDownloadingAnalyzedZip || !hasAnalyzedEligible)}
                onClick={() => {
                  if (analyzedReady) downloadReadyDocumentExport('analyzed');
                  else downloadAnalyzedFilesZip();
                  closeActionsMenu({ restoreFocus: true });
                }}
              >
                <Archive size={13} aria-hidden="true" /> {
                  analyzedReady
                    ? 'Baixar novamente analisados (ZIP)'
                    : (isDownloadingAnalyzedZip ? 'Preparando analisados…' : 'Baixar analisados (ZIP)')
                }
              </button>
              {analyzedUnavailableReason && (
                <span className="workspace-actions-hint" role="note">{analyzedUnavailableReason}</span>
              )}
              {selectedReady && (
                <button type="button" role="menuitem" onClick={() => {
                  downloadReadyDocumentExport('selected');
                  closeActionsMenu({ restoreFocus: true });
                }}>
                  <Archive size={13} aria-hidden="true" /> Baixar novamente ZIP selecionado
                </button>
              )}
              {capability === 'benchmarking' && (
                <button type="button" role="menuitem" onClick={() => {
                  updateCapabilityUi({ readerOpen: !activeCapabilityUi.readerOpen });
                  closeActionsMenu({ restoreFocus: true });
                }}>
                  {activeCapabilityUi.readerOpen ? 'Fechar leitor de Benchmarking' : 'Abrir leitor de Benchmarking'}
                </button>
              )}
            </div>
          )}
        </div>
    </div>
  );

  return (
    <div data-testid="workspace-shell" className="workspace-shell">
      {workspaceCapabilityError && (
        <span className="workspace-capability-error" role="alert">{workspaceCapabilityError}</span>
      )}

      {/* Main Content Layout (Criteria Sidebar + Workspace Queue) */}
      <div
        className={`workspace-main workspace-capability-${capability}`}
        data-capability={capability}
        data-capability-transition={isCapabilityTransitioning ? 'true' : 'false'}
      >
        {/* Right: Batch Controls + Candidate Queue (Full vertical space) */}
        <div className="workspace-content">
          {capability === 'benchmarking' && activeCapabilityUi.readerOpen && (
            <section className="workspace-benchmark-reader" data-testid="benchmark-reader">
              <h3>Base confirmada do Benchmarking</h3>
              <WorkspaceResearchPanel
                key={`${currentWorkspace.id}:${currentWorkspace.active_referential_revision || ''}:reader`}
                workspace={currentWorkspace}
              />
              <p>Respostas e evidências publicadas ainda não estão disponíveis nesta versão.</p>
            </section>
          )}
          {!isPanelsCollapsed && (
            <section ref={filtersRef} className="workspace-filter-popover" aria-label="Filtros do Workspace">
              <button type="button" className="workspace-filter-close" aria-label="Fechar filtros" onClick={() => setIsPanelsCollapsed(true)}><X size={14} /></button>
              <CriteriaPanel onOpenReferential={onOpenReferential} />
            </section>
          )}
          <BatchControls />
          <CandidateQueue
            toolbarActions={toolbarActions}
            filtersOpen={!isPanelsCollapsed}
            onToggleFilters={() => setIsPanelsCollapsed((collapsed) => !collapsed)}
            onVisibleCandidateIdsChange={handleVisibleCandidateIdsChange}
            priceRangeFilter={activeRange ? {
              label: EDITAL_PRICE_RANGES.find(range => range.id === activeRange).description,
              candidateIds: new Set(matchingRows.map(row => String(row.candidate_id))),
              onClear: () => changePriceRange(null),
            } : null}
          />
        </div>

        <WorkspaceRail
          side="right"
          title="Estatísticas"
          open={activeCapabilityUi.rightOpen}
          pinned={activeCapabilityUi.rightPinned}
          onOpenChange={(rightOpen) => updateCapabilityUi({ rightOpen })}
          onPinnedChange={(rightPinned) => updateCapabilityUi({ rightPinned })}
        >
          <WorkspaceStatisticsPanel
            view={browserView}
            rows={statisticsRows}
            loading={isLoadingBrowser}
            activeRange={activeRange}
            onPriceRangeChange={changePriceRange}
          />
        </WorkspaceRail>

      </div>

      {/* Floating or Overlay Drawer Agent Chat Window */}
      <AgentChatWindow onOpenReferential={onOpenReferential} referentialOpen={referentialOpen}
        criteriaRecord={criteriaWorkspace ? analysisCriteria.current : null}
        onCriteriaRefresh={criteriaWorkspace ? analysisCriteria.reload : undefined} />
      {referentialOpen && (
        <WorkspaceReferentialDialog
          workspace={referentialTarget?.revision
            ? { ...currentWorkspace, active_referential_revision: referentialTarget.revision }
            : currentWorkspace}
          readOnly={Boolean(referentialTarget?.revision && referentialTarget.revision !== currentWorkspace.active_referential_revision)}
          onConfirmed={refreshReferentialWorkspace}
          analysisCriteria={criteriaWorkspace ? analysisCriteria : undefined}
          targetSection={referentialTarget?.section}
          browserQuery={browserQuery}
          onClose={onCloseReferential}
          onAskMaestro={() => {
            const question = window.prompt(
              'O que você quer perguntar ao Maestro sobre este Workspace?',
              '',
            );
            if (question?.trim()) {
              onCloseReferential();
              startDeepAnalysis(null, question.trim());
            }
          }}
          askDisabled={analysisStatus === 'analisando' || analysisStatus === 'iniciando'}
        />
      )}

      {/* Modal de Fechamento de Pesquisa de Mercado (Art. 23) */}
      <ReportModal />
    </div>
  );
}


