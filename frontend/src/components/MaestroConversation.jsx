import React, { createContext, useContext } from 'react';
import {
  ActionBarPrimitive,
  ChainOfThoughtByIndicesProvider,
  ChainOfThoughtPrimitive,
  MessagePrimitive,
  ThreadPrimitive,
  groupPartByType,
  useAuiState,
} from '@assistant-ui/react';
import { MarkdownTextPrimitive } from '@assistant-ui/react-markdown';
import { AlertCircle, ArrowDown, Check, ChevronDown, Copy, Search, Wrench } from 'lucide-react';
import remarkGfm from 'remark-gfm';
import { defaultUrlTransform } from 'react-markdown';
import CitationBadge from './CitationBadge';
import { useWorkspaceStore } from '../store/workspaceStore';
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
const ACTIVITY_GROUPING = groupPartByType({
  reasoning: ['group-run-activity', 'group-reasoning'],
  'tool-call': ['group-run-activity', 'group-tools'],
});

function MarkdownText() {
  return <MarkdownTextPrimitive className="maestro-markdown" remarkPlugins={REMARK_PLUGINS}
    smooth={false} preprocess={citationLinks} components={MARKDOWN_COMPONENTS}
    urlTransform={(url) => url.startsWith('citation://') ? url : defaultUrlTransform(url)} />;
}

function activityIdForPart(part) {
  const value = part.type === 'tool-call' ? part.toolCallId : part.id;
  return String(value || '').startsWith('activity:') ? String(value).slice('activity:'.length) : null;
}

function verifiedChildForPart(part, activity) {
  const activityId = activityIdForPart(part);
  if (!activityId) return null;
  return activity.find((item) => String(item.id) === activityId
    && item.trajectory_kind === 'child'
    && item.trajectory_attribution === 'verified'
    && item.trajectory_id) || null;
}

function InspectTrajectory({ item }) {
  const state = useContext(ConversationContext);
  if (!item || !state?.onInspectSubagent) return null;
  return (
    <button
      type="button"
      className="maestro-run-inspect interactive-btn"
      onClick={() => state.onInspectSubagent({
        trajectory_id: item.trajectory_id,
        subagent_id: item.trajectory_id,
        parent_turn_id: item.parent_turn_id,
        trajectory_kind: item.trajectory_kind,
        trajectory_label: item.trajectory_label,
        status: item.status,
      })}
      aria-label={`Inspecionar ${item.trajectory_label || 'trajetória'}`}
    >
      <Search size={12} /> Inspecionar
    </button>
  );
}

function ReasoningPart({ part }) {
  const state = useContext(ConversationContext);
  const child = verifiedChildForPart(part, state.activity);
  if (!part.text?.trim()) return null;
  return (
    <div className="maestro-run-reasoning" data-testid="run-reasoning">
      <MarkdownText />
      <InspectTrajectory item={child} />
    </div>
  );
}

function ToolCallPart({ part }) {
  const state = useContext(ConversationContext);
  const child = verifiedChildForPart(part, state.activity);
  const failed = part.isError === true;
  const running = part.isPreliminary === true;
  const summary = typeof part.result === 'string'
    ? part.result
    : running ? 'Em andamento…' : failed ? 'Falha na execução.' : 'Concluída.';
  return (
    <div className={`maestro-run-tool${failed ? ' is-error' : ''}`} role={failed ? 'alert' : undefined}
      data-testid="run-tool-call" data-tool-name={part.toolName || 'ferramenta'}>
      <Wrench size={13} aria-hidden="true" />
      <div className="maestro-run-tool-copy">
        <strong>{part.toolName || 'Ferramenta'}</strong>
        <span>{summary}</span>
      </div>
      <InspectTrajectory item={child} />
    </div>
  );
}

function RunActivityBody({ children }) {
  const collapsed = useAuiState((s) => s.chainOfThought.collapsed);
  return collapsed ? null : <div className="maestro-run-body">{children}</div>;
}

function RunActivity({ part, children, message }) {
  const indices = part.indices;
  const outcome = message.metadata?.custom?.run_outcome;
  const running = message.status?.type === 'running' || message.status?.type === 'in_progress';
  const failed = outcome === 'failed';
  const label = failed ? 'Execução com erro'
    : ['stopped', 'cancelled'].includes(outcome) ? 'Execução interrompida'
      : ['awaiting_input', 'waiting_for_input'].includes(outcome) ? 'Execução aguardando decisão'
        : outcome === 'completed' ? 'Execução concluída'
          : running ? 'Execução em andamento' : 'Atividade da execução';
  return (
    <ChainOfThoughtByIndicesProvider startIndex={indices[0]} endIndex={indices.at(-1)}>
      <ChainOfThoughtPrimitive.Root className={`maestro-run-activity${failed ? ' is-error' : ''}`}
        data-testid="run-activity" data-run-outcome={outcome || (running ? 'running' : 'unknown')}>
        <ChainOfThoughtPrimitive.AccordionTrigger className="maestro-run-trigger">
          {failed && <AlertCircle size={14} aria-hidden="true" />}
          <span>{label}</span>
          <ChevronDown size={14} className="maestro-run-chevron" aria-hidden="true" />
        </ChainOfThoughtPrimitive.AccordionTrigger>
        <RunActivityBody>{children}</RunActivityBody>
      </ChainOfThoughtPrimitive.Root>
    </ChainOfThoughtByIndicesProvider>
  );
}

function ActivityParts({ message }) {
  return (
    <MessagePrimitive.GroupedParts groupBy={ACTIVITY_GROUPING} indicator="never">
      {({ part, children }) => {
        switch (part.type) {
          case 'group-run-activity':
            return <RunActivity part={part} message={message}>{children}</RunActivity>;
          case 'group-reasoning':
            return <div className="maestro-run-reasoning-group">{children}</div>;
          case 'group-tools':
            return (
              <div className="maestro-run-tool-group" data-testid="run-tool-group">
                {part.indices.length > 1 && <div className="maestro-run-tool-group-label">Ferramentas · {part.indices.length}</div>}
                {children}
              </div>
            );
          case 'reasoning':
            return <ReasoningPart part={part} />;
          case 'tool-call':
            return part.toolUI ?? <ToolCallPart part={part} />;
          case 'text':
            return <MarkdownText />;
          case 'indicator':
            return null;
          default:
            return null;
        }
      }}
    </MessagePrimitive.GroupedParts>
  );
}

function ConversationMessage() {
  const message = useAuiState((s) => s.message);
  const isUser = message.role === 'user';
  const hasVisibleParts = message.content.some((part) => (
    part.type === 'reasoning' || part.type === 'tool-call' || (part.type === 'text' && part.text.trim())
  ));
  if (!isUser && !hasVisibleParts) return null;
  return (
    <MessagePrimitive.Root className="maestro-message" data-testid="chat-message"
      data-message-role={message.role} data-message-id={message.id}
      data-message-kind={message.id === 'welcome' ? 'welcome' : 'conversation'}
      data-turn-id={message.metadata?.custom?.turn_id || undefined}
      data-message-status={message.status?.type || 'complete'}>
      <div className="maestro-message-bubble"><ActivityParts message={message} /></div>
      {!isUser && message.id !== 'welcome' && (
        <ActionBarPrimitive.Root className="maestro-message-actions" hideWhenRunning>
          <ActionBarPrimitive.Copy aria-label="Copiar resposta" title="Copiar resposta" className="maestro-copy">
            <Copy size={14} className="maestro-copy-idle" /><Check size={14} className="maestro-copy-done" />
          </ActionBarPrimitive.Copy>
        </ActionBarPrimitive.Root>
      )}
    </MessagePrimitive.Root>
  );
}
const MESSAGE_COMPONENTS = { Message: ConversationMessage };

export function MaestroConversation({
  children,
  activity = [],
  onInspectSubagent,
  activityHistoryHasMore = null,
  activityHistoryStatus = 'idle',
  activityHistoryLoading = false,
  activityHistoryError = null,
  onLoadMoreActivity,
}) {
  const context = { activity, onInspectSubagent };
  return (
    <ConversationContext.Provider value={context}>
      <div className="maestro-transcript">
        <ThreadPrimitive.Viewport className="maestro-message-feed" role="log" aria-label="Mensagens do Maestro"
          aria-live="polite" scrollToBottomOnRunStart={false}>
          <ThreadPrimitive.Messages components={MESSAGE_COMPONENTS} />
          {activityHistoryStatus === 'loading' && (
            <div role="status" data-testid="activity-history-continuation" style={{
              padding: '8px 10px', color: '#94a3b8', fontSize: '11px', textAlign: 'center',
            }}>
              {activityHistoryHasMore === true
                ? 'Carregando continuação do histórico de atividade…'
                : 'Carregando histórico de atividade…'}
            </div>
          )}
          {activityHistoryStatus === 'error' && (
            <div role="alert" data-testid="activity-history-error" style={{
              display: 'flex', alignItems: 'center', justifyContent: 'center', gap: '10px',
              flexWrap: 'wrap', padding: '8px 10px', color: '#fde68a', fontSize: '11px',
            }}>
              <span>{activityHistoryError || 'Não foi possível carregar todo o histórico de atividade. Os registros já exibidos foram preservados.'}</span>
              <button
                type="button"
                className="codex-pill-btn codex-pill-btn-secondary interactive-btn"
                data-testid="activity-history-retry"
                disabled={activityHistoryLoading}
                onClick={() => onLoadMoreActivity?.()}
                style={{ minHeight: '30px', padding: '5px 10px', fontSize: '11px' }}
              >
                Tentar novamente
              </button>
            </div>
          )}
          {activityHistoryStatus === 'unsupported' && (
            <div role="status" data-testid="activity-history-unsupported" style={{
              padding: '8px 10px', color: '#fde68a', fontSize: '11px', textAlign: 'center',
            }}>
              O servidor não informou se há mais atividade; o histórico pode estar incompleto.
            </div>
          )}
          {activityHistoryStatus === 'ready' && activityHistoryHasMore === true && (
            <div role="status" style={{
              display: 'flex', alignItems: 'center', justifyContent: 'center', gap: '10px',
              padding: '8px 10px', color: '#94a3b8', fontSize: '11px',
            }}>
              <span>Há mais atividade registrada para esta conversa.</span>
              <button
                type="button"
                className="codex-pill-btn codex-pill-btn-secondary interactive-btn"
                onClick={() => onLoadMoreActivity?.()}
                style={{ minHeight: '30px', padding: '5px 10px', fontSize: '11px' }}
              >
                Carregar mais atividade
              </button>
            </div>
          )}
          {children}
        </ThreadPrimitive.Viewport>
        <ThreadPrimitive.ScrollToBottom className="maestro-scroll-latest" behavior="instant" aria-label="Ir para a última mensagem">
          <ArrowDown size={15} /> Última mensagem
        </ThreadPrimitive.ScrollToBottom>
      </div>
    </ConversationContext.Provider>
  );
}
