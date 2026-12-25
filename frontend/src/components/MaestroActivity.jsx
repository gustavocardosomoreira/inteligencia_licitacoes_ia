// Presentation for the Maestro visual trial. No runtime ownership.
import React, { createContext } from 'react';
import { useAuiState } from '@assistant-ui/react';
import { Check, ExternalLink, FileText, Loader2, Wrench } from 'lucide-react';

export const MaestroActivityPresentation = createContext({ compact: false });

const TOOL_LABELS = {
  interface_navegar: 'Navegando no acervo',
  ler_documento: 'Lendo documento',
  documento_ler: 'Lendo documento',
  obter_detalhes: 'Consultando contratação',
  obter_detalhes_candidato: 'Consultando contratação',
  consultar_detalhes: 'Consultando contratação',
  contratacao_detalhes: 'Consultando contratação',
  pesquisar_licitacoes: 'Pesquisando referências',
  web_pesquisar: 'Pesquisando referências',
  buscar_pncp: 'Buscando contratações',
  buscar_evidencias_preco: 'Buscando preços',
  listar_candidatos: 'Consultando contratações',
  contratacoes_listar: 'Consultando contratações',
  listar_fontes_referenciais: 'Consultando fontes',
  ler_fonte_referencial: 'Lendo referência',
  consultar_pesquisa_precos: 'Consultando preços',
  precos_salvar: 'Registrando preço e avaliação',
  precos_observacao_salvar: 'Registrando preço',
  precos_observacao_excluir_registro_indevido: 'Excluindo registro indevido',
  precos_comparabilidade_registrar: 'Registrando comparabilidade',
  precos_base_transformar: 'Transformando base do preço',
  salvar_analise: 'Salvando análise',
  gerar_relatorio_art23: 'Gerando relatório',
  invoke_subagent: 'Analisando com subagente',
  start_subagent: 'Analisando com subagente',
};

const DOCUMENT_TOOLS = new Set(['ler_documento', 'documento_ler']);
const DETAIL_TOOLS = new Set(['obter_detalhes', 'obter_detalhes_candidato', 'consultar_detalhes', 'contratacao_detalhes']);
const SEARCH_TOOLS = new Set(['buscar_pncp', 'buscar_evidencias_preco', 'pesquisar_licitacoes', 'web_pesquisar']);

function publicText(value) {
  if (typeof value !== 'string') return null;
  const text = value.replace(/\s+/g, ' ').trim();
  if (!text || /(?:https?:\/\/|[\\/]|(?:token|secret|password|api[_-]?key)\s*[:=]|\bBearer\s)/i.test(text)) return null;
  return text;
}

function publicFilename(value) {
  const text = publicText(value);
  return text && /\.(?:pdf|docx?|xlsx?|odt|ods|txt|csv|pptx?)$/i.test(text) ? text : null;
}

export function activityToolLabel(part) {
  if (part.toolName === 'interface_navegar' && part.args?.destino?.acao === 'propor_revisao_referencial') return 'Propondo revisão do referencial';
  return TOOL_LABELS[part.toolName] || 'Executando ferramenta';
}

export function activityToolTarget(part) {
  const args = part?.args;
  if (!args || typeof args !== 'object' || Array.isArray(args)) return null;
  // assistant-ui can expose a best-effort parse of an unfinished argument stream.
  // Wait for valid JSON before projecting any public target.
  if (typeof part.argsText === 'string') {
    try {
      JSON.parse(part.argsText);
    } catch {
      return null;
    }
  }
  if (DOCUMENT_TOOLS.has(part.toolName)) {
    const file = args.arquivo;
    return publicFilename(typeof file === 'object' && file !== null ? file.filename ?? file.nome : file)
      ?? publicFilename(args.filename);
  }
  if (DETAIL_TOOLS.has(part.toolName)) {
    const value = args.candidate_id ?? args.candidato_id ?? args.contratacao_id;
    if ((typeof value === 'number' || typeof value === 'string') && /^\d+$/.test(String(value))) return String(value);
    const pncp = args.numero_controle_pncp;
    return typeof pncp === 'string' && /^\d{14}-\d-\d+\/\d{4}$/.test(pncp) ? pncp : null;
  }
  if (SEARCH_TOOLS.has(part.toolName)) return publicText(args.query ?? args.search_query ?? args.termo);
  return null;
}

export function activityToolSummary(part) {
  const label = activityToolLabel(part);
  const target = activityToolTarget(part);
  if (!target) return label;
  if (DOCUMENT_TOOLS.has(part.toolName)) return `Lendo “${target}”`;
  if (SEARCH_TOOLS.has(part.toolName)) return `Buscando “${target}”`;
  return `${label} ${target}`;
}

export function isActivityToolRunning(part, turnRunning) {
  return Boolean(turnRunning && !part.isError && part.status?.type !== 'incomplete'
    && (part.isPreliminary === true || part.result === undefined));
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

export function navigationDeliveryLabel(part) {
  if (part.toolName !== 'interface_navegar') return null;
  let value = part.result;
  if (typeof value === 'string') {
    try { value = JSON.parse(value); } catch { return null; }
  }
  return { aplicada: 'Aplicada', emitida: 'Emitida — aplicação não confirmada',
    indisponivel: 'Indisponível' }[value?.dados?.entrega] || null;
}

export function ActivityToolRow({ part, children, testId = 'run-tool-call' }) {
  const failed = part.isError === true || part.status?.type === 'incomplete';
  const threadRunning = useAuiState(state => state.thread.isRunning);
  const running = isActivityToolRunning(part, threadRunning);
  const source = documentLink(part);
  const target = activityToolTarget(part);
  const StatusIcon = running ? Loader2 : failed ? Wrench : Check;
  return (
    <div className="maestro-tool-entry" data-testid={testId} data-tool-name={part.toolName}>
      <div className={`maestro-tool-row${failed ? ' is-error' : ''}`}>
        <StatusIcon size={14} className={running ? 'maestro-activity-spin' : undefined} aria-hidden="true" />
        <span className="maestro-tool-label">{activityToolLabel(part)}</span>
        {target && <span className="maestro-tool-target">· {target}</span>}
        <small>{running ? 'Em andamento' : failed ? 'Falhou' : part.result === undefined ? 'Encerrada' : navigationDeliveryLabel(part) || 'Concluída'}</small>
      </div>
      {source && <a className="maestro-document-link" href={source.url} target="_blank" rel="noopener noreferrer">
        <FileText size={16} /> <span>{source.name}</span> <ExternalLink size={12} />
      </a>}
      {children}
    </div>
  );
}
