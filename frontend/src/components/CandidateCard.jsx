import React from 'react';
import { ThumbsUp, ThumbsDown, Eye, FileText, CheckCircle2, AlertTriangle, XCircle, Clock, Loader2, Cpu, Archive, Sparkles } from 'lucide-react';
import { useWorkspaceStore } from '../store/workspaceStore';
import { DeepAnalysisView } from './DeepAnalysisView';


export function CandidateCard({ candidate }) {
  const flagCandidate = useWorkspaceStore((state) => state.flagCandidate);
  const openCandidateDetail = useWorkspaceStore((state) => state.openCandidateDetail);
  const evaluatingCandidateIds = useWorkspaceStore((state) => state.evaluatingCandidateIds || []);
  const downloadCandidateFilesZip = useWorkspaceStore((state) => state.downloadCandidateFilesZip);
  const downloadingCandidateZipIds = useWorkspaceStore((state) => state.downloadingCandidateZipIds || []);

  const isBeingEvaluated = evaluatingCandidateIds.includes(candidate.id) || candidate.is_evaluating;
  const isDownloadingZip = downloadingCandidateZipIds.includes(candidate.id);

  const formatCurrency = (val) => {
    if (val === null || val === undefined) return 'Não informado';
    return new Intl.NumberFormat('pt-BR', { style: 'currency', currency: 'BRL' }).format(val);
  };

  const getTierBadge = () => {
    const tier = candidate.triagem_resultado || candidate.slm_tier;
    switch (tier) {
      case 'MATCH':
      case 'COMPLETO':
        return (
          <span className="codex-badge codex-badge-match">
            <CheckCircle2 size={12} /> {tier}
          </span>
        );
      case 'PARCIAL':
        return (
          <span className="codex-badge codex-badge-parcial">
            <AlertTriangle size={12} /> PARCIAL
          </span>
        );
      case 'DISCARD':
        return (
          <span className="codex-badge codex-badge-discard">
            <XCircle size={12} /> DISCARD
          </span>
        );
      default:
        return (
          <span className="codex-badge codex-badge-neutral">
            <Clock size={12} /> PENDENTE
          </span>
        );
    }
  };

  const [isDeepAnalysisExpanded, setIsDeepAnalysisExpanded] = React.useState(false);

  let analiseParsed = null;
  if (candidate.analise_profunda_json) {
    try {
      analiseParsed = typeof candidate.analise_profunda_json === 'string'
        ? JSON.parse(candidate.analise_profunda_json)
        : candidate.analise_profunda_json;
    } catch (e) {
      console.error("Erro ao fazer parse do analise_profunda_json:", e);
    }
  }

  const startDeepAnalysis = useWorkspaceStore((state) => state.startDeepAnalysis);
  const currentWorkspace = useWorkspaceStore((state) => state.currentWorkspace);

  const isOutdated = currentWorkspace?.maestro_instructions_updated_at && candidate.analise_profunda_updated_at
    ? new Date(candidate.analise_profunda_updated_at) < new Date(currentWorkspace.maestro_instructions_updated_at)
    : false;

  return (
    <div
      className={`pncp-row ${candidate.user_flag === 'applicable' ? 'border-success' : candidate.user_flag === 'unapplicable' ? 'opacity-60' : ''}`}
      style={{
        backgroundColor: isBeingEvaluated ? 'var(--color-primary-subtle)' : undefined,
        borderColor: isBeingEvaluated ? 'var(--color-primary)' : undefined,
      }}
    >
      <div className="pncp-row-header">
        <div className="pncp-row-body">
          {/* Top Line: Badges & Rank */}
          <div style={{ display: 'flex', alignItems: 'center', gap: '6px', marginBottom: '2px', flexWrap: 'wrap' }}>
            {isBeingEvaluated ? (
              <span className="codex-badge" style={{ backgroundColor: 'var(--color-primary)', color: '#fff' }}>
                <Loader2 size={10} className="animate-spin" /> SLM Avaliando...
              </span>
            ) : (
              getTierBadge()
            )}
            {candidate.potencial_aprofundamento && (
              <span
                className="codex-badge"
                style={{
                  backgroundColor: candidate.potencial_aprofundamento === 'ALTO' ? 'rgba(34, 197, 94, 0.12)' : 'rgba(234, 179, 8, 0.12)',
                  color: candidate.potencial_aprofundamento === 'ALTO' ? '#15803d' : '#b45309',
                  border: '1px solid currentColor'
                }}
              >
                DOC: {candidate.potencial_aprofundamento}
              </span>
            )}
            {candidate.analise_profunda_status === 'analyzed' && !isOutdated && (
              <span className="codex-badge codex-badge-match" style={{ backgroundColor: '#0284c7', color: '#fff', border: 'none' }}>
                🔬 Analisado
              </span>
            )}
            {isOutdated && (
              <span className="codex-badge codex-badge-parcial" style={{ backgroundColor: '#d97706', color: '#fff', border: 'none' }} title="O Maestro recebeu novas instruções desde a última análise deste card.">
                ⚠️ Desatualizada
              </span>
            )}
            {candidate.user_flag === 'applicable' && (
              <span className="codex-badge codex-badge-match">
                👍 Relevante
              </span>
            )}
            {candidate.user_flag === 'unapplicable' && (
              <span className="codex-badge codex-badge-discard">
                👎 Irrelevante
              </span>
            )}
            <span style={{ fontFamily: 'var(--font-mono)', fontSize: '10px', color: 'var(--color-text-muted)', marginLeft: 'auto' }}>
              ES #{candidate.es_rank || '-'}
            </span>
          </div>

          {/* Title */}
          <h3 className="pncp-row-title" title={candidate.title}>
            {candidate.title || 'Sem título registrado'}
          </h3>

          {/* Description */}
          <p className="pncp-row-description">
            {candidate.description || 'Sem descrição cadastrada'}
          </p>

          {/* Metadata Grid */}
          <div className="pncp-meta-grid">
            <span className="pncp-meta-item">🏢 {candidate.orgao_nome || 'Órgão não informado'}</span>
            <span className="pncp-meta-item">📍 {candidate.uf || 'BR'}</span>
            <span className="pncp-meta-item" style={{ fontWeight: '600', color: 'var(--color-text)' }}>💰 {formatCurrency(candidate.valor_estimado)}</span>
            <span className="pncp-meta-item">📅 {candidate.data_publicacao || 'Sem data'}</span>
          </div>
        </div>

        {/* Action Buttons Horizontal Toolbar */}
        <div className="pncp-actions">
          <button
            onClick={() => startDeepAnalysis([candidate.id])}
            className="codex-pill-btn"
            style={{ padding: '3px 8px', fontSize: '11px' }}
            title="Executar análise profunda individual com o Maestro e subagentes"
          >
            <Sparkles size={11} /> {candidate.analise_profunda_status === 'analyzed' ? (isOutdated ? 'Reanalisar (⚠️)' : 'Reanalisar') : 'Análise'}
          </button>

          <button
            onClick={() => flagCandidate(candidate.id, candidate.user_flag === 'applicable' ? null : 'applicable')}
            className={`codex-pill-btn ${candidate.user_flag === 'applicable' ? '' : 'codex-pill-btn-secondary'}`}
            style={{ padding: '3px 8px', fontSize: '11px' }}
            title="Marcar como relevante"
          >
            <ThumbsUp size={11} />
          </button>

          <button
            onClick={() => flagCandidate(candidate.id, candidate.user_flag === 'unapplicable' ? null : 'unapplicable')}
            className="codex-pill-btn codex-pill-btn-secondary"
            style={{ padding: '3px 8px', fontSize: '11px', opacity: candidate.user_flag === 'unapplicable' ? 1 : 0.7 }}
            title="Marcar como irrelevante"
          >
            <ThumbsDown size={11} />
          </button>

          <button
            onClick={() => downloadCandidateFilesZip(candidate.id)}
            disabled={isDownloadingZip}
            className="codex-pill-btn codex-pill-btn-secondary"
            style={{ padding: '3px 8px', fontSize: '11px' }}
            title="Baixar arquivos em ZIP"
          >
            {isDownloadingZip ? <Loader2 size={11} className="animate-spin" /> : <Archive size={11} />}
          </button>

          <button
            onClick={() => openCandidateDetail(candidate.id)}
            className="codex-pill-btn codex-pill-btn-secondary"
            style={{ padding: '3px 8px', fontSize: '11px' }}
            title="Ver Detalhes do Edital"
          >
            <Eye size={11} /> Detalhes
          </button>
        </div>
      </div>

      {/* Deep Analysis Accordion View */}
      {analiseParsed && (
        <div style={{ marginTop: '6px', paddingTop: '6px', borderTop: '1px dashed var(--color-border)' }}>
          <DeepAnalysisView
            analiseData={analiseParsed}
            isExpanded={isDeepAnalysisExpanded}
            onToggleExpand={() => setIsDeepAnalysisExpanded(!isDeepAnalysisExpanded)}
            onOpenDrawer={() => openCandidateDetail(candidate.id)}
          />
        </div>
      )}
    </div>
  );
}



