import React, { useContext, useEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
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
import { selectMaestroPrototype, useMaestroPrototypeVariant } from '../hooks/useMaestroUiPresentation';
import { activityToolLabel, MaestroActivityPresentation, PrototypeReasoning, PrototypeToolDisclosure } from './MaestroActivityPrototype';
import './MaestroConversation.css';
import './MaestroActivityPrototype.css';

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
          return variant ? <PrototypeReasoning key={key}><NativeMarkdown text={part.text} /></PrototypeReasoning>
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
  const [expanded, setExpanded] = useState(false);
  const metadata = subagentMetadata(message);
  const name = metadata.name || 'Subagente';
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

function ToolCallPart({ part }) {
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

function RunActivityBody({ children, label }) {
  const aui = useAui();
  const collapsed = useAuiState((s) => s.chainOfThought.collapsed);
  const { variant, target } = useContext(MaestroActivityPresentation);
  const running = useAuiState(s => ['running', 'in_progress'].includes(s.message.status?.type));
  const wasRunning = useRef(running);
  useEffect(() => {
    if (variant && wasRunning.current && !running) aui.chainOfThought.setCollapsed(true);
    wasRunning.current = running;
  }, [aui, running, variant]);
  if (collapsed) return null;
  const body = <div className="maestro-run-body">{children}</div>;
  return variant === 'B' && target ? createPortal(<section className="maestro-sidebar-run"><h3>{label}</h3>{body}</section>, target) : body;
}

function RunActivity({ part, children, message }) {
  const { variant, showThinking } = useContext(MaestroActivityPresentation);
  const indices = part.indices;
  const tools = indices.map(i => message.content[i]).filter(p => p.type === 'tool-call');
  if (variant && !tools.length && !showThinking) return null;
  const outcome = message.metadata?.custom?.run_outcome;
  const running = message.status?.type === 'running' || message.status?.type === 'in_progress';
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
          : tools.length ? `${tools.length} ferramenta${tools.length === 1 ? '' : 's'} utilizada${tools.length === 1 ? '' : 's'}` : 'Pensamentos';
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
        <RunActivityBody label={label}>{children}</RunActivityBody>
      </ChainOfThoughtPrimitive.Root>
    </ChainOfThoughtByIndicesProvider>
  );
}

function ActivityParts({ message }) {
  const { variant } = useContext(MaestroActivityPresentation);
  return (
    <MessagePrimitive.GroupedParts groupBy={ACTIVITY_GROUPING} indicator="never">
      {({ part, children }) => {
        switch (part.type) {
          case 'group-run-activity':
            return <RunActivity part={part} message={message}>{children}</RunActivity>;
          case 'group-reasoning':
            return variant ? <PrototypeReasoning>{children}</PrototypeReasoning>
              : <div className="maestro-run-reasoning-group">{children}</div>;
          case 'group-tools':
            return (
              <div className="maestro-run-tool-group" data-testid="run-tool-group">
                {!variant && part.indices.length > 1 && <div className="maestro-run-tool-group-label">Ferramentas · {part.indices.length}</div>}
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
  const { variant, showThinking } = useContext(MaestroActivityPresentation);
  const isUser = message.role === 'user';
  const hasVisibleParts = message.content.some((part) => (
    (part.type === 'reasoning' && (!variant || showThinking)) || part.type === 'tool-call' || (part.type === 'text' && part.text.trim())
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

export function MaestroConversation({
  children,
}) {
  const variant = useMaestroPrototypeVariant();
  const showThinking = useWorkspaceStore(s => s.showThinking);
  const setShowThinking = useWorkspaceStore(s => s.setShowThinking);
  const [activityTarget, setActivityTarget] = useState(null);
  useEffect(() => {
    if (!variant) return;
    const switchVariant = event => {
      if (!['ArrowLeft', 'ArrowRight'].includes(event.key) || event.target.closest('input, textarea, [contenteditable]')) return;
      event.preventDefault();
      selectMaestroPrototype(variant === 'A' ? 'B' : 'A');
    };
    window.addEventListener('keydown', switchVariant);
    return () => window.removeEventListener('keydown', switchVariant);
  }, [variant]);
  return (
    <MaestroActivityPresentation.Provider value={{ variant, target: activityTarget, showThinking }}>
    <div className="maestro-transcript" data-prototype-variant={variant || undefined}>
        <ThreadPrimitive.Viewport className="maestro-message-feed" role="log" aria-label="Mensagens do Maestro"
          aria-live="polite" scrollToBottomOnRunStart={false}>
          <ThreadPrimitive.Messages components={MESSAGE_COMPONENTS} />
          {children}
        </ThreadPrimitive.Viewport>
        {variant === 'B' && <aside className="maestro-activity-sidebar" aria-label="Painel de atividade">
          <header><span>Atividade</span><span className="maestro-activity-sidebar-hint">Detalhes das atividades abertas na conversa</span></header>
          <div ref={setActivityTarget} className="maestro-activity-sidebar-content" />
        </aside>}
        <ThreadPrimitive.ScrollToBottom className="maestro-scroll-latest" behavior="instant" aria-label="Ir para a última mensagem">
          <ArrowDown size={15} /> Última mensagem
        </ThreadPrimitive.ScrollToBottom>
    </div>
    {variant && <div className="maestro-prototype-switcher" aria-label="Variações do protótipo">
      <span>Protótipo</span>
      <button type="button" aria-pressed={variant === 'A'} onClick={() => selectMaestroPrototype('A')}>A · Conversa</button>
      <button type="button" aria-pressed={variant === 'B'} onClick={() => selectMaestroPrototype('B')}>B · Painel</button>
      <label><input type="checkbox" checked={showThinking} onChange={e => setShowThinking(e.target.checked)} /> Pensamentos</label>
    </div>}
    </MaestroActivityPresentation.Provider>
  );
}
