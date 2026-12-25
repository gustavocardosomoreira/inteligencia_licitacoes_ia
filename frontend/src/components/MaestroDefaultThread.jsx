import React, { createContext, useContext, useEffect, useRef, useState } from 'react';
import { ComposerPrimitive, QueueItemPrimitive, ThreadPrimitive, createThreadRowsSelector, unstable_useTriggerPopoverRootContext, useAui, useAuiState } from '@assistant-ui/react';
import { FileText, Plus } from 'lucide-react';
import { defaultUrlTransform } from 'react-markdown';
import { AssistantMessage as DefaultAssistantMessage, MaestroTextCopy, Thread, ThreadComposer } from '@/components/assistant-ui/elements/thread.aui';
import { MarkdownText } from '@/components/assistant-ui/elements/markdown-text';
import { ComposerTriggerPopover } from '@/components/assistant-ui/elements/composer-trigger-popover.aui';
import { TaskCard } from '@/components/assistant-ui/elements/task-card';
import { RunActivity } from '@/components/assistant-ui/elements/run-activity';
import { TooltipIconButton } from '@/components/assistant-ui/elements/tooltip-icon-button';
import { TooltipProvider } from '@/components/ui/tooltip';
import { useWorkspaceStore } from '../store/workspaceStore';
import { PLAIN_TEXT_FORMATTER, useMaestroComposerExtensions } from './MaestroComposerExtensions';
import { activityToolSummary, isActivityToolRunning, MaestroActivityPresentation } from './MaestroActivity';
import { citationLinks, MAESTRO_CITATION_RENDERER, ToolCallPart } from './MaestroConversation';
import '@fontsource-variable/public-sans';
import '@fontsource-variable/jetbrains-mono';
import '../maestro-kit/theme.css';

const Presentation = createContext(null);
const MAESTRO_THREAD_ROWS = createThreadRowsSelector();

function formatWorkedDuration(milliseconds) {
  if (!Number.isFinite(milliseconds) || milliseconds < 0) return null;
  const seconds = Math.max(1, Math.round(milliseconds / 1000));
  if (seconds < 60) return `${seconds} s`;
  const minutes = Math.floor(seconds / 60);
  const remainder = seconds % 60;
  return remainder ? `${minutes} min ${remainder} s` : `${minutes} min`;
}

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
  const turnMessageId = messages[previousUserIndex]?.id ?? turnMessages[0]?.id;
  const lastAssistantOffset = turnMessages.findLastIndex(entry => entry.role === 'assistant');
  const lastAssistant = turnMessages[lastAssistantOffset];
  const turnLive = nextUserIndex === messages.length && (
    threadRunning || ['running', 'in_progress', 'requires-action'].includes(lastAssistant?.status?.type)
  );
  return {
    turnLive,
    turnMessageId,
    visible: index === turnStart + lastAssistantOffset,
  };
}

function PublicActivityRow({ info }) {
  if (info.type !== 'part') return null;
  const { part } = info;
  switch (part.type) {
    case 'text':
      return <div className="maestro-activity-comment"><CitedMarkdown /></div>;
    case 'reasoning':
      return null;
    case 'tool-call':
      return part.toolUI ?? <ToolCallPart part={part} />;
    case 'data':
      return part.dataRendererUI ?? null;
    default:
      return null;
  }
}

function rowPart(row, messageById) {
  const source = messageById.get(row.messageId);
  return source?.parts?.[row.indices[0]] ?? source?.content?.[row.indices[0]] ?? null;
}

function settledStatus(message) {
  const outcome = message.metadata?.custom?.run_outcome;
  if (['stopped', 'cancelled'].includes(outcome) || ['cancelled', 'canceled'].includes(message.status?.reason)) return 'cancelled';
  if (outcome === 'failed' || message.status?.reason === 'error') return 'error';
  if (message.status?.type === 'incomplete') return 'incomplete';
  return 'complete';
}

function TurnContent({ message, turnMessageId, turnLive }) {
  const rows = useAuiState(MAESTRO_THREAD_ROWS);
  const messages = useAuiState(s => s.thread.messages);
  const { activityOpen, setActivityOpen } = useContext(Presentation);
  const open = activityOpen[turnMessageId] ?? false;
  const setOpen = value => setActivityOpen(current => ({ ...current, [turnMessageId]: value }));
  const [lastActiveToolId, setLastActiveToolId] = useState(null);
  const messageById = new Map(messages.map(entry => [entry.id, entry]));
  const publicRows = rows.filter(row => {
    if (row.type !== 'part' || row.turnMessageId !== turnMessageId) return false;
    const source = messageById.get(row.messageId);
    const part = rowPart(row, messageById);
    if (source?.role !== 'assistant' || !part || part.type === 'reasoning') return false;
    if (part.type === 'text') return Boolean(part.text?.trim());
    return part.type === 'tool-call' || part.type === 'data';
  });
  const status = message.status?.type === 'requires-action' ? 'requires-action'
    : turnLive ? 'running' : settledStatus(message);
  const lastPublicRow = publicRows.at(-1);
  // AG-UI streams public text with the same shape for comments and answers.
  // Promote the last text only after a successful turn.
  const finalRow = status === 'complete' && lastPublicRow && rowPart(lastPublicRow, messageById)?.type === 'text'
    ? lastPublicRow : null;
  const activityRows = publicRows.filter(row => row !== finalRow);
  const turnEnd = rows.find(row => row.type === 'turn-end' && row.turnMessageId === turnMessageId);
  const custom = message.metadata?.custom || {};
  const persistedStart = Date.parse(custom.run_started_at || '');
  const persistedEnd = Date.parse(custom.run_completed_at || '');
  const startedAt = Number.isFinite(persistedStart) ? persistedStart : turnEnd?.startedAt;
  const nativeDuration = turnEnd?.completedAt == null ? null : turnEnd.completedAt - turnEnd.startedAt;
  const persistedDuration = Number.isFinite(persistedStart) && Number.isFinite(persistedEnd)
    ? persistedEnd - persistedStart : null;
  const durationLabel = turnLive ? null : formatWorkedDuration(persistedDuration ?? nativeDuration);
  const statusLabel = status === 'running' ? 'Trabalhando'
    : status === 'requires-action' ? 'Aguardando sua decisão'
      : status === 'error' ? (durationLabel ? 'Falhou após' : 'Falhou')
    : status === 'cancelled' ? (durationLabel ? 'Interrompido após' : 'Interrompido')
      : status === 'incomplete' ? (durationLabel ? 'Incompleto após' : 'Incompleto')
      : durationLabel ? 'Trabalhou por' : 'Atividade concluída';
  useEffect(() => {
    if (!turnLive) setActivityOpen(current => current[turnMessageId]
      ? { ...current, [turnMessageId]: false } : current);
  }, [turnLive, turnMessageId, setActivityOpen]);
  const entries = activityRows.map(row => {
    const part = rowPart(row, messageById);
    return {
      id: row.key,
      kind: part?.type === 'tool-call' ? 'tool' : 'commentary',
      content: <ThreadPrimitive.Row row={row}>{info => <PublicActivityRow info={info} />}</ThreadPrimitive.Row>,
    };
  });
  const tools = activityRows.map(row => rowPart(row, messageById)).filter(part => part?.type === 'tool-call');
  const activeTool = tools.findLast(part => isActivityToolRunning(part, turnLive));
  if (activeTool && activeTool.toolCallId !== lastActiveToolId) {
    setLastActiveToolId(activeTool.toolCallId);
  }
  const recentTool = tools.findLast(part => part.toolCallId === lastActiveToolId);
  const summaryTool = activeTool ?? recentTool ?? tools.at(-1);
  const actionLabel = summaryTool ? activityToolSummary(summaryTool) : undefined;
  return <>
    {entries.length > 0 && <RunActivity status={status} statusLabel={statusLabel} durationLabel={durationLabel}
      startedAt={Number.isFinite(startedAt) ? startedAt : undefined} actionLabel={actionLabel}
      actionInProgress={Boolean(activeTool)} entries={entries} open={open} onOpenChange={setOpen} className="maestro-kit-run" />}
    {finalRow && <ThreadPrimitive.Row row={finalRow}>{info => (
      info.type === 'part' && info.part.type === 'text'
        ? <><CitedMarkdown /><MaestroTextCopy /></> : null
    )}</ThreadPrimitive.Row>}
  </>;
}

function ActivityContent() {
  const message = useAuiState(s => s.message);
  const { turnLive, turnMessageId } = useMaestroTurnPresentation();
  return <TurnContent key={turnMessageId} message={message} turnMessageId={turnMessageId} turnLive={turnLive} />;
}

function MaestroAssistantMessage() {
  const { visible } = useMaestroTurnPresentation();
  return visible ? <DefaultAssistantMessage /> : null;
}

function MaestroWelcome() {
  const workspace = useWorkspaceStore(state => state.currentWorkspace);
  const isBenchmarking = workspace?.modo_operacao === 'benchmarking';
  const object = workspace?.descricao_necessidade?.trim();
  return (
    <div className="aui-thread-welcome-root mb-3 flex flex-col px-2">
      <p className="text-muted-foreground text-xs font-medium">Maestro · {isBenchmarking ? 'Benchmarking' : 'Pesquisa de Preços'}</p>
      {object && <p className="text-foreground mt-1 text-lg font-medium tracking-tight wrap-anywhere">{object}</p>}
      <p className="text-foreground mt-2 text-sm">
        {isBenchmarking ? 'Posso ajudar a comparar contratações e conferir os documentos.'
          : 'Posso ajudar a consultar fontes, comparar preços e verificar as referências da pesquisa.'}
      </p>
    </div>
  );
}

function BeforeComposer() {
  const { status } = useContext(Presentation);
  return status ?? null;
}

function ReplaceTranscript({ children }) {
  const { view, contextChanges } = useContext(Presentation);
  return view ?? <>{children}{contextChanges}</>;
}

function Composer({ autoFocus }) {
  return <ComposerPrimitive.TriggerPopoverRoot>
    <ComposerWithTriggers autoFocus={autoFocus} />
  </ComposerPrimitive.TriggerPopoverRoot>;
}

function ComposerWithTriggers({ autoFocus }) {
  const { isRunning, awaitingInput, onCancel, onSend, searchReferences, workspaceId, conversationId, canFocusComposer } = useContext(Presentation);
  const composer = useAui().composer;
  const draft = useAuiState(s => s.composer.text);
  const sendDisabled = useAuiState(s => s.thread.isSendDisabled);
  const queueLength = useAuiState(s => s.composer.queue?.length || 0);
  const inputRef = useRef(null);
  useEffect(() => {
    if (!autoFocus || (canFocusComposer && !canFocusComposer())) return;
    const input = inputRef.current;
    if (!input || input.disabled) return;
    input.focus({ preventScroll: true });
    input.setSelectionRange(input.value.length, input.value.length);
  }, [autoFocus, canFocusComposer]);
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
    <ThreadComposer autoFocus={false} controls={controls} />
  </div>;
}

const MAESTRO_COMPONENTS = {
  AssistantMessage: MaestroAssistantMessage,
  AssistantContent: ActivityContent,
  Welcome: MaestroWelcome,
  BeforeComposer,
  Composer,
  ReplaceTranscript,
};

export default function MaestroDefaultThread({
  isRunning, awaitingInput = false, onSend, onCancel, status, view,
  searchReferences, autoFocus = false, canFocusComposer, contextChanges,
}) {
  const storeSearch = useWorkspaceStore(s => s.searchBrowserReferences);
  const workspaceId = useWorkspaceStore(s => s.currentWorkspace?.id);
  const conversationId = useWorkspaceStore(s => s.activeThreadId);
  const [tooltipContainer, setTooltipContainer] = useState(null);
  const [activityOpen, setActivityOpen] = useState({});
  return (
    <div className="maestro-kit maestro-kit-thread">
      <TooltipProvider delayDuration={250} container={tooltipContainer}>
        <Presentation.Provider value={{ isRunning, awaitingInput, onSend, onCancel, status, view, canFocusComposer, contextChanges,
          workspaceId, conversationId, activityOpen, setActivityOpen, searchReferences: searchReferences ?? storeSearch }}>
          <MaestroActivityPresentation.Provider value={{ compact: true, TaskCard }}>
            <Thread autoFocus={autoFocus} components={MAESTRO_COMPONENTS} />
          </MaestroActivityPresentation.Provider>
        </Presentation.Provider>
      </TooltipProvider>
      <div ref={setTooltipContainer} />
    </div>
  );
}
