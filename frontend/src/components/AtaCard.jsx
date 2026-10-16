import React, { useEffect, useRef, useState } from 'react';
import { ExternalLink, FileText, Loader2, RotateCcw } from 'lucide-react';
import { useWorkspaceStore } from '../store/workspaceStore';
import { getPncpAtaUrl, getSourceSystemUrl } from '../services/pncpUrl';
import { CandidateFavoriteButton } from './CandidateFavoriteButton';
import { CandidateSelectionButton } from './CandidateSelectionButton';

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
    if (!(event.ctrlKey || event.metaKey)) return;
    if (event.target.closest('button, a, input, select, textarea, [role="button"]')) return;
    toggleWorkspaceSelection(event);
  };

  return (
    <article
      className={`pncp-row candidate-card ata-card workspace-browser-card appearance-${appearance} ${isMultiSelected ? 'is-multiselected' : ''} ${isExpanded && effectiveDetailPlacement === 'side' ? 'has-detail-side' : ''}`}
      data-testid="ata-card"
      data-detail-placement={effectiveDetailPlacement}
      data-ata-pncp-id={ata.ata_pncp_id}
      data-candidate-id={ata.candidate_id}
      data-multiselected={isMultiSelected ? 'true' : 'false'}
      style={{ fontFamily: "'Raleway', sans-serif" }}
    >
      <div
        className="candidate-card-layout workspace-browser-summary"
        onClick={handleSummaryActivate}
        onPointerDown={handleSelectionPointerDown}
        onPointerMove={handleSelectionPointerMove}
        onPointerUp={() => clearLongPress({ preserveTriggered: true })}
        onPointerCancel={() => clearLongPress()}
        onPointerLeave={() => clearLongPress()}
      >
        <div className="candidate-card-copy">
          <div className="candidate-title-row">
            <button
              type="button"
              className="workspace-browser-title-button"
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
          <div className="candidate-card-meta-row">
            <span><strong>Id ata PNCP:</strong> {ata.ata_pncp_id}</span>
          </div>
          <div className="candidate-card-meta-row">
            <span><strong>Última Atualização:</strong> {formatDate(ata.data_atualizacao)}</span>
          </div>
          <div className="candidate-card-meta-row">
            <span><strong>Órgão:</strong> {ata.orgao_nome || 'Não informado'}</span>
            <span><strong>Local:</strong> {ata.local || 'Não informado'}</span>
          </div>
          <div className="candidate-card-meta-row">
            <span><strong>Permite Adesão:</strong> {adhesionLabel(ata.permite_adesao)}</span>
          </div>
          <div className="candidate-object">
            <strong>Objeto:</strong> {ata.objeto || 'Objeto não informado.'}
          </div>
        </div>

        <div className="candidate-card-actions workspace-browser-card-actions">
          <CandidateSelectionButton candidateId={ata.candidate_id} candidateTitle={canonicalCandidateTitle} />
          <CandidateFavoriteButton candidateId={ata.candidate_id} />
          <span className={`workspace-resource-state state-${ata.resource_state || 'unknown'}`}>
            {stateLabel(ata.resource_state)}
          </span>
          <button
            type="button"
            className="codex-pill-btn"
            onClick={() => setExpandedAta(ata.candidate_id, ata.ata_pncp_id)}
            aria-expanded={isExpanded}
            aria-controls={detailId}
          >
            <FileText size={12} /> Detalhes &amp; Arquivos
          </button>
          {pncpUrl && (
            <a
              className="codex-pill-btn codex-pill-btn-secondary workspace-external-action"
              href={pncpUrl}
              target="_blank"
              rel="noopener noreferrer"
            >
              <ExternalLink size={12} /> Abrir no PNCP
            </a>
          )}
          {sourceUrl && (
            <a
              className="workspace-source-link"
              href={sourceUrl}
              target="_blank"
              rel="noopener noreferrer"
            >
              Sistema de origem <ExternalLink size={11} />
            </a>
          )}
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
