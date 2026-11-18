import React, { useState, useRef, useEffect, useMemo } from 'react';
import { Send } from 'lucide-react';
import { ComposerPrimitive, useAuiState, useComposerRuntime } from '@assistant-ui/react';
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
 */
export default function ChatComposer({ handleSendMessage, isRunning, draftRef }) {
  const searchBrowserReferences = useWorkspaceStore(state => state.searchBrowserReferences);

  const composer = useComposerRuntime();
  const draft = useAuiState((s) => s.composer.text);
  const setDraft = (text) => composer.setText(text);
  useEffect(() => {
    if (draftRef?.current && !composer.getState().text) composer.setText(draftRef.current);
  }, [composer, draftRef]);
  useEffect(() => {
    if (draftRef) draftRef.current = draft;
  }, [draft, draftRef]);
  const [showPopover, setShowPopover] = useState(false);
  const [popoverType, setPopoverType] = useState(null); // 'candidates' or 'skills'
  const [filterText, setFilterText] = useState('');
  const [selectedIndex, setSelectedIndex] = useState(0);
  const [referenceSuggestions, setReferenceSuggestions] = useState([]);
  const [selectedReferences, setSelectedReferences] = useState([]);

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

  useEffect(() => {
    if (popoverType !== 'candidates' || !showPopover || !searchBrowserReferences) {
      setReferenceSuggestions([]);
      return undefined;
    }
    let active = true;
    Promise.resolve(searchBrowserReferences(filterText))
      .then((results) => {
        if (active) setReferenceSuggestions(Array.isArray(results) ? results : []);
      })
      .catch(() => {
        if (active) setReferenceSuggestions([]);
      });
    return () => {
      active = false;
    };
  }, [filterText, popoverType, searchBrowserReferences, showPopover]);

  const filteredItems = useMemo(() => {
    if (!popoverType) return [];
    return popoverType === 'skills'
      ? SKILLS.filter(s => s.command.startsWith(filterText))
      : referenceSuggestions;
  }, [popoverType, filterText, referenceSuggestions]);

  const handleKeyDown = (e) => {
    if (!showPopover || filteredItems.length === 0) {
      // Maestro accepts immediate steering while the native composer is busy.
      if (isRunning && e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
        e.preventDefault();
        e.currentTarget.closest('form')?.requestSubmit();
      }
      return;
    }
    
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
      e.preventDefault();
      setShowPopover(false);
    }
  };

  const applyCompletion = (item) => {
    const textToInsert = popoverType === 'skills' ? item.command : null;

    if (popoverType === 'skills') {
      const replaced = draft.replace(/(?:^|\s)(\/[^\s]*)$/, ` ${textToInsert} `);
      setDraft(replaced.trimStart());
    } else {
      const candidateId = item.candidate_id ?? item.id;
      if (candidateId === null || candidateId === undefined) return;
      setSelectedReferences((current) => (
        current.some((reference) => String(reference.candidateId) === String(candidateId))
          ? current
          : [
              ...current,
              {
                candidateId,
                reference: item.reference || `@candidate-${candidateId}`,
                title: item.title || item.razao_social || `Candidato ${candidateId}`,
                ataPncpId: item.ata_pncp_id || null,
                ataNumero: item.ata_numero || null,
              },
            ]
      ));
      const replaced = draft.replace(/(?:^|\s)(@[^\s]*)$/, ' ');
      setDraft(replaced.trimStart());
    }

    setShowPopover(false);
    inputRef.current?.focus();
  };

  const removeReference = (candidateId) => {
    setSelectedReferences((current) => current.filter(
      (reference) => String(reference.candidateId) !== String(candidateId)
    ));
    inputRef.current?.focus();
  };

  const itemIdentity = (item) => (
    popoverType === 'skills'
      ? item.id
      : `${item.candidate_id ?? item.id}:${item.ata_pncp_id || 'candidate'}`
  );

  const activeDescendantId = showPopover && filteredItems[selectedIndex] 
    ? `autocomplete-opt-${popoverType}-${itemIdentity(filteredItems[selectedIndex])}`
    : undefined;

  const usesMaestroTransport = isRunning || selectedReferences.length > 0;

  const handleSubmit = (event) => {
    // Ordinary sends use the library lifecycle. Canonical references and
    // instructions during a run retain the Maestro transport contract.
    if (!usesMaestroTransport) return;
    event.preventDefault();
    const referenceText = selectedReferences.map((reference) => {
      if (!reference.ataPncpId) return reference.reference;
      const readableAta = reference.ataNumero || reference.ataPncpId;
      return `${reference.reference} [Ata ${readableAta} · ${reference.ataPncpId}]`;
    }).join(' ');
    const submittedText = [referenceText, draft.trim()].filter(Boolean).join(' ').trim();
    if (!submittedText) return;

    if (selectedReferences.length > 0) {
      handleSendMessage({
        text: submittedText,
        candidateIds: selectedReferences.map((reference) => reference.candidateId),
      });
    } else {
      handleSendMessage(submittedText);
    }
    setDraft('');
    setSelectedReferences([]);
  };

  const SendButton = usesMaestroTransport ? 'button' : ComposerPrimitive.Send;

  return (
    <div className="maestro-composer" style={{ position: 'relative' }}>
      {selectedReferences.length > 0 && (
        <div
          aria-label="Referências selecionadas"
          style={{ display: 'flex', flexWrap: 'wrap', gap: '6px', padding: '6px 12px 0' }}
        >
          {selectedReferences.map((reference) => {
            const label = reference.ataPncpId
              ? `Ata ${reference.ataNumero || reference.ataPncpId} · ${reference.title}`
              : reference.title;
            return (
              <button
                key={String(reference.candidateId)}
                type="button"
                aria-label={`Remover referência ${label}`}
                title={reference.ataPncpId || reference.reference}
                onClick={() => removeReference(reference.candidateId)}
                className="interactive-btn"
                style={{
                  border: '1px solid rgba(56, 189, 248, 0.35)',
                  borderRadius: '999px',
                  background: 'rgba(56, 189, 248, 0.1)',
                  color: '#e2e8f0',
                  padding: '4px 8px',
                  fontSize: '11px',
                }}
              >
                {label} ×
              </button>
            );
          })}
        </div>
      )}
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
              key={itemIdentity(item)}
              id={`autocomplete-opt-${popoverType}-${itemIdentity(item)}`}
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
                {popoverType === 'skills'
                  ? item.command
                  : item.ata_pncp_id
                    ? `Ata ${item.ata_numero || item.ata_pncp_id}`
                    : item.title || item.razao_social || `Candidato ${item.candidate_id ?? item.id}`}
              </div>
              <div style={{ color: '#94a3b8', fontSize: '10px' }}>
                {popoverType === 'skills'
                  ? item.desc
                  : item.ata_pncp_id
                    ? `${item.title || 'Contratação'} · ${item.ata_pncp_id}`
                    : `${item.numero_controle_pncp || `ID: ${item.candidate_id ?? item.id}`}`}
              </div>
            </button>
          ))}
        </div>
      )}

      <ComposerPrimitive.Root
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
        <ComposerPrimitive.Input
          data-testid="chat-composer-input"
          className="maestro-composer-input"
          ref={inputRef}
          role="combobox"
          aria-autocomplete="list"
          aria-expanded={showPopover}
          aria-controls="autocomplete-listbox"
          aria-activedescendant={activeDescendantId}
          onKeyDown={handleKeyDown}
          cancelOnEscape={false}
          unstable_focusOnRunStart={false}
          unstable_focusOnScrollToBottom={false}
          unstable_focusOnThreadSwitched={false}
          rows={1}
          maxRows={6}
          placeholder="Digite sua instrução para o Agente Maestro... (@ ou /)"
          style={{
            flex: 1,
            padding: '7px 12px',
            fontSize: '14px',
            border: '1px solid #64748b',
            borderRadius: '8px',
            backgroundColor: 'rgba(255, 255, 255, 0.05)',
            color: '#ffffff',
            outline: 'none',
            transition: 'border-color 0.15s ease, box-shadow 0.15s ease'
          }}
        />
        <SendButton
          data-testid="chat-send"
          {...(usesMaestroTransport ? { type: "submit" } : {})}
          disabled={!draft.trim() && selectedReferences.length === 0}
          className="codex-pill-btn interactive-btn"
          aria-label="Enviar mensagem ao Maestro"
          style={{ padding: '7px 14px', fontSize: '12px', backgroundColor: 'var(--color-primary)', color: 'var(--color-text-inverse)', border: 'none' }}
        >
          <Send size={14} /> Enviar
        </SendButton>
      </ComposerPrimitive.Root>
      <p className="maestro-composer-hint">{isRunning ? "Envie uma orientação enquanto o Maestro trabalha." : "Enter para enviar · Shift+Enter para nova linha"}</p>
    </div>
  );
}
