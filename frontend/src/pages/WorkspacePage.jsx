import React, { useCallback, useEffect, useRef, useState } from 'react';
import { useWorkspaceStore } from '../store/workspaceStore';
import { useCandidateHydrationFocus } from '../hooks/useCandidateHydrationFocus';
import { CriteriaPanel } from '../components/CriteriaPanel';
import { BatchControls } from '../components/BatchControls';
import { AgentChatWindow } from '../components/AgentChatWindow';
import { CandidateQueue } from '../components/CandidateQueue';
import { ReportModal } from '../components/ReportModal';
import { Archive, FileText, MoreHorizontal, RefreshCw, SlidersHorizontal, Sparkles, X } from 'lucide-react';
import { WorkspaceRail } from '../components/workspace-shell/WorkspaceRail';
import { WorkspaceStatisticsPanel } from '../components/workspace-shell/WorkspaceStatisticsPanel';
import './WorkspaceShell.css';
import '../styles/workspace-normal.css';




export function WorkspacePage() {
  useCandidateHydrationFocus();
  const currentWorkspace = useWorkspaceStore((state) => state.currentWorkspace);
  const loadWorkspace = useWorkspaceStore((state) => state.loadWorkspace);
  const setActiveTab = useWorkspaceStore((state) => state.setActiveTab);
  const setReportModalOpen = useWorkspaceStore((state) => state.setReportModalOpen);
  const switchWorkspaceCapability = useWorkspaceStore((state) => state.switchWorkspaceCapability);
  const isSwitchingWorkspaceCapability = useWorkspaceStore((state) => state.isSwitchingWorkspaceCapability);
  const workspaceCapabilityError = useWorkspaceStore((state) => state.workspaceCapabilityError);
  const browserQuery = useWorkspaceStore((state) => state.browserQuery);
  const browserView = useWorkspaceStore((state) => state.browserView);
  const browserRows = useWorkspaceStore((state) => state.browserRows);
  const isLoadingBrowser = useWorkspaceStore((state) => state.isLoadingBrowser);
  const downloadAllFilesZip = useWorkspaceStore((state) => state.downloadAllFilesZip);
  const isDownloadingZip = useWorkspaceStore((state) => state.isDownloadingZip);

  // Deep Analysis Store State & Actions
  const analysisStatus = useWorkspaceStore((state) => state.analysisStatus);
  const startDeepAnalysis = useWorkspaceStore((state) => state.startDeepAnalysis);

  const [isPanelsCollapsed, setIsPanelsCollapsed] = useState(true);
  const [isActionsOpen, setIsActionsOpen] = useState(false);
  const [isActionsClosing, setIsActionsClosing] = useState(false);
  const [visibleEditalIds, setVisibleEditalIds] = useState(null);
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
      leftOpen: false,
      leftPinned: false,
      rightOpen: false,
      rightPinned: false,
      readerOpen: false,
    },
    benchmarking: {
      leftOpen: false,
      leftPinned: false,
      rightOpen: false,
      rightPinned: false,
      readerOpen: false,
    },
  });
  const defaultChatLayout = useWorkspaceStore((state) => state.defaultChatLayout);
  const chatLayoutOverride = useWorkspaceStore((state) => state.chatLayoutOverride);
  const setChatLayoutOverride = useWorkspaceStore((state) => state.setChatLayoutOverride);
  const activeChatLayout = (chatLayoutOverride || defaultChatLayout) === 'drawer' ? 'drawer' : 'floating';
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

  if (!currentWorkspace) {
    return (
      <div style={{ padding: '60px', textAlign: 'center', color: 'var(--color-text-muted)' }}>
        Nenhum workspace selecionado. <button onClick={() => setActiveTab('home')} className="codex-pill-btn" style={{ marginLeft: '12px' }}>Ir para Home</button>
      </div>
    );
  }

  const activeCapabilityUi = capabilityUi[capability];
  const statisticsRows = browserView === 'editais' && visibleEditalIds !== null
    ? (browserRows || []).filter((row) => visibleEditalIds.includes(String(row?.candidate_id)))
    : browserRows;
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
                  setIsPanelsCollapsed((collapsed) => !collapsed);
                  closeActionsMenu({ restoreFocus: true });
                }}
              >
                <SlidersHorizontal size={13} aria-hidden="true" />
                {isPanelsCollapsed ? 'Mostrar filtros' : 'Ocultar filtros'}
              </button>
              <button
                type="button"
                role="menuitem"
                onClick={() => {
                  loadWorkspace(currentWorkspace.id);
                  closeActionsMenu({ restoreFocus: true });
                }}
              >
                <RefreshCw size={13} aria-hidden="true" /> Atualizar fila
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
              <button
                type="button"
                role="menuitem"
                onClick={() => {
                  setReportModalOpen(true);
                  closeActionsMenu({ restoreFocus: true });
                }}
              >
                <FileText size={13} aria-hidden="true" /> Relatório Art. 23
              </button>
              <div className="workspace-actions-separator" role="separator" />
              {browserView === 'editais' && (
                <button type="button" role="menuitem" disabled={isDownloadingZip} onClick={() => {
                  downloadAllFilesZip();
                  closeActionsMenu({ restoreFocus: true });
                }}>
                  <Archive size={13} aria-hidden="true" /> {isDownloadingZip ? 'Baixando…' : 'Baixar Anexos ZIP'}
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
              <span className="workspace-actions-label">Maestro nesta sessão</span>
              <button
                type="button"
                role="menuitemradio"
                aria-checked={activeChatLayout === 'floating'}
                onClick={() => {
                  setChatLayoutOverride('floating');
                  closeActionsMenu({ restoreFocus: true });
                }}
              >
                Maestro flutuante
              </button>
              <button
                type="button"
                role="menuitemradio"
                aria-checked={activeChatLayout === 'drawer'}
                onClick={() => {
                  setChatLayoutOverride('drawer');
                  closeActionsMenu({ restoreFocus: true });
                }}
              >
                Maestro lateral
              </button>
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
        <WorkspaceRail
          key={`${capability}-left`}
          side="left"
          title={capability === 'benchmarking' ? 'Perguntas' : 'Itens e consultas'}
          open={activeCapabilityUi.leftOpen}
          pinned={activeCapabilityUi.leftPinned}
          onOpenChange={(leftOpen) => updateCapabilityUi({ leftOpen })}
          onPinnedChange={(leftPinned) => updateCapabilityUi({ leftPinned })}
        >
          {capability === 'benchmarking' ? (
            <div className="workspace-rail-stack">
              {/* IMPLEMENTATION HANDOFF: pending Benchmarking questions/queries ledger and published answer surface. Reference: docs/architecture/benchmarking_question_mvp.md, Workspace page (left Questions rail + Research Artifact), and docs/roadmap/ux_master_plan.md Benchmarking workspace prototype page. Remove this comment when the Benchmarking backend question/query integration is connected. */}
              <p className="workspace-rail-empty">
                Nenhuma pergunta de Benchmarking está disponível nesta versão.
              </p>
              <button
                type="button"
                className="workspace-rail-action"
                disabled={analysisStatus === 'analisando' || analysisStatus === 'iniciando'}
                onClick={() => {
                  const question = window.prompt(
                    'O que você quer perguntar ao Maestro sobre este Workspace?',
                    '',
                  );
                  if (question && question.trim()) startDeepAnalysis(null, question.trim());
                }}
              >
                <Sparkles size={13} aria-hidden="true" /> Perguntar ao Maestro
              </button>
            </div>
          ) : browserQuery ? (
            <div className="workspace-rail-query">
              <span>Filtro atual da fila</span>
              <strong>{browserQuery}</strong>
            </div>
          ) : (
            <p className="workspace-rail-empty">
              Nenhum item estruturado ou termo de consulta está disponível para exibir aqui.
            </p>
          )}
        </WorkspaceRail>

        {/* Right: Batch Controls + Candidate Queue (Full vertical space) */}
        <div className="workspace-content">
          {capability === 'benchmarking' && activeCapabilityUi.readerOpen && (
            <section className="workspace-benchmark-reader" data-testid="benchmark-reader">
              <h3>Leitor de pergunta</h3>
              <p>Nenhuma pergunta ou resposta publicada está disponível nesta versão.</p>
            </section>
          )}
          {!isPanelsCollapsed && (
            <section ref={filtersRef} className="workspace-filter-popover" aria-label="Filtros do Workspace">
              <button type="button" className="workspace-filter-close" aria-label="Fechar filtros" onClick={() => setIsPanelsCollapsed(true)}><X size={14} /></button>
              <CriteriaPanel />
            </section>
          )}
          <BatchControls />
          <CandidateQueue
            toolbarActions={toolbarActions}
            filtersOpen={!isPanelsCollapsed}
            onToggleFilters={() => setIsPanelsCollapsed((collapsed) => !collapsed)}
            onVisibleCandidateIdsChange={handleVisibleCandidateIdsChange}
          />
        </div>

        {capability === 'pesquisa_precos' && (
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
            />
          </WorkspaceRail>
        )}

      </div>

      {/* Floating or Overlay Drawer Agent Chat Window */}
      <AgentChatWindow />

      {/* Modal de Fechamento de Pesquisa de Mercado (Art. 23) */}
      <ReportModal />
    </div>
  );
}


