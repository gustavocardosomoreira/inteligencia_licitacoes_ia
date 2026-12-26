import React, { lazy, Suspense, useState, useEffect, useRef, useCallback } from 'react';
import { useWorkspaceStore } from '../store/workspaceStore';
import { MaestroWorkspaceRuntimes } from './MaestroWorkspaceRuntimes';
import { ThreadPrimitive, useAuiState } from '@assistant-ui/react';
import { useAgUiInterrupts, useAgUiSubmitInterruptResponses } from '@assistant-ui/react-ag-ui';
import { MaestroCheckpointDialog } from './MaestroCheckpointDialog';
import { MaestroConversationSurface } from './MaestroConversationSurface';
import { MaestroThreadSwitcher } from './MaestroThreadSwitcher';
import ChatComposer from './ChatComposer';
import { DesktopPanelResizeHandle } from './DesktopPanelResizeHandle';
import { MobilePanelResizeHandle } from './MobilePanelResizeHandle';
import { useDesktopPanelBounds } from './desktopPanelBounds';
import { useMaestroUiVariant, useVisualViewportKeyboard } from '../hooks/useMaestroUiPresentation';
import {
  Loader2, Sparkles,
  X, Minimize2,
  HelpCircle, Search, FileText
} from 'lucide-react';
import styles from './AgentChatWindow.module.css';
import { MaestroContextChanges } from './MaestroContextChanges';

const MaestroDefaultThread = lazy(() => import('./MaestroDefaultThread'));

/**
 * Main AgentChatWindow component integrated with @assistant-ui/react and the Maestro AG-UI runtime.
 * Resolves Issue #76 (Visual Polish & iOS Safe Areas), Issue #78 (Composer), and Issue #80 (Multi-Thread UI).
 * Responsive Dual-Form Shell: Bottom-Center Floating Window ↔ Right-Panel Drawer & Mobile Sheet.
 *
 * @param {string} displayMode - Force display mode ('floating' or 'drawer')
 * @param {boolean} isOpen - Whether the chat window is visible
 * @param {Function} onClose - Callback when window is closed
 */
export function AgentChatWindow({
  displayMode, isOpen = true, onClose, onOpenReferential, referentialOpen = false, criteriaRecord, onCriteriaRefresh,
}) {
  const workspaceId = useWorkspaceStore((state) => state.currentWorkspace?.id);
  return (
    <MaestroWorkspaceRuntimes workspaceId={workspaceId}>
      {adapter => <AgentChatWindowBody adapter={adapter} displayMode={displayMode} isOpen={isOpen} onClose={onClose}
        onOpenReferential={onOpenReferential} referentialOpen={referentialOpen}
        criteriaRecord={criteriaRecord} onCriteriaRefresh={onCriteriaRefresh} />}
    </MaestroWorkspaceRuntimes>
  );
}

function AgentChatWindowBody({
  adapter, displayMode, isOpen, onClose, onOpenReferential, referentialOpen = false, criteriaRecord, onCriteriaRefresh,
}) {
  const currentWorkspace = useWorkspaceStore((state) => state.currentWorkspace);
  const pendingMaestroIntent = useWorkspaceStore((state) => state.pendingMaestroIntent);
  const consumeMaestroIntent = useWorkspaceStore((state) => state.consumeMaestroIntent);

  const activeThreadId = useWorkspaceStore((state) => state.activeThreadId);
  const interrupts = useAgUiInterrupts();
  const submitInterrupts = useAgUiSubmitInterruptResponses();
  const runtimeConversationId = useAuiState(state => state.threadListItem.remoteId);
  const analysisStatus = interrupts.length ? 'checkpoint' : 'idle';

  const defaultChatLayout = useWorkspaceStore((state) => state.defaultChatLayout);

  const {
    isRunning,
    prepareNewThread,
    onNewMessage,
    cancelTurn,
  } = adapter;

  const emptyConversation = useAuiState(state => state.thread.isEmpty);
  const hasActiveRun = isRunning;
  const wasRunning = useRef(false);
  useEffect(() => {
    if (wasRunning.current && !isRunning) onCriteriaRefresh?.();
    wasRunning.current = isRunning;
  }, [isRunning, onCriteriaRefresh]);
  const presentationState = analysisStatus === 'checkpoint'
    ? 'needs-input'
    : isRunning
      ? 'streaming'
      : 'active';
  const statusLabel = {
    active: 'Disponível', streaming: 'Em atividade', 'needs-input': 'Decisão pendente',
  }[presentationState];
  const StatusIcon = presentationState === 'streaming' || (presentationState === 'active' && hasActiveRun) ? Loader2
    : presentationState === 'needs-input' ? HelpCircle
      : Sparkles;

  const handleCancelTurn = () => { void cancelTurn(); };

  const [isMinimized, setIsMinimized] = useState(true);
  const [hasPresented, setHasPresented] = useState(false);
  const launcherRef = useRef(null);
  const lastPanelFocusRef = useRef(null);
  const wasVisibleRef = useRef(false);
  const layoutMode = displayMode || defaultChatLayout || 'floating';
  const [isMobile, setIsMobile] = useState(typeof window !== 'undefined' ? window.innerWidth < 768 : false);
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
  const contextChanges = panelVisible && onOpenReferential && (
    <MaestroContextChanges key={currentWorkspace.id} workspaceId={currentWorkspace.id} activeRevision={currentWorkspace.active_referential_revision}
      threadId={activeThreadId} isRunning={isRunning} criteria={criteriaRecord} onOpen={onOpenReferential} />
  );
  const maestroUiVariant = useMaestroUiVariant();
  const useDefaultThread = maestroUiVariant === 'assistant';
  const showInvestigation = Boolean(artifactInvestigationId || isInvestigationIndexOpen);
  const { keyboardOpen, keyboardInset, visualHeight } = useVisualViewportKeyboard(isMobile && panelVisible);
  // A question is a native interrupt, not a tool result or a projected turn.
  const questionInterrupts = interrupts.filter(i => i.reason === 'ask_question');
  const checkpointData = questionInterrupts.length && questionInterrupts.length === interrupts.length
    ? { checkpoint_id: JSON.stringify([runtimeConversationId, ...questionInterrupts.map(i => i.id)]),
        conversationId: runtimeConversationId, interrupts: questionInterrupts }
    : null;
  const handleHitlAction = async (responses, _unused, checkpoint) => {
    if (checkpoint?.checkpoint_id !== checkpointData?.checkpoint_id) return;
    await submitInterrupts(responses);
    closeQuestionModal();
  };

  useEffect(() => {
    const opening = panelVisible && !wasVisibleRef.current;
    if (opening) {
      setHasPresented(true);
      if (!isQuestionModalOpen && !referentialOpen) {
        const previous = lastPanelFocusRef.current;
        const target = previous?.isConnected && panelRef.current?.contains(previous)
          ? previous
          : panelRef.current?.querySelector('[data-testid="chat-composer-input"]');
        target?.focus({ preventScroll: true });
      }
    } else if (!panelVisible && wasVisibleRef.current && isOpen && !referentialOpen) {
      launcherRef.current?.focus({ preventScroll: true });
    }
    wasVisibleRef.current = panelVisible;
  }, [panelVisible, isOpen, isQuestionModalOpen, referentialOpen]);

  const canFocusComposer = useCallback(() => (
    document.activeElement === document.body || document.activeElement === launcherRef.current
  ), []);

  useEffect(() => () => {
    if (touchFrameRef.current !== null) window.cancelAnimationFrame(touchFrameRef.current);
  }, []);

  useEffect(() => {
    if (!pendingMaestroIntent?.id || !currentWorkspace?.id) return;
    const intent = consumeMaestroIntent();
    if (!intent?.message) return;
    setIsMinimized(false);
    void onNewMessage({ text: intent.message, candidateIds: intent.candidateIds });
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
    if (checkpointData?.checkpoint_id) setIsQuestionModalOpen(true);
    else setIsQuestionModalOpen(false);
  }, [checkpointData?.checkpoint_id]);

  // Keyboard shortcut: Escape to minimize/close
  useEffect(() => {
    const handleKeyDown = (e) => {
      if (!panelVisible || e.defaultPrevented || referentialOpen) return;
      // Nested menus/composer suggestions consume the first Escape.
      if (e.target?.closest?.('[aria-expanded="true"]')) return;
      if (e.key === 'Escape') {
        if (artifactInvestigationId) {
          setArtifactInvestigationId(null);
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
  }, [artifactInvestigationId, isInvestigationIndexOpen, isQuestionModalOpen, isMinimized, panelVisible, referentialOpen]);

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
                height: `${useDefaultThread && emptyConversation && !isRunning ? Math.min(300, desktopPanelBounds.height) : desktopPanelBounds.height}px`,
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
          key={checkpointData?.checkpoint_id}
          isOpen={isQuestionModalOpen && panelVisible && !!checkpointData}
          checkpointData={checkpointData}
          onClose={closeQuestionModal}
          onAction={handleHitlAction}
        />
        <ThreadPrimitive.Root className={styles.content} inert={isQuestionModalOpen && panelVisible && !!checkpointData}>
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

            {analysisStatus === 'checkpoint' && (
              <span style={{ fontSize: '10.5px', color: '#eab308', display: 'flex', alignItems: 'center', gap: '4px', fontWeight: '600' }}>
                <HelpCircle size={11} /> Decisão pendente
              </span>
            )}
          </div>

          <div className="maestro-header-actions" style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
            {onOpenReferential && (
              <button
                type="button"
                className="interactive-btn maestro-referential-button"
                title="Consultar referencial"
                aria-label="Consultar referencial"
                aria-haspopup="dialog"
                onClick={onOpenReferential}
              >
                <FileText size={15} aria-hidden="true" />
              </button>
            )}
            <button
              type="button"
              onClick={() => {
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

            {!useDefaultThread && (isRunning || analysisStatus === 'checkpoint') && (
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

        {useDefaultThread ? (
          <Suspense fallback={<div role="status">Carregando conversa…</div>}>
            <MaestroDefaultThread
              autoFocus={panelVisible && !isQuestionModalOpen && !referentialOpen}
              canFocusComposer={canFocusComposer}
              contextChanges={contextChanges}
              isRunning={isRunning}
              awaitingInput={analysisStatus === 'checkpoint'}
              onSend={handleSendMessage}
              onCancel={handleCancelTurn}
              status={checkpointData && (
                <button type="button" className="maestro-kit-checkpoint" onClick={() => setIsQuestionModalOpen(true)}>
                  <HelpCircle size={14} /> Responder pergunta do Maestro
                </button>
              )}
              view={showInvestigation ? (
                <MaestroConversationSurface
                  workspaceId={currentWorkspace.id}
                  artifactInvestigationId={artifactInvestigationId}
                  onCloseArtifact={() => setArtifactInvestigationId(null)}
                  onOpenArtifact={setArtifactInvestigationId}
                  isInvestigationIndexOpen={isInvestigationIndexOpen}
                  onCloseInvestigations={() => setIsInvestigationIndexOpen(false)}
                />
              ) : null}
            />
          </Suspense>
        ) : <>
          <MaestroConversationSurface
            workspaceId={currentWorkspace.id}
            artifactInvestigationId={artifactInvestigationId}
            onCloseArtifact={() => setArtifactInvestigationId(null)}
            onOpenArtifact={setArtifactInvestigationId}
            isInvestigationIndexOpen={isInvestigationIndexOpen}
            onCloseInvestigations={() => setIsInvestigationIndexOpen(false)}
            activeThreadId={activeThreadId}
            isRunning={isRunning}
            analysisStatus={analysisStatus}
            onOpenCheckpoint={checkpointData ? () => setIsQuestionModalOpen(true) : undefined}
          />
          {contextChanges}
          <ChatComposer
            handleSendMessage={handleSendMessage}
            isRunning={isRunning}
            keyboardOpen={keyboardOpen}
          />
        </>}
        </ThreadPrimitive.Root>
      </div>
      )}
    </>
  );
}
