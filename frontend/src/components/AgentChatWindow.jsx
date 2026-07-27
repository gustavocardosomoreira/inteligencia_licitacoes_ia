import React, { useState, useEffect, useRef } from 'react';
import { useWorkspaceStore } from '../store/workspaceStore';
import { Bot, Send, Loader2, Sparkles, ChevronDown, ChevronRight, CheckCircle2, AlertCircle, Play, Filter, XOctagon, CornerDownRight } from 'lucide-react';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';

export function AgentChatWindow() {
  const currentWorkspace = useWorkspaceStore((state) => state.currentWorkspace);
  const startDeepAnalysis = useWorkspaceStore((state) => state.startDeepAnalysis);
  const respondCheckpoint = useWorkspaceStore((state) => state.respondCheckpoint);
  const cancelDeepAnalysis = useWorkspaceStore((state) => state.cancelDeepAnalysis);
  
  const analysisStatus = useWorkspaceStore((state) => state.analysisStatus);
  const analysisProgress = useWorkspaceStore((state) => state.analysisProgress);
  const analysisMessage = useWorkspaceStore((state) => state.analysisMessage);
  const checkpointData = useWorkspaceStore((state) => state.checkpointData);

  const [inputTask, setInputTask] = useState('');
  const [isExecutingTask, setIsExecutingTask] = useState(false);
  const [customHitlText, setCustomHitlText] = useState('');
  const [showRedirectForm, setShowRedirectForm] = useState(false);
  const [isReasoningOpen, setIsReasoningOpen] = useState(false);


  // Chat conversation state stored per session
  const [messages, setMessages] = useState([
    {
      id: 'welcome',
      role: 'assistant',
      content: 'Olá! Sou o **Agente Maestro**. Posso executar tarefas de pesquisa de mercado, varredura de editais PNCP e análise profunda de orçamentos (Art. 23). Como posso ajudar?',
      timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
    }
  ]);

  const [reasoningSteps, setReasoningSteps] = useState([]);
  const messagesEndRef = useRef(null);

  const scrollToBottom = () => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  };

  useEffect(() => {
    scrollToBottom();
  }, [messages, reasoningSteps, analysisStatus]);

  // Sync SSE status updates into reasoning steps
  useEffect(() => {
    if (!analysisStatus || analysisStatus === 'idle') return;

    setReasoningSteps(prev => {
      const existing = prev.find(s => s.message === analysisMessage);
      if (existing) return prev;

      return [
        ...prev,
        {
          id: Date.now(),
          status: analysisStatus,
          message: analysisMessage,
          progress: analysisProgress,
          timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
        }
      ];
    });

    if (analysisStatus === 'concluido') {
      setMessages(prev => [
        ...prev,
        {
          id: `msg-${Date.now()}`,
          role: 'assistant',
          content: `✅ **Análise Profunda Concluída!**\n\n${analysisMessage}`,
          timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
        }
      ]);
    } else if (analysisStatus === 'erro') {
      setMessages(prev => [
        ...prev,
        {
          id: `msg-${Date.now()}`,
          role: 'assistant',
          content: `❌ **Falha na Execução:**\n\n${analysisMessage}`,
          timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
        }
      ]);
    }
  }, [analysisStatus, analysisMessage, analysisProgress]);

  if (!currentWorkspace) return null;

  const handleSendMessage = async (e) => {
    e.preventDefault();
    if (!inputTask.trim() || isExecutingTask || analysisStatus === 'analisando') return;

    const userText = inputTask.trim();
    setInputTask('');

    const newMsg = {
      id: `user-${Date.now()}`,
      role: 'user',
      content: userText,
      timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
    };

    setMessages(prev => [...prev, newMsg]);

    // If currently at a checkpoint, typing into the text bar answers the checkpoint!
    if (analysisStatus === 'checkpoint') {
      respondCheckpoint({
        acao: 'expandir',
        mensagem_livre: userText
      });
      return;
    }

    setIsExecutingTask(true);
    setReasoningSteps([]);

    // Check if command is asking for deep analysis or custom task
    if (userText.toLowerCase().includes('analis') || userText.toLowerCase().includes('deep') || userText.toLowerCase().includes('profund')) {
      await startDeepAnalysis(null);
    } else {
      // Execute general agent task endpoint
      try {
        const res = await fetch(`http://localhost:8000/api/workspace/${currentWorkspace.id}/agent-task`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ instruction: userText })
        });

        if (res.ok) {
          const data = await res.json();
          const events = data.events || [];
          setReasoningSteps(events.map((ev, idx) => ({
            id: idx,
            status: ev.step,
            message: ev.message,
            timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
          })));

          const lastEvent = events.find(ev => ev.step === 'completed');
          setMessages(prev => [
            ...prev,
            {
              id: `msg-${Date.now()}`,
              role: 'assistant',
              content: lastEvent?.result || 'Tarefa concluída com sucesso.',
              timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
            }
          ]);
        }
      } catch (err) {
        console.error('Error executing task:', err);
        setMessages(prev => [
          ...prev,
          {
            id: `msg-err-${Date.now()}`,
            role: 'assistant',
            content: `Ops, ocorreu um erro ao comunicar com o agente: ${err.message}`,
            timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
          }
        ]);
      } finally {
        setIsExecutingTask(false);
      }
    }
  };

  const handleHitlAction = (decisao, apenasPotencial = null, customText = null) => {
    const textLabel = customText || (decisao === 'expandir' && !apenasPotencial ? 'Aceitar Parciais (50%+)' : 'Manter Apenas MATCH 100%');
    
    setMessages(prev => [
      ...prev,
      {
        id: `user-hitl-${Date.now()}`,
        role: 'user',
        content: `[ Decisão HITL ]: ${textLabel}`,
        timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
      }
    ]);

    respondCheckpoint({
      acao: decisao,
      apenas_potencial: apenasPotencial,
      mensagem_livre: customText ? customText.trim() : (customHitlText.trim() || null)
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

  return (
    <div
      className="codex-card"
      style={{
        display: 'flex',
        flexDirection: 'column',
        height: '280px',
        maxHeight: '340px',
        marginBottom: '8px',
        backgroundColor: 'var(--color-surface)',
        border: '1px solid var(--color-border)',
        borderRadius: 'var(--radius-md)',
        overflow: 'hidden'
      }}
    >
      {/* Header */}
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', padding: '8px 12px', borderBottom: '1px solid var(--color-border)', backgroundColor: 'var(--color-surface-subtle)' }}>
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
          {analysisStatus && analysisStatus !== 'idle' && (
            <span style={{ fontSize: '10px', color: getStatusColor(), display: 'flex', alignItems: 'center', gap: '4px', fontWeight: '600' }}>
              {analysisStatus === 'analisando' || analysisStatus === 'iniciando' ? (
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
        {(analysisStatus === 'analisando' || analysisStatus === 'iniciando') && (
          <button
            onClick={cancelDeepAnalysis}
            className="codex-pill-btn codex-pill-btn-secondary"
            style={{ padding: '2px 8px', fontSize: '10px', color: '#ef4444', borderColor: '#ef4444' }}
          >
            Interromper
          </button>
        )}
      </div>

      {/* Integrated Progress Bar */}
      {analysisProgress?.total > 0 && (
        <div style={{ width: '100%', height: '4px', backgroundColor: 'rgba(255, 255, 255, 0.08)', overflow: 'hidden' }}>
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


      {/* Messages Feed */}
      <div style={{ flex: 1, overflowY: 'auto', padding: '8px 12px', display: 'flex', flexDirection: 'column', gap: '8px' }}>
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
            <ReactMarkdown remarkPlugins={[remarkGfm]}>{msg.content}</ReactMarkdown>
            <span style={{ fontSize: '9px', opacity: 0.7, display: 'block', textAlign: 'right', marginTop: '2px' }}>
              {msg.timestamp}
            </span>
          </div>
        ))}

        {/* Collapsible Reasoning Steps Accordion */}
        {reasoningSteps.length > 0 && (
          <div style={{ border: '1px solid var(--color-border)', borderRadius: '6px', backgroundColor: 'var(--color-surface-subtle)', overflow: 'hidden' }}>
            <button
              onClick={() => setIsReasoningOpen(!isReasoningOpen)}
              style={{
                width: '100%',
                display: 'flex',
                alignItems: 'center',
                justify: 'space-between',
                padding: '4px 8px',
                background: 'none',
                border: 'none',
                cursor: 'pointer',
                fontSize: '11px',
                fontWeight: '600',
                color: 'var(--color-text-secondary)'
              }}
            >
              <span style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
                <Sparkles size={12} color="var(--color-primary)" />
                Raciocínio e Passos do Agente ({reasoningSteps.length})
              </span>
              {isReasoningOpen ? <ChevronDown size={12} /> : <ChevronRight size={12} />}
            </button>

            {isReasoningOpen && (
              <div style={{ padding: '6px 10px', borderTop: '1px solid var(--color-border)', fontSize: '11px', display: 'flex', flexDirection: 'column', gap: '4px' }}>
                {reasoningSteps.map((step) => (
                  <div key={step.id} style={{ display: 'flex', alignItems: 'center', gap: '6px', color: 'var(--color-text)' }}>
                    <span style={{ color: 'var(--color-text-muted)', fontSize: '10px' }}>• {step.timestamp}</span>
                    <span>{step.message}</span>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}

        {/* Proactive HITL Checkpoint Card (2-3 Buttons + Text Input) */}
        {analysisStatus === 'checkpoint' && (
          <div style={{ padding: '10px', backgroundColor: '#fefce8', border: '1px solid #fde047', borderRadius: '8px', fontSize: '12px' }}>
            <div style={{ fontWeight: '700', color: '#854d0e', marginBottom: '4px', display: 'flex', alignItems: 'center', gap: '6px' }}>
              <Sparkles size={14} color="#ca8a04" />
              Checkpoint do Agente Maestro — Decisão Necessária
            </div>
            <p style={{ color: '#713f12', marginBottom: '8px' }}>
              {checkpointData?.mensagem || 'Há dúvidas de compatibilidade em itens parciais para completar a pesquisa. Como prefere prosseguir?'}
            </p>

            {!showRedirectForm ? (
              <div style={{ display: 'flex', gap: '6px', flexWrap: 'wrap' }}>
                <button
                  onClick={() => handleHitlAction('expandir', null)}
                  className="codex-pill-btn"
                  style={{ padding: '4px 10px', fontSize: '11px', backgroundColor: '#16a34a', color: '#fff' }}
                >
                  <Play size={11} /> [ Aceitar Parciais (50%+) ]
                </button>

                <button
                  onClick={() => handleHitlAction('apenas_100', 'ALTO')}
                  className="codex-pill-btn codex-pill-btn-secondary"
                  style={{ padding: '4px 10px', fontSize: '11px' }}
                >
                  <Filter size={11} /> [ Manter Apenas MATCH 100% ]
                </button>

                <button
                  onClick={() => setShowRedirectForm(true)}
                  className="codex-pill-btn codex-pill-btn-secondary"
                  style={{ padding: '4px 10px', fontSize: '11px' }}
                >
                  [ Redirecionar Foco ]
                </button>
              </div>
            ) : (
              <form onSubmit={(e) => { e.preventDefault(); handleHitlAction('redirecionar', 'ALTO'); }} style={{ display: 'flex', gap: '6px', marginTop: '6px' }}>
                <input
                  type="text"
                  placeholder="Ex: Priorize modelos 4x4 ou editais do Estado de SP..."
                  value={customHitlText}
                  onChange={(e) => setCustomHitlText(e.target.value)}
                  style={{ flex: 1, padding: '4px 8px', fontSize: '11px', border: '1px solid #ca8a04', borderRadius: '4px' }}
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
      <form onSubmit={handleSendMessage} style={{ display: 'flex', gap: '6px', padding: '6px 10px', borderTop: '1px solid var(--color-border)', backgroundColor: 'var(--color-surface-subtle)' }}>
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
            backgroundColor: 'var(--color-surface)'
          }}
          disabled={isExecutingTask || analysisStatus === 'analisando'}
        />
        <button
          type="submit"
          disabled={!inputTask.trim() || isExecutingTask || analysisStatus === 'analisando'}
          className="codex-pill-btn"
          style={{ padding: '3px 10px', fontSize: '11px' }}
        >
          {isExecutingTask ? <Loader2 size={12} className="animate-spin" /> : <Send size={12} />} Enviar
        </button>
      </form>
    </div>
  );
}
