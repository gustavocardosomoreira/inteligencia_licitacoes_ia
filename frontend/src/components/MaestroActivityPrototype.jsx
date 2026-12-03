// Presentation for the Maestro visual trial. No runtime ownership.
import React, { createContext } from 'react';
import { useAuiState } from '@assistant-ui/react';
import { Check, ExternalLink, FileText, Loader2, Wrench } from 'lucide-react';

export const MaestroActivityPresentation = createContext({ variant: null });

const TOOL_LABELS = {
  ler_documento: 'Lendo documento',
  documento_ler: 'Lendo documento',
  obter_detalhes: 'Consultando detalhes',
  obter_detalhes_candidato: 'Consultando detalhes',
  consultar_detalhes: 'Consultando detalhes',
  contratacao_detalhes: 'Consultando detalhes',
  pesquisar_licitacoes: 'Pesquisando referências',
  web_pesquisar: 'Pesquisando referências',
  listar_candidatos: 'Consultando contratações',
  contratacoes_listar: 'Consultando contratações',
  invoke_subagent: 'Analisando com subagente',
  start_subagent: 'Analisando com subagente',
};

const SAFE_TARGET_KEYS = [
  'query', 'search_query', 'termo', 'busca', 'texto',
  'candidate_id', 'candidato_id', 'contratacao_id', 'pncp_id', 'numero_controle_pncp',
  'documento', 'document_id', 'arquivo', 'filename', 'nome', 'titulo', 'item', 'item_id',
];

function compactTarget(value) {
  if (typeof value === 'number' && Number.isFinite(value)) return String(value);
  if (typeof value !== 'string') return null;
  const compact = value.replace(/\s+/g, ' ').trim();
  if (!compact) return null;
  return compact.length > 84 ? `${compact.slice(0, 81)}…` : compact;
}

function targetFromValue(value) {
  const scalar = compactTarget(value);
  if (scalar) return scalar;
  if (!value || typeof value !== 'object' || Array.isArray(value)) return null;
  for (const key of ['titulo', 'nome', 'filename', 'numero', 'id']) {
    const nested = compactTarget(value[key]);
    if (nested) return nested;
  }
  return null;
}

export function activityToolLabel(part) {
  return TOOL_LABELS[part.toolName] || (part.toolName || 'Ferramenta').replaceAll('_', ' ');
}

export function activityToolTarget(part) {
  const args = part?.args;
  if (!args || typeof args !== 'object' || Array.isArray(args)) return null;
  for (const key of SAFE_TARGET_KEYS) {
    if (!(key in args)) continue;
    const target = targetFromValue(args[key]);
    if (target) return target;
  }
  return null;
}

export function activityToolSummary(part) {
  const label = activityToolLabel(part);
  const target = activityToolTarget(part);
  return target ? `${label} · ${target}` : label;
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
  const failed = part.isError === true || part.status?.type === 'incomplete';
  const threadRunning = useAuiState(state => state.thread.isRunning);
  const running = !failed && (part.isPreliminary === true || part.status?.type === 'running'
    || (threadRunning && part.result === undefined));
  const source = documentLink(part);
  const target = activityToolTarget(part);
  const StatusIcon = running ? Loader2 : failed ? Wrench : Check;
  return (
    <div className="maestro-tool-entry" data-testid={testId} data-tool-name={part.toolName}>
      <div className={`maestro-tool-row${failed ? ' is-error' : ''}`}>
        <StatusIcon size={14} className={running ? 'maestro-activity-spin' : undefined} aria-hidden="true" />
        <span className="maestro-tool-label">{activityToolLabel(part)}</span>
        {target && <span className="maestro-tool-target">· {target}</span>}
        <small>{running ? 'Em andamento' : failed ? 'Falhou' : part.result === undefined ? 'Encerrada' : 'Concluída'}</small>
      </div>
      {source && <a className="maestro-document-link" href={source.url} target="_blank" rel="noopener noreferrer">
        <FileText size={16} /> <span>{source.name}</span> <ExternalLink size={12} />
      </a>}
      {children}
    </div>
  );
}
