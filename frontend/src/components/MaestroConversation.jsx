import React, { useContext, useState } from 'react';
import {
  ActionBarPrimitive,
  ChainOfThoughtByIndicesProvider,
  ChainOfThoughtPrimitive,
  MessagePrimitive,
  ThreadPrimitive,
  groupPartByType,
  useAuiState,
  useAui,
} from '@assistant-ui/react';
import { MarkdownTextPrimitive } from '@assistant-ui/react-markdown';
import { AlertCircle, ArrowDown, Check, ChevronDown, Copy, Search, Wrench } from 'lucide-react';
import remarkGfm from 'remark-gfm';
import ReactMarkdown, { defaultUrlTransform } from 'react-markdown';
import CitationBadge from './CitationBadge';
import { TooltipIconButton } from '@/components/assistant-ui/elements/tooltip-icon-button';
import { useWorkspaceStore } from '../store/workspaceStore';
import { MaestroActivityPresentation, ActivityToolRow } from './MaestroActivity';
import './MaestroConversation.css';
import './MaestroActivity.css';

export function citationLinks(text) {
  return text.replace(/\[([^\]]+)\](?!\()/g, (match, label) => (
    /(\.pdf|ata|termo|art|p\.|edital|candidato|doc|lei|decreto)/i.test(label) || label.length < 40
      ? `[${label}](citation://${encodeURIComponent(label)})` : match
  ));
}

export const MAESTRO_CITATION_RENDERER = {
  a: ({ node: _node, href, children, ...props }) => {
    if (href?.startsWith('citation://')) {
      return <CitationBadge citation={decodeURIComponent(href.slice(11))} onClick={(citation) => {
        const candidate = citation.match(/candidato:(\S+)/i);
        if (candidate) useWorkspaceStore.getState().setSelectedCandidateDetail(candidate[1]);
      }} />;
    }
    return <a href={href} target="_blank" rel="noopener noreferrer" {...props}>{children}</a>;
  },
};
const MARKDOWN_COMPONENTS = {
  ...MAESTRO_CITATION_RENDERER,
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

function NativeMarkdown({ text }) {
  if (!text?.trim()) return null;
  return (
    <div className="maestro-markdown">
      <ReactMarkdown
        remarkPlugins={REMARK_PLUGINS}
        components={MARKDOWN_COMPONENTS}
        urlTransform={(url) => url.startsWith('citation://') ? url : defaultUrlTransform(url)}
      >
        {citationLinks(text)}
      </ReactMarkdown>
    </div>
  );
}

function subagentMetadata(message) {
  const metadata = message?.metadata?.custom?.agui;
  return metadata && typeof metadata === 'object' ? metadata : {};
}

function subagentStatus(message) {
  switch (message?.status?.type) {
    case 'running':
    case 'in_progress': return 'Em andamento';
    case 'requires-action': return 'Aguardando decisão';
    case 'incomplete': return 'Falhou';
    case 'complete': return 'Concluído';
    default: return 'Registrado';
  }
}

function NativeNestedTool({ part }) {
  return <ActivityToolRow part={part} testId="native-subagent-tool" />;
}

function NativeSubagentContent({ message }) {
  return (
    <div className="maestro-native-subagent-content">
      {(message?.content || []).map((part, index) => {
        const key = part.id || part.toolCallId || `${part.type}-${index}`;
        if (part.type === 'reasoning') return null;
        if (part.type === 'tool-call') {
          return (
            <React.Fragment key={key}>
              <NativeNestedTool part={part} />
              {(part.messages || []).map((nested) => <NativeSubagentCard key={nested.id} message={nested} />)}
            </React.Fragment>
          );
        }
        if (part.type === 'text') return <NativeMarkdown key={key} text={part.text} />;
        return null;
      })}
    </div>
  );
}

function NativeSubagentCard({ message }) {
  const { TaskCard } = useContext(MaestroActivityPresentation);
  const [expanded, setExpanded] = useState(false);
  const metadata = subagentMetadata(message);
  const name = metadata.name || 'Subagente';
  if (TaskCard) {
    const status = message.status?.type;
    const state = status === 'incomplete'
      ? (['cancelled', 'canceled'].includes(message.status.reason) ? 'cancelled' : 'failed')
      : { running: 'working', in_progress: 'working', 'requires-action': 'waiting', complete: 'done' }[status] || 'waiting';
    return <TaskCard label={name} state={state} data-testid="native-subagent" data-subagent-id={message.id}>
      {metadata.description && <p>{metadata.description}</p>}
      <NativeSubagentContent message={message} />
    </TaskCard>;
  }
  return (
    <section className="maestro-native-subagent" data-testid="native-subagent" data-subagent-id={message?.id}>
      <div className="maestro-native-subagent-header">
        <div className="maestro-native-subagent-copy">
          <strong>{name}</strong>
          {metadata.description && <span>{metadata.description}</span>}
          <span>{subagentStatus(message)}</span>
        </div>
        <button type="button" className="maestro-run-inspect interactive-btn"
          aria-expanded={expanded}
          aria-label={`Inspecionar ${name}`}
          onClick={() => setExpanded((value) => !value)}>
          <Search size={12} /> Inspecionar
        </button>
      </div>
      {expanded && <NativeSubagentContent message={message} />}
    </section>
  );
}

export function ToolCallPart({ part }) {
  const { compact } = useContext(MaestroActivityPresentation);
  if (compact) return <ActivityToolRow part={part}>
    {(part.messages || []).map(message => <NativeSubagentCard key={message.id} message={message} />)}
  </ActivityToolRow>;
  const failed = part.isError === true;
  const running = part.isPreliminary === true;
  const summary = typeof part.result === 'string'
    ? part.result
    : running ? 'Em andamento…' : failed ? 'Falha na execução.' : 'Concluída.';
  return (
    <>
      <div className={`maestro-run-tool${failed ? ' is-error' : ''}`} role={failed ? 'alert' : undefined}
        data-testid="run-tool-call" data-tool-name={part.toolName || 'ferramenta'}>
        <Wrench size={13} aria-hidden="true" />
        <div className="maestro-run-tool-copy">
          <strong>{part.toolName || 'Ferramenta'}</strong>
          <span>{summary}</span>
        </div>
      </div>
      {(part.messages || []).map((message) => <NativeSubagentCard key={message.id} message={message} />)}
    </>
  );
}

function useRunActivityDisclosure() {
  const aui = useAui();
  const collapsed = useAuiState((s) => s.chainOfThought.collapsed);
  return { open: !collapsed, onOpenChange: open => aui.chainOfThought.setCollapsed(!open) };
}

function RunActivityBody({ children }) {
  const { open } = useRunActivityDisclosure();
  return open ? <div className="maestro-run-body">{children}</div> : null;
}

function RunActivity({ part, children, message }) {
  const indices = part.indices;
  const outcome = message.metadata?.custom?.run_outcome;
  const messageRunning = message.status?.type === 'running' || message.status?.type === 'in_progress';
  const hasLaterPart = message.content.slice(indices.at(-1) + 1).some(item => (
    item.type === 'tool-call' || item.type === 'reasoning' || (item.type === 'text' && item.text?.trim())
  ));
  const running = messageRunning && !hasLaterPart;
  const failed = outcome === 'failed' || (message.status?.type === 'incomplete' && message.status.reason === 'error');
  const label = failed ? 'Execução com erro'
    : ['stopped', 'cancelled'].includes(outcome) ? 'Execução interrompida'
      : ['awaiting_input'].includes(outcome) ? 'Execução aguardando decisão'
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
            return null;
          case 'group-tools':
            return (
              <div className="maestro-run-tool-group" data-testid="run-tool-group">
                {part.indices.length > 1 && <div className="maestro-run-tool-group-label">Ferramentas · {part.indices.length}</div>}
                {children}
              </div>
            );
          case 'reasoning':
            return null;
          case 'tool-call':
            return part.toolUI ?? <ToolCallPart part={part} />;
          case 'text':
            return <MarkdownText />;
          case 'data':
            return part.dataRendererUI ?? null;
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
    part.type === 'tool-call' || (part.type === 'text' && part.text.trim())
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
          <ActionBarPrimitive.Copy asChild>
            <TooltipIconButton tooltip="Copiar" className="maestro-copy">
              <Copy size={14} className="maestro-copy-idle" /><Check size={14} className="maestro-copy-done" />
            </TooltipIconButton>
          </ActionBarPrimitive.Copy>
        </ActionBarPrimitive.Root>
      )}
    </MessagePrimitive.Root>
  );
}
const MESSAGE_COMPONENTS = { Message: ConversationMessage };

export function MaestroConversation({ children }) {
  return (
    <div className="maestro-transcript">
        <ThreadPrimitive.Viewport className="maestro-message-feed" role="log" aria-label="Mensagens do Maestro"
          aria-live="polite" scrollToBottomOnRunStart={false}>
          <ThreadPrimitive.Messages components={MESSAGE_COMPONENTS} />
          {children}
        </ThreadPrimitive.Viewport>
        <ThreadPrimitive.ScrollToBottom className="maestro-scroll-latest" behavior="instant" aria-label="Ir para a última mensagem">
          <ArrowDown size={15} /> Última mensagem
        </ThreadPrimitive.ScrollToBottom>
    </div>
  );
}
