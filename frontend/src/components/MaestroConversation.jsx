import React, { useContext, useEffect, useRef, useState } from 'react';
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
import { AlertCircle, ArrowDown, Check, ChevronDown, Copy, Search, Wrench, Loader2 } from 'lucide-react';
import remarkGfm from 'remark-gfm';
import ReactMarkdown, { defaultUrlTransform } from 'react-markdown';
import CitationBadge from './CitationBadge';
import { useWorkspaceStore } from '../store/workspaceStore';
import { MAESTRO_PROTOTYPE_VARIANTS, selectMaestroPrototype, useMaestroPrototypeVariant } from '../hooks/useMaestroUiPresentation';
import { activityToolLabel, MaestroActivityPresentation, PrototypeThinking, PrototypeToolDisclosure } from './MaestroActivityPrototype';
import './MaestroConversation.css';
import './MaestroActivityPrototype.css';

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

function ReasoningPart({ part }) {
  if (!part.text?.trim()) return null;
  return (
    <div className="maestro-run-reasoning" data-testid="run-reasoning">
      <MarkdownText />
    </div>
  );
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
  const { variant } = useContext(MaestroActivityPresentation);
  if (variant) return <PrototypeToolDisclosure part={part} testId="native-subagent-tool" />;
  const failed = part.isError === true;
  const running = part.isPreliminary === true;
  const summary = typeof part.result === 'string'
    ? part.result
    : running ? 'Em andamento…' : failed ? 'Falha na execução.' : 'Concluída.';
  return (
    <div className={`maestro-run-tool${failed ? ' is-error' : ''}`} role={failed ? 'alert' : undefined}
      data-testid="native-subagent-tool" data-tool-name={part.toolName || 'ferramenta'}>
      <Wrench size={13} aria-hidden="true" />
      <div className="maestro-run-tool-copy">
        <strong>{part.toolName || 'Ferramenta'}</strong>
        <span>{summary}</span>
      </div>
    </div>
  );
}

function NativeSubagentContent({ message }) {
  const { variant } = useContext(MaestroActivityPresentation);
  return (
    <div className="maestro-native-subagent-content">
      {(message?.content || []).map((part, index) => {
        const key = part.id || part.toolCallId || `${part.type}-${index}`;
        if (part.type === 'reasoning') {
          return variant ? <PrototypeThinking key={key} />
            : <div key={key} className="maestro-run-reasoning"><NativeMarkdown text={part.text} /></div>;
        }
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
  const { variant } = useContext(MaestroActivityPresentation);
  if (variant) return <PrototypeToolDisclosure part={part}>
    {(part.messages || []).map(message => <NativeSubagentCard key={message.id} message={message} />)}
  </PrototypeToolDisclosure>;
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
  const { variant } = useContext(MaestroActivityPresentation);
  const messageId = useAuiState((s) => s.message.id);
  const running = useAuiState(s => ['running', 'in_progress'].includes(s.message.status?.type));
  const wasRunning = useRef(running);
  const initializedMessage = useRef(null);
  useEffect(() => {
    if (variant && initializedMessage.current !== messageId) {
      initializedMessage.current = messageId;
      aui.chainOfThought.setCollapsed(true);
    }
    if (variant && wasRunning.current !== running) aui.chainOfThought.setCollapsed(true);
    wasRunning.current = running;
  }, [aui, messageId, running, variant]);
  return { open: !collapsed, onOpenChange: open => aui.chainOfThought.setCollapsed(!open) };
}

function RunActivityBody({ children }) {
  const { open } = useRunActivityDisclosure();
  return open ? <div className="maestro-run-body">{children}</div> : null;
}

function RegistryRunActivity({ Component, status, label, kind, children }) {
  const disclosure = useRunActivityDisclosure();
  return <Component {...disclosure} status={status} statusLabel={label} className="maestro-kit-run"
    entries={[{ id: 'grouped-parts', kind, label: '', content: children }]} />;
}

function RunActivity({ part, children, message }) {
  const { variant, RunActivityComponent } = useContext(MaestroActivityPresentation);
  const indices = part.indices;
  const tools = indices.map(i => message.content[i]).filter(p => p.type === 'tool-call');
  const outcome = message.metadata?.custom?.run_outcome;
  const messageRunning = message.status?.type === 'running' || message.status?.type === 'in_progress';
  const hasLaterPart = message.content.slice(indices.at(-1) + 1).some(item => (
    item.type === 'tool-call' || item.type === 'reasoning' || (item.type === 'text' && item.text?.trim())
  ));
  const running = messageRunning && !hasLaterPart;
  const failed = outcome === 'failed' || (message.status?.type === 'incomplete' && message.status.reason === 'error');
  const legacyLabel = failed ? 'Execução com erro'
    : ['stopped', 'cancelled'].includes(outcome) ? 'Execução interrompida'
      : ['awaiting_input'].includes(outcome) ? 'Execução aguardando decisão'
        : outcome === 'completed' ? 'Execução concluída'
          : running ? 'Execução em andamento' : 'Atividade da execução';
  const label = !variant ? legacyLabel : failed ? 'A execução encontrou um erro'
    : ['stopped', 'cancelled'].includes(outcome) ? 'Execução interrompida'
      : message.status?.type === 'requires-action' || outcome === 'awaiting_input' ? 'Aguardando sua decisão'
        : running ? (tools.length ? `${activityToolLabel(tools.at(-1))}…` : 'Pensando…')
          : tools.length ? `${tools.length} ferramenta${tools.length === 1 ? '' : 's'} utilizada${tools.length === 1 ? '' : 's'}` : 'Pensou';
  if (RunActivityComponent) {
    const status = failed ? 'error'
      : ['stopped', 'cancelled'].includes(outcome) ? 'cancelled'
        : outcome === 'awaiting_input' || message.status?.type === 'requires-action' ? 'requires-action'
          : running ? 'running' : 'complete';
    return <ChainOfThoughtByIndicesProvider startIndex={indices[0]} endIndex={indices.at(-1)}>
      <RegistryRunActivity Component={RunActivityComponent} status={status} label={label}
        kind={tools.length ? 'tool' : 'commentary'}>{children}</RegistryRunActivity>
    </ChainOfThoughtByIndicesProvider>;
  }
  return (
    <ChainOfThoughtByIndicesProvider startIndex={indices[0]} endIndex={indices.at(-1)}>
      <ChainOfThoughtPrimitive.Root className={`maestro-run-activity${failed ? ' is-error' : ''}`}
        data-testid="run-activity" data-run-outcome={outcome || (running ? 'running' : 'unknown')}>
        <ChainOfThoughtPrimitive.AccordionTrigger className="maestro-run-trigger">
          {failed && <AlertCircle size={14} aria-hidden="true" />}
          {variant && !failed && (running ? <Loader2 size={14} className="maestro-activity-spin" aria-hidden="true" /> : <Check size={14} aria-hidden="true" />)}
          <span>{label}</span>
          <ChevronDown size={14} className="maestro-run-chevron" aria-hidden="true" />
        </ChainOfThoughtPrimitive.AccordionTrigger>
        <RunActivityBody>{children}</RunActivityBody>
      </ChainOfThoughtPrimitive.Root>
    </ChainOfThoughtByIndicesProvider>
  );
}

export function ActivityParts({ message, Text = MarkdownText, live: liveOverride }) {
  const { variant } = useContext(MaestroActivityPresentation);
  const live = liveOverride ?? ['running', 'in_progress', 'requires-action'].includes(message.status?.type);
  if (variant && !live) {
    const finalText = message.content.findLast(part => part.type === 'text' && part.text?.trim());
    return finalText ? <NativeMarkdown text={finalText.text} /> : null;
  }
  return (
    <MessagePrimitive.GroupedParts groupBy={ACTIVITY_GROUPING} indicator="never">
      {({ part, children }) => {
        switch (part.type) {
          case 'group-run-activity':
            return <RunActivity part={part} message={message}>{children}</RunActivity>;
          case 'group-reasoning':
            return variant ? <PrototypeThinking />
              : <div className="maestro-run-reasoning-group">{children}</div>;
          case 'group-tools':
            return (
              <div className="maestro-run-tool-group" data-testid="run-tool-group">
                {!variant && part.indices.length > 1 && <div className="maestro-run-tool-group-label">Ferramentas · {part.indices.length}</div>}
                {children}
              </div>
            );
          case 'reasoning':
            return variant ? null : <ReasoningPart part={part} />;
          case 'tool-call':
            return part.toolUI ?? <ToolCallPart part={part} />;
          case 'text':
            return <Text />;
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
  const { variant } = useContext(MaestroActivityPresentation);
  const isUser = message.role === 'user';
  const live = ['running', 'in_progress', 'requires-action'].includes(message.status?.type);
  const hasVisibleParts = message.content.some((part) => (
    (part.type === 'reasoning' && (!variant || live)) || (part.type === 'tool-call' && (!variant || live)) || (part.type === 'text' && part.text.trim())
  ));
  if (!isUser && !hasVisibleParts) return null;
  return (
    <MessagePrimitive.Root className="maestro-message" data-testid="chat-message"
      data-message-role={message.role} data-message-id={message.id}
      data-message-kind={message.id === 'welcome' ? 'welcome' : 'conversation'}
      data-turn-id={message.metadata?.custom?.turn_id || undefined}
      data-message-status={message.status?.type || 'complete'}>
      <div className="maestro-message-bubble"><ActivityParts message={message} /></div>
      {!isUser && message.id !== 'welcome' && (!variant || message.content.some(p => p.type === 'text' && p.text?.trim())) && (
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

export function MaestroPrototypeSwitcher() {
  const variant = useMaestroPrototypeVariant();
  useEffect(() => {
    if (!variant) return;
    const switchVariant = event => {
      if (!['ArrowLeft', 'ArrowRight'].includes(event.key) || event.target.closest('input, textarea, [contenteditable]')) return;
      event.preventDefault();
      const next = MAESTRO_PROTOTYPE_VARIANTS.find(option => option !== variant);
      selectMaestroPrototype(next);
    };
    window.addEventListener('keydown', switchVariant);
    return () => window.removeEventListener('keydown', switchVariant);
  }, [variant]);
  if (!variant) return null;
  return <div className="maestro-prototype-switcher" aria-label="Variações do protótipo">
    <span>Visual</span>
    <button type="button" title="C · Default do assistant-ui" aria-pressed={variant === 'C'} onClick={() => selectMaestroPrototype('C')}>C · Default</button>
    <button type="button" title="D · Identidade visual do Maestro" aria-pressed={variant === 'D'} onClick={() => selectMaestroPrototype('D')}>D · Maestro</button>
  </div>;
}

export function MaestroConversation({ children }) {
  const variant = useMaestroPrototypeVariant();
  return (
    <MaestroActivityPresentation.Provider value={{ variant }}>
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
    <MaestroPrototypeSwitcher />
    </MaestroActivityPresentation.Provider>
  );
}
