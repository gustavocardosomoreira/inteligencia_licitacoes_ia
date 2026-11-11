import React, { useCallback, useEffect, useRef, useState } from 'react';
import { useWorkspaceStore } from '../store/workspaceStore';
import { getPncpEditalUrl, getSourceSystemUrl } from '../services/pncpUrl';
import { useDialogFocusTrap } from '../hooks/useDialogFocusTrap';
import { X, ExternalLink, FileText, Archive, Loader2 } from 'lucide-react';
import './PreviewPanel.css';

const currencyFormatter = new Intl.NumberFormat('pt-BR', { style: 'currency', currency: 'BRL' });

function formatCurrency(value) {
  if (value === null || value === undefined || value === '') return 'Não capturado';
  const numeric = Number(value);
  return Number.isFinite(numeric) ? currencyFormatter.format(numeric) : 'Não capturado';
}

function formatEstimatedValue(value, isSecret) {
  if (isSecret || value === -1) return 'Sigiloso';
  if (value === null || value === undefined || value === 0) return 'Não capturado';
  return formatCurrency(value);
}

function formatHomologatedValue(value) {
  if (value === null || value === undefined) return 'Não capturado';
  return formatCurrency(value);
}

function formatFileSize(value) {
  if (value === null || value === undefined || value === '') return null;
  const bytes = Number(value);
  if (!Number.isFinite(bytes) || bytes < 0) return null;
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toLocaleString('pt-BR', { maximumFractionDigits: 1 })} KB`;
  return `${(bytes / (1024 * 1024)).toLocaleString('pt-BR', { maximumFractionDigits: 1 })} MB`;
}

function fileExtensionLabel(file) {
  for (const source of [file?.titulo, file?.nome, file?.url]) {
    const match = String(source || '').match(/\.([a-z0-9]{2,5})(?:$|[?#])/i);
    if (match) return match[1].toUpperCase();
  }
  return 'ARQ';
}

function fileMetadata(file) {
  const parts = [];
  const type = file?.tipo_documento_nome || file?.tipoDocumentoNome;
  const pages = file?.paginas ?? file?.numero_paginas ?? file?.page_count;
  const size = file?.size_bytes ?? file?.file_size_bytes ?? file?.tamanho_bytes;
  if (type) parts.push(type);
  if (pages !== null && pages !== undefined) parts.push(`${pages} página${Number(pages) === 1 ? '' : 's'}`);
  const formattedSize = formatFileSize(size);
  if (formattedSize) parts.push(formattedSize);
  return parts.join(' · ');
}

function itemField(item, ...keys) {
  for (const key of keys) {
    if (item?.[key] !== null && item?.[key] !== undefined && item?.[key] !== '') return item[key];
  }
  return null;
}

function relatedTitle(row, type) {
  if (type === 'atas') {
    const number = row?.numeroAtaRegistroPreco || row?.numero_ata || row?.numeroAta;
    return number ? `Ata ${number}${row?.anoAta ? `/${row.anoAta}` : ''}` : 'Ata sem número';
  }
  const number = row?.numeroContratoEmpenho || row?.numero_contrato || row?.numeroContrato;
  return number ? `Contrato ${number}` : 'Contrato sem número';
}

function formatPncpDate(value) {
  const match = typeof value === 'string' && value.match(/^(\d{4})-(\d{2})-(\d{2})(?:T|$)/);
  return match ? `${match[3]}/${match[2]}/${match[1]}` : 'Não informada';
}

function fileSource(file) {
  return file?.source || file?.source_type || String(file?.id || '').split('__')[0];
}

function relatedIdentity(row, type) {
  return type === 'atas'
    ? row?.numeroControlePNCPAta || row?.numeroControlePNCP || row?.ata_pncp_id || row?.numero_controle_pncp_ata || row?.numero_controle_pncp
    : row?.numeroControlePNCP || row?.numero_controle_pncp || row?.numeroControlePNCPContrato;
}

function RelatedFiles({ files, loading, state }) {
  const [expanded, setExpanded] = useState(false);
  const file = files[0];
  if (!file) return <span className="candidate-preview-related-file-status">{loading ? 'Carregando arquivos…'
    : state === 'failed' ? 'Falha ao carregar arquivos'
      : state === 'empty' ? 'Sem arquivo publicado' : 'Arquivos indisponíveis'}</span>;
  if (files.length > 1) return (
    <div className="candidate-preview-related-files">
      <button type="button" aria-expanded={expanded} onClick={() => setExpanded(value => !value)}>
        Arquivos ({files.length})
      </button>
      {expanded && <ul>
        {files.map((item, index) => {
          const href = item.url || item.uri || item.download_url;
          const label = item.titulo || item.nome || `Arquivo ${index + 1}`;
          return <li key={item.id ?? index}>{href
            ? <a href={href} target="_blank" rel="noreferrer">{label}</a>
            : <span>{label} (sem link)</span>}</li>;
        })}
      </ul>}
    </div>
  );
  const url = file.url || file.uri || file.download_url;
  return url
    ? <a href={url} target="_blank" rel="noreferrer">Abrir arquivo</a>
    : <span className="candidate-preview-related-file-status">Arquivo sem link</span>;
}

export function PreviewPanel({ embedded = false }) {
  const isPreviewOpen = useWorkspaceStore((state) => state.isPreviewOpen);
  const isFetchingDetail = useWorkspaceStore((state) => state.isFetchingDetail);
  const isFetchingFiles = useWorkspaceStore((state) => state.isFetchingFiles);
  const selectedCandidateDetail = useWorkspaceStore((state) => state.selectedCandidateDetail);
  const closeCandidateDetail = useWorkspaceStore((state) => state.closeCandidateDetail);
  const openCandidateDetail = useWorkspaceStore((state) => state.openCandidateDetail);
  const downloadCandidateFilesZip = useWorkspaceStore((state) => state.downloadCandidateFilesZip);
  const downloadingCandidateZipIds = useWorkspaceStore((state) => state.downloadingCandidateZipIds || []);
  const workspaceDetailPlacement = useWorkspaceStore((state) => state.workspaceDetailPlacement);
  const revealCandidate = useWorkspaceStore((state) => state.revealCandidate);
  const workspaceBrowserAppearance = useWorkspaceStore((state) => state.workspaceBrowserAppearance);
  const [isClosing, setIsClosing] = useState(false);
  const isClosingRef = useRef(false);
  const closingDetailRef = useRef(null);

  const finishClose = useCallback(() => {
    const closingDetail = closingDetailRef.current;
    const currentState = useWorkspaceStore.getState();
    if (closingDetail && (
      currentState.detailRequestId !== closingDetail.requestId
      || currentState.selectedCandidateDetail?.candidate?.id !== closingDetail.candidateId
    )) {
      closingDetailRef.current = null;
      isClosingRef.current = false;
      setIsClosing(false);
      return;
    }
    if (embedded && document.getElementById('candidate-preview-panel')?.contains(document.activeElement)) {
      const id = closingDetail?.candidateId;
      document.getElementById(`candidate-card-${id}`)
        ?.querySelector('[data-candidate-title-control]')?.focus({ preventScroll: true });
    }
    closingDetailRef.current = null;
    isClosingRef.current = false;
    closeCandidateDetail();
    setIsClosing(false);
  }, [closeCandidateDetail, embedded]);

  const handleClose = useCallback(() => {
    if (isClosingRef.current) return;
    const state = useWorkspaceStore.getState();
    closingDetailRef.current = {
      requestId: state.detailRequestId,
      candidateId: state.selectedCandidateDetail?.candidate?.id,
    };
    if (window.matchMedia?.('(prefers-reduced-motion: reduce)').matches) {
      finishClose();
      return;
    }
    isClosingRef.current = true;
    setIsClosing(true);
  }, [finishClose]);

  const dialogRef = useDialogFocusTrap(isPreviewOpen && !embedded, handleClose);
  const [viewportWidth, setViewportWidth] = useState(() => (
    typeof window === 'undefined' ? 1440 : window.innerWidth
  ));
  const [activeTab, setActiveTab] = useState('items');
  const detailCandidateId = selectedCandidateDetail?.candidate?.id;

  useEffect(() => {
    if (!isPreviewOpen) {
      closingDetailRef.current = null;
      isClosingRef.current = false;
      setIsClosing(false);
    }
  }, [isPreviewOpen]);

  useEffect(() => {
    if (!isClosing) return undefined;
    const fallback = window.setTimeout(() => {
      finishClose();
    }, 180);
    return () => window.clearTimeout(fallback);
  }, [finishClose, isClosing]);

  useEffect(() => {
    if (!isPreviewOpen) return undefined;
    const panel = dialogRef.current?.querySelector('[role="tabpanel"]:not([hidden])');
    const reducedMotion = window.matchMedia?.('(prefers-reduced-motion: reduce)');
    if (!panel?.animate || reducedMotion?.matches) return undefined;
    const animation = panel.animate([{ opacity: 0.7 }, { opacity: 1 }], {
      duration: 180, easing: 'ease-out',
    });
    const handleMotionPreference = () => { if (reducedMotion.matches) animation.cancel(); };
    reducedMotion?.addEventListener?.('change', handleMotionPreference);
    return () => {
      animation.cancel();
      reducedMotion?.removeEventListener?.('change', handleMotionPreference);
    };
  }, [activeTab, detailCandidateId, isPreviewOpen, dialogRef]);

  useEffect(() => {
    if (!embedded) return undefined;
    const handleResize = () => setViewportWidth(window.innerWidth);
    window.addEventListener('resize', handleResize);
    return () => window.removeEventListener('resize', handleResize);
  }, [embedded]);

  useEffect(() => {
    if (!embedded || !isPreviewOpen) return undefined;
    const handleKeyDown = (event) => {
      if (event.key === 'Escape' && !event.defaultPrevented && document.getElementById('candidate-preview-panel')?.contains(event.target)) {
        event.preventDefault();
        event.stopPropagation();
        handleClose();
      }
    };
    document.addEventListener('keydown', handleKeyDown);
    return () => document.removeEventListener('keydown', handleKeyDown);
  }, [embedded, isPreviewOpen, handleClose]);

  if (!isPreviewOpen) return null;

  const candidate = selectedCandidateDetail?.candidate;
  const metadata = selectedCandidateDetail?.metadata;
  const allFiles = selectedCandidateDetail?.arquivos || [];
  const arquivos = allFiles.filter(file => !['ata', 'contrato'].includes(fileSource(file)));
  const items = Array.isArray(selectedCandidateDetail?.items)
    ? selectedCandidateDetail.items
    : (Array.isArray(metadata?.itens) ? metadata.itens : []);
  const atas = selectedCandidateDetail?.atas || [];
  const contratos = selectedCandidateDetail?.contratos || [];
  const fileAcquisition = selectedCandidateDetail?.sections?.files?.provenance?.file_acquisition;
  const purchaseFileState = fileAcquisition?.resources?.contratacao_files;
  const documentSection = purchaseFileState ? {
    ...selectedCandidateDetail.sections.files,
    state: purchaseFileState === 'unattempted' ? 'deferred' : purchaseFileState,
    errors: fileAcquisition.errors?.contratacao_files ? [fileAcquisition.errors.contratacao_files] : [],
    total_count: arquivos.length,
  } : selectedCandidateDetail?.sections?.files;
  const tabs = [
    { id: 'items', label: 'Itens', rows: items },
    { id: 'files', label: 'Documentos', rows: arquivos },
    { id: 'atas', label: 'Atas', rows: atas },
    { id: 'contratos', label: 'Contratos', rows: contratos },
  ];

  const handleTabKeyDown = (event, index) => {
    let next;
    if (event.key === 'ArrowRight') next = (index + 1) % tabs.length;
    else if (event.key === 'ArrowLeft') next = (index + tabs.length - 1) % tabs.length;
    else if (event.key === 'Home') next = 0;
    else if (event.key === 'End') next = tabs.length - 1;
    else return;
    event.preventDefault();
    setActiveTab(tabs[next].id);
    event.currentTarget.parentElement.querySelectorAll('[role="tab"]')[next].focus();
  };

  const isDownloadingZip = candidate ? downloadingCandidateZipIds.includes(candidate.id) : false;
  const sourceSystemUrl = getSourceSystemUrl(candidate);
  const effectiveDetailPlacement = (
    embedded && workspaceDetailPlacement === 'side' && viewportWidth >= 1280
      ? 'side'
      : 'below'
  );
  const local = candidate?.local || [candidate?.municipio, candidate?.uf].filter(Boolean).join('/');
  const showSideContext = embedded && effectiveDetailPlacement === 'side' && candidate;
  const appearance = workspaceBrowserAppearance === 'clean' ? 'clean' : 'normal';

  const handleDetailWheel = (event) => {
    if (!embedded || effectiveDetailPlacement !== 'side' || event.defaultPrevented || event.ctrlKey
      || !event.deltaY || Math.abs(event.deltaX) > Math.abs(event.deltaY)) return;
    const content = event.currentTarget;
    const canScroll = event.deltaY < 0
      ? content.scrollTop > 0
      : content.scrollTop + content.clientHeight < content.scrollHeight - 1;
    if (canScroll) return;
    const host = content.closest('.workspace-inline-preview');
    // A fixed host chains to the viewport, skipping its candidate-list ancestor.
    // Bridge that boundary without cancelling native wheel or horizontal panning.
    if (!host || getComputedStyle(host).position !== 'fixed') return;
    const list = host.closest('.workspace-browser-list');
    if (!list) return;
    const unit = event.deltaMode === 1
      ? (Number.parseFloat(getComputedStyle(content).lineHeight) || 16)
      : event.deltaMode === 2 ? content.clientHeight : 1;
    list.scrollBy({ top: event.deltaY * unit });
  };

  const renderTabs = () => (
    <div role="tablist" aria-label="Detalhes da contratação" className="candidate-preview-tabs">
      {tabs.map((tab, index) => {
        const section = tab.id === 'files' ? documentSection : selectedCandidateDetail?.sections?.[tab.id];
        const countUnavailable = (section ? !['fresh', 'empty'].includes(section.state) : Boolean(selectedCandidateDetail?.request_error))
          && tab.rows.length === 0 && !(section?.total_count > 0);
        const count = countUnavailable ? '?' : (tab.id === 'files' ? arquivos.length : (section?.total_count ?? tab.rows.length));
        return (
          <button
            key={tab.id}
            type="button"
            role="tab"
            id={`candidate-detail-tab-${tab.id}`}
            aria-controls={`candidate-detail-panel-${tab.id}`}
            aria-selected={activeTab === tab.id}
            aria-label={`${tab.label} (${countUnavailable ? 'quantidade indisponível' : count})`}
            tabIndex={activeTab === tab.id ? 0 : -1}
            className={activeTab === tab.id ? 'is-active' : undefined}
            onClick={() => setActiveTab(tab.id)}
            onKeyDown={(event) => handleTabKeyDown(event, index)}
          >
            {tab.label} <span aria-hidden="true">{count}</span>
          </button>
        );
      })}
    </div>
  );

  const renderEmbeddedUtilities = () => {
    if (!embedded) return null;
    return (
      <div className="candidate-preview-utilities" aria-label="Ações dos detalhes">
        {candidate && effectiveDetailPlacement !== 'side' && (
          <button
            type="button"
            className="candidate-preview-utility"
            aria-label="Voltar ao card"
            title="Voltar ao card"
            onClick={() => revealCandidate(candidate.id)}
          >
            <span aria-hidden="true">↑</span>
          </button>
        )}
        {candidate?.numero_controle_pncp && (
          <a
            className="candidate-preview-utility"
            href={getPncpEditalUrl(candidate)}
            target="_blank"
            rel="noopener noreferrer"
            aria-label="Ver Edital no PNCP"
            title="Ver Edital no PNCP"
          >
            <ExternalLink size={13} aria-hidden="true" />
          </a>
        )}
        {sourceSystemUrl && (
          <a
            className="candidate-preview-utility"
            href={sourceSystemUrl}
            target="_blank"
            rel="noopener noreferrer"
            aria-label="Sistema de origem"
            title="Sistema de origem"
          >
            <ExternalLink size={13} aria-hidden="true" />
          </a>
        )}
        <button
          type="button"
          className="candidate-preview-utility"
          aria-label="Fechar"
          title="Fechar"
          onClick={handleClose}
        >
          <X size={13} aria-hidden="true" />
        </button>
      </div>
    );
  };

  return (
    <>
      {!embedded && (
        <div
          onClick={handleClose}
          data-testid="preview-backdrop"
          className="candidate-preview-backdrop"
          data-phase={isClosing ? 'exiting' : 'open'}
        />
      )}

      <div
        id="candidate-preview-panel"
        data-testid="candidate-preview-panel"
        data-candidate-id={candidate?.id}
        ref={dialogRef}
        onClick={(event) => event.stopPropagation()}
        className={`candidate-preview-panel ${embedded ? 'candidate-preview-embedded' : 'candidate-preview-drawer'} placement-${effectiveDetailPlacement}${isClosing ? ' is-closing' : ''}`}
        data-phase={isClosing ? 'exiting' : 'open'}
        data-detail-placement={effectiveDetailPlacement}
        data-card-appearance={appearance}
        role="dialog"
        aria-modal={embedded ? undefined : 'true'}
        aria-label={embedded ? 'Detalhes do Edital' : undefined}
        aria-labelledby={embedded ? undefined : 'candidate-preview-title'}
        tabIndex={-1}
      >
        {!embedded && (
          <header className="candidate-preview-header">
            <h3 id="candidate-preview-title"><FileText size={18} /> Detalhes do Edital</h3>
            <button type="button" onClick={handleClose} className="candidate-preview-close">
              <X size={14} /> Fechar
            </button>
          </header>
        )}

        <div data-testid="candidate-detail-scroll" className="candidate-preview-content" onWheel={handleDetailWheel}>
          {embedded && !candidate && (
            <div className="candidate-preview-detail-nav">{renderEmbeddedUtilities()}</div>
          )}
          {isFetchingDetail && <p role="status" className="candidate-preview-status">{candidate ? 'Trocando detalhes…' : 'Carregando metadados e arquivos do PNCP...'}</p>}
          {isFetchingFiles && <p role="status" className="candidate-preview-status">Carregando anexos do PNCP...</p>}
          {selectedCandidateDetail?.request_error && (
            <div>
              <p role="status" className="candidate-preview-section-status">{selectedCandidateDetail.request_error}</p>
              <button type="button" disabled={isFetchingDetail || isFetchingFiles}
                onClick={() => openCandidateDetail(candidate.id)}>Tentar novamente</button>
            </div>
          )}
          {!candidate && !isFetchingDetail ? (
            <div className="candidate-preview-empty">Sem detalhes disponíveis.</div>
          ) : candidate ? (
            <>
              {!embedded && (
                <section className="candidate-preview-summary">
                  <div className="candidate-preview-summary-kicker">
                    <span>{candidate.numero_controle_pncp}</span>
                    <div className="candidate-preview-summary-actions">
                      {candidate.numero_controle_pncp && (
                        <a href={getPncpEditalUrl(candidate)} target="_blank" rel="noopener noreferrer">
                          <ExternalLink size={12} /> Ver Edital no PNCP
                        </a>
                      )}
                      {sourceSystemUrl && (
                        <a href={sourceSystemUrl} target="_blank" rel="noopener noreferrer">
                          <ExternalLink size={12} /> Sistema de origem
                        </a>
                      )}
                    </div>
                  </div>
                  <h2>{candidate.title || 'Sem título'}</h2>
                  <p>{candidate.description || 'Sem descrição cadastrada'}</p>
                  <dl className="candidate-preview-summary-grid">
                    {candidate.orgao_nome && <div><dt>Órgão</dt><dd>{candidate.orgao_nome}</dd></div>}
                    {local && <div><dt>Local</dt><dd>{local}</dd></div>}
                    <div><dt>Valor Estimado</dt><dd>{formatEstimatedValue(candidate.valor_estimado, candidate.sigiloso)}</dd></div>
                    <div><dt>Valor Homologado</dt><dd>{formatHomologatedValue(candidate.valor_homologado)}</dd></div>
                    {candidate.data_publicacao && <div><dt>Data</dt><dd>{candidate.data_publicacao}</dd></div>}
                  </dl>
                </section>
              )}

              <div className={showSideContext ? 'candidate-preview-sticky-head' : undefined}>
                {showSideContext && (
                  <button
                    type="button"
                    className="candidate-preview-side-context"
                    title={`Voltar ao card de ${candidate.title || 'contratação selecionada'}`}
                    aria-label={`Voltar ao card de ${candidate.title || 'contratação selecionada'}`}
                    onClick={() => revealCandidate(candidate.id, { expandItems: false })}
                  >
                    <strong className="candidate-preview-side-title">{candidate.title || 'Contratação selecionada'}</strong>
                    <span className="candidate-preview-side-meta">
                      {candidate.orgao_nome && <span><b>Órgão:</b> {candidate.orgao_nome}</span>}
                      {local && <span><b>Local:</b> {local}</span>}
                    </span>
                    <span className="candidate-preview-side-values">
                      <span><b>Valor Estimado:</b> {formatEstimatedValue(candidate.valor_estimado, candidate.sigiloso)}</span>
                      <span><b>Valor Homologado:</b> {formatHomologatedValue(candidate.valor_homologado)}</span>
                    </span>
                  </button>
                )}
                <div className="candidate-preview-detail-nav">
                  {renderTabs()}
                  {renderEmbeddedUtilities()}
                </div>
              </div>

              {tabs.map((tab) => {
                const section = tab.id === 'files' ? documentSection : selectedCandidateDetail?.sections?.[tab.id];
                const status = {
                  partial: 'Dados parciais', failed: 'Falha ao carregar', stale: 'Dados desatualizados',
                  deferred: 'Carregamento pendente', not_available: 'Dados indisponíveis',
                }[section?.state];
                const shouldShowPendingEmpty = Boolean(status || (tab.id === 'files' && isFetchingFiles));

                return (
                  <div
                    key={tab.id}
                    hidden={activeTab !== tab.id}
                    role="tabpanel"
                    id={`candidate-detail-panel-${tab.id}`}
                    aria-labelledby={`candidate-detail-tab-${tab.id}`}
                    tabIndex={0}
                    className="candidate-preview-tab-panel"
                  >
                    {status && <p role="status" className="candidate-preview-section-status">{status}{section.errors?.length ? `: ${section.errors.join('; ')}` : '.'}</p>}
                    {!selectedCandidateDetail?.request_error && (section?.state === 'failed' || section?.errors?.length > 0) && (
                      <button type="button" disabled={isFetchingDetail || isFetchingFiles}
                        onClick={() => openCandidateDetail(candidate.id)}>
                        Tentar novamente
                      </button>
                    )}
                    {section?.warnings?.length > 0 && <p role="status" className="candidate-preview-section-status">{section.warnings.join('; ')}</p>}
                    {section?.omitted_count > 0 && (
                      <p className="candidate-preview-section-status">{tab.id === 'files'
                        ? `Projeção de anexos do dossiê incompleta: ${section.omitted_count} registros omitidos.`
                        : `Exibindo ${tab.rows.length} de ${section.total_count} registros; ${section.omitted_count} omitidos nesta projeção.`}</p>
                    )}
                    {tab.rows.length === 0 && (
                      <div className="candidate-preview-empty-state">
                        {shouldShowPendingEmpty ? 'Ainda sem dados disponíveis nesta seção.' : 'Nenhum registro informado nesta seção.'}
                      </div>
                    )}

                    {tab.id === 'items' && items.length > 0 && (
                      <div className="candidate-preview-table-wrap">
                        <table className="candidate-preview-items-table">
                          <thead>
                            <tr>
                              <th>Item #</th>
                              <th>Descrição</th>
                              <th>Qtd</th>
                              <th>Unidade</th>
                              <th>Valor Unitário</th>
                              <th>Valor Total</th>
                            </tr>
                          </thead>
                          <tbody>
                            {items.map((item, index) => {
                              const number = itemField(item, 'numeroItem', 'numero_item');
                              const quantity = itemField(item, 'quantidade');
                              const unit = itemField(item, 'unidadeMedida', 'unidade_medida', 'unidade');
                              const unitValue = itemField(item, 'valorUnitarioEstimado', 'valor_unitario_estimado', 'valor_unitario');
                              const totalValue = itemField(item, 'valorTotal', 'valor_total');
                              return (
                                <tr key={number ?? item?.id ?? index}>
                                  <td>{number ?? '—'}</td>
                                  <td>{item?.descricao || 'Descrição não informada'}</td>
                                  <td>
                                    <span className="candidate-preview-sr-only">Qtd: {quantity ?? '—'}</span>
                                    <span aria-hidden="true">{quantity ?? '—'}</span>
                                  </td>
                                  <td>{unit ?? '—'}</td>
                                  <td>{formatCurrency(unitValue)}</td>
                                  <td>{formatCurrency(totalValue)}</td>
                                </tr>
                              );
                            })}
                          </tbody>
                        </table>
                      </div>
                    )}

                    {tab.id === 'files' && arquivos.length > 0 && (
                      <div className="candidate-preview-documents">
                        {candidate && (
                          <div className="candidate-preview-files-actions">
                            <button
                              type="button"
                              onClick={() => downloadCandidateFilesZip(candidate.id)}
                              disabled={isDownloadingZip}
                              title="Baixar todos os anexos da contratação, incluindo atas e contratos, em arquivo ZIP"
                            >
                              {isDownloadingZip ? <Loader2 size={12} className="animate-spin" /> : <Archive size={12} />}
                              {isDownloadingZip ? 'Baixando…' : 'Baixar todos (ZIP)'}
                            </button>
                          </div>
                        )}
                        {arquivos.map((file, index) => {
                          const url = file?.url || getSourceSystemUrl(file);
                          const title = file?.titulo || file?.nome || file?.tipo_documento_nome || 'Arquivo sem título';
                          const meta = fileMetadata(file);
                          const content = (
                            <>
                              <span className="candidate-preview-file-icon">{fileExtensionLabel(file)}</span>
                              <span className="candidate-preview-document-copy">
                                <b>{title}</b>
                                {meta && <small>{meta}</small>}
                              </span>
                              {url && <span className="candidate-preview-doc-action">Abrir</span>}
                            </>
                          );
                          return url ? (
                            <a
                              key={file?.id ?? file?.sequencialDocumento ?? index}
                              href={url}
                              target="_blank"
                              rel="noreferrer"
                              className="candidate-preview-document-row"
                            >
                              {content}
                            </a>
                          ) : (
                            <div key={file?.id ?? file?.sequencialDocumento ?? index} className="candidate-preview-document-row is-static">
                              {content}
                            </div>
                          );
                        })}
                      </div>
                    )}

                    {(tab.id === 'atas' || tab.id === 'contratos') && tab.rows.length > 0 && (
                      <div className="candidate-preview-related-list">
                        {tab.rows.map((row, index) => {
                          const title = relatedTitle(row, tab.id);
                          const identity = relatedIdentity(row, tab.id);
                          const source = tab.id === 'atas' ? 'ata' : 'contrato';
                          const files = identity ? allFiles.filter(file => fileSource(file) === source
                            && String(file.source_entity_id) === String(identity)) : [];
                          return (
                            <div key={identity || row.id || index} className={`candidate-preview-related-row is-${tab.id}`}>
                              <b>{title}</b>
                              {tab.id === 'atas' ? (
                                <span>Vigência: {formatPncpDate(row.dataVigenciaInicio)} a {formatPncpDate(row.dataVigenciaFim)}</span>
                              ) : <>
                                <span title={row.nomeRazaoSocialFornecedor}>{row.nomeRazaoSocialFornecedor || 'Fornecedor não informado'}</span>
                                <span className="candidate-preview-related-value">{formatCurrency(row.valorGlobal)}</span>
                              </>}
                              <RelatedFiles files={files} loading={isFetchingFiles}
                                state={fileAcquisition?.resources?.[`${source}_files:${identity}`]} />
                            </div>
                          );
                        })}
                      </div>
                    )}
                  </div>
                );
              })}
            </>
          ) : null}
        </div>
      </div>
    </>
  );
}
