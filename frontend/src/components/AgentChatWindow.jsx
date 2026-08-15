import React, { useState, useEffect, useRef } from 'react';
import { useWorkspaceStore } from '../store/workspaceStore';
import { useMaestroRuntimeAdapter } from '../adapters/MaestroRuntimeAdapter';
import { AssistantRuntimeProvider } from '@assistant-ui/react';
import { MarkdownTextPrimitive } from '@assistant-ui/react-markdown';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import {
  Bot, Send, Loader2, Sparkles, ChevronDown, ChevronRight,
  CheckCircle2, AlertCircle, Play, Filter, CornerDownRight,
  X, Minimize2, Maximize2
} from 'lucide-react';
import { GroupedReasoning } from './ReasoningAccordion';
import '../styles/reasoning.css';

/**
 * Helper to extract string text from message content structures.
 */
function extractMessageText(content) {
  if (typeof content === 'string') return content;
  if (!content) return '';
  if (Array.isArray(content)) {
    return content
      .filter((part) => part.type === 'text')
      .map((part) => part.text || '')
      .join('\n');
  }
  if (content.text) return content.text;
  return String(content);
}

/**
 * Reasoning accordion component displaying agent thought steps collapsed by default.
 */
function Reasoning({ thoughts = [], isOpen, onToggle }) {
  if (!thoughts || thoughts.length === 0) return null;

  return (
    <div
      style={{
        border: '1px solid var(--color-border)',
        borderRadius: '8px',
        backgroundColor: 'rgba(255, 255, 255, 0.03)',
        marginBottom: '6px',
        overflow: 'hidden',
        transition: 'all 0.2s ease'
      }}
    >
      <button
        type="button"
        onClick={onToggle}
        style={{
          width: '100%',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          padding: '6px 10px',
          background: 'none',
          border: 'none',
          cursor: 'pointer',
          fontSize: '11px',
          fontWeight: '600',
          color: 'var(--color-text-secondary)'
        }}
      >
        <span style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
          <Sparkles size={13} color="var(--color-primary)" />
          Raciocínio e Passos do Agente ({thoughts.length})
        </span>
        {isOpen ? <ChevronDown size={13} /> : <ChevronRight size={13} />}
      </button>

      {isOpen && (
        <div
          style={{
            padding: '8px 12px',
            borderTop: '1px solid var(--color-border-subtle)',
            maxHeight: '160px',
            overflowY: 'auto',
            fontSize: '11px',
            display: 'flex',
            flexDirection: 'column',
            gap: '6px',
            backgroundColor: 'rgba(0, 0, 0, 0.2)'
          }}
        >
          {thoughts.map((thought, idx) => (
            <div key={idx} style={{ display: 'flex', alignItems: 'flex-start', gap: '8px', color: 'var(--color-text)' }}>
              <span style={{ color: 'var(--color-primary)', fontFamily: 'var(--font-mono)', fontSize: '10px', minWidth: '18px', paddingTop: '2px' }}>
                #{idx + 1}
              </span>
              <div style={{ flex: 1, wordBreak: 'break-word', overflowWrap: 'break-word' }}>
                <ReactMarkdown remarkPlugins={[remarkGfm]}>
                  {typeof thought === 'string' ? thought : JSON.stringify(thought)}
                </ReactMarkdown>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

/**
 * Message Markdown renderer supporting clean tables via remarkGfm and ReactMarkdown.
 */
function MessageMarkdown({ content }) {
  const text = extractMessageText(content);
  return (
    <div style={{ wordBreak: 'break-word', overflowWrap: 'break-word', fontSize: '12px', lineHeight: '1.5' }}>
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        components={{
          table: ({ node, ...props }) => (
            <div
              style={{
                overflowX: 'auto',
                margin: '8px 0',
                borderRadius: '6px',
                border: '1px solid var(--color-border)',
                maxWidth: '100%'
              }}
            >
              <table
                style={{
                  width: '100%',
                  borderCollapse: 'collapse',
                  fontSize: '11px',
                  textAlign: 'left'
                }}
                {...props}
              />
            </div>
          ),
          thead: ({ node, ...props }) => (
            <thead style={{ backgroundColor: 'var(--color-surface-subtle)', borderBottom: '1px solid var(--color-border)' }} {...props} />
          ),
          th: ({ node, ...props }) => (
            <th style={{ padding: '6px 10px', fontWeight: '600', color: 'var(--color-text)' }} {...props} />
          ),
          td: ({ node, ...props }) => (
            <td style={{ padding: '6px 10px', borderBottom: '1px solid var(--color-border-subtle)', color: 'var(--color-text)' }} {...props} />
          ),
          p: ({ node, ...props }) => (
            <p style={{ margin: '4px 0' }} {...props} />
          ),
          ul: ({ node, ...props }) => (
            <ul style={{ margin: '4px 0', paddingLeft: '18px' }} {...props} />
          ),
          ol: ({ node, ...props }) => (
            <ol style={{ margin: '4px 0', paddingLeft: '18px' }} {...props} />
          ),
          code: ({ node, inline, className, children, ...props }) => {
            if (inline) {
              return (
                <code
                  style={{
                    backgroundColor: 'rgba(255, 255, 255, 0.1)',
                    padding: '1px 5px',
                    borderRadius: '4px',
                    fontFamily: 'var(--font-mono)',
                    fontSize: '11px'
                  }}
                  {...props}
                >
                  {children}
                </code>
              );
            }
            return (
              <pre
                style={{
                  backgroundColor: 'rgba(0, 0, 0, 0.3)',
                  padding: '8px 12px',
                  borderRadius: '6px',
                  overflowX: 'auto',
                  fontFamily: 'var(--font-mono)',
                  fontSize: '11px',
                  margin: '6px 0'
                }}
              >
                <code {...props}>{children}</code>
              </pre>
            );
          }
        }}
      >
        {text}
      </ReactMarkdown>
    </div>
  );
}

/**
 * Main AgentChatWindow component integrated with @assistant-ui/react and MaestroRuntimeAdapter.
 * Supports displayMode: 'floating' | 'drawer' | 'modal' | 'inline'.
 */
export function AgentChatWindow({ displayMode = 'floating', isOpen = true, onClose }) {
  const currentWorkspace = useWorkspaceStore((state) => state.currentWorkspace);
  const respondCheckpoint = useWorkspaceStore((state) => state.respondCheckpoint);
  const cancelDeepAnalysis = useWorkspaceStore((state) => state.cancelDeepAnalysis);
  const analysisStatus = useWorkspaceStore((state) => state.analysisStatus);
  const analysisProgress = useWorkspaceStore((state) => state.analysisProgress);
  const checkpointData = useWorkspaceStore((state) => state.checkpointData);

  const adapter = useMaestroRuntimeAdapter({ workspaceId: currentWorkspace?.id });
  const { runtime, messages, thoughts, isRunning, onNewMessage } = adapter;

  const [inputTask, setInputTask] = useState('');
  const [customHitlText, setCustomHitlText] = useState('');
  const [showRedirectForm, setShowRedirectForm] = useState(false);
  const [isReasoningOpen, setIsReasoningOpen] = useState(false);
  const [isMinimized, setIsMinimized] = useState(true);

  const messagesEndRef = useRef(null);

  const scrollToBottom = () => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  };

  useEffect(() => {
    scrollToBottom();
  }, [messages, thoughts, analysisStatus]);

  if (!currentWorkspace || !isOpen) return null;

  const handleSendMessage = async (e) => {
    e.preventDefault();
    if (!inputTask.trim() || isRunning || analysisStatus === 'analisando') return;

    const userText = inputTask.trim();
    setInputTask('');

    if (analysisStatus === 'checkpoint') {
      respondCheckpoint({
        acao: 'expandir',
        mensagem_livre: userText
      });
      return;
    }

    await onNewMessage(userText);
  };

  const handleHitlAction = (decisao, apenasPotencial = null, customText = null) => {
    const freeText = customText !== null ? customText.trim() : (customHitlText.trim() || null);

    respondCheckpoint({
      acao: decisao,
      apenas_potencial: apenasPotencial,
      mensagem_livre: freeText
    });

    setCustomHitlText('');
    setShowRedirectForm(false);
  };

  const getStatusColor = () => {
    switch (analysisStatus) {
      case 'checkpoint': return '#eab308';
      case 'concluido': return '#22c55e';
      case 'erro': return '#ef4444';
      default: return 'var(--color-primary)';
    }
  };

  // Base container styles per displayMode
  const getContainerStyles = () => {
    const base = {
      display: 'flex',
      flexDirection: 'column',
      overflow: 'hidden',
      backgroundColor: 'var(--color-surface)',
      border: '1px solid var(--color-border)',
      boxShadow: '0 8px 32px rgba(0, 0, 0, 0.4)',
      transition: 'all 0.25s ease-in-out',
      zIndex: 1000
    };

    switch (displayMode) {
      case 'drawer':
        return {
          ...base,
          position: 'fixed',
          top: 0,
          right: 0,
          bottom: 0,
          width: '420px',
          maxWidth: '100vw',
          height: '100vh',
          borderRadius: 0,
          borderLeft: '1px solid var(--color-border)',
          zIndex: 1050
        };

      case 'modal':
        return {
          ...base,
          width: '640px',
          maxWidth: '92vw',
          height: isMinimized ? '54px' : '520px',
          maxHeight: '85vh',
          borderRadius: '16px',
          border: '1px solid rgba(255, 255, 255, 0.15)',
          backgroundColor: 'rgba(22, 26, 38, 0.96)',
          backdropFilter: 'blur(16px)',
          boxShadow: '0 24px 60px rgba(0, 0, 0, 0.65)'
        };

      case 'inline':
        return {
          ...base,
          position: 'relative',
          width: '100%',
          height: isMinimized ? '48px' : '280px',
          maxHeight: '340px',
          marginBottom: '8px',
          borderRadius: 'var(--radius-md)',
          boxShadow: 'none'
        };

      case 'floating':
      default:
        return {
          ...base,
          position: 'fixed',
          bottom: '16px',
          right: isMinimized ? '16px' : 'auto',
          left: isMinimized ? 'auto' : '50%',
          transform: isMinimized ? 'none' : 'translateX(-50%)',
          width: isMinimized ? 'auto' : '680px',
          maxWidth: '92vw',
          height: isMinimized ? 'auto' : '340px',
          maxHeight: '80vh',
          borderRadius: isMinimized ? '999px' : '14px',
          border: '1px solid rgba(255, 255, 255, 0.12)',
          backgroundColor: isMinimized ? 'var(--color-primary)' : 'rgba(18, 22, 34, 0.95)',
          backdropFilter: 'blur(16px)',
          boxShadow: '0 16px 40px rgba(0, 0, 0, 0.5)',
          cursor: isMinimized ? 'pointer' : 'default',
          padding: isMinimized ? '10px 20px' : '0'
        };
    }
  };

  const renderContent = () => (
    <AssistantRuntimeProvider runtime={runtime}>
      <div 
        style={getContainerStyles()}
        onClick={isMinimized && displayMode === 'floating' ? () => setIsMinimized(false) : undefined}
      >
        {isMinimized && displayMode === 'floating' ? (
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px', color: '#ffffff', fontWeight: '700', fontSize: '13px' }}>
            <span style={{ fontSize: '16px' }}>💬</span> Maestro AI
          </div>
        ) : (
          <>
            {/* Header */}
        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            padding: '8px 12px',
            borderBottom: isMinimized ? 'none' : '1px solid var(--color-border)',
            backgroundColor: 'var(--color-surface-subtle)',
            flexShrink: 0
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
            <Bot size={16} color="var(--color-primary)" />
            <span style={{ fontWeight: '700', fontSize: '13px', fontFamily: 'var(--font-display)', color: 'var(--color-text)' }}>
              Agente Maestro
            </span>
            {analysisProgress?.total > 0 && (
              <span style={{ fontSize: '11px', fontFamily: 'var(--font-mono)', fontWeight: '600', color: 'var(--color-text-secondary)', backgroundColor: 'rgba(255, 255, 255, 0.08)', padding: '1px 6px', borderRadius: '4px' }}>
                [{analysisProgress.atual || 0}/{analysisProgress.total}]
              </span>
            )}
            {(isRunning || (analysisStatus && analysisStatus !== 'idle')) && (
              <span style={{ fontSize: '10px', color: getStatusColor(), display: 'flex', alignItems: 'center', gap: '4px', fontWeight: '600' }}>
                {isRunning || analysisStatus === 'analisando' || analysisStatus === 'iniciando' ? (
                  <><Loader2 size={10} className="animate-spin" /> Processando...</>
                ) : analysisStatus === 'checkpoint' ? (
                  <><Sparkles size={10} color="#eab308" /> Checkpoint</>
                ) : analysisStatus === 'concluido' ? (
                  <><CheckCircle2 size={10} color="#22c55e" /> Concluído</>
                ) : (
                  <><AlertCircle size={10} color="#ef4444" /> Erro</>
                )}
              </span>
            )}
          </div>

          <div style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
            {(isRunning || analysisStatus === 'analisando' || analysisStatus === 'iniciando') && (
              <button
                type="button"
                onClick={cancelDeepAnalysis}
                className="codex-pill-btn codex-pill-btn-secondary"
                style={{ padding: '2px 8px', fontSize: '10px', color: '#ef4444', borderColor: '#ef4444' }}
              >
                Interromper
              </button>
            )}

            {displayMode !== 'drawer' && (
              <button
                type="button"
                onClick={() => setIsMinimized(!isMinimized)}
                style={{ background: 'none', border: 'none', color: 'var(--color-text-muted)', cursor: 'pointer', padding: '2px' }}
                title={isMinimized ? 'Expandir Chat' : 'Minimizar Chat'}
              >
                {isMinimized ? <Maximize2 size={14} /> : <Minimize2 size={14} />}
              </button>
            )}

            {onClose && (
              <button
                type="button"
                onClick={onClose}
                style={{ background: 'none', border: 'none', color: 'var(--color-text-muted)', cursor: 'pointer', padding: '2px' }}
                title="Fechar Chat"
              >
                <X size={14} />
              </button>
            )}
          </div>
        </div>

        {/* Integrated Progress Bar */}
        {analysisProgress?.total > 0 && !isMinimized && (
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

        {!isMinimized && (
          <>
            {/* Messages Feed */}
            <div style={{ flex: 1, overflowY: 'auto', overflowX: 'hidden', padding: '8px 12px', display: 'flex', flexDirection: 'column', gap: '8px' }}>
              {messages.map((msg) => (
                <div
                  key={msg.id}
                  style={{
                    alignSelf: msg.role === 'user' ? 'flex-end' : 'flex-start',
                    maxWidth: '85%',
                    backgroundColor: msg.role === 'user' ? 'var(--color-primary)' : 'var(--color-surface-subtle)',
                    color: msg.role === 'user' ? '#ffffff' : 'var(--color-text)',
                    padding: '6px 10px',
                    borderRadius: '8px',
                    fontSize: '12px',
                    lineHeight: '1.4'
                  }}
                >
                  <MessageMarkdown content={msg.content} />
                </div>
              ))}

              {/* Reasoning / Thinking Accordion — enhanced with subagent grouping */}
              <GroupedReasoning
                thoughts={thoughts.map((t, i) =>
                  typeof t === 'string'
                    ? { id: `thought-${i}`, text: t, timestamp: Date.now() - (thoughts.length - i) * 1000 }
                    : t
                )}
              />

              {/* Proactive HITL Checkpoint Card */}
              {analysisStatus === 'checkpoint' && (
                <div
                  style={{
                    padding: '10px 12px',
                    backgroundColor: 'rgba(234, 179, 8, 0.1)',
                    border: '1px solid rgba(234, 179, 8, 0.4)',
                    borderRadius: '8px',
                    fontSize: '12px'
                  }}
                >
                  <div style={{ fontWeight: '700', color: '#eab308', marginBottom: '4px', display: 'flex', alignItems: 'center', gap: '6px' }}>
                    <Sparkles size={14} color="#eab308" />
                    Checkpoint do Agente Maestro — Decisão Necessária
                  </div>
                  <p style={{ color: 'var(--color-text)', marginBottom: '8px', fontSize: '11px', lineHeight: '1.4' }}>
                    {checkpointData?.mensagem || 'Há dúvidas de compatibilidade em itens parciais para completar a pesquisa. Como prefere prosseguir?'}
                  </p>

                  {!showRedirectForm ? (
                    <div style={{ display: 'flex', gap: '6px', flexWrap: 'wrap' }}>
                      <button
                        type="button"
                        onClick={() => handleHitlAction('expandir', null)}
                        className="codex-pill-btn"
                        style={{ padding: '4px 10px', fontSize: '11px', backgroundColor: '#16a34a', color: '#fff', border: 'none' }}
                      >
                        <Play size={11} /> [ Aceitar Parciais (50%+) ]
                      </button>

                      <button
                        type="button"
                        onClick={() => handleHitlAction('apenas_100', 'ALTO')}
                        className="codex-pill-btn codex-pill-btn-secondary"
                        style={{ padding: '4px 10px', fontSize: '11px' }}
                      >
                        <Filter size={11} /> [ Manter Apenas MATCH 100% ]
                      </button>

                      <button
                        type="button"
                        onClick={() => setShowRedirectForm(true)}
                        className="codex-pill-btn codex-pill-btn-secondary"
                        style={{ padding: '4px 10px', fontSize: '11px' }}
                      >
                        [ Redirecionar Foco ]
                      </button>
                    </div>
                  ) : (
                    <form onSubmit={(e) => { e.preventDefault(); handleHitlAction('redirecionar', 'ALTO', customHitlText); }} style={{ display: 'flex', gap: '6px', marginTop: '6px' }}>
                      <input
                        type="text"
                        placeholder="Ex: Priorize modelos 4x4 ou editais do Estado de SP..."
                        value={customHitlText}
                        onChange={(e) => setCustomHitlText(e.target.value)}
                        style={{ flex: 1, padding: '4px 8px', fontSize: '11px', border: '1px solid #eab308', borderRadius: '4px', backgroundColor: 'var(--color-surface)', color: 'var(--color-text)' }}
                        autoFocus
                      />
                      <button type="submit" className="codex-pill-btn" style={{ padding: '4px 8px', fontSize: '11px' }}>
                        <CornerDownRight size={11} /> Enviar
                      </button>
                      <button type="button" onClick={() => setShowRedirectForm(false)} className="codex-pill-btn codex-pill-btn-secondary" style={{ padding: '4px 8px', fontSize: '11px' }}>
                        Cancelar
                      </button>
                    </form>
                  )}
                </div>
              )}

              <div ref={messagesEndRef} />
            </div>

            {/* Input Bar */}
            <form onSubmit={handleSendMessage} style={{ display: 'flex', gap: '6px', padding: '6px 10px', borderTop: '1px solid var(--color-border)', backgroundColor: 'var(--color-surface-subtle)', flexShrink: 0 }}>
              <input
                type="text"
                value={inputTask}
                onChange={(e) => setInputTask(e.target.value)}
                placeholder="Digite sua instrução para o Agente (ex: 'Execute análise profunda nas melhores opções')..."
                style={{
                  flex: 1,
                  padding: '4px 8px',
                  fontSize: '11px',
                  border: '1px solid var(--color-border)',
                  borderRadius: 'var(--radius-sm)',
                  backgroundColor: 'var(--color-surface)',
                  color: 'var(--color-text)'
                }}
                disabled={isRunning || analysisStatus === 'analisando'}
              />
              <button
                type="submit"
                disabled={!inputTask.trim() || isRunning || analysisStatus === 'analisando'}
                className="codex-pill-btn"
                style={{ padding: '3px 10px', fontSize: '11px' }}
              >
                {isRunning ? <Loader2 size={12} className="animate-spin" /> : <Send size={12} />} Enviar
              </button>
            </form>
          </>
        )}
          </>
        )}
      </div>
    </AssistantRuntimeProvider>
  );

  if (displayMode === 'modal') {
    return (
      <div
        style={{
          position: 'fixed',
          inset: 0,
          backgroundColor: 'rgba(0, 0, 0, 0.65)',
          backdropFilter: 'blur(8px)',
          zIndex: 1100,
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center',
          padding: '16px'
        }}
      >
        {renderContent()}
      </div>
    );
  }

  return renderContent();
}
