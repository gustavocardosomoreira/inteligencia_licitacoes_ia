import React, { useState, useEffect, useRef, useCallback } from 'react';
import { useWorkspaceStore } from '../store/workspaceStore';
import { MaestroWorkspaceRuntimes } from './MaestroWorkspaceRuntimes';
import { ThreadPrimitive } from '@assistant-ui/react';
import { MaestroCheckpointDialog } from './MaestroCheckpointDialog';
import { MaestroConversationSurface } from './MaestroConversationSurface';
import { MaestroThreadSwitcher } from './MaestroThreadSwitcher';
import ChatComposer from './ChatComposer';
import { DesktopPanelResizeHandle } from './DesktopPanelResizeHandle';
import { MobilePanelResizeHandle } from './MobilePanelResizeHandle';
import { useDesktopPanelBounds } from './desktopPanelBounds';
import { useMaestroCheckpointController } from '../hooks/useMaestroCheckpointController';
import { useMaestroUiVariant, useVisualViewportKeyboard } from '../hooks/useMaestroUiPresentation';
import {
  Loader2, Sparkles,
  CheckCircle2, AlertCircle,
  X, Minimize2,
  HelpCircle, Search
} from 'lucide-react';
import styles from './AgentChatWindow.module.css';

/**
 * Main AgentChatWindow component integrated with @assistant-ui/react and MaestroRuntimeAdapter.
 * Resolves Issue #76 (Visual Polish & iOS Safe Areas), Issue #78 (Composer), and Issue #80 (Multi-Thread UI).
 * Responsive Dual-Form Shell: Bottom-Center Floating Window ↔ Right-Panel Drawer & Mobile Sheet.
 *
 * @param {string} displayMode - Force display mode ('floating' or 'drawer')
 * @param {boolean} isOpen - Whether the chat window is visible
 * @param {Function} onClose - Callback when window is closed
 */
export function AgentChatWindow({ displayMode, isOpen = true, onClose }) {
  const workspaceId = useWorkspaceStore((state) => state.currentWorkspace?.id);
  return (
    <MaestroWorkspaceRuntimes workspaceId={workspaceId}>
      {adapter => <AgentChatWindowBody adapter={adapter} displayMode={displayMode} isOpen={isOpen} onClose={onClose} />}
    </MaestroWorkspaceRuntimes>
  );
}

function AgentChatWindowBody({ adapter, displayMode, isOpen, onClose }) {
  const currentWorkspace = useWorkspaceStore((state) => state.currentWorkspace);
  const respondCheckpoint = useWorkspaceStore((state) => state.respondCheckpoint);
  const cancelDeepAnalysis = useWorkspaceStore((state) => state.cancelDeepAnalysis);
  const pendingMaestroIntent = useWorkspaceStore((state) => state.pendingMaestroIntent);
  const consumeMaestroIntent = useWorkspaceStore((state) => state.consumeMaestroIntent);

  const activeThreadId = useWorkspaceStore((state) => state.activeThreadId);
  const activeThread = useWorkspaceStore((state) => state.threads.find(t => t.id === activeThreadId));

  const globalAnalysisStatus = useWorkspaceStore((state) => state.analysisStatus);
  const globalAnalysisProgress = useWorkspaceStore((state) => state.analysisProgress);
  const globalAnalysisMessage = useWorkspaceStore((state) => state.analysisMessage);
  const globalCheckpointData = useWorkspaceStore((state) => state.checkpointData);

  const analysisStatus = activeThread?.analysisStatus || globalAnalysisStatus;
  const analysisProgress = activeThread?.analysisProgress || globalAnalysisProgress;
  const analysisMessage = activeThread?.analysisMessage || globalAnalysisMessage;
  const projectedCheckpointData = activeThread?.checkpointData || globalCheckpointData;

  const showThinking = useWorkspaceStore((state) => state.showThinking);
  const defaultChatLayout = useWorkspaceStore((state) => state.defaultChatLayout);

  const {
    activity,
    turns,
    activityHistoryHasMore,
    activityHistoryStatus,
    activityHistoryLoading,
    activityHistoryError,
    loadMoreActivity,
    isRunning,
    sendError,
    pendingQueue,
    activeStreamTurnId,
    prepareNewThread,
    onNewMessage,
    cancelTurn,
    resumeCheckpoint,
  } = adapter;

  const latestRootTurn = Array.isArray(turns)
    ? [...turns].reverse().find((turn) => turn.trajectory_kind !== 'child')
    : null;
  const turnStatus = latestRootTurn?.outcome_status;
  const hasActiveRun = turnStatus === 'running' || ['analisando', 'iniciando'].includes(analysisStatus);
  const presentationState = analysisStatus === 'checkpoint' || ['awaiting_input', 'waiting_for_input'].includes(turnStatus)
    ? 'needs-input'
    : sendError || analysisStatus === 'erro' || turnStatus === 'failed'
      ? 'error'
      : isRunning
        ? 'streaming'
        : analysisStatus === 'parado' || ['stopped', 'cancelled'].includes(turnStatus)
          ? 'stopped'
          : analysisStatus === 'concluido' || turnStatus === 'completed'
            ? 'completed'
            : 'active';
  const statusLabel = {
    active: hasActiveRun ? 'Em atividade' : 'Disponível', streaming: 'Em atividade', 'needs-input': 'Decisão pendente',
    error: 'Erro', completed: 'Concluído', stopped: 'Stopped',
  }[presentationState];
  const StatusIcon = presentationState === 'streaming' || (presentationState === 'active' && hasActiveRun) ? Loader2
    : presentationState === 'needs-input' ? HelpCircle
      : presentationState === 'error' || presentationState === 'stopped' ? AlertCircle
        : presentationState === 'completed' ? CheckCircle2 : Sparkles;

  const handleCancelTurn = () => {
    if (typeof cancelTurn === 'function') {
      void cancelTurn();
    } else {
      void cancelDeepAnalysis();
    }
  };

  const [isMinimized, setIsMinimized] = useState(true);
  const [hasPresented, setHasPresented] = useState(false);
  const launcherRef = useRef(null);
  const lastPanelFocusRef = useRef(null);
  const wasVisibleRef = useRef(false);
  const draftRef = useRef('');
  const layoutMode = displayMode || defaultChatLayout || 'floating';
  const [isMobile, setIsMobile] = useState(typeof window !== 'undefined' ? window.innerWidth < 768 : false);
  const [inspectingSubagent, setInspectingSubagent] = useState(null);
  const [artifactInvestigationId, setArtifactInvestigationId] = useState(null);
  const [isInvestigationIndexOpen, setIsInvestigationIndexOpen] = useState(false);
  const [isQuestionModalOpen, setIsQuestionModalOpen] = useState(false);
  const [dragOffsetY, setDragOffsetY] = useState(0);
  const [isDragging, setIsDragging] = useState(false);
  const [mobilePanelHeight, setMobilePanelHeight] = useState(88);
  const panelRef = useRef(null);
  const touchStartYRef = useRef(null);
  const dragOffsetYRef = useRef(0);
  const pendingTouchYRef = useRef(null);
  const touchFrameRef = useRef(null);
  const { bounds: desktopPanelBounds, resizePanel } = useDesktopPanelBounds(layoutMode);
  const closeQuestionModal = useCallback(() => setIsQuestionModalOpen(false), []);
  const panelVisible = isOpen && !isMinimized && Boolean(currentWorkspace);
  const maestroUiVariant = useMaestroUiVariant();
  const { keyboardOpen, keyboardInset, visualHeight } = useVisualViewportKeyboard(isMobile && panelVisible);
  const { checkpointData, handleHitlAction } = useMaestroCheckpointController({
    workspaceId: currentWorkspace?.id,
    activeThreadId,
    projectedCheckpointData,
    activity,
    resumeCheckpoint,
    respondCheckpoint,
    onResolved: closeQuestionModal,
  });

  useEffect(() => {
    const opening = panelVisible && !wasVisibleRef.current;
    if (opening) {
      setHasPresented(true);
      if (!isQuestionModalOpen) {
        const previous = lastPanelFocusRef.current;
        const target = previous?.isConnected && panelRef.current?.contains(previous)
          ? previous
          : panelRef.current?.querySelector('[data-testid="chat-composer-input"]');
        target?.focus({ preventScroll: true });
      }
    } else if (wasVisibleRef.current && isOpen) {
      launcherRef.current?.focus({ preventScroll: true });
    }
    wasVisibleRef.current = panelVisible;
  }, [panelVisible, isOpen, isQuestionModalOpen]);

  useEffect(() => () => {
    if (touchFrameRef.current !== null) window.cancelAnimationFrame(touchFrameRef.current);
  }, []);

  useEffect(() => {
    if (!pendingMaestroIntent?.id || !currentWorkspace?.id) return;
    const intent = consumeMaestroIntent();
    if (!intent?.message) return;
    setIsMinimized(false);
    void onNewMessage(intent.message);
  }, [
    pendingMaestroIntent?.id,
    currentWorkspace?.id,
    consumeMaestroIntent,
    onNewMessage,
  ]);

  const handleTouchStart = (e) => {
    const startY = e.touches[0].clientY;
    touchStartYRef.current = startY;
    dragOffsetYRef.current = 0;
    setIsDragging(true);
  };

  const handleTouchMove = (e) => {
    if (touchStartYRef.current !== null) {
      pendingTouchYRef.current = e.touches[0].clientY;
      if (touchFrameRef.current === null) {
        touchFrameRef.current = window.requestAnimationFrame(() => {
          touchFrameRef.current = null;
          const currentY = pendingTouchYRef.current;
          pendingTouchYRef.current = null;
          if (currentY === null || touchStartYRef.current === null) return;
          const diff = currentY - touchStartYRef.current;
          if (diff > 0) {
            dragOffsetYRef.current = diff;
            setDragOffsetY(diff);
          }
        });
      }
    }
  };

  const handleTouchEnd = () => {
    if (touchFrameRef.current !== null) {
      window.cancelAnimationFrame(touchFrameRef.current);
      touchFrameRef.current = null;
    }
    if (pendingTouchYRef.current !== null && touchStartYRef.current !== null) {
      const diff = pendingTouchYRef.current - touchStartYRef.current;
      if (diff > 0) {
        dragOffsetYRef.current = diff;
        setDragOffsetY(diff);
      }
      pendingTouchYRef.current = null;
    }
    if (dragOffsetYRef.current > 70) {
      setIsMinimized(true);
    }
    touchStartYRef.current = null;
    dragOffsetYRef.current = 0;
    setDragOffsetY(0);
    setIsDragging(false);
  };


  useEffect(() => {
    const handleResize = () => {
      setIsMobile(window.innerWidth < 768);
    };
    window.addEventListener('resize', handleResize);
    return () => window.removeEventListener('resize', handleResize);
  }, []);

  // Open question modal automatically when checkpoint status is reached
  useEffect(() => {
    if (analysisStatus === 'checkpoint') {
      setIsQuestionModalOpen(true);
    }
  }, [analysisStatus]);

  // Keyboard shortcut: Escape to minimize/close
  useEffect(() => {
    const handleKeyDown = (e) => {
      if (!panelVisible || e.defaultPrevented) return;
      // Nested menus/composer suggestions consume the first Escape.
      if (e.target?.closest?.('[aria-expanded="true"]')) return;
      if (e.key === 'Escape') {
        if (artifactInvestigationId) {
          setArtifactInvestigationId(null);
        } else if (inspectingSubagent) {
          setInspectingSubagent(null);
        } else if (isInvestigationIndexOpen) {
          setIsInvestigationIndexOpen(false);
        } else if (isQuestionModalOpen) {
          setIsQuestionModalOpen(false);
        } else if (!isMinimized) {
          setIsMinimized(true);
        }
      }
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [artifactInvestigationId, inspectingSubagent, isInvestigationIndexOpen, isQuestionModalOpen, isMinimized, panelVisible]);

  const isDrawer = layoutMode === 'drawer' && !isMobile;
  if (!currentWorkspace) return null;

  const handleSendMessage = async (submittedText) => {
    const userText = typeof submittedText === 'string'
      ? submittedText.trim()
      : typeof submittedText?.text === 'string'
        ? submittedText.text.trim()
        : '';
    if (!userText) return;

    if (submittedText && typeof submittedText === 'object' && !Array.isArray(submittedText)) {
      await onNewMessage({ ...submittedText, text: userText });
      return;
    }
    await onNewMessage(userText);
  };

  const getStatusColor = () => {
    switch (analysisStatus) {
      case 'checkpoint': return '#eab308';
      case 'concluido': return '#22c55e';
      case 'erro': return '#ef4444';
      case 'parado': return '#f97316';
      default: return '#0284c7';
    }
  };

  // Keep the related child window backed by the live activity projection.
  // The descriptor stored on click is only the initial selection; subsequent
  // SSE events replace its timeline without exposing raw SDK payloads.
  const liveChildActivity = inspectingSubagent?.trajectory_id && Array.isArray(activity)
    ? activity.filter((item) => item.trajectory_id === inspectingSubagent.trajectory_id
      && item.trajectory_kind === 'child'
      && item.trajectory_attribution === 'verified')
    : [];
  const inspectedTurn = inspectingSubagent?.trajectory_id && Array.isArray(turns)
    ? turns.find((turn) => turn.trajectory_id === inspectingSubagent.trajectory_id)
    : null;
  const inspectedSubagent = inspectingSubagent && liveChildActivity.length > 0
    ? {
        ...inspectingSubagent,
        status: inspectedTurn?.outcome_status
          || (isRunning ? 'running' : (liveChildActivity.some((item) => item.status === 'failed') ? 'failed' : 'completed')),
        thoughts: liveChildActivity.map((item) => ({
          id: `activity-${item.id}`,
          text: item.summary,
          timestamp: item.created_at,
          tool_name: item.metadata?.tool_name,
          error: item.event_type === 'error',
        })),
      }
    : inspectingSubagent;

  // Keep one conversation/composer tree alive through presentation transitions.
  return (
    <>
      {isOpen && isMinimized && (
      <button
        ref={launcherRef}
        onClick={() => setIsMinimized(false)}
        className={`${styles.launcher} interactive-btn`}
        data-testid="resting-chat-pill"
        data-state={presentationState}
        style={{
          position: 'fixed',
          bottom: 'max(16px, env(safe-area-inset-bottom, 16px))',
          left: '50%',
          transform: 'translateX(-50%)',
          zIndex: 1000,
          minWidth: '48px',
          height: '48px',
          borderRadius: '999px',
          backgroundColor: 'var(--color-primary)',
          color: '#ffffff',
          border: '1px solid rgba(255, 255, 255, 0.3)',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center',
          cursor: 'pointer'
        }}
        title="Abrir Agente Maestro AI"
        aria-label={`Abrir Agente Maestro AI — ${statusLabel}`}
        aria-expanded={false}
        aria-controls="maestro-conversation-panel"
      >
        <StatusIcon size={21} aria-hidden="true" className={presentationState === 'streaming' ? 'animate-spin' : undefined} />
        <span aria-live="polite" aria-atomic="true" className={presentationState === 'active' && !hasActiveRun ? styles.srOnly : styles.launcherLabel}>
          Maestro · {statusLabel}
        </span>
      </button>
      )}
      {(hasPresented || panelVisible) && (
      <div
        id="maestro-conversation-panel"
        role={isMobile ? 'dialog' : 'region'}
        aria-modal={isMobile && panelVisible ? true : undefined}
        aria-label="Conversa com o Maestro"
        aria-hidden={!panelVisible}
        inert={!panelVisible}
        data-presentation={panelVisible ? 'open' : 'minimized'}
        data-state={presentationState}
        data-testid="active-chat-window"
        data-layout={isMobile ? 'mobile' : layoutMode}
        data-maestro-ui={maestroUiVariant}
        data-keyboard-open={keyboardOpen ? 'true' : 'false'}
        ref={panelRef}
        onFocusCapture={(event) => {
          if (!event.target.closest('.maestro-header-actions')) lastPanelFocusRef.current = event.target;
        }}
        onKeyDown={(event) => {
          if (!isMobile || event.key !== 'Tab' || isQuestionModalOpen) return;
          const focusable = [...panelRef.current.querySelectorAll('*')]
            .filter((element) => element.matches('button:not(:disabled), input:not(:disabled), textarea:not(:disabled), a[href], [tabindex="0"]')
              && !element.closest('[inert]'));
          const first = focusable[0];
          const last = focusable.at(-1);
          if (event.shiftKey && document.activeElement === first) {
            event.preventDefault();
            last?.focus();
          } else if (!event.shiftKey && document.activeElement === last) {
            event.preventDefault();
            first?.focus();
          }
        }}
        className={`${styles.panel} maestro-panel ${isMobile ? 'maestro-panel--mobile' : isDrawer ? 'maestro-panel--drawer' : 'maestro-panel--floating'}`}
        style={{
          position: 'fixed',
          ...(isMobile
            ? {
                bottom: keyboardOpen ? `${keyboardInset}px` : 0,
                left: 0,
                width: '100%',
                minHeight: keyboardOpen && visualHeight ? `${visualHeight}px` : `${mobilePanelHeight}dvh`,
                height: keyboardOpen && visualHeight ? `${visualHeight}px` : `${mobilePanelHeight}dvh`,
                maxHeight: keyboardOpen && visualHeight ? `${visualHeight}px` : '100dvh',
                borderTopLeftRadius: '20px',
                borderTopRightRadius: '20px',
                display: 'flex',
                flexDirection: 'column',
                transform: `translateY(${dragOffsetY}px)`,
                transition: isDragging ? 'none' : undefined,
                zIndex: 1000,
                paddingBottom: keyboardOpen ? 0 : 'env(safe-area-inset-bottom, 0px)'
              }
            : isDrawer
            ? {
                top: '40px',
                right: 0,
                bottom: 0,
                width: `${desktopPanelBounds.width}px`,
                maxWidth: '90vw',
                borderRadius: 0,
                borderLeft: '1px solid var(--maestro-panel-border)',
                zIndex: 1050
              }
            : {
                bottom: '16px',
                left: `calc(50% - ${desktopPanelBounds.width / 2}px)`,
                width: `${desktopPanelBounds.width}px`,
                maxWidth: '94vw',
                height: `${desktopPanelBounds.height}px`,
                maxHeight: 'calc(100vh - 32px)',
                borderRadius: '16px',
                border: '1px solid var(--maestro-panel-border)',
                zIndex: 1050
              }),
          backgroundColor: 'var(--maestro-panel-bg)',
          backdropFilter: 'var(--maestro-panel-backdrop)',
          boxShadow: 'var(--maestro-panel-shadow)',
          display: 'flex',
          flexDirection: 'column',
          color: 'var(--maestro-panel-fg)',
          overflow: 'hidden'
        }}
      >
        <MaestroCheckpointDialog
          isOpen={isQuestionModalOpen && panelVisible}
          checkpointData={checkpointData}
          onClose={closeQuestionModal}
          onAction={handleHitlAction}
        />
        <ThreadPrimitive.Root className={styles.content} inert={isQuestionModalOpen && panelVisible}>
        {/* Mobile Top Drag Handle Bar with Swipe-down Gesture */}
        {isMobile && !keyboardOpen && (
          <div
            data-testid="mobile-drag-handle"
            className="maestro-mobile-drag-handle"
            role="button"
            aria-label="Arrastar para fechar a janela"
            tabIndex={0}
            onTouchStart={handleTouchStart}
            onTouchMove={handleTouchMove}
            onTouchEnd={handleTouchEnd}
            onKeyDown={(event) => {
              if (event.key === 'Enter' || event.key === ' ') {
                event.preventDefault();
                setIsMinimized(true);
              }
            }}
            style={{
              width: '100%',
              display: 'flex',
              justifyContent: 'center',
              padding: '12px 0 6px 0',
              cursor: 'grab',
              touchAction: 'none',
              userSelect: 'none'
            }}
          >
            <div
              style={{
                width: '40px',
                height: '4px',
                backgroundColor: 'rgba(255, 255, 255, 0.35)',
                borderRadius: '2px',
                transition: 'background-color 0.2s'
              }}
            />
          </div>
        )}

        {isMobile && !keyboardOpen && (
          <MobilePanelResizeHandle
            height={mobilePanelHeight}
            onResize={setMobilePanelHeight}
            panelRef={panelRef}
          />
        )}

        {!isMobile && (
          <DesktopPanelResizeHandle
            layoutMode={isDrawer ? 'drawer' : 'floating'}
            bounds={desktopPanelBounds}
            onResize={resizePanel}
            panelRef={panelRef}
          />
        )}

        {/* Chat Window Header */}
        <div
          className="maestro-header"
          style={{
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            padding: '10px 14px',
            borderBottom: '1px solid var(--maestro-divider)',
            backgroundColor: 'var(--maestro-header-bg)',
            flexShrink: 0
          }}
        >
          <div className="maestro-header-main" style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
            <div style={{ width: '24px', height: '24px', borderRadius: '6px', backgroundColor: 'var(--maestro-brand-icon-bg)', display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
              <Sparkles size={14} color="var(--maestro-live-accent)" />
            </div>

            <MaestroThreadSwitcher onNewThreadIntent={prepareNewThread} />

            {analysisProgress?.total > 0 && (
              <span style={{ fontSize: '11px', fontFamily: 'var(--font-mono)', fontWeight: '600', color: '#94a3b8', backgroundColor: 'rgba(255, 255, 255, 0.08)', padding: '1px 6px', borderRadius: '4px' }}>
                [{analysisProgress.atual || 0}/{analysisProgress.total}]
              </span>
            )}

            {(isRunning || (analysisStatus && analysisStatus !== 'idle')) && (
              <span style={{ fontSize: '10.5px', color: getStatusColor(), display: 'flex', alignItems: 'center', gap: '4px', fontWeight: '600' }}>
                {analysisStatus === 'checkpoint' ? (
                  <><HelpCircle size={11} /> Decisão pendente</>
                ) : isRunning || analysisStatus === 'analisando' || analysisStatus === 'iniciando' ? (
                  <><Loader2 size={11} className="animate-spin" /> Analisando...</>
                ) : analysisStatus === 'concluido' ? (
                  <><CheckCircle2 size={11} color="#22c55e" /> Concluído</>
                ) : analysisStatus === 'parado' ? (
                  <><AlertCircle size={11} color="#f97316" /> Stopped</>
                ) : (
                  <><AlertCircle size={11} color="#ef4444" /> Erro</>
                )}
              </span>
            )}
          </div>

          <div className="maestro-header-actions" style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
            <button
              type="button"
              onClick={() => {
                setInspectingSubagent(null);
                setArtifactInvestigationId(null);
                setIsInvestigationIndexOpen(true);
              }}
              className="interactive-btn"
              style={{ background: 'none', border: '1px solid var(--maestro-control-border)', color: 'var(--maestro-control-accent)', cursor: 'pointer', padding: '8px', minWidth: '44px', minHeight: '44px', borderRadius: '6px', display: 'flex', alignItems: 'center', justifyContent: 'center' }}
              title="Abrir investigações"
              aria-label="Abrir investigações"
            >
              <Search size={15} />
            </button>

            {(isRunning || analysisStatus === 'analisando' || analysisStatus === 'iniciando' || analysisStatus === 'checkpoint') && (
              <button
                type="button"
                data-testid="chat-stop"
                onClick={handleCancelTurn}
                className="codex-pill-btn codex-pill-btn-secondary interactive-btn"
                style={{ padding: '6px 12px', minHeight: '36px', fontSize: '11px', fontWeight: '600', color: '#ef4444', borderColor: '#ef4444' }}
              >
                Interromper
              </button>
            )}

            <button
              type="button"
              onClick={() => setIsMinimized(true)}
              className="interactive-btn"
              style={{ background: 'none', border: 'none', color: 'var(--maestro-muted-fg)', cursor: 'pointer', padding: '8px', minWidth: '36px', minHeight: '36px', borderRadius: '4px', display: 'flex', alignItems: 'center', justifyContent: 'center' }}
              title="Minimizar para Botão Ícone"
              aria-label="Minimizar para Botão Ícone"
            >
              <Minimize2 size={15} />
            </button>

            {onClose && (
              <button
                type="button"
                onClick={onClose}
                className="interactive-btn"
                style={{ background: 'none', border: 'none', color: 'var(--maestro-muted-fg)', cursor: 'pointer', padding: '8px', minWidth: '36px', minHeight: '36px', borderRadius: '4px', display: 'flex', alignItems: 'center', justifyContent: 'center' }}
                title="Fechar Chat"
                aria-label="Fechar Chat"
              >
                <X size={16} />
              </button>
            )}
          </div>
        </div>

        {/* Integrated Progress Bar */}
        {analysisProgress?.total > 0 && (
          <div style={{ width: '100%', height: '3px', backgroundColor: 'var(--maestro-divider)', overflow: 'hidden' }}>
            <div
              style={{
                height: '100%',
                width: `${Math.min(100, ((analysisProgress.atual || 0) / analysisProgress.total) * 100)}%`,
                backgroundColor: getStatusColor(),
                transition: 'width 0.4s ease'
              }}
            />
          </div>
        )}

        <MaestroConversationSurface
          workspaceId={currentWorkspace.id}
          artifactInvestigationId={artifactInvestigationId}
          onCloseArtifact={() => setArtifactInvestigationId(null)}
          inspectedSubagent={inspectedSubagent}
          onCloseTrajectory={() => setInspectingSubagent(null)}
          onInspectSubagent={setInspectingSubagent}
          onOpenArtifact={setArtifactInvestigationId}
          isInvestigationIndexOpen={isInvestigationIndexOpen}
          onCloseInvestigations={() => setIsInvestigationIndexOpen(false)}
          activeThreadId={activeThreadId}
          activity={activity}
          turns={turns}
          activityHistoryHasMore={activityHistoryHasMore}
          activityHistoryStatus={activityHistoryStatus}
          activityHistoryLoading={activityHistoryLoading}
          activityHistoryError={activityHistoryError}
          onLoadMoreActivity={loadMoreActivity}
          showThinking={showThinking}
          isRunning={isRunning}
          activeStreamTurnId={activeStreamTurnId}
          analysisStatus={analysisStatus}
          analysisMessage={analysisMessage}
          sendError={sendError}
          onOpenCheckpoint={() => setIsQuestionModalOpen(true)}
        />

        {/* Input Composer */}
        <ChatComposer
          pendingQueue={pendingQueue}
          handleSendMessage={handleSendMessage}
          isRunning={isRunning}
          draftRef={draftRef}
          keyboardOpen={keyboardOpen}
        />
        </ThreadPrimitive.Root>
      </div>
      )}
    </>
  );
}
