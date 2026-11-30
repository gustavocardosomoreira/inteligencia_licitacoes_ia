import React, { createContext, useContext } from 'react';
import { ActionBarPrimitive, MessagePrimitive, ThreadPrimitive, useAuiState } from '@assistant-ui/react';
import { MarkdownTextPrimitive } from '@assistant-ui/react-markdown';
import { ArrowDown, Check, Copy } from 'lucide-react';
import remarkGfm from 'remark-gfm';
import { defaultUrlTransform } from 'react-markdown';
import CitationBadge from './CitationBadge';
import { GroupedReasoning } from './ReasoningAccordion';
import { useWorkspaceStore } from '../store/workspaceStore';
import { activityForAssistantMessage } from './maestroConversationUtils';
import './MaestroConversation.css';

const ConversationContext = createContext(null);

function citationLinks(text) {
  return text.replace(/\[([^\]]+)\](?!\()/g, (match, label) => (
    /(\.pdf|ata|termo|art|p\.|edital|candidato|doc|lei|decreto)/i.test(label) || label.length < 40
      ? `[${label}](citation://${encodeURIComponent(label)})` : match
  ));
}

const MARKDOWN_COMPONENTS = {
  a: ({ node: _node, href, children, ...props }) => {
    if (href?.startsWith('citation://')) {
      return <CitationBadge citation={decodeURIComponent(href.slice(11))} onClick={(citation) => {
        const candidate = citation.match(/candidato:(\S+)/i);
        if (candidate) useWorkspaceStore.getState().setSelectedCandidateDetail(candidate[1]);
      }} />;
    }
    return <a href={href} target="_blank" rel="noopener noreferrer" {...props}>{children}</a>;
  },
  table: ({ node: _node, ...props }) => (
    <div className="maestro-markdown-table" role="region" aria-label="Tabela da resposta" tabIndex={0}>
      <table {...props} />
    </div>
  ),
};
const REMARK_PLUGINS = [remarkGfm];

function MarkdownText() {
  return <MarkdownTextPrimitive className="maestro-markdown" remarkPlugins={REMARK_PLUGINS}
    smooth={false} preprocess={citationLinks} components={MARKDOWN_COMPONENTS}
    urlTransform={(url) => url.startsWith('citation://') ? url : defaultUrlTransform(url)} />;
}
const MESSAGE_PARTS = { Text: MarkdownText, Reasoning: () => null, Empty: () => null };

function TurnActivity({ message }) {
  const state = useContext(ConversationContext);
  const activity = activityForAssistantMessage(state.messages, message, state.activity);
  const turnId = message.metadata?.custom?.turn_id || message.metadata?.turn_id || message.turn_id;
  const turn = state.turns.find((entry) => entry.id === turnId) || null;
  const thoughts = Array.isArray(message.content) ? message.content
    .filter((part) => part.type === 'reasoning' && (part.text || part.reasoning)?.trim())
    .map((part, index) => ({ id: `${message.id}-reasoning-${index}`, text: part.text || part.reasoning, turn_id: turnId })) : [];
  if (!activity.length && !thoughts.length) return null;
  return <GroupedReasoning activity={activity} turn={turn} thoughts={thoughts}
    showReasoning={state.showThinking} isStreaming={state.isRunning && Boolean(state.activeStreamTurnId) && turn?.id === state.activeStreamTurnId}
    onInspectSubagent={state.onInspectSubagent} />;
}

function ConversationMessage() {
  const message = useAuiState((s) => s.message);
  const isUser = message.role === 'user';
  const hasText = message.content.some((part) => part.type === 'text' && part.text.trim());
  return <>
    {!isUser && <TurnActivity message={message} />}
    {(isUser || hasText) && (
      <MessagePrimitive.Root className="maestro-message" data-testid="chat-message"
        data-message-role={message.role} data-message-id={message.id}
        data-message-kind={message.id === 'welcome' ? 'welcome' : 'conversation'}
        data-turn-id={message.metadata?.custom?.turn_id || message.metadata?.turn_id || undefined}
        data-message-status={message.status?.type || 'complete'}>
        <div className="maestro-message-bubble"><MessagePrimitive.Parts components={MESSAGE_PARTS} /></div>
        {!isUser && message.id !== 'welcome' && (
          <ActionBarPrimitive.Root className="maestro-message-actions" hideWhenRunning>
            <ActionBarPrimitive.Copy aria-label="Copiar resposta" title="Copiar resposta" className="maestro-copy">
              <Copy size={14} className="maestro-copy-idle" /><Check size={14} className="maestro-copy-done" />
            </ActionBarPrimitive.Copy>
          </ActionBarPrimitive.Root>
        )}
      </MessagePrimitive.Root>
    )}
  </>;
}
const MESSAGE_COMPONENTS = { Message: ConversationMessage };

function UnassignedActivity() {
  const state = useContext(ConversationContext);
  const assigned = new Set(state.messages.flatMap((message) => activityForAssistantMessage(state.messages, message, state.activity)).map((item) => item.id));
  const groups = new Map();
  state.activity.filter((item) => !assigned.has(item.id)).forEach((item) => {
    const id = item.turn_id || 'unknown';
    groups.set(id, [...(groups.get(id) || []), item]);
  });
  return [...groups].map(([id, activity]) => <GroupedReasoning key={id} activity={activity}
    turn={state.turns.find((turn) => turn.id === id) || null} thoughts={[]} showReasoning={state.showThinking}
    isStreaming={state.isRunning && Boolean(state.activeStreamTurnId) && id === state.activeStreamTurnId}
    onInspectSubagent={state.onInspectSubagent} />);
}

export function MaestroConversation({ children, ...state }) {
  return <ConversationContext.Provider value={state}>
    <div className="maestro-transcript">
      <ThreadPrimitive.Viewport className="maestro-message-feed" role="log" aria-label="Mensagens do Maestro"
        aria-live="polite" scrollToBottomOnRunStart={false}>
        <ThreadPrimitive.Messages components={MESSAGE_COMPONENTS} />
        <UnassignedActivity />
        {children}
      </ThreadPrimitive.Viewport>
      <ThreadPrimitive.ScrollToBottom className="maestro-scroll-latest" behavior="instant" aria-label="Ir para a última mensagem">
        <ArrowDown size={15} /> Última mensagem
      </ThreadPrimitive.ScrollToBottom>
    </div>
  </ConversationContext.Provider>;
}
