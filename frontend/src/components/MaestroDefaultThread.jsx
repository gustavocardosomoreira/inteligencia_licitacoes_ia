import React, { createContext, useContext, useRef, useState } from 'react';
import { ComposerPrimitive, QueueItemPrimitive, unstable_useTriggerPopoverRootContext, useAui, useAuiState } from '@assistant-ui/react';
import { FileText, Plus } from 'lucide-react';
import { defaultUrlTransform } from 'react-markdown';
import { AssistantMessage as DefaultAssistantMessage, Thread, ThreadComposer } from '@/components/assistant-ui/elements/thread.aui';
import { MarkdownText } from '@/components/assistant-ui/elements/markdown-text';
import { ComposerTriggerPopover } from '@/components/assistant-ui/elements/composer-trigger-popover.aui';
import { TaskCard } from '@/components/assistant-ui/elements/task-card';
import { RunActivity } from '@/components/assistant-ui/elements/run-activity';
import { TooltipIconButton } from '@/components/assistant-ui/elements/tooltip-icon-button';
import { TooltipProvider } from '@/components/ui/tooltip';
import { useWorkspaceStore } from '../store/workspaceStore';
import { PLAIN_TEXT_FORMATTER, useMaestroComposerExtensions } from './MaestroComposerExtensions';
import { MaestroActivityPresentation } from './MaestroActivityPrototype';
import { ActivityParts, citationLinks, MAESTRO_CITATION_RENDERER, MaestroPrototypeSwitcher } from './MaestroConversation';
import '@fontsource-variable/public-sans';
import '@fontsource-variable/jetbrains-mono';
import '../maestro-kit/theme.css';

const Presentation = createContext(null);

function CitedMarkdown() {
  return <MarkdownText preprocess={citationLinks} components={MAESTRO_CITATION_RENDERER}
    urlTransform={url => url.startsWith('citation://') ? url : defaultUrlTransform(url)} />;
}

function useMaestroTurnPresentation() {
  const index = useAuiState(s => s.message.index);
  const messages = useAuiState(s => s.thread.messages);
  const threadRunning = useAuiState(s => s.thread.isRunning);
  const previousUserIndex = messages.findLastIndex((entry, candidateIndex) => candidateIndex < index && entry.role === 'user');
  const nextUserOffset = messages.slice(index + 1).findIndex(entry => entry.role === 'user');
  const nextUserIndex = nextUserOffset < 0 ? messages.length : index + 1 + nextUserOffset;
  const turnStart = previousUserIndex + 1;
  const turnMessages = messages.slice(turnStart, nextUserIndex);
  const lastAssistantOffset = turnMessages.findLastIndex(entry => entry.role === 'assistant');
  const lastTextAssistantOffset = turnMessages.findLastIndex(entry => (
    entry.role === 'assistant' && entry.content?.some(part => part.type === 'text' && part.text?.trim())
  ));
  const settledVisibleIndex = turnStart + (lastTextAssistantOffset >= 0 ? lastTextAssistantOffset : lastAssistantOffset);
  const turnLive = nextUserIndex === messages.length && (
    threadRunning || turnMessages.some(entry => entry.role === 'assistant'
      && ['running', 'in_progress', 'requires-action'].includes(entry.status?.type))
  );
  return { turnLive, visible: turnLive || index === settledVisibleIndex };
}

function ActivityContent() {
  const message = useAuiState(s => s.message);
  const { turnLive } = useMaestroTurnPresentation();
  return <ActivityParts message={message} Text={CitedMarkdown} live={turnLive} />;
}

function MaestroAssistantMessage() {
  const { visible } = useMaestroTurnPresentation();
  return visible ? <DefaultAssistantMessage /> : null;
}

function BeforeComposer() {
  const { status } = useContext(Presentation);
  return status ?? null;
}

function ReplaceTranscript({ children }) {
  const { view } = useContext(Presentation);
  return view ?? children;
}

function Composer({ autoFocus }) {
  return <ComposerPrimitive.TriggerPopoverRoot>
    <ComposerWithTriggers autoFocus={autoFocus} />
  </ComposerPrimitive.TriggerPopoverRoot>;
}

function ComposerWithTriggers({ autoFocus }) {
  const { isRunning, awaitingInput, onCancel, onSend, searchReferences, workspaceId, conversationId } = useContext(Presentation);
  const composer = useAui().composer;
  const draft = useAuiState(s => s.composer.text);
  const sendDisabled = useAuiState(s => s.thread.isSendDisabled);
  const queueLength = useAuiState(s => s.composer.queue?.length || 0);
  const inputRef = useRef(null);
  const triggerRoot = unstable_useTriggerPopoverRootContext();
  const extensions = useMaestroComposerExtensions({
    draft, setDraft: text => composer.setText(text), isRunning,
    searchBrowserReferences: searchReferences,
    inputRef, handleSendMessage: onSend, cacheKey: workspaceId, conversationKey: conversationId,
  });
  const { mentions, slash, selectedReferences, insertReference, removeReference } = extensions;
  const openReferences = () => {
    const next = draft ? `${draft.trimEnd()} @` : '@';
    composer.setText(next, { origin: 'user' });
    for (const trigger of triggerRoot.getTriggers().values()) {
      trigger.resource.setCursorPosition(next.length);
    }
    inputRef.current?.focus();
  };
  const controls = {
    inputRef,
    onSubmit: event => {
      if (sendDisabled) event.preventDefault();
      else extensions.handleSubmit(event);
    },
    onKeyDown: extensions.handleRunningKeyDown,
    onCancel,
    canSend: !sendDisabled && Boolean(draft.trim() || selectedReferences.length),
    canCancel: isRunning || awaitingInput,
    start: <TooltipIconButton tooltip="Adicionar referência" variant="ghost" size="icon" side="bottom"
      className="size-7 rounded-full" type="button" onClick={openReferences}><Plus className="size-4" /></TooltipIconButton>,
    references: selectedReferences.length > 0 && (
      <div className="flex flex-wrap gap-1.5 px-1" aria-label="Referências selecionadas">
        {selectedReferences.map(reference => <button key={reference.candidateId} type="button"
          className="text-muted-foreground hover:bg-accent flex max-w-full items-center gap-1.5 rounded-md border px-2 py-1 text-xs"
          onClick={() => removeReference(reference.candidateId)}
          aria-label={`Remover referência ${reference.ataPncpId ? `Ata ${reference.ataNumero || reference.ataPncpId} · ${reference.title}` : reference.title}`}>
          <FileText className="size-3 shrink-0" />
          <span className="truncate">{reference.ataPncpId ? `Ata ${reference.ataNumero || reference.ataPncpId} · ${reference.title}` : reference.title}</span>
          <span aria-hidden="true">×</span>
        </button>)}
      </div>
    ),
  };
  return <div className="relative">
    {queueLength > 0 && <div className="text-muted-foreground mb-2 px-1 text-xs" aria-label="Mensagens pendentes" role="status">
      <p>Na fila</p>
      <ComposerPrimitive.Queue>
        {() => <div className="flex items-center gap-2"><QueueItemPrimitive.Text />
          <QueueItemPrimitive.Remove aria-label="Remover mensagem da fila">×</QueueItemPrimitive.Remove>
        </div>}
      </ComposerPrimitive.Queue>
    </div>}
    <ComposerTriggerPopover char="@" adapter={mentions.adapter} isLoading={mentions.isLoading}
      aria-label="Referências do workspace" loadingLabel="Buscando referências…"
      emptyItemsLabel="Nenhuma referência encontrada" action={{ onExecute: insertReference, removeOnExecute: true }} />
    <ComposerTriggerPopover char="/" adapter={slash.adapter} aria-label="Comandos do Maestro"
      emptyItemsLabel="Nenhum comando encontrado" action={{
        ...slash.action,
        formatter: PLAIN_TEXT_FORMATTER,
      }} />
    <ThreadComposer autoFocus={autoFocus} controls={controls} />
  </div>;
}

const MAESTRO_COMPONENTS = {
  AssistantMessage: MaestroAssistantMessage,
  AssistantContent: ActivityContent,
  BeforeComposer,
  Composer,
  ReplaceTranscript,
};

export default function MaestroDefaultThread({
  isRunning, awaitingInput = false, onSend, onCancel, status, view,
  searchReferences, stock = false, autoFocus = false, showPrototypeSwitcher = false,
}) {
  const storeSearch = useWorkspaceStore(s => s.searchBrowserReferences);
  const workspaceId = useWorkspaceStore(s => s.currentWorkspace?.id);
  const conversationId = useWorkspaceStore(s => s.activeThreadId);
  const [tooltipContainer, setTooltipContainer] = useState(null);
  return (
    <div className="maestro-kit maestro-kit-thread">
      <TooltipProvider delayDuration={250} container={tooltipContainer}>
        <Presentation.Provider value={{ isRunning, awaitingInput, onSend, onCancel, status, view,
          workspaceId, conversationId, searchReferences: searchReferences ?? storeSearch }}>
          <MaestroActivityPresentation.Provider value={{ variant: 'C', TaskCard, RunActivityComponent: RunActivity }}>
            <Thread autoFocus={autoFocus} components={stock ? undefined : MAESTRO_COMPONENTS} />
          </MaestroActivityPresentation.Provider>
        </Presentation.Provider>
      </TooltipProvider>
      <div ref={setTooltipContainer} />
      {showPrototypeSwitcher && <MaestroPrototypeSwitcher />}
    </div>
  );
}
