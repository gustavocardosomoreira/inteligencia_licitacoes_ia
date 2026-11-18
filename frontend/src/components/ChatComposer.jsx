import React, { useRef, useEffect } from 'react';
import { Send } from 'lucide-react';
import { ComposerPrimitive, useAuiState, useComposerRuntime } from '@assistant-ui/react';
import { useWorkspaceStore } from '../store/workspaceStore';
import {
  MaestroComposerAutocomplete,
  MaestroReferenceChips,
  useMaestroComposerExtensions,
} from './MaestroComposerExtensions';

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
  const inputRef = useRef(null);
  const extensions = useMaestroComposerExtensions({
    draft,
    setDraft,
    isRunning,
    searchBrowserReferences,
    inputRef,
    handleSendMessage,
  });
  const {
    activeDescendantId,
    applyCompletion,
    filteredItems,
    handleKeyDown,
    handleSubmit,
    itemIdentity,
    popoverType,
    removeReference,
    selectedIndex,
    selectedReferences,
    setSelectedIndex,
    showPopover,
    usesMaestroTransport,
  } = extensions;

  const SendButton = usesMaestroTransport ? 'button' : ComposerPrimitive.Send;

  return (
    <div className="maestro-composer" style={{ position: 'relative' }}>
      <MaestroReferenceChips references={selectedReferences} onRemove={removeReference} />
      <MaestroComposerAutocomplete
        showPopover={showPopover}
        filteredItems={filteredItems}
        popoverType={popoverType}
        selectedIndex={selectedIndex}
        setSelectedIndex={setSelectedIndex}
        itemIdentity={itemIdentity}
        applyCompletion={applyCompletion}
      />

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
