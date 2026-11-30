import React, { useRef, useSyncExternalStore } from 'react';
import { Send } from 'lucide-react';
import { ComposerPrimitive, QueueItemPrimitive, useAui, useAuiState } from '@assistant-ui/react';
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
 * @param {boolean} isRunning - If the agent is currently streaming a response
 */
const emptyQueue = [];
const noQueueSubscription = () => () => {};

export default function ChatComposer({ handleSendMessage, isRunning, keyboardOpen = false, pendingQueue }) {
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
  const nativeQueueSize = useAuiState(s => s.composer.queue?.length || 0);
  const sendDisabled = useAuiState(s => s.thread.isSendDisabled);
  const setDraft = (text) => composer.setText(text);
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
  } = extensions;


  return (
    <div className="maestro-composer" data-keyboard-open={keyboardOpen ? 'true' : 'false'} style={{ position: 'relative' }}>
      {pendingItems.length > 0 && (
        <div aria-label="Mensagens pendentes" role="status" style={{ padding: '0 14px 10px', color: 'var(--maestro-panel-fg)', fontSize: 12, whiteSpace: 'pre-wrap' }}>
          <span>Na fila</span>
          {pendingItems.map(item => <div key={item.id}>{item.parts.filter(part => part.type === 'text').map(part => part.text).join('\n')}</div>)}
        </div>
      )}
      {!pendingQueue && nativeQueueSize > 0 && (
        <div aria-label="Mensagens pendentes" role="status" style={{ padding: '0 14px 10px', color: 'var(--maestro-panel-fg)', fontSize: 12, whiteSpace: 'pre-wrap' }}>
          <span>Na fila</span>
          <ComposerPrimitive.Queue>
            {() => <div><QueueItemPrimitive.Text /> <QueueItemPrimitive.Remove aria-label="Remover mensagem da fila">×</QueueItemPrimitive.Remove></div>}
          </ComposerPrimitive.Queue>
        </div>
      )}
      <ComposerPrimitive.TriggerPopoverRoot>
        <MaestroReferenceChips references={selectedReferences} onRemove={removeReference} />
        <MaestroComposerTriggers extensions={extensions} />
        <ComposerPrimitive.Root
          onSubmit={event => { if (sendDisabled) event.preventDefault(); else handleSubmit(event); }}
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
          <button
            data-testid="chat-send"
            type="submit"
            disabled={sendDisabled || (!draft.trim() && selectedReferences.length === 0)}
            className="codex-pill-btn interactive-btn"
            aria-label="Enviar mensagem ao Maestro"
            style={{ padding: '7px 14px', fontSize: '12px', backgroundColor: 'var(--maestro-send-bg)', color: 'var(--maestro-send-fg)', border: 'none' }}
          >
            <Send size={14} /> Enviar
          </button>
        </ComposerPrimitive.Root>
      </ComposerPrimitive.TriggerPopoverRoot>
      <p className="maestro-composer-hint">{isRunning ? "Envie uma orientação enquanto o Maestro trabalha." : "Enter para enviar · Shift+Enter para nova linha"}</p>
    </div>
  );
}
