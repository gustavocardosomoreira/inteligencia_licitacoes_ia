import React, { useEffect, useRef, useState } from 'react';
import { ChevronRight, ExternalLink, Loader2, RotateCcw } from 'lucide-react';
import { useWorkspaceStore } from '../store/workspaceStore';
import { getPncpAtaUrl, getSourceSystemUrl } from '../services/pncpUrl';
import { CandidateFavoriteButton } from './CandidateFavoriteButton';
import { CandidateSelectionButton } from './CandidateSelectionButton';
import { CardActionsMenu } from './CandidateCard';
import styles from './CandidateCard.module.css';
import ataStyles from './AtaCard.module.css';

function formatDate(value) {
  if (!value) return 'Não informada';
  const datePart = String(value).split('T')[0];
  const parts = datePart.split('-');
  return parts.length === 3 ? `${parts[2]}/${parts[1]}/${parts[0]}` : value;
}

function adhesionLabel(value) {
  if (value === true) return 'Sim';
  if (value === false) return 'Não';
  return 'Não informado';
}

function stateLabel(state) {
  return ({
    fresh: 'Atualizado',
    stale: 'Cache disponível',
    failed: 'Falha localizada',
    empty: 'Sem arquivos',
    not_available: 'Ainda não disponível',
    unattempted: 'Ainda não consultado',
  })[state] || state || 'Estado desconhecido';
}

export function AtaCard({ ata, appearance = 'clean', detailPlacement = 'below' }) {
  const expandedAtaPncpId = useWorkspaceStore((state) => state.expandedAtaPncpId);
  const setExpandedAta = useWorkspaceStore((state) => state.setExpandedAta);
  const ataFilesByKey = useWorkspaceStore((state) => state.ataFilesByKey);
  const isFetchingAtaFiles = useWorkspaceStore((state) => state.isFetchingAtaFiles);
  const pendingNavigation = useWorkspaceStore((state) => state.pendingNavigation);
  const navigateToParent = useWorkspaceStore((state) => state.navigateToParent);
  const retryParentNavigation = useWorkspaceStore((state) => state.retryParentNavigation);
  const currentWorkspace = useWorkspaceStore((state) => state.currentWorkspace);
  const toggleCandidateSelection = useWorkspaceStore((state) => state.toggleCandidateSelection);
  const candidateSelectionByWorkspace = useWorkspaceStore((state) => state.candidateSelectionByWorkspace);
  const [viewportWidth, setViewportWidth] = useState(() => (
    typeof window === 'undefined' ? 1440 : window.innerWidth
  ));
  const longPressTimerRef = useRef(null);
  const longPressStartRef = useRef(null);
  const longPressTriggeredRef = useRef(false);

  useEffect(() => {
    const handleResize = () => setViewportWidth(window.innerWidth);
    window.addEventListener('resize', handleResize);
    return () => window.removeEventListener('resize', handleResize);
  }, []);

  useEffect(() => () => {
    if (longPressTimerRef.current) window.clearTimeout(longPressTimerRef.current);
  }, []);

  const key = `${ata.candidate_id}:${ata.ata_pncp_id}`;
  const filesPage = ataFilesByKey[key];
  const isExpanded = expandedAtaPncpId === ata.ata_pncp_id;
  const effectiveDetailPlacement = detailPlacement === 'side' && viewportWidth >= 1280 ? 'side' : 'below';
  const nav = pendingNavigation?.candidateId === ata.candidate_id ? pendingNavigation : null;
  const pncpUrl = getPncpAtaUrl(ata);
  const sourceUrl = getSourceSystemUrl(ata);
  const detailId = `ata-detail-${ata.ata_pncp_id.replace(/[^a-zA-Z0-9_-]/g, '-')}`;
  const canonicalCandidateTitle = ata.parent_summary?.title
    || ata.numero_controle_pncp
    || `Contratação ${ata.candidate_id}`;
  const isMultiSelected = Boolean(
    currentWorkspace?.id !== null
    && currentWorkspace?.id !== undefined
    && (candidateSelectionByWorkspace?.[String(currentWorkspace.id)] || [])
      .some((entry) => entry.candidateId === String(ata.candidate_id))
  );
  const toggleWorkspaceSelection = (event) => {
    event?.stopPropagation?.();
    event?.preventDefault?.();
    toggleCandidateSelection(currentWorkspace?.id, {
      candidateId: ata.candidate_id,
      title: canonicalCandidateTitle,
    });
  };
  const clearLongPress = ({ preserveTriggered = false } = {}) => {
    if (longPressTimerRef.current) window.clearTimeout(longPressTimerRef.current);
    longPressTimerRef.current = null;
    longPressStartRef.current = null;
    if (!preserveTriggered) longPressTriggeredRef.current = false;
  };
  const handleSelectionPointerDown = (event) => {
    if (event.pointerType !== 'touch') return;
    if (event.target.closest('button, a, input, select, textarea, [role="button"]')) return;
    clearLongPress();
    longPressStartRef.current = { x: event.clientX, y: event.clientY };
    longPressTimerRef.current = window.setTimeout(() => {
      if (!longPressStartRef.current) return;
      longPressTimerRef.current = null;
      longPressTriggeredRef.current = true;
      toggleCandidateSelection(currentWorkspace?.id, {
        candidateId: ata.candidate_id,
        title: canonicalCandidateTitle,
      });
    }, 520);
  };
  const handleSelectionPointerMove = (event) => {
    if (!longPressStartRef.current) return;
    const dx = event.clientX - longPressStartRef.current.x;
    const dy = event.clientY - longPressStartRef.current.y;
    if (Math.hypot(dx, dy) > 10) clearLongPress();
  };
  const handleSummaryActivate = (event) => {
    if (longPressTriggeredRef.current) {
      longPressTriggeredRef.current = false;
      event.stopPropagation();
      event.preventDefault();
      return;
    }
    if (event.target.closest('button, a, input, select, textarea, [role="button"]')) return;
    if (event.ctrlKey || event.metaKey) {
      toggleWorkspaceSelection(event);
      return;
    }
    setExpandedAta(ata.candidate_id, ata.ata_pncp_id);
  };

  return (
    <article
      className={`pncp-row candidate-card ata-card workspace-browser-card appearance-${appearance} ${styles.card} ${styles[appearance]} ${ataStyles.card} ${isMultiSelected ? 'is-multiselected' : ''} ${isExpanded && effectiveDetailPlacement === 'side' ? 'has-detail-side' : ''}`}
      data-testid="ata-card"
      data-appearance={appearance}
      data-detail-state={isExpanded ? 'open' : 'idle'}
      data-detail-placement={effectiveDetailPlacement}
      data-ata-pncp-id={ata.ata_pncp_id}
      data-candidate-id={ata.candidate_id}
      data-multiselected={isMultiSelected ? 'true' : 'false'}
    >
      <div
        className={`candidate-card-layout workspace-browser-summary ${styles.summary}`}
        onClick={handleSummaryActivate}
        onPointerDown={handleSelectionPointerDown}
        onPointerMove={handleSelectionPointerMove}
        onPointerUp={() => clearLongPress({ preserveTriggered: true })}
        onPointerCancel={() => clearLongPress()}
        onPointerLeave={() => clearLongPress()}
      >
        <div className={`candidate-card-copy ${styles.copy}`}>
          <div className={`candidate-title-row ${styles.titleRow}`}>
            <button
              type="button"
              className={`workspace-browser-title-button ${styles.titleButton}`}
              onClick={(event) => {
                if (longPressTriggeredRef.current) {
                  longPressTriggeredRef.current = false;
                  event.stopPropagation();
                  event.preventDefault();
                  return;
                }
                if (event.ctrlKey || event.metaKey) {
                  toggleWorkspaceSelection(event);
                  return;
                }
                setExpandedAta(ata.candidate_id, ata.ata_pncp_id);
              }}
              aria-expanded={isExpanded}
              aria-controls={detailId}
            >
              {ata.numero_ata || `Ata ${ata.ata_pncp_id}`}
            </button>
          </div>
          <div className={`candidate-card-meta-row ${styles.metaRow}`}>
            <span><strong>Id ata PNCP:</strong> {ata.ata_pncp_id}</span>
          </div>
          <div className={`candidate-card-meta-row ${styles.metaRow}`}>
            <span><strong>Última Atualização:</strong> {formatDate(ata.data_atualizacao)}</span>
          </div>
          <div className={`candidate-card-meta-row ${styles.metaRow}`}>
            <span><strong>Modalidade da Contratação:</strong> {ata.modalidade || 'Não informada'}</span>
          </div>
          <div className={`candidate-card-meta-row ${styles.metaRow}`}>
            <span><strong>Órgão:</strong> {ata.orgao_nome || 'Não informado'}</span>
            <span><strong>Local:</strong> {ata.local || 'Não informado'}</span>
          </div>
          <div className={`candidate-card-meta-row ${styles.metaRow}`}>
            <span><strong>Permite Adesão:</strong> {adhesionLabel(ata.permite_adesao)}</span>
          </div>
          <div className={styles.mobileSummary}>
            <div>{[ata.modalidade || 'Modalidade não informada', ata.orgao_nome || 'Não informado', ata.local || 'Não informado', formatDate(ata.data_atualizacao)].join(' · ')}</div>
          </div>
          <div className={`candidate-object ${styles.object}`}>
            <strong>Objeto:</strong> {ata.objeto || 'Objeto não informado.'}
          </div>
        </div>

        <div className={`candidate-card-actions ${styles.actions}`}>
          <div className={styles.desktopFavorite}><CandidateFavoriteButton candidateId={ata.candidate_id} /></div>
          <CardActionsMenu>
            <div className={styles.mobileMenuActions}>
              <CandidateFavoriteButton candidateId={ata.candidate_id} />
              <button type="button" onClick={() => setExpandedAta(ata.candidate_id, ata.ata_pncp_id)}
                aria-expanded={isExpanded} aria-controls={detailId}>Detalhes &amp; Arquivos</button>
            </div>
            <CandidateSelectionButton candidateId={ata.candidate_id} candidateTitle={canonicalCandidateTitle} />
            {pncpUrl && <a href={pncpUrl} target="_blank" rel="noopener noreferrer">
              Abrir no PNCP <ExternalLink size={12} aria-hidden="true" />
            </a>}
            {sourceUrl && <a href={sourceUrl} target="_blank" rel="noopener noreferrer">
              Sistema de origem <ExternalLink size={12} aria-hidden="true" />
            </a>}
            <div className={styles.assessment}>
              <span className={`workspace-resource-state state-${ata.resource_state || 'unknown'}`}>
                {stateLabel(ata.resource_state)}
              </span>
              <div><strong>Id ata PNCP:</strong> {ata.ata_pncp_id}</div>
              <div><strong>Permite Adesão:</strong> {adhesionLabel(ata.permite_adesao)}</div>
            </div>
          </CardActionsMenu>
          <button type="button" className={styles.detailsButton}
            onClick={() => setExpandedAta(ata.candidate_id, ata.ata_pncp_id)}
            aria-label="Detalhes & Arquivos" title="Detalhes & Arquivos"
            aria-expanded={isExpanded} aria-controls={detailId}>
            <ChevronRight size={18} strokeWidth={3} aria-hidden="true" />
          </button>
        </div>
      </div>

      {isExpanded && (
        <div
          id={detailId}
          className={`workspace-browser-detail detail-${effectiveDetailPlacement}`}
        >
          <button
            type="button"
            className="ata-linked-procurement"
            onClick={() => navigateToParent(ata.candidate_id)}
            aria-busy={nav?.status === 'preparing' ? 'true' : undefined}
          >
            <b>Contratação vinculada:</b>
            <span>
              {ata.parent_summary?.title || ata.numero_controle_pncp}
              {' · Id PNCP: '}{ata.numero_controle_pncp}
            </span>
            <span aria-hidden="true">→</span>
          </button>

          {nav?.status === 'preparing' && (
            <div className="ata-parent-status" role="status">
              <Loader2 size={13} className="animate-spin" /> Preparando contratação…
            </div>
          )}
          {nav?.status === 'failed' && (
            <div className="ata-parent-status failed" role="status">
              <span>Não foi possível carregar a contratação: {nav.reason}.</span>
              {nav.retryable && (
                <button type="button" onClick={retryParentNavigation}>
                  <RotateCcw size={12} /> Tentar novamente
                </button>
              )}
            </div>
          )}

          <div className="ata-files" aria-live="polite">
            {isFetchingAtaFiles && !filesPage ? (
              <div className="workspace-detail-loading"><Loader2 size={14} className="animate-spin" /> Carregando arquivos…</div>
            ) : filesPage?.state === 'failed' ? (
              <div className="workspace-detail-error" role="status">
                Não foi possível carregar os arquivos desta ata.
              </div>
            ) : (filesPage?.files || []).length === 0 ? (
              <div className="workspace-detail-empty">
                {filesPage ? 'Nenhum arquivo informado para esta ata.' : 'Arquivos ainda não carregados.'}
              </div>
            ) : (
              (filesPage.files || []).map((file) => (
                <div className="document-row" key={file.id}>
                  <span className="file-icon">PDF</span>
                  <span className="document-copy">
                    <b>{file.titulo || file.nome || `Arquivo ${file.id}`}</b>
                    <small>{file.tipo_documento_nome || 'Documento da ata'}</small>
                  </span>
                  {file.url && (
                    <a className="doc-action" href={file.url} target="_blank" rel="noopener noreferrer">
                      Abrir
                    </a>
                  )}
                </div>
              ))
            )}
          </div>
        </div>
      )}
    </article>
  );
}
