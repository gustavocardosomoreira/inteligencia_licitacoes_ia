import React, { useState, useEffect, useRef, useCallback } from 'react';
import { useWorkspaceStore } from '../store/workspaceStore';
import { useMaestroRuntimeAdapter } from '../adapters/MaestroRuntimeAdapter';
import { AssistantRuntimeProvider, ThreadPrimitive } from '@assistant-ui/react';
import { MaestroConversation } from './MaestroConversation';
import ChatComposer from './ChatComposer';
import { DesktopPanelResizeHandle } from './DesktopPanelResizeHandle';
import { MobilePanelResizeHandle } from './MobilePanelResizeHandle';
import { InvestigationIndexPanel, ResearchArtifactPanel, TrajectoryInspectorPanel } from './InvestigationPanels';
import { useDesktopPanelBounds } from './desktopPanelBounds';
import { useDialogFocusTrap } from '../hooks/useDialogFocusTrap';
import {
  Loader2, Sparkles,
  CheckCircle2, AlertCircle,
  X, Minimize2,
  HelpCircle, Pencil, Trash2, Check, Search
} from 'lucide-react';
import '../styles/reasoning.css';
import styles from './AgentChatWindow.module.css';

/**
 * AGY 2.0 Question Modal Dialog (Rendered on top of chat for HITL decisions).
 */
function AGYQuestionModal({ isOpen, checkpointData, onClose, onAction }) {
  const renderedCheckpointRef = useRef(null);
  if (checkpointData) {
    renderedCheckpointRef.current = checkpointData;
  } else if (!isOpen) {
    renderedCheckpointRef.current = null;
  }
  const modalCheckpoint = checkpointData
    ? checkpointData
    : renderedCheckpointRef.current;
  const defaultOptions = [
    { id: 'expandir', label: 'Aceitar Parciais (50%+)', desc: 'Inclui itens análogos na amostragem legal do Art. 23' },
    { id: 'apenas_100', label: 'Manter Apenas MATCH 100%', desc: 'Descarta parciais e restringe a candidatos idênticos' },
    { id: 'redirecionar', label: 'Redirecionar Foco da Pesquisa', desc: 'Especificar critérios ou filtros adicionais por texto livre' },
  ];
  const dynamicOptions = modalCheckpoint?.opcoes && Array.isArray(modalCheckpoint.opcoes) && modalCheckpoint.opcoes.length > 0
    ? modalCheckpoint.opcoes.map((option, index) => {
        if (typeof option === 'string') return { id: option, label: option };
        return {
          ...option,
          id: option?.id || option?.value || `option-${index}`,
          label: option?.label || option?.text || option?.value || option?.id || `Opção ${index + 1}`,
        };
      })
    : defaultOptions;

  const [selectedOption, setSelectedOption] = useState(dynamicOptions[0]?.id || 'expandir');
  const [customText, setCustomText] = useState('');
  const dialogRef = useDialogFocusTrap(isOpen, onClose);

  useEffect(() => {
    setSelectedOption(dynamicOptions[0]?.id || 'expandir');
    setCustomText('');
  }, [modalCheckpoint?.checkpoint_id]);

  if (!isOpen) return null;

  return (
    <div
      data-testid="agy-question-modal-overlay"
      className="maestro-question-overlay"
      style={{
        position: 'absolute',
        inset: 0,
        backgroundColor: 'rgba(5, 10, 20, 0.86)',
        backdropFilter: 'blur(16px)',
        zIndex: 1200,
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        padding: '16px',
        animation: 'fadeIn 0.2s ease'
      }}
    >
      <div
        ref={dialogRef}
        className="maestro-question-dialog"
        role="dialog"
        aria-modal="true"
        aria-labelledby="maestro-question-title"
        tabIndex={-1}
        style={{
          width: '100%',
          maxWidth: '460px',
          backgroundColor: '#0f172a',
          border: '1px solid rgba(234, 179, 8, 0.45)',
          borderRadius: '16px',
          boxShadow: '0 25px 60px rgba(0, 0, 0, 0.8), 0 0 30px rgba(234, 179, 8, 0.15)',
          display: 'flex',
          flexDirection: 'column',
          overflow: 'hidden',
          color: '#ffffff',
          animation: 'spring-pop-modal 0.32s cubic-bezier(0.16, 1, 0.3, 1)'
        }}
      >
        <div style={{ padding: '12px 16px', backgroundColor: 'rgba(234, 179, 8, 0.12)', borderBottom: '1px solid rgba(234, 179, 8, 0.25)', display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
            <HelpCircle size={17} color="#fde047" />
            <span id="maestro-question-title" style={{ fontSize: '12.5px', fontWeight: '700', color: '#fef08a' }}>
              AGY 2.0 • Decisão do Usuário (HITL)
            </span>
          </div>
          <button onClick={onClose} className="interactive-btn" aria-label="Fechar modal de decisão" style={{ background: 'none', border: 'none', color: '#94a3b8', cursor: 'pointer', padding: '8px', minWidth: '36px', minHeight: '36px', display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
            <X size={16} />
          </button>
        </div>

        <div style={{ padding: '16px', display: 'flex', flexDirection: 'column', gap: '12px' }}>
          <div style={{ fontSize: '12px', fontWeight: '600', color: '#f8fafc', lineHeight: '1.45' }}>
            {modalCheckpoint?.mensagem || modalCheckpoint?.pergunta || modalCheckpoint?.question || 'Há dúvidas de compatibilidade em itens parciais para fechar o quórum legal. Como deseja prosseguir?'}
          </div>

          <div style={{ display: 'flex', flexDirection: 'column', gap: '8px' }}>
            {dynamicOptions.map((opt) => (
              <label
                key={opt.id}
                onClick={() => setSelectedOption(opt.id)}
                className="interactive-chip"
                style={{
                  display: 'flex',
                  alignItems: 'flex-start',
                  gap: '10px',
                  padding: '12px 14px',
                  minHeight: '44px',
                  borderRadius: '8px',
                  backgroundColor: selectedOption === opt.id ? 'rgba(56, 189, 248, 0.14)' : 'rgba(255, 255, 255, 0.04)',
                  border: selectedOption === opt.id ? '1px solid #38bdf8' : '1px solid rgba(255, 255, 255, 0.08)',
                  cursor: 'pointer'
                }}
              >
                <input
                  type="radio"
                  name="hitl_choice"
                  checked={selectedOption === opt.id}
                  onChange={() => setSelectedOption(opt.id)}
                  style={{ marginTop: '2px', accentColor: '#38bdf8' }}
                />
                <div>
                  <div style={{ fontSize: '11.5px', fontWeight: '700', color: selectedOption === opt.id ? '#38bdf8' : '#ffffff' }}>
                    {opt.label || opt.text || opt.value || opt.id}
                  </div>
                  {opt.desc && <div style={{ fontSize: '10.5px', color: '#94a3b8', marginTop: '2px' }}>{opt.desc}</div>}
                </div>
              </label>
            ))}
          </div>

          {selectedOption === 'redirecionar' && (
            <input
              type="text"
              placeholder="Ex: Priorize modelos 4x4 ou editais da região Sul..."
              value={customText}
              onChange={(e) => setCustomText(e.target.value)}
              style={{ width: '100%', padding: '10px 12px', fontSize: '12px', minHeight: '40px', borderRadius: '6px', border: '1px solid #eab308', backgroundColor: 'rgba(0,0,0,0.3)', color: '#fff', outline: 'none' }}
              autoFocus
            />
          )}
        </div>

        <div style={{ padding: '12px 16px', borderTop: '1px solid rgba(255, 255, 255, 0.1)', backgroundColor: 'rgba(0, 0, 0, 0.3)', display: 'flex', justifyContent: 'flex-end', gap: '8px' }}>
          <button onClick={onClose} className="codex-pill-btn codex-pill-btn-secondary interactive-btn" style={{ padding: '8px 16px', minHeight: '36px', fontSize: '11.5px', color: '#94a3b8' }}>
            Pular
          </button>
          <button
            onClick={() => onAction(
              selectedOption,
              selectedOption === 'apenas_100' ? 'ALTO' : null,
              customText,
              modalCheckpoint,
            )}
            className="codex-pill-btn interactive-btn"
            style={{ padding: '8px 18px', minHeight: '36px', fontSize: '12px', fontWeight: '600', backgroundColor: '#0284c7', color: '#fff', border: 'none' }}
          >
            Confirmar Decisão
          </button>
        </div>
      </div>
    </div>
  );
}

/**
 * ThreadSwitcher — Accessible ARIA Combobox for switching conversation threads.
 */
function ThreadSwitcher() {
  const threads = useWorkspaceStore(state => state.threads) || [];
  const activeThreadId = useWorkspaceStore(state => state.activeThreadId);
  const switchThread = useWorkspaceStore(state => state.switchThread);
  const createThread = useWorkspaceStore(state => state.createThread);

  const [isOpen, setIsOpen] = useState(false);
  const [focusedIndex, setFocusedIndex] = useState(0);
  const [editingThreadId, setEditingThreadId] = useState(null);
  const [draftTitle, setDraftTitle] = useState('');
  const [titleError, setTitleError] = useState('');
  const containerRef = useRef(null);

  const activeThread = threads.find(t => t.id === activeThreadId);

  useEffect(() => {
    const activeIdx = threads.findIndex(t => t.id === activeThreadId);
    if (activeIdx >= 0) setFocusedIndex(activeIdx);
  }, [activeThreadId, threads]);

  useEffect(() => {
    const handleClickOutside = (e) => {
      if (containerRef.current && !containerRef.current.contains(e.target)) {
        setIsOpen(false);
      }
    };
    document.addEventListener('mousedown', handleClickOutside);
    return () => document.removeEventListener('mousedown', handleClickOutside);
  }, []);

  const handleKeyDown = (e) => {
    if (!isOpen) {
      if (e.key === 'ArrowDown' || e.key === 'Enter' || e.key === ' ') {
        e.preventDefault();
        setIsOpen(true);
      }
      return;
    }

    if (e.key === 'ArrowDown') {
      e.preventDefault();
      setFocusedIndex(prev => (prev < threads.length ? prev + 1 : prev));
    } else if (e.key === 'ArrowUp') {
      e.preventDefault();
      setFocusedIndex(prev => (prev > 0 ? prev - 1 : 0));
    } else if (e.key === 'Enter' || e.key === ' ') {
      e.preventDefault();
      if (focusedIndex < threads.length) {
        switchThread(threads[focusedIndex].id);
      } else {
        createThread();
      }
      setIsOpen(false);
    } else if (e.key === 'Escape') {
      e.preventDefault();
      setIsOpen(false);
    }
  };

  const activeDescendantId = isOpen && threads[focusedIndex] ? `thread-opt-${threads[focusedIndex].id}` : undefined;

  const beginRename = (thread) => {
    setEditingThreadId(thread.id);
    setDraftTitle(thread.title || '');
    setTitleError('');
  };

  const commitRename = async (threadId) => {
    const normalized = draftTitle.trim().replace(/\s+/g, ' ');
    if (!normalized) {
      setTitleError('Digite um título para a conversa.');
      return;
    }
    if (normalized.length > 120) {
      setTitleError('O título deve ter no máximo 120 caracteres.');
      return;
    }
    const saved = await useWorkspaceStore.getState().renameThread(threadId, normalized);
    if (saved) {
      setEditingThreadId(null);
      setTitleError('');
    }
  };

  const confirmDelete = async (thread) => {
    if (typeof window !== 'undefined' && typeof window.confirm === 'function' &&
        !window.confirm(`Excluir a conversa "${thread.title}"? As mensagens e a atividade serão removidas.`)) return;
    const deleted = await useWorkspaceStore.getState().deleteThread(thread.id);
    return deleted;
  };

  return (
    <div className="maestro-thread-switcher" style={{ position: 'relative' }} ref={containerRef}>
      <button
        onClick={() => setIsOpen(!isOpen)}
        onKeyDown={handleKeyDown}
        className="interactive-btn maestro-thread-trigger"
        role="combobox"
        aria-haspopup="listbox"
        aria-expanded={isOpen}
        aria-controls="thread-listbox"
        aria-activedescendant={activeDescendantId}
        aria-label="Selecionar ou criar conversa"
        style={{
          display: 'flex', alignItems: 'center', gap: '6px',
          background: 'transparent', border: 'none', cursor: 'pointer',
          padding: '6px 10px', minHeight: '36px', borderRadius: '6px',
          color: '#ffffff'
        }}
      >
        <span style={{ fontWeight: '700', fontSize: '13px', fontFamily: 'var(--font-display)' }}>
          {activeThread?.title || 'Agente Maestro'}
        </span>
        <span style={{ fontSize: '10px', opacity: 0.7 }}>▼</span>
      </button>

      {isOpen && (
        <div
          id="thread-listbox"
          role="listbox"
          aria-label="Lista de conversas do workspace"
          className="maestro-thread-listbox"
          style={{
            position: 'absolute', top: '100%', left: 0, marginTop: '8px',
            backgroundColor: '#0f172a', border: '1px solid rgba(255, 255, 255, 0.15)',
            borderRadius: '8px', padding: '6px', width: '220px',
            boxShadow: '0 10px 25px rgba(0,0,0,0.5)', zIndex: 1200,
            animation: 'fadeIn 0.2s cubic-bezier(0.16, 1, 0.3, 1)'
          }}
        >
          {threads.map((thread, idx) => (
            <div
              key={thread.id}
              id={`thread-opt-${thread.id}`}
              role="option"
              aria-selected={thread.id === activeThreadId}
              onMouseEnter={() => setFocusedIndex(idx)}
              style={{
                width: '100%', textAlign: 'left', padding: '4px', minHeight: '36px',
                backgroundColor: (idx === focusedIndex || thread.id === activeThreadId) ? 'rgba(56, 189, 248, 0.15)' : 'transparent',
                color: thread.id === activeThreadId ? '#38bdf8' : '#e2e8f0',
                borderRadius: '4px', fontSize: '12px',
                marginBottom: '2px', display: 'flex', alignItems: 'center', gap: '2px'
              }}
              className="interactive-btn"
            >
              {editingThreadId === thread.id ? (
                <div style={{ flex: 1 }}>
                  <input
                    autoFocus
                    aria-label="Título da conversa"
                    value={draftTitle}
                    maxLength={120}
                    onChange={(event) => { setDraftTitle(event.target.value); setTitleError(''); }}
                    onKeyDown={(event) => {
                      if (event.key === 'Enter') { event.preventDefault(); commitRename(thread.id); }
                      if (event.key === 'Escape') setEditingThreadId(null);
                    }}
                    style={{ width: '100%', boxSizing: 'border-box', background: '#1e293b', color: '#fff', border: '1px solid #38bdf8', borderRadius: '4px', padding: '6px 7px', fontSize: '12px' }}
                  />
                  {titleError && <div role="alert" style={{ color: '#fca5a5', fontSize: '10px', marginTop: '3px' }}>{titleError}</div>}
                </div>
              ) : (
                <button
                  type="button"
                  onClick={() => { switchThread(thread.id); setIsOpen(false); }}
                  style={{ flex: 1, minWidth: 0, textAlign: 'left', padding: '6px', background: 'transparent', color: 'inherit', border: 'none', cursor: 'pointer', fontSize: '12px' }}
                >
                  <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', display: 'block' }}>{thread.title}</span>
                </button>
              )}
              {editingThreadId === thread.id ? (
                <button type="button" aria-label="Salvar título" onClick={() => commitRename(thread.id)} style={{ background: 'transparent', color: '#38bdf8', border: 'none', cursor: 'pointer', padding: '5px' }}><Check size={13} /></button>
              ) : (
                <button type="button" aria-label={`Renomear ${thread.title}`} onClick={() => beginRename(thread)} style={{ background: 'transparent', color: '#94a3b8', border: 'none', cursor: 'pointer', padding: '5px' }}><Pencil size={12} /></button>
              )}
              <button type="button" aria-label={`Excluir ${thread.title}`} onClick={() => confirmDelete(thread)} style={{ background: 'transparent', color: '#94a3b8', border: 'none', cursor: 'pointer', padding: '5px' }}><Trash2 size={12} /></button>
              {thread.id === activeThreadId && <CheckCircle2 size={12} />}
            </div>
          ))}
          <div style={{ height: '1px', backgroundColor: 'rgba(255, 255, 255, 0.1)', margin: '4px 0' }} />
          <button
            id="thread-opt-new"
            role="option"
            onClick={() => { createThread(); setIsOpen(false); }}
            onMouseEnter={() => setFocusedIndex(threads.length)}
            style={{
              width: '100%', textAlign: 'left', padding: '8px 10px', minHeight: '36px',
              backgroundColor: focusedIndex === threads.length ? 'rgba(56, 189, 248, 0.15)' : 'transparent',
              color: '#94a3b8',
              border: 'none', borderRadius: '4px', fontSize: '12px', cursor: 'pointer',
              display: 'flex', alignItems: 'center', gap: '6px'
            }}
            className="interactive-btn"
          >
            <span style={{ fontSize: '14px', fontWeight: 'bold' }}>+</span> Nova Conversa
          </button>
        </div>
      )}
    </div>
  );
}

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

  const adapter = useMaestroRuntimeAdapter({ workspaceId: currentWorkspace?.id });
  const {
    runtime,
    messages,
    activity,
    turns,
    isRunning,
    sendError,
    activeStreamTurnId,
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

  const pendingCheckpointActivity = Array.isArray(activity)
    ? [...activity].reverse().find((item) => (
        item?.event_type === 'checkpoint'
        && item?.status === 'awaiting_input'
        && item?.metadata?.checkpoint_id
      ))
    : null;
  const activityCheckpointData = pendingCheckpointActivity
    ? {
        checkpoint_id: pendingCheckpointActivity.metadata.checkpoint_id,
        turn_id: pendingCheckpointActivity.turn_id,
        pergunta: pendingCheckpointActivity.summary,
        opcoes: pendingCheckpointActivity.metadata.options || [],
      }
    : null;
  const checkpointData = projectedCheckpointData?.checkpoint_id
    ? projectedCheckpointData
    : activityCheckpointData || projectedCheckpointData;

  const resolvePendingCheckpoint = async (renderedCheckpoint) => {
    if (renderedCheckpoint?.checkpoint_id && renderedCheckpoint?.turn_id) return renderedCheckpoint;
    if (!currentWorkspace?.id || !activeThreadId || activeThreadId === 'default') {
      return renderedCheckpoint;
    }

    try {
      const apiBase = import.meta.env.VITE_API_URL || '/api';
      const response = await fetch(
        `${apiBase}/workspace/${currentWorkspace.id}/activity?conversation_id=${encodeURIComponent(activeThreadId)}`,
      );
      if (!response.ok) return renderedCheckpoint;
      const projection = await response.json();
      const waitingTurnIds = new Set(
        (projection?.turns || [])
          .filter((turn) => ['awaiting_input', 'waiting_for_input'].includes(turn?.outcome_status))
          .map((turn) => turn.id),
      );
      const pending = [...(projection?.activity || [])].reverse().find((item) => (
        item?.event_type === 'checkpoint'
        && item?.status === 'awaiting_input'
        && item?.metadata?.checkpoint_id
        && waitingTurnIds.has(item.turn_id)
      ));
      if (!pending) return renderedCheckpoint;
      return {
        checkpoint_id: pending.metadata.checkpoint_id,
        turn_id: pending.turn_id,
        pergunta: pending.summary,
        opcoes: pending.metadata.options || [],
      };
    } catch {
      return renderedCheckpoint;
    }
  };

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

  const handleHitlAction = async (
    decisao,
    apenasPotencial = null,
    customText = null,
    renderedCheckpoint = checkpointData,
  ) => {
    const freeText = customText && typeof customText === 'string' && customText.trim() ? customText.trim() : null;
    const resolvedCheckpoint = await resolvePendingCheckpoint(renderedCheckpoint);

    if (resolvedCheckpoint?.checkpoint_id && typeof resumeCheckpoint === 'function') {
      const result = await resumeCheckpoint(
        resolvedCheckpoint.checkpoint_id,
        freeText
          ? { freeformResponse: freeText }
          : { selectedOptionIds: [decisao] },
        {
          turnId: resolvedCheckpoint.turn_id,
          workspaceId: currentWorkspace?.id,
        },
      );
      if (result?.status === 'accepted') setIsQuestionModalOpen(false);
      return;
    } else {
      await respondCheckpoint({
        acao: decisao,
        apenas_potencial: apenasPotencial,
        mensagem_livre: freeText
      });
    }

    setIsQuestionModalOpen(false);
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
    <AssistantRuntimeProvider runtime={runtime}>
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
                bottom: 0,
                left: 0,
                width: '100%',
                minHeight: `${mobilePanelHeight}dvh`,
                height: `${mobilePanelHeight}dvh`,
                maxHeight: '100dvh',
                backgroundColor: '#0f172a',
                borderTopLeftRadius: '20px',
                borderTopRightRadius: '20px',
                boxShadow: '0 -10px 40px rgba(0,0,0,0.5)',
                display: 'flex',
                flexDirection: 'column',
                transform: `translateY(${dragOffsetY}px)`,
                transition: isDragging ? 'none' : undefined,
                zIndex: 1000,
                paddingBottom: 'env(safe-area-inset-bottom, 0px)'
              }
            : isDrawer
            ? {
                top: '40px',
                right: 0,
                bottom: 0,
                width: `${desktopPanelBounds.width}px`,
                maxWidth: '90vw',
                borderRadius: 0,
                borderLeft: '1px solid rgba(255, 255, 255, 0.15)',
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
                border: '1px solid rgba(255, 255, 255, 0.18)',
                zIndex: 1050
              }),
          backgroundColor: 'rgba(15, 23, 42, 0.97)',
          backdropFilter: 'blur(16px)',
          boxShadow: '0 24px 60px rgba(0, 0, 0, 0.65), 0 0 20px rgba(2, 132, 199, 0.2)',
          display: 'flex',
          flexDirection: 'column',
          color: '#ffffff',
          overflow: 'hidden'
        }}
      >
        <AGYQuestionModal
          isOpen={isQuestionModalOpen && panelVisible}
          checkpointData={checkpointData}
          onClose={closeQuestionModal}
          onAction={handleHitlAction}
        />
        <ThreadPrimitive.Root className={styles.content} inert={isQuestionModalOpen && panelVisible}>
        {/* Mobile Top Drag Handle Bar with Swipe-down Gesture */}
        {isMobile && (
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

        {isMobile && (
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
            borderBottom: '1px solid rgba(255, 255, 255, 0.1)',
            backgroundColor: 'rgba(255, 255, 255, 0.03)',
            flexShrink: 0
          }}
        >
          <div className="maestro-header-main" style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
            <div style={{ width: '24px', height: '24px', borderRadius: '6px', backgroundColor: 'rgba(56, 189, 248, 0.15)', display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
              <Sparkles size={14} color="#38bdf8" />
            </div>

            <ThreadSwitcher />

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
              style={{ background: 'none', border: '1px solid rgba(148, 163, 184, 0.25)', color: '#bae6fd', cursor: 'pointer', padding: '8px', minWidth: '44px', minHeight: '44px', borderRadius: '6px', display: 'flex', alignItems: 'center', justifyContent: 'center' }}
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
              style={{ background: 'none', border: 'none', color: '#94a3b8', cursor: 'pointer', padding: '8px', minWidth: '36px', minHeight: '36px', borderRadius: '4px', display: 'flex', alignItems: 'center', justifyContent: 'center' }}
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
                style={{ background: 'none', border: 'none', color: '#94a3b8', cursor: 'pointer', padding: '8px', minWidth: '36px', minHeight: '36px', borderRadius: '4px', display: 'flex', alignItems: 'center', justifyContent: 'center' }}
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
          <div style={{ width: '100%', height: '3px', backgroundColor: 'rgba(255, 255, 255, 0.08)', overflow: 'hidden' }}>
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

        {/* Message Feed */}
        {artifactInvestigationId ? (
          <ResearchArtifactPanel
            workspaceId={currentWorkspace.id}
            investigationId={artifactInvestigationId}
            onClose={() => setArtifactInvestigationId(null)}
          />
        ) : inspectedSubagent ? (
          <TrajectoryInspectorPanel
            workspaceId={currentWorkspace.id}
            subagent={inspectedSubagent}
            onClose={() => setInspectingSubagent(null)}
            onOpenArtifact={(investigationId) => setArtifactInvestigationId(investigationId)}
          />
        ) : isInvestigationIndexOpen ? (
          <InvestigationIndexPanel
            workspaceId={currentWorkspace.id}
            onClose={() => setIsInvestigationIndexOpen(false)}
            onOpenArtifact={(investigationId) => setArtifactInvestigationId(investigationId)}
          />
        ) : (
          <MaestroConversation key={activeThreadId} messages={messages} activity={activity} turns={turns || []}
            showThinking={showThinking} isRunning={isRunning} activeStreamTurnId={activeStreamTurnId}
            onInspectSubagent={setInspectingSubagent}>
          {analysisStatus === 'erro' && analysisMessage && (
            <div
              role="alert"
              style={{
                padding: '8px 10px',
                borderRadius: '8px',
                border: '1px solid rgba(239, 68, 68, 0.35)',
                backgroundColor: 'rgba(239, 68, 68, 0.08)',
                color: '#fecaca',
                fontSize: '11px',
                lineHeight: '1.4',
                display: 'flex',
                alignItems: 'flex-start',
                gap: '6px',
              }}
            >
              <AlertCircle size={13} style={{ marginTop: '1px', flexShrink: 0 }} />
              <span>{analysisMessage}</span>
            </div>
          )}
          {/* AGY 2.0 Question Trigger Pill inside stream if checkpoint active */}
          {analysisStatus === 'checkpoint' && (
            <div style={{ padding: '10px 12px', backgroundColor: 'rgba(234, 179, 8, 0.12)', border: '1px solid rgba(234, 179, 8, 0.35)', borderRadius: '8px', display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
              <div style={{ fontSize: '11px', color: '#fef08a', display: 'flex', alignItems: 'center', gap: '6px' }}>
                <HelpCircle size={14} color="#fde047" />
                <span>Decisão Pendente (HITL)</span>
              </div>
              <button
                onClick={() => setIsQuestionModalOpen(true)}
                className="codex-pill-btn interactive-btn"
                style={{ padding: '8px 14px', minHeight: '36px', fontSize: '11px', backgroundColor: '#eab308', color: '#000', fontWeight: '700', border: 'none' }}
              >
                Responder Pergunta →
              </button>
            </div>
          )}

          {isRunning && (
            <div style={{ display: 'flex', alignItems: 'center', gap: '6px', color: '#94a3b8', fontSize: '12px', padding: '4px 0' }}>
              <Sparkles size={13} color="#38bdf8" />
              <span>Agente Maestro digitando</span>
              <span aria-hidden="true" style={{ display: 'inline-block', width: '2px', height: '14px', backgroundColor: '#38bdf8', animation: 'pulse-caret 1s infinite' }} />
            </div>
          )}

          {sendError && (
            <div
              role="alert"
              data-testid="chat-send-error"
              style={{
                padding: '8px 10px',
                borderRadius: '8px',
                border: '1px solid rgba(239, 68, 68, 0.35)',
                backgroundColor: 'rgba(239, 68, 68, 0.08)',
                color: '#fecaca',
                fontSize: '11px',
                lineHeight: '1.4',
                display: 'flex',
                alignItems: 'flex-start',
                gap: '6px',
              }}
            >
              <AlertCircle size={13} style={{ marginTop: '1px', flexShrink: 0 }} />
              <span>{sendError}</span>
            </div>
          )}

          </MaestroConversation>
        )}

        {/* Input Composer */}
        <ChatComposer
          handleSendMessage={handleSendMessage}
          isRunning={isRunning}
          draftRef={draftRef}
        />
        </ThreadPrimitive.Root>
      </div>
      )}
    </AssistantRuntimeProvider>
  );
}
