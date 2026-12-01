// Throwaway presentation for the A/B Maestro visual trial. No runtime ownership.
import React, { createContext, useContext, useState } from 'react';
import { Check, ChevronRight, ExternalLink, FileText, Loader2, Wrench } from 'lucide-react';

export const MaestroActivityPresentation = createContext({ variant: null, target: null, showThinking: false });

const TOOL_LABELS = {
  ler_documento: 'Leitura de documento',
  obter_detalhes: 'Consulta de detalhes',
  consultar_detalhes: 'Consulta de detalhes',
  pesquisar_licitacoes: 'Pesquisa de licitações',
  listar_candidatos: 'Consulta de contratações',
  invoke_subagent: 'Análise por subagente',
  start_subagent: 'Análise por subagente',
};

export function activityToolLabel(part) {
  return TOOL_LABELS[part.toolName] || (part.toolName || 'Ferramenta').replaceAll('_', ' ');
}

// Reuse only explicit source URLs supplied with a document. Never guess a URL
// from a filename, tool result prose, or SDK/private storage path.
function documentLink(part) {
  if (part.toolName !== 'ler_documento') return null;
  const args = part.args || {};
  const result = typeof part.result === 'object' && part.result ? part.result : {};
  const source = typeof args.arquivo === 'object' && args.arquivo ? args.arquivo : {};
  const url = result.source_url || result.url || source.url || args.url;
  if (typeof url !== 'string' || !/^https?:\/\//i.test(url)) return null;
  return { url, name: result.filename || source.titulo || source.nome || 'Abrir documento original' };
}

export function PrototypeToolDisclosure({ part, children, testId = 'run-tool-call' }) {
  const [open, setOpen] = useState(false);
  const failed = part.isError === true || part.status?.type === 'incomplete';
  const running = part.isPreliminary === true || part.status?.type === 'running';
  const source = documentLink(part);
  const StatusIcon = running ? Loader2 : failed ? Wrench : Check;
  return (
    <div className="maestro-tool-entry" data-testid={testId} data-tool-name={part.toolName}>
      <details className={`maestro-tool-disclosure${failed ? ' is-error' : ''}`}
        onToggle={event => setOpen(event.currentTarget.open)}>
        <summary>
          <StatusIcon size={14} className={running ? 'maestro-activity-spin' : undefined} aria-hidden="true" />
          <span>{activityToolLabel(part)}</span>
          <small>{running ? 'Em andamento' : failed ? 'Falhou' : 'Concluída'}</small>
          <ChevronRight size={13} className="maestro-disclosure-chevron" aria-hidden="true" />
        </summary>
        {open && <div className="maestro-tool-details">
          <code className="maestro-tool-technical-name">{part.toolName}</code>
          {source && <a className="maestro-document-link" href={source.url} target="_blank" rel="noopener noreferrer">
            <FileText size={16} /> <span>{source.name}</span> <ExternalLink size={12} />
          </a>}
          <div className="maestro-tool-detail-label">Parâmetros</div>
          <pre>{JSON.stringify(part.args || {}, null, 2)}</pre>
          <div className="maestro-tool-detail-label">Resultado</div>
          <pre>{part.result === undefined ? (running ? 'Aguardando resultado…' : 'Sem resultado textual registrado.')
            : typeof part.result === 'string' ? part.result : JSON.stringify(part.result, null, 2)}</pre>
        </div>}
      </details>
      {children}
    </div>
  );
}

export function PrototypeReasoning({ children }) {
  const { showThinking } = useContext(MaestroActivityPresentation);
  if (!showThinking) return null;
  return <details className="maestro-thought-disclosure">
    <summary><ChevronRight size={13} className="maestro-disclosure-chevron" /> Pensamentos</summary>
    <div className="maestro-thought-text">{children}</div>
  </details>;
}
