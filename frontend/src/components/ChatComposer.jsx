import React, { useState, useRef, useEffect, useMemo } from 'react';
import { Send, Loader2 } from 'lucide-react';
import { useWorkspaceStore } from '../store/workspaceStore';

const SKILLS = [
  { id: 'goal', command: '/goal', desc: 'Ativa o modo Autônomo e focado' },
  { id: 'schedule', command: '/schedule', desc: 'Agenda uma tarefa periódica' },
  { id: 'grill', command: '/grill-me', desc: 'Agente Maestro fará perguntas' },
  { id: 'relatorio', command: '/relatorio', desc: 'Gera relatório da conversa' },
];

/**
 * ChatComposer Component
 * Implements an accessible input field with an autocomplete popover for '@candidato' and '/skills'.
 * Resolves Issue #78 (@Contratação Tags & /Skill Slash Commands).
 *
 * @param {Function} handleSendMessage - Callback receiving submitted text
 * @param {Object} [draftRef] - Optional ref used to retain the draft while the shell is minimized
 * @param {boolean} isRunning - If the agent is currently streaming a response
 * @param {string} analysisStatus - Current deep analysis status
 */
export default function ChatComposer({ handleSendMessage, isRunning, analysisStatus, draftRef }) {
  const candidates = useWorkspaceStore(state => state.candidates) || [];

  const [draft, setDraftState] = useState(() => draftRef?.current || '');
  const setDraft = (nextDraft) => {
    setDraftState(nextDraft);
    if (draftRef) draftRef.current = nextDraft;
  };
  const [showPopover, setShowPopover] = useState(false);
  const [popoverType, setPopoverType] = useState(null); // 'candidates' or 'skills'
  const [filterText, setFilterText] = useState('');
  const [selectedIndex, setSelectedIndex] = useState(0);
  const [isFocused, setIsFocused] = useState(false);

  const inputRef = useRef(null);

  useEffect(() => {
    // Heuristic: Check for @ or / near the end of the input
    const matchCommand = draft.match(/(?:^|\s)(\/[^\s]*)$/);
    const matchTag = draft.match(/(?:^|\s)(@[^\s]*)$/);

    if (matchCommand) {
      setPopoverType('skills');
      setFilterText(matchCommand[1].toLowerCase());
      setShowPopover(true);
      setSelectedIndex(0);
    } else if (matchTag) {
      setPopoverType('candidates');
      setFilterText(matchTag[1].substring(1).toLowerCase());
      setShowPopover(true);
      setSelectedIndex(0);
    } else {
      setShowPopover(false);
    }
  }, [draft]);

  const filteredItems = useMemo(() => {
    if (!popoverType) return [];
    return popoverType === 'skills'
      ? SKILLS.filter(s => s.command.startsWith(filterText))
      : candidates.filter(c => c.razao_social?.toLowerCase().includes(filterText) || String(c.id)?.toLowerCase().includes(filterText));
  }, [popoverType, filterText, candidates]);

  const handleKeyDown = (e) => {
    if (!showPopover || filteredItems.length === 0) return;
    
    if (e.key === 'ArrowDown') {
      e.preventDefault();
      setSelectedIndex(prev => (prev < filteredItems.length - 1 ? prev + 1 : prev));
    } else if (e.key === 'ArrowUp') {
      e.preventDefault();
      setSelectedIndex(prev => (prev > 0 ? prev - 1 : 0));
    } else if (e.key === 'Enter' || e.key === 'Tab') {
      e.preventDefault();
      if (filteredItems[selectedIndex]) {
        applyCompletion(filteredItems[selectedIndex]);
      }
    } else if (e.key === 'Escape') {
      setShowPopover(false);
    }
  };

  const applyCompletion = (item) => {
    const textToInsert = popoverType === 'skills' ? item.command : `@candidato:${item.id} `;
    
    if (popoverType === 'skills') {
      const replaced = draft.replace(/(?:^|\s)(\/[^\s]*)$/, ` ${textToInsert} `);
      setDraft(replaced.trimStart());
    } else {
      const replaced = draft.replace(/(?:^|\s)(@[^\s]*)$/, ` ${textToInsert} `);
      setDraft(replaced.trimStart());
    }
    
    setShowPopover(false);
    inputRef.current?.focus();
  };

  const activeDescendantId = showPopover && filteredItems[selectedIndex] 
    ? `autocomplete-opt-${popoverType}-${filteredItems[selectedIndex].id}` 
    : undefined;

  const handleSubmit = (event) => {
    event.preventDefault();
    const submittedText = draft.trim();
    if (!submittedText || isRunning || analysisStatus === 'analisando') return;

    handleSendMessage(submittedText);
    setDraft('');
  };

  return (
    <div className="maestro-composer" style={{ position: 'relative' }}>
      {showPopover && filteredItems.length > 0 && (
        <div
          id="autocomplete-listbox"
          role="listbox"
          aria-label="Sugestões de autocompletar"
          className="maestro-autocomplete"
          style={{
            position: 'absolute',
            bottom: '100%',
            left: '12px',
            marginBottom: '8px',
            backgroundColor: '#0f172a',
            border: '1px solid rgba(255, 255, 255, 0.15)',
            borderRadius: '8px',
            padding: '6px',
            minWidth: '240px',
            maxHeight: '200px',
            overflowY: 'auto',
            boxShadow: '0 -4px 20px rgba(0,0,0,0.5)',
            zIndex: 100
          }}
        >
          {filteredItems.map((item, idx) => (
            <button
              key={item.id}
              id={`autocomplete-opt-${popoverType}-${item.id}`}
              role="option"
              aria-selected={idx === selectedIndex}
              onClick={(e) => { e.preventDefault(); applyCompletion(item); }}
              style={{
                width: '100%',
                textAlign: 'left',
                padding: '6px 10px',
                backgroundColor: idx === selectedIndex ? 'rgba(56, 189, 248, 0.15)' : 'transparent',
                border: 'none',
                borderRadius: '4px',
                cursor: 'pointer',
                display: 'flex',
                flexDirection: 'column',
                gap: '2px',
                marginBottom: '2px'
              }}
              className="interactive-btn"
              onMouseEnter={() => setSelectedIndex(idx)}
            >
              <div style={{ color: idx === selectedIndex ? '#38bdf8' : '#e2e8f0', fontSize: '12px', fontWeight: '600' }}>
                {popoverType === 'skills' ? item.command : item.razao_social || `Candidato ${item.id}`}
              </div>
              <div style={{ color: '#94a3b8', fontSize: '10px' }}>
                {popoverType === 'skills' ? item.desc : `ID: ${item.id} • Match: ${item.match_score || 0}%`}
              </div>
            </button>
          ))}
        </div>
      )}

      <form
        onSubmit={handleSubmit}
        className="maestro-composer-form"
        style={{
          display: 'flex',
          gap: '8px',
          padding: '10px 12px',
          borderTop: '1px solid rgba(255, 255, 255, 0.1)',
          backgroundColor: 'rgba(0, 0, 0, 0.25)',
          flexShrink: 0
        }}
      >
        <input
          data-testid="chat-composer-input"
          className="maestro-composer-input"
          ref={inputRef}
          type="text"
          role="combobox"
          aria-autocomplete="list"
          aria-expanded={showPopover}
          aria-controls="autocomplete-listbox"
          aria-activedescendant={activeDescendantId}
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          onKeyDown={handleKeyDown}
          onFocus={() => setIsFocused(true)}
          onBlur={() => setIsFocused(false)}
          placeholder="Digite sua instrução para o Agente Maestro... (@ ou /)"
          style={{
            flex: 1,
            padding: '7px 12px',
            fontSize: '12px',
            border: isFocused ? '1px solid #38bdf8' : '1px solid rgba(255, 255, 255, 0.12)',
            boxShadow: isFocused ? '0 0 0 2px rgba(56, 189, 248, 0.25)' : 'none',
            borderRadius: '8px',
            backgroundColor: 'rgba(255, 255, 255, 0.05)',
            color: '#ffffff',
            outline: 'none',
            transition: 'border-color 0.15s ease, box-shadow 0.15s ease'
          }}
          disabled={isRunning || analysisStatus === 'analisando'}
        />
        <button
          data-testid="chat-send"
          type="submit"
          disabled={!draft.trim() || isRunning || analysisStatus === 'analisando'}
          className="codex-pill-btn interactive-btn"
          aria-label="Enviar mensagem ao Maestro"
          style={{ padding: '7px 14px', fontSize: '12px', backgroundColor: '#0284c7', color: '#ffffff', border: 'none' }}
        >
          {isRunning ? <Loader2 size={12} className="animate-spin" /> : <Send size={12} />} Enviar
        </button>
      </form>
    </div>
  );
}
