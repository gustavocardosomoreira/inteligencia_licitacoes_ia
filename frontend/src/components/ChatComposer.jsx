import React, { useRef, useEffect, useSyncExternalStore } from 'react';
import { Send } from 'lucide-react';
import { ComposerPrimitive, useAui, useAuiState } from '@assistant-ui/react';
import { useWorkspaceStore } from '../store/workspaceStore';
import {
  MaestroComposerTriggers,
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
const emptyQueue = [];
const noQueueSubscription = () => () => {};

export default function ChatComposer({ handleSendMessage, isRunning, draftRef, keyboardOpen = false, pendingQueue }) {
  const pendingItems = useSyncExternalStore(
    pendingQueue?.subscribe || noQueueSubscription,
    () => pendingQueue?.adapter.items || emptyQueue,
    () => emptyQueue,
  );
  const searchBrowserReferences = useWorkspaceStore(state => state.searchBrowserReferences);
  const workspaceId = useWorkspaceStore(state => state.currentWorkspace?.id);
  const activeThreadId = useWorkspaceStore(state => state.activeThreadId);

  const composer = useAui().composer;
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
    cacheKey: workspaceId,
    conversationKey: activeThreadId,
  });
  const {
    handleRunningKeyDown,
    handleSubmit,
    removeReference,
    selectedReferences,
    usesMaestroTransport,
  } = extensions;

  const SendButton = usesMaestroTransport ? 'button' : ComposerPrimitive.Send;

  return (
    <div className="maestro-composer" data-keyboard-open={keyboardOpen ? 'true' : 'false'} style={{ position: 'relative' }}>
      {pendingItems.length > 0 && (
        <div aria-label="Mensagens pendentes" role="status" style={{ padding: '0 14px 10px', color: 'var(--maestro-panel-fg)', fontSize: 12, whiteSpace: 'pre-wrap' }}>
          <span>Na fila</span>
          {pendingItems.map(item => <div key={item.id}>{item.parts.filter(part => part.type === 'text').map(part => part.text).join('\n')}</div>)}
        </div>
      )}
      <ComposerPrimitive.TriggerPopoverRoot>
        <MaestroReferenceChips references={selectedReferences} onRemove={removeReference} />
        <MaestroComposerTriggers extensions={extensions} />
        <ComposerPrimitive.Root
          onSubmit={handleSubmit}
          className="maestro-composer-form"
          style={{
            display: 'flex',
            gap: '8px',
            padding: '10px 12px',
            borderTop: '1px solid var(--maestro-divider)',
            backgroundColor: 'var(--maestro-composer-bg)',
            flexShrink: 0
          }}
        >
          <ComposerPrimitive.Input
            data-testid="chat-composer-input"
            className="maestro-composer-input"
            ref={inputRef}
            onKeyDown={handleRunningKeyDown}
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
            style={{ padding: '7px 14px', fontSize: '12px', backgroundColor: 'var(--maestro-send-bg)', color: 'var(--maestro-send-fg)', border: 'none' }}
          >
            <Send size={14} /> Enviar
          </SendButton>
        </ComposerPrimitive.Root>
      </ComposerPrimitive.TriggerPopoverRoot>
      <p className="maestro-composer-hint">{isRunning ? "Envie uma orientação enquanto o Maestro trabalha." : "Enter para enviar · Shift+Enter para nova linha"}</p>
    </div>
  );
}
