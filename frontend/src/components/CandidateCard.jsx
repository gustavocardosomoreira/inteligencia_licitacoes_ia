import React, { useEffect, useId, useLayoutEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { ChevronRight, Ellipsis, ExternalLink } from 'lucide-react';
import { getPncpEditalUrl, getSourceSystemUrl } from '../services/pncpUrl';
import { useWorkspaceStore } from '../store/workspaceStore';
import styles from './CandidateCard.module.css';
import { CandidateFavoriteButton } from './CandidateFavoriteButton';
import { CandidateSelectionButton } from './CandidateSelectionButton';

const DEEP_ANALYSIS_ENABLED = import.meta.env.VITE_DEEP_ANALYSIS_ENABLED === 'true';
import { DeepAnalysisView } from './DeepAnalysisView';


// Shared by the two projections: portal keeps the popup outside clipped cards.
export function CardActionsMenu({ children }) {
  const [open, setOpen] = useState(false);
  const [position, setPosition] = useState({ left: 8, top: 8 });
  const trigger = useRef(null);
  const popup = useRef(null);
  const id = useId();

  useLayoutEffect(() => {
    if (!open) return;
    const rect = trigger.current.getBoundingClientRect();
    const height = popup.current.offsetHeight;
    const width = popup.current.offsetWidth;
    setPosition({
      left: Math.max(8, Math.min(rect.right - width, window.innerWidth - width - 8)),
      top: Math.max(8, rect.bottom + height + 8 > window.innerHeight
        ? rect.top - height - 4 : rect.bottom + 4),
    });
    const controls = [...popup.current.querySelectorAll('button:not(:disabled), a[href]')];
    (controls.find(control => !control.checkVisibility || control.checkVisibility()) || popup.current).focus();
  }, [open]);

  useEffect(() => {
    if (!open) return;
    const outside = (event) => {
      if (!popup.current?.contains(event.target) && !trigger.current?.contains(event.target)) {
        setOpen(false);
      }
    };
    const escape = (event) => {
      if (event.key === 'Escape') {
        event.stopPropagation();
        event.preventDefault();
        setOpen(false);
        trigger.current?.focus();
      }
    };
    const dismiss = (event) => {
      if (popup.current?.contains(event.target)) return;
      setOpen(false);
    };
    document.addEventListener('pointerdown', outside);
    document.addEventListener('focusin', outside);
    document.addEventListener('keydown', escape);
    window.addEventListener('resize', dismiss);
    window.addEventListener('scroll', dismiss, true);
    return () => {
      document.removeEventListener('pointerdown', outside);
      document.removeEventListener('focusin', outside);
      document.removeEventListener('keydown', escape);
      window.removeEventListener('resize', dismiss);
      window.removeEventListener('scroll', dismiss, true);
    };
  }, [open]);

  return <>
    {/* The selection panel uses this selector to return focus to its source card. */}
    <button type="button" ref={trigger} className={`candidate-selection-button ${styles.moreButton}`}
      aria-label="Mais opções" title="Mais opções" aria-haspopup="dialog"
      aria-expanded={open} aria-controls={open ? id : undefined}
      onClick={(event) => { event.stopPropagation(); setOpen(current => !current); }}>
      <Ellipsis size={18} aria-hidden="true" />
    </button>
    {open && createPortal(
      <div ref={popup} id={id} role="dialog" aria-label="Mais opções" tabIndex={-1}
        className={styles.actionsMenu} style={position}
        onClick={(event) => {
          event.stopPropagation();
          if (event.target.closest('button:not(:disabled), a[href]')) {
            setOpen(false);
            trigger.current?.focus();
          }
        }}>
        {children}
      </div>, document.body)}
  </>;
}

function formatDateOnly(isoString) {
  if (!isoString) return 'Data não informada';
  try {
    const parts = isoString.split('T')[0].split('-');
    if (parts.length === 3) {
      return `${parts[2]}/${parts[1]}/${parts[0]}`;
    }
  } catch {
    // Fallback
  }
  return isoString;
}

export function CandidateCard({ candidate, isHighlighted = false, variant: _variant = 'B', appearance = 'clean' }) {
  const [isDeepAnalysisExpanded, setIsDeepAnalysisExpanded] = useState(false);
  const [isObjectExpanded, setIsObjectExpanded] = useState(false);
  const [isUpdatingDisposition, setIsUpdatingDisposition] = useState(false);

  const openCandidateDetail = useWorkspaceStore((state) => state.openCandidateDetail);
  const closeCandidateDetail = useWorkspaceStore((state) => state.closeCandidateDetail);
  const isPreviewOpen = useWorkspaceStore((state) => state.isPreviewOpen);
  const isFetchingDetail = useWorkspaceStore((state) => state.isFetchingDetail);
  const detailRequestId = useWorkspaceStore((state) => state.detailRequestId);
  const selectedCandidateDetail = useWorkspaceStore((state) => state.selectedCandidateDetail);
  const expandedCandidateId = useWorkspaceStore((state) => state.expandedCandidateId);
  const toggleCandidateExpansion = useWorkspaceStore((state) => state.toggleCandidateExpansion);
  const startDeepAnalysis = useWorkspaceStore((state) => state.startDeepAnalysis);
  const setCandidateDisposition = useWorkspaceStore((state) => state.setCandidateDisposition);
  const toggleCandidateSelection = useWorkspaceStore((state) => state.toggleCandidateSelection);
  const candidateSelectionByWorkspace = useWorkspaceStore((state) => state.candidateSelectionByWorkspace);
  const candidateDecisionStates = useWorkspaceStore((state) => state.candidateDecisionStates || {});
  const decisionState = candidateDecisionStates[candidate.id];
  const currentWorkspace = useWorkspaceStore((state) => state.currentWorkspace);
  const [openingRequestId, setOpeningRequestId] = useState(null);
  const longPressTimerRef = useRef(null);
  const longPressStartRef = useRef(null);
  const longPressTriggeredRef = useRef(false);

  useEffect(() => () => {
    if (longPressTimerRef.current) window.clearTimeout(longPressTimerRef.current);
  }, []);

  const userDisposition = decisionState?.user_disposition || candidate.user_disposition || 'neutral';
  const semanticTriage = decisionState?.semantic_triage
    || candidate.semantic_triage
    || 'Não avaliado';
  const quickViability = decisionState?.quick_viability || candidate.quick_viability || 'unknown';
  const quickViabilityLabel = {
    viable: 'viável (advisória)',
    discarded: 'atenção (advisória)',
    unknown: 'não avaliada',
  }[quickViability] || `${quickViability} (advisória)`;
  const workspaceRevisions = [...new Set(
    Object.values(candidateDecisionStates)
      .flatMap(state => [
        state?.current_referential_revision,
        state?.semantic_triage_referential_revision,
        state?.disposition_referential_revision,
      ])
      .filter(Boolean)
  )];
  const hasReferentialRevision = Boolean(
    decisionState?.current_referential_revision
    || decisionState?.semantic_triage_referential_revision
    || decisionState?.disposition_referential_revision
    || workspaceRevisions.length === 1
  );

  const dispositionLabel = userDisposition === 'excluded'
    ? 'Excluído pelo usuário'
    : userDisposition === 'prioritized'
      ? 'Priorizado pelo usuário'
      : 'Neutro';

  const handleDisposition = async (event, disposition, reason) => {
    event.stopPropagation();
    setIsUpdatingDisposition(true);
    try {
      await setCandidateDisposition(candidate.id, disposition, reason);
    } catch (error) {
      console.error('Erro ao atualizar decisão do candidato:', error);
    } finally {
      setIsUpdatingDisposition(false);
    }
  };

  const formatValorEstimado = (val, isSigiloso) => {
    if (isSigiloso || val === -1) {
      return <span style={{ color: '#d97706', fontWeight: '700' }}>Sigiloso</span>;
    }
    if (val === null || val === undefined || val === 0) {
      return <span style={{ color: '#64748b', fontStyle: 'italic' }}>Não capturado</span>;
    }
    return new Intl.NumberFormat('pt-BR', { style: 'currency', currency: 'BRL' }).format(val);
  };

  const formatValorHomologado = (val, isSigiloso) => {
    if (isSigiloso) {
      return <span style={{ color: '#d97706', fontWeight: '700' }}>Sigiloso</span>;
    }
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

  let rawItems = [];
  if (candidate.metadata_json) {
    try {
      const parsedMeta = typeof candidate.metadata_json === 'string'
        ? JSON.parse(candidate.metadata_json)
        : candidate.metadata_json;
      if (parsedMeta && Array.isArray(parsedMeta.itens)) {
        rawItems = parsedMeta.itens;
      }
    } catch (e) {
      console.error("Erro ao fazer parse do metadata_json:", e);
    }
  }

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

  const isOutdated = currentWorkspace?.maestro_instructions_updated_at && candidate.analise_profunda_updated_at
    ? new Date(candidate.analise_profunda_updated_at) < new Date(currentWorkspace.maestro_instructions_updated_at)
    : false;

  const titleText = candidate.title || `Contratação ${candidate.id}`;
  const pncpId = candidate.numero_controle_pncp || candidate.pncp_id || 'Não informado';
  const pncpUrl = getPncpEditalUrl(candidate);
  const sourceUrl = getSourceSystemUrl(candidate);
  const modalidade = candidate.modalidade_nome || 'Não informada';
  const srp = candidate.srp === true ? 'Sim' : candidate.srp === false ? 'Não' : 'Não informado';
  const dataAtualizacao = formatDateOnly(candidate.data_publicacao);
  const orgao = candidate.orgao_nome || 'Órgão não informado';
  const local = candidate.local || [candidate.municipio, candidate.uf].filter(Boolean).join('/') || 'Não informado';
  const objeto = candidate.description || 'Sem descrição do objeto cadastrada.';
  const isMultiSelected = Boolean(
    currentWorkspace?.id !== null
    && currentWorkspace?.id !== undefined
    && (candidateSelectionByWorkspace?.[String(currentWorkspace.id)] || [])
      .some((entry) => entry.candidateId === String(candidate.id))
  );
  const toggleWorkspaceSelection = (event) => {
    event?.stopPropagation?.();
    event?.preventDefault?.();
    toggleCandidateSelection(currentWorkspace?.id, {
      candidateId: candidate.id,
      title: titleText,
    });
  };

  const hasBottomLayer = !analiseParsed;
  const isCardExpanded = expandedCandidateId === candidate.id;
  const selectedDetailCandidateId = selectedCandidateDetail?.candidate?.id;
  const isDetailSelected = Boolean(
    isPreviewOpen
    && selectedDetailCandidateId !== null
    && selectedDetailCandidateId !== undefined
    && String(selectedDetailCandidateId) === String(candidate.id)
  );
  const isOpeningDetail = isPreviewOpen && openingRequestId !== null && openingRequestId === detailRequestId;
  const detailState = isDetailSelected
    ? (!isFetchingDetail ? 'open' : (isOpeningDetail ? 'opening' : 'replacing'))
    : (isOpeningDetail ? 'opening' : 'idle');
  const detailStatusLabel = detailState === 'open'
    ? 'Detalhes abertos'
    : detailState === 'opening'
      ? 'Abrindo detalhes…'
      : detailState === 'replacing'
        ? 'Trocando detalhes…'
        : null;
  const toggleCardExpansion = () => {
    toggleCandidateExpansion(candidate.id);
    if (!candidate.metadata_json) {
      useWorkspaceStore.getState().pncpQueueEngine.fetchOnDemand(candidate.id);
    }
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
        candidateId: candidate.id,
        title: titleText,
      });
    }, 520);
  };

  const handleSelectionPointerMove = (event) => {
    if (!longPressStartRef.current) return;
    const dx = event.clientX - longPressStartRef.current.x;
    const dy = event.clientY - longPressStartRef.current.y;
    if (Math.hypot(dx, dy) > 10) clearLongPress();
  };

  const toggleCandidateDetail = async (event) => {
    event?.stopPropagation?.();
    event?.preventDefault?.();

    if ((isDetailSelected && !isFetchingDetail) || isOpeningDetail) {
      setOpeningRequestId(null);
      closeCandidateDetail();
      return;
    }

    const opening = openCandidateDetail(candidate.id);
    const requestId = useWorkspaceStore.getState().detailRequestId;
    setOpeningRequestId(requestId);
    try {
      await opening;
    } finally {
      setOpeningRequestId((current) => current === requestId ? null : current);
    }
  };

  const handleCardActivate = (event) => {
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
    toggleCandidateDetail(event);
  };

  return (
    <article
      id={`candidate-card-${candidate.id}`}
      data-candidate-id={candidate.id}
      data-testid="single-card-container"
      data-appearance={appearance}
      data-detail-state={detailState}
      data-highlighted={isHighlighted ? 'true' : 'false'}
      data-multiselected={isMultiSelected ? 'true' : 'false'}
      aria-busy={detailState === 'opening' ? 'true' : undefined}
      className={`pncp-row candidate-card workspace-browser-card appearance-${appearance} ${isMultiSelected ? 'is-multiselected' : ''} ${styles.card} ${styles[appearance]} ${isHighlighted ? 'ring-2 ring-emerald-400' : ''}`}
      title="Clique no resumo para abrir ou fechar os detalhes da contratação"
    >
      {/* MAIN CONTENT: Authentic PNCP 5-Line Schema & Side Toolbar */}
      <div
        onClick={handleCardActivate}
        onPointerDown={handleSelectionPointerDown}
        onPointerMove={handleSelectionPointerMove}
        onPointerUp={() => clearLongPress({ preserveTriggered: true })}
        onPointerCancel={() => clearLongPress()}
        onPointerLeave={() => clearLongPress()}
        className={`candidate-card-layout ${styles.summary}`}
      >
        {/* Left Column: Authentic PNCP 5-Line Schema */}
        <div className={`candidate-card-copy ${styles.copy}`}>
          {/* Line 1 (L1): Title / Edital Number */}
          <div className={styles.titleRow} style={{ marginBottom: '4px' }}>
            <button
              type="button"
              data-candidate-title-control="true"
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
                toggleCandidateDetail(event);
              }}
              className={styles.titleButton}
              aria-expanded={isDetailSelected || isOpeningDetail}
              aria-controls="candidate-preview-panel"
            >
              {titleText}
            </button>
            {detailStatusLabel && appearance !== 'normal' && (
              <span className={styles.detailState} role={detailState === 'opening' || detailState === 'replacing' ? 'status' : undefined}>
                {detailStatusLabel}
              </span>
            )}
          </div>

          {/* Line 2 (L2): Id contratação PNCP + Valor Estimado + Valor Homologado */}
          <div className={`candidate-card-meta-row ${styles.metaRow}`}>
            <span><strong style={{ fontWeight: '700' }}>Id contratação PNCP:</strong> {pncpId}</span>
            <span><strong style={{ fontWeight: '700' }}>Valor Estimado:</strong> {formatValorEstimado(candidate.valor_estimado, candidate.sigiloso)}</span>
            <span><strong style={{ fontWeight: '700' }}>Valor Homologado:</strong> {formatValorHomologado(candidate.valor_homologado, candidate.sigiloso)}</span>
          </div>

          {/* Line 3 (L3): Modalidade da Contratação + SRP + Última Atualização */}
          <div className={`candidate-card-meta-row ${styles.metaRow}`}>
            <span><strong style={{ fontWeight: '700' }}>Modalidade da Contratação:</strong> {modalidade}</span>
            <span><strong style={{ fontWeight: '700' }}>SRP:</strong> {srp}</span>
            <span><strong style={{ fontWeight: '700' }}>Última Atualização:</strong> {dataAtualizacao}</span>
          </div>

          {/* Line 4 (L4): Órgão + Local */}
          <div className={`candidate-card-meta-row ${styles.metaRow}`}>
            <span><strong style={{ fontWeight: '700' }}>Órgão:</strong> {orgao}</span>
            <span><strong style={{ fontWeight: '700' }}>Local:</strong> {local}</span>
          </div>

          <div className={styles.mobileSummary}>
            <div>{[modalidade, `SRP: ${srp}`, orgao, local, dataAtualizacao].join(' · ')}</div>
            <div className={styles.mobileValues}>Est. {formatValorEstimado(candidate.valor_estimado, candidate.sigiloso)} · Homol. {formatValorHomologado(candidate.valor_homologado, candidate.sigiloso)}</div>
          </div>
          <div id={`candidate-object-${candidate.id}`} className={styles.object}
            data-expanded={isObjectExpanded ? 'true' : 'false'}>
            <strong>Objeto:</strong> {objeto}
          </div>

          {/* Deep Analysis View */}
          {analiseParsed && (
            <div style={{ marginTop: '10px', paddingTop: '8px', borderTop: '1px dashed #cbd5e1' }}>
              <DeepAnalysisView
                analiseData={analiseParsed}
                isExpanded={isDeepAnalysisExpanded}
                onToggleExpand={(e) => {
                  if (e) e.stopPropagation();
                  setIsDeepAnalysisExpanded(!isDeepAnalysisExpanded);
                }}
                onOpenDrawer={() => openCandidateDetail(candidate.id)}
              />
            </div>
          )}
        </div>

        <div className={`candidate-card-actions ${styles.actions}`}>
          <div className={styles.desktopFavorite}><CandidateFavoriteButton candidateId={candidate.id} /></div>
          <CardActionsMenu>
            <div className={styles.mobileMenuActions}>
              <CandidateFavoriteButton candidateId={candidate.id} />
              <button type="button" onClick={toggleCandidateDetail}
                aria-expanded={isDetailSelected || isOpeningDetail} aria-controls="candidate-preview-panel">
                Detalhes &amp; Arquivos
              </button>
            </div>
            <CandidateSelectionButton candidateId={candidate.id} candidateTitle={titleText} />
            {pncpUrl && <a href={pncpUrl} target="_blank" rel="noopener noreferrer">Abrir no PNCP <ExternalLink size={12} /></a>}
            {sourceUrl && <a href={sourceUrl} target="_blank" rel="noopener noreferrer">Sistema de origem <ExternalLink size={12} /></a>}
            <button type="button" aria-expanded={isObjectExpanded} aria-controls={`candidate-object-${candidate.id}`}
              onClick={() => setIsObjectExpanded(current => !current)}>
              {isObjectExpanded ? 'Recolher objeto' : 'Ver objeto completo'}
            </button>
            {hasBottomLayer && <button type="button" onClick={toggleCardExpansion}
              aria-expanded={isCardExpanded} aria-controls={`candidate-items-${candidate.id}`}>
              {isCardExpanded ? 'Recolher itens' : 'Ver itens'}
            </button>}
            <div className={styles.assessment}>
              <div><strong>Avaliação semântica:</strong> {semanticTriage}</div>
              <div><strong>Viabilidade rápida:</strong> {quickViabilityLabel}</div>
              <div><strong>Decisão:</strong> {dispositionLabel}</div>
            </div>
            {userDisposition === 'excluded' ? (
              <button type="button" onClick={event => handleDisposition(event, 'neutral', 'Reintroduzido pelo usuário na fila de pesquisa')}
                disabled={isUpdatingDisposition || !hasReferentialRevision}
                title={hasReferentialRevision ? 'Reintroduzir na fila automática' : 'Aguardando revisão referencial ativa'}>
                Reintroduzir
              </button>
            ) : <>
              {userDisposition !== 'prioritized' && <button type="button"
                onClick={event => handleDisposition(event, 'prioritized', 'Priorizado pelo usuário para pesquisa')}
                disabled={isUpdatingDisposition || !hasReferentialRevision}
                title={hasReferentialRevision ? 'Priorizar na fila automática' : 'Aguardando revisão referencial ativa'}>
                Priorizar
              </button>}
              <button type="button"
                onClick={event => handleDisposition(event, 'excluded', 'Excluído pelo usuário da fila automática e da amostra padrão')}
                disabled={isUpdatingDisposition || !hasReferentialRevision}
                title={hasReferentialRevision ? 'Excluir da fila automática e da amostra padrão' : 'Aguardando revisão referencial ativa'}>
                Excluir
              </button>
              {userDisposition === 'prioritized' && <button type="button"
                onClick={event => handleDisposition(event, 'neutral', 'Prioridade removida pelo usuário')}
                disabled={isUpdatingDisposition || !hasReferentialRevision}
                title={hasReferentialRevision ? 'Retornar a decisão do usuário para neutra' : 'Aguardando revisão referencial ativa'}>
                Neutralizar
              </button>}
            </>}
            <button type="button" disabled={!DEEP_ANALYSIS_ENABLED}
              title={DEEP_ANALYSIS_ENABLED ? 'Executar análise profunda com o Maestro' : 'Análise profunda temporariamente indisponível durante a estabilização do agente'}
              onClick={() => {
                if (!DEEP_ANALYSIS_ENABLED) return;
                const question = window.prompt('Qual pergunta o Maestro deve responder sobre este candidato?', '');
                if (question?.trim()) startDeepAnalysis([candidate.id], question.trim());
              }}>
              {DEEP_ANALYSIS_ENABLED
                ? (candidate.analise_profunda_status === 'analyzed' ? (isOutdated ? 'Reanalisar Maestro' : 'Reanalisar') : 'Análise Maestro')
                : 'Análise profunda em implementação'}
            </button>
          </CardActionsMenu>
          <button type="button" className={styles.detailsButton} onClick={toggleCandidateDetail}
            aria-expanded={isDetailSelected || isOpeningDetail} aria-controls="candidate-preview-panel"
            aria-label="Detalhes & Arquivos" title="Detalhes & Arquivos">
            <ChevronRight size={18} strokeWidth={3} aria-hidden="true" />
          </button>
        </div>
      </div>

      {/* EXPANDED STATE: Items Table attached seamlessly inside the card */}
      {hasBottomLayer && isCardExpanded && (
        <div
          id={`candidate-items-${candidate.id}`}
          data-testid="items-section"
          style={{
            borderTop: '1px solid #e2e8f0',
            backgroundColor: '#ffffff'
          }}
        >
          {rawItems.length > 0 ? (
            <div className="candidate-items-scroll" tabIndex={0} aria-label="Tabela de itens da contratação; role horizontalmente para ver todas as colunas">
              <table style={{ width: '100%', borderCollapse: 'collapse', textAlign: 'left', fontSize: '13px' }}>
                <thead>
                  <tr style={{ borderBottom: '1px solid #cbd5e1', color: '#475569', fontWeight: '700', backgroundColor: '#f8fafc' }}>
                    <th style={{ padding: '10px 16px' }}>Item #</th>
                    <th style={{ padding: '10px 16px' }}>Descrição</th>
                    <th style={{ padding: '10px 16px' }}>Qtd</th>
                    <th style={{ padding: '10px 16px' }}>Unidade</th>
                    <th style={{ padding: '10px 16px' }}>Valor Unitário</th>
                    <th style={{ padding: '10px 16px' }}>Valor Total</th>
                  </tr>
                </thead>
                <tbody>
                  {rawItems.map((item, idx) => {
                    const num = item.numeroItem || item.numero_item || idx + 1;
                    const desc = item.descricao || item.descricaoItem || '-';
                    const qtd = item.quantidade || item.quantidadeItem || '-';
                    const und = item.unidadeMedida || item.unidade || '-';
                    const vUnit = item.valorUnitarioEstimado || item.valor_unitario;
                    const vTot = item.valorTotal || item.valor_total || (vUnit && typeof qtd === 'number' ? vUnit * qtd : null);
                    return (
                      <tr key={idx} style={{ borderBottom: '1px solid #e2e8f0' }}>
                        <td style={{ padding: '10px 16px' }}>{num}</td>
                        <td style={{ padding: '10px 16px' }}>{desc}</td>
                        <td style={{ padding: '10px 16px' }}>{qtd}</td>
                        <td style={{ padding: '10px 16px' }}>{und}</td>
                        <td style={{ padding: '10px 16px' }}>{formatCurrency(vUnit)}</td>
                        <td style={{ padding: '10px 16px' }}>{formatCurrency(vTot)}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          ) : (
            <div style={{ color: '#64748b', fontSize: '13px', fontStyle: 'italic', textAlign: 'center', padding: '14px 16px' }}>
              Nenhum item cadastrado ou em processo de carregamento.
            </div>
          )}
        </div>
      )}
    </article>
  );
}
