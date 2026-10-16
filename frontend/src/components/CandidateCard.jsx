import React, { useEffect, useRef, useState } from 'react';
import { useWorkspaceStore } from '../store/workspaceStore';
import styles from './CandidateCard.module.css';
import { CandidateFavoriteButton } from './CandidateFavoriteButton';
import { CandidateSelectionButton } from './CandidateSelectionButton';

const DEEP_ANALYSIS_ENABLED = import.meta.env.VITE_DEEP_ANALYSIS_ENABLED === 'true';
import { DeepAnalysisView } from './DeepAnalysisView';

function formatDateOnly(isoString) {
  if (!isoString) return 'Data não informada';
  try {
    const parts = isoString.split('T')[0].split('-');
    if (parts.length === 3) {
      return `${parts[2]}/${parts[1]}/${parts[0]}`;
    }
  } catch (e) {
    // Fallback
  }
  return isoString;
}

export function CandidateCard({ candidate, isHighlighted = false, variant = 'B', appearance = 'clean' }) {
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

  const titleText = candidate.title || `Edital nº ${candidate.id}/2026`;
  const pncpId = candidate.numero_controle_pncp || `13096029000160-1-0000${candidate.id}/2026`;
  const modalidade = candidate.modalidade_nome || 'Pregão - Eletrônico';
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
    ? (isFetchingDetail ? 'replacing' : 'open')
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
      style={{
        position: 'relative',
        marginBottom: appearance === 'normal' ? '20px' : '0',
        fontFamily: "'Raleway', sans-serif",
        fontSize: '14px',
        color: '#0f172a',
        cursor: 'pointer',
        overflow: 'hidden'
      }}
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
        className="candidate-card-layout"
        style={{
          padding: '16px 20px',
          display: 'grid',
          gridTemplateColumns: '1fr 220px',
          gap: '20px',
          alignItems: 'start'
        }}
      >
        {/* Left Column: Authentic PNCP 5-Line Schema */}
        <div className="candidate-card-copy" style={{ minWidth: 0 }}>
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
            {detailStatusLabel && (
              <span className={styles.detailState} role={detailState === 'opening' || detailState === 'replacing' ? 'status' : undefined}>
                {detailStatusLabel}
              </span>
            )}
          </div>

          {/* Line 2 (L2): Id contratação PNCP + Valor Estimado + Valor Homologado */}
          <div className="candidate-card-meta-row" style={{ marginBottom: '4px', color: '#334155', display: 'flex', flexWrap: 'wrap', gap: '20px' }}>
            <span><strong style={{ fontWeight: '700' }}>Id contratação PNCP:</strong> {pncpId}</span>
            <span><strong style={{ fontWeight: '700' }}>Valor Estimado:</strong> {formatValorEstimado(candidate.valor_estimado, candidate.sigiloso)}</span>
            <span><strong style={{ fontWeight: '700' }}>Valor Homologado:</strong> {formatValorHomologado(candidate.valor_homologado)}</span>
          </div>

          {/* Line 3 (L3): Modalidade da Contratação + Última Atualização */}
          <div className="candidate-card-meta-row" style={{ marginBottom: '4px', color: '#334155', display: 'flex', flexWrap: 'wrap', gap: '20px' }}>
            <span><strong style={{ fontWeight: '700' }}>Modalidade da Contratação:</strong> {modalidade}</span>
            <span><strong style={{ fontWeight: '700' }}>Última Atualização:</strong> {dataAtualizacao}</span>
          </div>

          {/* Line 4 (L4): Órgão + Local */}
          <div className="candidate-card-meta-row" style={{ marginBottom: '6px', color: '#334155', display: 'flex', flexWrap: 'wrap', gap: '20px' }}>
            <span><strong style={{ fontWeight: '700' }}>Órgão:</strong> {orgao}</span>
            <span><strong style={{ fontWeight: '700' }}>Local:</strong> {local}</span>
          </div>

          {/* Line 5 (L5): Objeto */}
          <div
            id={`candidate-object-${candidate.id}`}
            style={{
              color: '#334155',
              lineHeight: '1.5',
              marginTop: '2px',
              display: isObjectExpanded ? 'block' : '-webkit-box',
              WebkitLineClamp: isObjectExpanded ? 'unset' : 3,
              WebkitBoxOrient: 'vertical',
              overflow: 'hidden',
              textOverflow: 'ellipsis'
            }}
          >
            <strong style={{ fontWeight: '700', color: '#0f172a' }}>Objeto:</strong> {objeto}
          </div>
          <button
            type="button"
            className="codex-pill-btn codex-pill-btn-secondary"
            aria-expanded={isObjectExpanded}
            aria-controls={`candidate-object-${candidate.id}`}
            onClick={(event) => {
              event.stopPropagation();
              setIsObjectExpanded((current) => !current);
            }}
            style={{ marginTop: '6px', padding: '2px 8px', fontSize: '11px' }}
          >
            {isObjectExpanded ? 'Recolher objeto' : 'Ver objeto completo'}
          </button>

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

        {/* Right Column: Bordered Side Box with Stacked Buttons */}
        <div
          className="candidate-card-actions"
          style={{
            backgroundColor: '#f8fafc',
            border: '1px solid #cbd5e1',
            padding: '10px 12px',
            borderRadius: '6px',
            display: 'flex',
            flexDirection: 'column',
            gap: '8px',
            justify: 'center'
          }}
          >
          <div className="candidate-card-favorite-row">
            <CandidateSelectionButton candidateId={candidate.id} candidateTitle={titleText} />
            <CandidateFavoriteButton candidateId={candidate.id} />
          </div>
          <div
            style={{
              padding: '6px 8px',
              borderRadius: '4px',
              border: '1px solid #e2e8f0',
              backgroundColor: '#ffffff',
              fontSize: '11px',
              lineHeight: '1.45',
              color: '#334155'
            }}
          >
            <div><strong>Avaliação semântica:</strong> {semanticTriage}</div>
            <div><strong>Viabilidade rápida:</strong> {quickViabilityLabel}</div>
            <div><strong>Decisão:</strong> {dispositionLabel}</div>
          </div>

          {userDisposition === 'excluded' ? (
            <button
              onClick={(e) => handleDisposition(
                e,
                'neutral',
                'Reintroduzido pelo usuário na fila de pesquisa',
              )}
              disabled={isUpdatingDisposition || !hasReferentialRevision}
              style={{
                padding: '6px 12px',
                fontSize: '12px',
                fontWeight: '700',
                fontFamily: "'Raleway', sans-serif",
                backgroundColor: '#ffffff',
                color: '#047857',
                border: '1px solid #047857',
                borderRadius: '4px',
                cursor: isUpdatingDisposition || !hasReferentialRevision ? 'not-allowed' : 'pointer',
                opacity: isUpdatingDisposition || !hasReferentialRevision ? 0.55 : 1,
                textAlign: 'center',
                width: '100%'
              }}
              title={hasReferentialRevision ? 'Reintroduzir na fila automática' : 'Aguardando revisão referencial ativa'}
            >
              Reintroduzir
            </button>
          ) : (
            <div className="candidate-card-decision-grid" style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '6px' }}>
              {userDisposition !== 'prioritized' && (
                <button
                  onClick={(e) => handleDisposition(
                    e,
                    'prioritized',
                    'Priorizado pelo usuário para pesquisa',
                  )}
                  disabled={isUpdatingDisposition || !hasReferentialRevision}
                  style={{
                    padding: '5px 6px',
                    fontSize: '11px',
                    fontWeight: '700',
                    backgroundColor: '#ffffff',
                    color: '#0369a1',
                    border: '1px solid #0369a1',
                    borderRadius: '4px',
                    cursor: isUpdatingDisposition || !hasReferentialRevision ? 'not-allowed' : 'pointer',
                    opacity: isUpdatingDisposition || !hasReferentialRevision ? 0.55 : 1,
                  }}
                  title={hasReferentialRevision ? 'Priorizar na fila automática' : 'Aguardando revisão referencial ativa'}
                >
                  Priorizar
                </button>
              )}
              <button
                onClick={(e) => handleDisposition(
                  e,
                  'excluded',
                  'Excluído pelo usuário da fila automática e da amostra padrão',
                )}
                disabled={isUpdatingDisposition || !hasReferentialRevision}
                style={{
                  padding: '5px 6px',
                  fontSize: '11px',
                  fontWeight: '700',
                  backgroundColor: '#ffffff',
                  color: '#b45309',
                  border: '1px solid #b45309',
                  borderRadius: '4px',
                  cursor: isUpdatingDisposition || !hasReferentialRevision ? 'not-allowed' : 'pointer',
                  opacity: isUpdatingDisposition || !hasReferentialRevision ? 0.55 : 1,
                }}
                title={hasReferentialRevision ? 'Excluir da fila automática e da amostra padrão' : 'Aguardando revisão referencial ativa'}
              >
                Excluir
              </button>
              {userDisposition === 'prioritized' && (
                <button
                  onClick={(e) => handleDisposition(
                    e,
                    'neutral',
                    'Prioridade removida pelo usuário',
                  )}
                  disabled={isUpdatingDisposition || !hasReferentialRevision}
                  style={{
                    padding: '5px 6px',
                    fontSize: '11px',
                    fontWeight: '700',
                    backgroundColor: '#ffffff',
                    color: '#475569',
                    border: '1px solid #94a3b8',
                    borderRadius: '4px',
                    cursor: isUpdatingDisposition || !hasReferentialRevision ? 'not-allowed' : 'pointer',
                    opacity: isUpdatingDisposition || !hasReferentialRevision ? 0.55 : 1,
                  }}
                  title={hasReferentialRevision ? 'Retornar a decisão do usuário para neutra' : 'Aguardando revisão referencial ativa'}
                >
                  Neutralizar
                </button>
              )}
            </div>
          )}

          <button
            disabled={!DEEP_ANALYSIS_ENABLED}
            onClick={(e) => {
              e.stopPropagation();
              if (!DEEP_ANALYSIS_ENABLED) return;
              const question = window.prompt(
                'Qual pergunta o Maestro deve responder sobre este candidato?',
                '',
              );
              if (!question || !question.trim()) return;
              startDeepAnalysis([candidate.id], question.trim());
            }}
            style={{
              padding: '6px 12px',
              fontSize: '12px',
              fontWeight: '700',
              fontFamily: "'Raleway', sans-serif",
              backgroundColor: '#003366',
              color: '#ffffff',
              border: 'none',
              borderRadius: '4px',
              cursor: DEEP_ANALYSIS_ENABLED ? 'pointer' : 'not-allowed',
              opacity: DEEP_ANALYSIS_ENABLED ? 1 : 0.6,
              textAlign: 'center',
              width: '100%'
            }}
            title={DEEP_ANALYSIS_ENABLED
              ? 'Executar análise profunda com o Maestro'
              : 'Análise profunda temporariamente indisponível durante a estabilização do agente'}
          >
            {DEEP_ANALYSIS_ENABLED
              ? (candidate.analise_profunda_status === 'analyzed' ? (isOutdated ? 'Reanalisar Maestro' : 'Reanalisar') : 'Análise Maestro')
              : 'Análise profunda em implementação'}
          </button>

          <button
            onClick={toggleCandidateDetail}
            aria-expanded={isDetailSelected || isOpeningDetail}
            aria-controls="candidate-preview-panel"
            style={{
              padding: '6px 12px',
              fontSize: '12px',
              fontWeight: '600',
              fontFamily: "'Raleway', sans-serif",
              backgroundColor: '#ffffff',
              color: '#003366',
              border: '1px solid #003366',
              borderRadius: '4px',
              cursor: 'pointer',
              textAlign: 'center',
              width: '100%'
            }}
            title="Ver Detalhes do Edital e Links PNCP"
          >
            Detalhes & Arquivos
          </button>

          {hasBottomLayer && (
            <button
              type="button"
              onClick={(event) => {
                event.stopPropagation();
                toggleCardExpansion();
              }}
              className="candidate-card-expand"
              aria-expanded={isCardExpanded}
              aria-controls={`candidate-items-${candidate.id}`}
            >
              {isCardExpanded ? 'Recolher itens' : 'Ver itens'}
            </button>
          )}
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
