import React, { useCallback, useEffect, useState } from 'react';
import { useWorkspaceStore } from '../store/workspaceStore';
import { getPncpEditalUrl, getSourceSystemUrl } from '../services/pncpUrl';
import { useDialogFocusTrap } from '../hooks/useDialogFocusTrap';
import { X, ExternalLink, FileText, Download, MessageSquare, CheckCircle2, AlertTriangle, XCircle, Clock, Archive, Loader2 } from 'lucide-react';

export function PreviewPanel({ embedded = false }) {
  const isPreviewOpen = useWorkspaceStore((state) => state.isPreviewOpen);
  const isFetchingDetail = useWorkspaceStore((state) => state.isFetchingDetail);
  const isFetchingFiles = useWorkspaceStore((state) => state.isFetchingFiles);
  const selectedCandidateDetail = useWorkspaceStore((state) => state.selectedCandidateDetail);
  const closeCandidateDetail = useWorkspaceStore((state) => state.closeCandidateDetail);
  const downloadCandidateFilesZip = useWorkspaceStore((state) => state.downloadCandidateFilesZip);
  const downloadingCandidateZipIds = useWorkspaceStore((state) => state.downloadingCandidateZipIds || []);
  const workspaceDetailPlacement = useWorkspaceStore((state) => state.workspaceDetailPlacement);
  const revealCandidate = useWorkspaceStore((state) => state.revealCandidate);
  const handleClose = useCallback(() => closeCandidateDetail(), [closeCandidateDetail]);
  const dialogRef = useDialogFocusTrap(isPreviewOpen && !embedded, handleClose);
  const [viewportWidth, setViewportWidth] = useState(() => (
    typeof window === 'undefined' ? 1440 : window.innerWidth
  ));

  useEffect(() => {
    if (!embedded) return undefined;
    const handleResize = () => setViewportWidth(window.innerWidth);
    window.addEventListener('resize', handleResize);
    return () => window.removeEventListener('resize', handleResize);
  }, [embedded]);

  useEffect(() => {
    if (!embedded || !isPreviewOpen) return undefined;
    const handleKeyDown = (event) => {
      if (event.key === 'Escape') handleClose();
    };
    document.addEventListener('keydown', handleKeyDown);
    return () => document.removeEventListener('keydown', handleKeyDown);
  }, [embedded, isPreviewOpen, handleClose]);

  if (!isPreviewOpen) return null;

  const candidate = selectedCandidateDetail?.candidate;
  const metadata = selectedCandidateDetail?.metadata;
  const arquivos = selectedCandidateDetail?.arquivos || [];
  const isDownloadingZip = candidate ? downloadingCandidateZipIds.includes(candidate.id) : false;
  const sourceSystemUrl = getSourceSystemUrl(candidate);
  const effectiveDetailPlacement = (
    embedded && workspaceDetailPlacement === 'side' && viewportWidth >= 1280
      ? 'side'
      : 'below'
  );

  const formatValorEstimado = (val, isSigiloso) => {
    if (isSigiloso || val === -1) {
      return <span style={{ color: '#d97706', fontWeight: '700' }}>Sigiloso</span>;
    }
    if (val === null || val === undefined || val === 0) {
      return <span style={{ color: '#64748b', fontStyle: 'italic' }}>Não capturado</span>;
    }
    return new Intl.NumberFormat('pt-BR', { style: 'currency', currency: 'BRL' }).format(val);
  };

  const formatValorHomologado = (val) => {
    if (val === null || val === undefined) {
      return <span style={{ color: '#64748b', fontStyle: 'italic' }}>Não capturado</span>;
    }
    if (val === 0 || val === 0.0) {
      return new Intl.NumberFormat('pt-BR', { style: 'currency', currency: 'BRL' }).format(0);
    }
    return new Intl.NumberFormat('pt-BR', { style: 'currency', currency: 'BRL' }).format(val);
  };

  const formatCurrency = (val) => {
    if (val === null || val === undefined) return 'Não capturado';
    return new Intl.NumberFormat('pt-BR', { style: 'currency', currency: 'BRL' }).format(val);
  };

  return (
    <>
      {/* Backdrop overlay (clicking outside closes the drawer) */}
      {!embedded && (
        <div
          onClick={handleClose}
          data-testid="preview-backdrop"
          className="candidate-preview-backdrop"
          style={{
            position: 'fixed',
            inset: 0,
            backgroundColor: 'rgba(15, 23, 42, 0.35)',
            backdropFilter: 'blur(2px)',
            zIndex: 999
          }}
        />
      )}

      <div
        ref={dialogRef}
        onClick={(e) => e.stopPropagation()}
        className={`candidate-preview-panel ${embedded ? 'candidate-preview-embedded' : ''} placement-${effectiveDetailPlacement}`}
        data-detail-placement={effectiveDetailPlacement}
        role="dialog"
        aria-modal={embedded ? undefined : 'true'}
        aria-labelledby="candidate-preview-title"
        tabIndex={-1}
        style={{
          position: embedded ? 'relative' : 'fixed',
          top: embedded ? undefined : 0,
          right: embedded ? undefined : 0,
          width: embedded ? '100%' : '500px',
          height: embedded ? 'auto' : '100vh',
          backgroundColor: 'var(--color-surface)',
          border: embedded ? '1px solid var(--color-border)' : undefined,
          borderLeft: '1px solid var(--color-border)',
          boxShadow: embedded ? 'none' : '-6px 0 24px rgba(0,0,0,0.12)',
          zIndex: embedded ? 'auto' : 1000,
          display: 'flex',
          flexDirection: 'column'
        }}
      >
      {/* Header */}
      <div className="candidate-preview-header" style={{ padding: '16px 20px', borderBottom: '1px solid var(--color-border)', display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
        <h3 id="candidate-preview-title" style={{ fontSize: '16px', fontWeight: '700', color: 'var(--color-text)', display: 'flex', alignItems: 'center', gap: '8px' }}>
          <FileText size={18} /> Detalhes do Edital
        </h3>
        <div className="candidate-preview-header-actions">
          {embedded && candidate?.id !== undefined && (
            <button
              type="button"
              onClick={() => revealCandidate(candidate.id)}
              className="codex-pill-btn codex-pill-btn-secondary"
            >
              Voltar ao card
            </button>
          )}
          <button onClick={handleClose} className="codex-pill-btn codex-pill-btn-secondary" style={{ padding: '4px 10px', fontSize: '12px' }}>
            <X size={14} /> Fechar
          </button>
        </div>
      </div>

      {/* Content */}
      <div className="candidate-preview-content" style={{ flex: 1, overflowY: 'auto', padding: '20px' }}>
        {isFetchingDetail ? (
          <div style={{ padding: '40px', textAlign: 'center', color: 'var(--color-text-muted)' }}>
            Carregando metadados e arquivos do PNCP...
          </div>
        ) : !candidate ? (
          <div style={{ padding: '40px', textAlign: 'center', color: 'var(--color-text-muted)' }}>
            Sem detalhes disponíveis.
          </div>
        ) : (
          <>
            {/* Title & Control Number */}
            <div style={{ marginBottom: '16px' }}>
              <div className="candidate-preview-title-row" style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '4px' }}>
                <span style={{ fontFamily: 'var(--font-mono)', fontSize: '11px', color: 'var(--color-text-muted)' }}>
                  {candidate.numero_controle_pncp}
                </span>

                {candidate.numero_controle_pncp && (
                  <a
                    href={getPncpEditalUrl(candidate)}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="codex-pill-btn"
                    style={{ display: 'inline-flex', alignItems: 'center', gap: '4px', padding: '3px 10px', fontSize: '11px', backgroundColor: '#0056b3', color: '#ffffff', textDecoration: 'none', fontFamily: "'Raleway', sans-serif", fontWeight: '700' }}
                  >
                    <ExternalLink size={12} /> Ver Edital no PNCP
                  </a>
                )}
                {sourceSystemUrl && (
                  <a
                    href={sourceSystemUrl}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="codex-pill-btn codex-pill-btn-secondary"
                    style={{ display: 'inline-flex', alignItems: 'center', gap: '4px', padding: '3px 10px', fontSize: '11px', textDecoration: 'none' }}
                  >
                    <ExternalLink size={12} /> Sistema de origem
                  </a>
                )}
              </div>
              <h2 style={{ fontSize: '16px', fontWeight: '700', color: 'var(--color-text)', marginTop: '4px', marginBottom: '8px', fontFamily: "'Raleway', sans-serif" }}>
                {candidate.title || 'Sem título'}
              </h2>
              <p style={{ fontSize: '14px', color: 'var(--color-text-secondary)', lineHeight: '1.5', fontFamily: "'Raleway', sans-serif" }}>
                {candidate.description || 'Sem descrição cadastrada'}
              </p>
            </div>

            {/* General Info Card */}
            <div className="codex-card" style={{ marginBottom: '16px', backgroundColor: 'var(--color-surface-subtle)' }}>
              <h4 style={{ fontSize: '12px', fontWeight: '700', textTransform: 'uppercase', fontFamily: "'Raleway', sans-serif", color: 'var(--color-text-muted)', marginBottom: '8px' }}>
                Informações da Compra
              </h4>
              <div className="candidate-preview-info-grid" style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '8px', fontSize: '13px', fontFamily: "'Raleway', sans-serif" }}>
                <div><strong>Órgão:</strong> {candidate.orgao_nome}</div>
                <div><strong>UF:</strong> {candidate.uf}</div>
                <div><strong>Valor Estimado:</strong> {formatValorEstimado(candidate.valor_estimado, candidate.sigiloso)}</div>
                <div><strong>Valor Homologado:</strong> {formatValorHomologado(candidate.valor_homologado)}</div>
                <div><strong>Data:</strong> {candidate.data_publicacao}</div>
              </div>
            </div>



            {/* Items Table */}
            {metadata && metadata.itens && metadata.itens.length > 0 && (
              <div style={{ marginBottom: '16px' }}>
                <h4 style={{ fontSize: '13px', fontWeight: '700', color: 'var(--color-text)', marginBottom: '8px', fontFamily: "'Raleway', sans-serif" }}>
                  Itens da Contratação ({metadata.itens.length})
                </h4>
                <div style={{ border: '1px solid var(--color-border)', borderRadius: 'var(--radius-sm)', overflow: 'hidden', fontSize: '12px' }}>
                  {metadata.itens.slice(0, 10).map((item, idx) => (
                    <div key={idx} style={{ padding: '8px 12px', borderBottom: '1px solid var(--color-border)', backgroundColor: idx % 2 === 0 ? 'var(--color-surface)' : 'var(--color-surface-subtle)' }}>
                      <div style={{ fontWeight: '600', color: 'var(--color-text)' }}>{item.descricao || `Item ${idx+1}`}</div>
                      <div className="candidate-preview-item-meta" style={{ display: 'flex', gap: '12px', color: 'var(--color-text-muted)', fontFamily: 'var(--font-mono)', marginTop: '2px' }}>
                        <span>Qtd: {item.quantidade || '-'}</span>
                        <span>Unitário: {formatCurrency(item.valorUnitarioEstimado)}</span>
                        <span>Total: {formatCurrency(item.valorTotal)}</span>
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {/* Attached Files List */}
            <div style={{ marginBottom: '16px' }}>
              <div className="candidate-preview-files-header" style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '8px' }}>
                <h4 style={{ fontSize: '13px', fontWeight: '700', color: 'var(--color-text)' }}>
                  📎 Anexos e Documentos ({arquivos.length})
                </h4>
                {arquivos.length > 0 && candidate && (
                  <button
                    onClick={() => downloadCandidateFilesZip(candidate.id)}
                    disabled={isDownloadingZip}
                    className="codex-pill-btn codex-pill-btn-secondary"
                    style={{ padding: '3px 8px', fontSize: '11px', display: 'flex', alignItems: 'center', gap: '4px' }}
                    title="Baixar todos os anexos desta contratação em arquivo ZIP"
                  >
                    {isDownloadingZip ? <Loader2 size={11} className="animate-spin" /> : <Archive size={11} />}
                    {isDownloadingZip ? 'Baixando...' : 'Baixar Todos (ZIP)'}
                  </button>
                )}
              </div>
              {isFetchingFiles ? (
                <p style={{ fontSize: '12px', color: 'var(--color-text-muted)' }}>
                  Carregando anexos do PNCP...
                </p>
              ) : arquivos.length === 0 ? (
                <p style={{ fontSize: '12px', color: 'var(--color-text-muted)' }}>Nenhum anexo listado no PNCP.</p>
              ) : (
                <div style={{ display: 'flex', flexDirection: 'column', gap: '6px' }}>
                  {arquivos.map((file) => (
                    <div key={file.id} className="candidate-preview-file-row" style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', padding: '8px 12px', border: '1px solid var(--color-border)', borderRadius: 'var(--radius-sm)', fontSize: '12px' }}>
                      <span className="candidate-preview-file-name" style={{ fontWeight: '500', color: 'var(--color-text)', whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis', maxWidth: '300px' }}>
                        {file.titulo || file.tipo_documento_nome || `Arquivo ${file.id}`}
                      </span>
                      {file.url && (
                        <a href={file.url} target="_blank" rel="noreferrer" className="codex-pill-btn codex-pill-btn-secondary" style={{ padding: '2px 8px', fontSize: '11px', textDecoration: 'none' }}>
                          <Download size={11} /> Baixar
                        </a>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </div>
          </>
        )}
      </div>
    </div>
  </>
  );
}
