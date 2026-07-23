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
      className={`codex-card ${candidate.user_flag === 'applicable' ? 'border-success' : candidate.user_flag === 'unapplicable' ? 'opacity-60' : ''}`}
      style={{
        padding: '10px 14px',
        marginBottom: '8px',
        backgroundColor: isBeingEvaluated ? '#eff6ff' : undefined,
        borderColor: isBeingEvaluated ? 'var(--color-primary)' : undefined,
        boxShadow: isBeingEvaluated ? '0 0 12px rgba(99, 102, 241, 0.25)' : undefined,
        transition: 'all 0.3s ease'
      }}
    >
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: '16px' }}>
        <div style={{ flex: 1 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px', marginBottom: '4px' }}>
            {isBeingEvaluated ? (
              <span className="codex-badge" style={{ backgroundColor: 'var(--color-primary)', color: '#fff', display: 'flex', alignItems: 'center', gap: '4px', fontWeight: '600' }}>
                <Loader2 size={11} className="animate-spin" /> 🧠 SLM Avaliando...
              </span>
            ) : (
              getTierBadge()
            )}
            {candidate.potencial_aprofundamento && (
              <span
                className="codex-badge"
                style={{
                  backgroundColor: candidate.potencial_aprofundamento === 'ALTO' ? 'rgba(34, 197, 94, 0.15)' : 'rgba(234, 179, 8, 0.15)',
                  color: candidate.potencial_aprofundamento === 'ALTO' ? '#22c55e' : '#eab308',
                  fontSize: '10px'
                }}
              >
                DOC: {candidate.potencial_aprofundamento}
              </span>
            )}
            {candidate.analise_profunda_status === 'analyzed' && !isOutdated && (
              <span className="codex-badge codex-badge-match" style={{ backgroundColor: '#0284c7', color: '#fff' }}>
                🔬 Analisado
              </span>
            )}
            {isOutdated && (
              <span className="codex-badge codex-badge-parcial" style={{ backgroundColor: '#d97706', color: '#fff' }} title="O Maestro recebeu novas instruções desde a última análise deste card.">
                ⚠️ Desatualizada
              </span>
            )}
            {candidate.user_flag === 'applicable' && (
              <span className="codex-badge codex-badge-match" style={{ backgroundColor: '#16a34a', color: '#fff' }}>
                👍 Selecionado
              </span>
            )}
            {candidate.user_flag === 'unapplicable' && (
              <span className="codex-badge codex-badge-discard" style={{ backgroundColor: '#6b7280', color: '#fff' }}>
                👎 Descartado
              </span>
            )}
            <span style={{ fontFamily: 'var(--font-mono)', fontSize: '11px', color: 'var(--color-text-muted)' }}>
              Posição ES #{candidate.es_rank || '-'}
            </span>
          </div>

          <h3 style={{ fontSize: '14px', fontWeight: '600', color: 'var(--color-text)', marginBottom: '3px', lineHeight: '1.3' }}>
            {candidate.title || 'Sem título registrado'}
          </h3>

          <p style={{ fontSize: '12px', color: 'var(--color-text-secondary)', marginBottom: '6px', display: '-webkit-box', WebkitLineClamp: 2, WebkitBoxOrient: 'vertical', overflow: 'hidden' }}>
            {candidate.description || 'Sem descrição cadastrada'}
          </p>

          <div style={{ display: 'flex', flexWrap: 'wrap', gap: '14px', fontSize: '11px', color: 'var(--color-text-muted)', fontFamily: 'var(--font-mono)' }}>
            <span>🏢 {candidate.orgao_nome || 'Órgão não informado'}</span>
            <span>📍 {candidate.uf || 'BR'}</span>
            <span>💰 {formatCurrency(candidate.valor_estimado)}</span>
            <span>📅 {candidate.data_publicacao || 'Sem data'}</span>
          </div>

          {/* Deep Analysis Accordion View */}
          {analiseParsed && (
            <DeepAnalysisView
              analiseData={analiseParsed}
              isExpanded={isDeepAnalysisExpanded}
              onToggleExpand={() => setIsDeepAnalysisExpanded(!isDeepAnalysisExpanded)}
              onOpenDrawer={() => openCandidateDetail(candidate.id)}
            />
          )}
        </div>

        <div style={{ display: 'flex', flexDirection: 'column', gap: '4px' }}>
          <button
            onClick={() => startDeepAnalysis([candidate.id])}
            className="codex-pill-btn"
            style={{ padding: '4px 10px', fontSize: '11px', backgroundColor: '#6366f1', color: '#fff', display: 'flex', alignItems: 'center', gap: '4px' }}
            title="Executar análise profunda individual com o Maestro e subagentes"
          >
            <Sparkles size={12} /> {candidate.analise_profunda_status === 'analyzed' ? (isOutdated ? 'Reanalisar (⚠️)' : 'Reanalisar') : '🔬 Análise'}
          </button>

          <button
            onClick={() => flagCandidate(candidate.id, candidate.user_flag === 'applicable' ? null : 'applicable')}
            className={`codex-pill-btn ${candidate.user_flag === 'applicable' ? '' : 'codex-pill-btn-secondary'}`}
            style={{ padding: '4px 10px', fontSize: '11px' }}
            title="Marcar como relevante (Re-ordena a fila via Aprendizado Ativo)"
          >
            <ThumbsUp size={12} /> {candidate.user_flag === 'applicable' ? 'Relevante' : 'Gostei'}
          </button>

          <button
            onClick={() => flagCandidate(candidate.id, candidate.user_flag === 'unapplicable' ? null : 'unapplicable')}
            className="codex-pill-btn codex-pill-btn-secondary"
            style={{ padding: '4px 10px', fontSize: '11px', opacity: candidate.user_flag === 'unapplicable' ? 1 : 0.7 }}
            title="Marcar como irrelevante"
          >
            <ThumbsDown size={12} /> {candidate.user_flag === 'unapplicable' ? 'Irrelevante' : 'Ignorar'}
          </button>

          <button
            onClick={() => downloadCandidateFilesZip(candidate.id)}
            disabled={isDownloadingZip}
            className="codex-pill-btn codex-pill-btn-secondary"
            style={{ padding: '4px 10px', fontSize: '11px', display: 'flex', alignItems: 'center', gap: '4px' }}
            title="Baixar todos os anexos desta contratação em ZIP (download cadenciado)"
          >
            {isDownloadingZip ? <Loader2 size={11} className="animate-spin" /> : <Archive size={11} />}
            {isDownloadingZip ? 'Baixando...' : 'Arquivos (ZIP)'}
          </button>

          <button
            onClick={() => openCandidateDetail(candidate.id)}
            className="codex-pill-btn codex-pill-btn-secondary"
            style={{ padding: '4px 10px', fontSize: '11px' }}
          >
            <Eye size={12} /> Detalhes
          </button>
        </div>
      </div>
    </div>
  );
}



