import React, { useEffect, useRef, useState } from 'react';
import { Check, CheckCircle2, Pencil, Trash2 } from 'lucide-react';
import { useWorkspaceStore } from '../store/workspaceStore';

/**
 * ThreadSwitcher — Accessible ARIA Combobox for switching conversation threads.
 */
export function MaestroThreadSwitcher() {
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
