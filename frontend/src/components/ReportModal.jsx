import React, { useState, useEffect, useCallback, useRef } from 'react';
import { useWorkspaceStore } from '../store/workspaceStore';
import { useDialogFocusTrap } from '../hooks/useDialogFocusTrap';

export function ReportModal() {
  const {
    currentWorkspace,
    candidates,
    isReportModalOpen,
    setReportModalOpen,
    isFetchingReportPreview,
    reportPreviewData,
    reportPreviewRequest,
    reportPreviewError,
    reportExportError,
    reportTargets,
    reportTargetsWorkspaceId,
    reportTargetsError,
    isFetchingReportTargets,
    fetchReportTargets,
    invalidateReportPreview,
    clearReportState,
    fetchReportPreview,
    exportReport
  } = useWorkspaceStore();

  const [selectedIds, setSelectedIds] = useState([]);
  const [metricaRef, setMetricaRef] = useState('mediana');
  const [observacoes, setObservacoes] = useState('');
  const [targetSelection, setTargetSelection] = useState(null);
  const [selectionReady, setSelectionReady] = useState(false);
  const selectionEditedRef = useRef(false);
  const [isExporting, setIsExporting] = useState(false);
  const [isClosing, setIsClosing] = useState(false);
  const isClosingRef = useRef(false);
  const handleClose = useCallback(() => {
    if (isClosingRef.current) return;
    clearReportState();
    if (window.matchMedia?.('(prefers-reduced-motion: reduce)').matches) {
      setReportModalOpen(false);
      return;
    }
    isClosingRef.current = true;
    setIsClosing(true);
  }, [setReportModalOpen, clearReportState]);
  useEffect(() => {
    if (!isClosing) return undefined;
    if (!isReportModalOpen) {
      isClosingRef.current = false;
      setIsClosing(false);
      return undefined;
    }
    const fallback = window.setTimeout(() => {
      isClosingRef.current = false;
      setReportModalOpen(false);
      setIsClosing(false);
    }, 180);
    return () => window.clearTimeout(fallback);
  }, [isClosing, isReportModalOpen, setReportModalOpen]);
  const dialogRef = useDialogFocusTrap(isReportModalOpen, handleClose);

  const workspaceId = currentWorkspace?.id;
  const targetsReady = reportTargetsWorkspaceId === workspaceId;
  const availableTargets = targetsReady ? reportTargets.filter(target => target.included) : [];
  const selectedTarget = availableTargets.find(target => (
    targetSelection?.workspaceId === workspaceId && target.key === targetSelection.key
  )) || availableTargets[0] || null;
  const selectedTargetKey = selectedTarget?.key || null;

  useEffect(() => {
    if (!isReportModalOpen || !workspaceId) return undefined;
    selectionEditedRef.current = false;
    setSelectionReady(false);
    setTargetSelection(null);
    setIsExporting(false);
    fetchReportTargets();
    return () => clearReportState();
  }, [isReportModalOpen, workspaceId, fetchReportTargets, clearReportState]);

  // Exclusions are a reversible user decision. Machine triage remains
  // advisory and must not silently remove candidates from the default sample.
  useEffect(() => {
    if (isReportModalOpen && candidates) {
      const availableIds = new Set(candidates.map(c => c.id));
      setSelectedIds(previous => {
        const next = selectionEditedRef.current
          ? previous.filter(id => availableIds.has(id))
          : candidates.filter(c => c.user_disposition !== 'excluded').map(c => c.id);
        return previous.length === next.length && previous.every((id, index) => id === next[index])
          ? previous : next;
      });
      setSelectionReady(true);
    } else {
      setSelectionReady(false);
    }
  }, [isReportModalOpen, candidates, workspaceId]);

  // Recarrega a prévia quando os selecionados ou a métrica mudam
  useEffect(() => {
    if (isReportModalOpen && !isClosing && selectionReady && workspaceId && selectedTargetKey) {
      fetchReportPreview(
        selectedIds,
        metricaRef,
        observacoes,
        selectedTargetKey
      );
    }
  }, [isReportModalOpen, isClosing, selectionReady, workspaceId, selectedTargetKey, selectedIds,
    metricaRef, observacoes, fetchReportPreview]);

  if (!isReportModalOpen) return null;

  const handleToggleCandidate = (id) => {
    selectionEditedRef.current = true;
    setSelectedIds(prev =>
      prev.includes(id) ? prev.filter(item => item !== id) : [...prev, id]
    );
  };

  const handleSelectAll = () => {
    selectionEditedRef.current = true;
    if (selectedIds.length === candidates.length) {
      setSelectedIds([]);
    } else {
      setSelectedIds(candidates.map(c => c.id));
    }
  };

  const handleExport = async (format) => {
    if (!canExport) return;
    setIsExporting(true);
    try {
      await exportReport(selectedIds, metricaRef, observacoes, format, selectedTarget.key);
    } finally {
      setIsExporting(false);
    }
  };

  // Match the rendered form as well as the server response. This also hides the
  // old sample during the render before the next request effect starts.
  const request = reportPreviewRequest;
  const previewIsCurrent = selectedTarget && request?.workspaceId === workspaceId
    && request.body.reference_target_key === selectedTarget.key
    && reportPreviewData?.reference_target_key === selectedTarget.key
    && request.body.metrica_referencia === metricaRef
    && request.body.observacoes_usuario === observacoes
    && JSON.stringify(request.body.candidate_ids) === JSON.stringify(selectedIds);
  const previewData = previewIsCurrent ? reportPreviewData : null;
  const stats = previewData?.estatisticas || {};
  const evidence = previewData?.price_evidence;
  const qualitative = evidence?.qualitative;
  const money = value => value == null ? "—" : value.toLocaleString("pt-BR", { style: "currency", currency: "BRL" });
  const hasReportData = Number(stats.quantidade_amostras) > 0;
  const showReportControls = Boolean(selectedTarget && !reportPreviewError && (!previewData || hasReportData || qualitative));
  const targetsLoading = isFetchingReportTargets || (!targetsReady && !reportTargetsError);
  const canExport = Boolean(previewData && !isFetchingReportPreview
    && !reportPreviewError && !reportTargetsError && !isExporting && !isClosing && (qualitative || (hasReportData && selectedIds.length)));

  return (
    <div className={`fixed inset-0 z-50 flex items-center justify-center bg-slate-900/60 backdrop-blur-sm p-4 overflow-y-auto report-modal-overlay${isClosing ? ' is-closing' : ''}`}>
      <div
        ref={dialogRef}
        className={`bg-white rounded-2xl shadow-2xl w-full max-w-4xl max-h-[90vh] flex flex-col border border-slate-100 overflow-hidden text-slate-800 report-modal${isClosing ? ' is-closing' : ''}`}
        data-phase={isClosing ? 'exiting' : 'open'}
        role="dialog"
        aria-modal="true"
        aria-labelledby="report-modal-title"
        tabIndex={-1}
      >
        
        {/* Modal Header */}
        <div className="bg-slate-900 text-white p-6 flex justify-between items-center shrink-0 report-modal-header" style={{ fontFamily: "'Raleway', sans-serif" }}>
          <div>
            <div className="flex items-center space-x-2">
              <h2 id="report-modal-title" className="text-xl font-bold tracking-tight">Relatório de Fechamento & Pesquisa de Mercado</h2>
            </div>
            <p className="text-slate-400 text-xs mt-1">Consolidação Estatística (Art. 23 da Lei 14.133/2021) e Parecer Auditável</p>
          </div>
          <button
            onClick={handleClose}
            aria-label="Fechar relatório"
            className="text-slate-400 hover:text-white text-2xl font-semibold leading-none p-1 rounded-lg hover:bg-slate-800 transition-colors report-modal-close"
          >
            &times;
          </button>
        </div>

        {/* Modal Body */}
        <div className="p-6 overflow-y-auto space-y-6 report-modal-body" style={{ fontFamily: "'Raleway', sans-serif" }}>
          
          {/* Quadro Sintético de Estatísticas Art. 23 */}
          <div>
            <div className="mb-4 space-y-2">
              <label htmlFor="report-research-target" className="block text-xs font-bold text-slate-700 uppercase">
                Alvo da pesquisa
              </label>
              <select
                id="report-research-target"
                value={selectedTarget?.key || ''}
                disabled={targetsLoading || !availableTargets.length || isExporting}
                onChange={event => {
                  invalidateReportPreview();
                  setTargetSelection({ workspaceId, key: event.target.value });
                }}
                className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
              >
                {!availableTargets.length && <option value="">Selecione um alvo confirmado</option>}
                {targetsReady && reportTargets.map(target => (
                  <option key={target.key} value={target.key} disabled={!target.included}>
                    {target.description || target.key}{!target.included ? ' (fora da pesquisa)' : ''}
                  </option>
                ))}
              </select>
              {selectedTarget && (
                <p className="text-xs text-slate-600">Unidade do alvo: {selectedTarget.unit || 'não informada'}</p>
              )}
            </div>
            <h3 className="text-sm font-bold text-slate-700 uppercase tracking-wider mb-3 flex items-center gap-2">
              Quadro Estatístico Apurado
            </h3>
            
            {reportTargetsError ? (
              <div role="alert" className="p-3 rounded-xl bg-red-50 text-sm text-red-800">
                {reportTargetsError}
                <button onClick={fetchReportTargets} className="ml-3 underline">Tentar novamente</button>
              </div>
            ) : targetsLoading ? (
              <p role="status">Carregando alvos confirmados da pesquisa...</p>
            ) : !selectedTarget ? (
              <p role="status">Nenhum alvo confirmado está incluído na pesquisa.</p>
            ) : reportPreviewError ? (
              <div role="alert" className="p-3 rounded-xl bg-red-50 text-sm text-red-800">
                {reportPreviewError}
                <button
                  onClick={() => fetchReportPreview(selectedIds, metricaRef, observacoes, selectedTarget.key)}
                  className="ml-3 underline"
                >Tentar novamente</button>
              </div>
            ) : isFetchingReportPreview || !previewData ? (
              <div className="p-8 text-center bg-slate-50 rounded-xl border border-slate-200 text-slate-500 animate-pulse">
                Calculando estatísticas e sintetizando dados da amostra...
              </div>
            ) : !hasReportData ? (
              <div className="report-unavailable" role="status">
                <div className="report-unavailable-title">Relatório Art. 23 indisponível</div>
                <p>A Pesquisa de Preços ainda não possui evidências admitidas para gerar este relatório.</p>
                <p className="report-unavailable-hint">
                  Conclua a coleta e a avaliação das observações de preço para habilitar as estatísticas e os arquivos de exportação.
                </p>
              </div>
            ) : (
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 report-stats-grid">
                <div className="bg-teal-50 border border-teal-200 rounded-xl p-3 text-center">
                  <div className="text-xs text-teal-700 font-semibold uppercase">Amostras Válidas</div>
                  <div className="text-2xl font-black text-teal-900 mt-1">{stats.quantidade_amostras}</div>
                </div>

                <div className="bg-slate-50 border border-slate-200 rounded-xl p-3 text-center">
                  <div className="text-xs text-slate-500 font-semibold uppercase">Média Aritmética</div>
                  <div className="text-lg font-bold text-slate-800 mt-1">
                    {money(stats.media)}
                  </div>
                </div>

                <div className="bg-emerald-50 border border-emerald-300 rounded-xl p-3 text-center ring-2 ring-emerald-500/20">
                  <div className="text-xs text-emerald-700 font-semibold uppercase">Mediana (P50)</div>
                  <div className="text-lg font-black text-emerald-900 mt-1">
                    {money(stats.mediana)}
                  </div>
                </div>

                <div className="bg-slate-50 border border-slate-200 rounded-xl p-3 text-center">
                  <div className="text-xs text-slate-500 font-semibold uppercase">P25 — P75</div>
                  <div className="text-xs font-bold text-slate-700 mt-2">
                    {money(stats.percentil_25)} — {money(stats.percentil_75)}
                  </div>
                </div>
              </div>
            )}

            {hasReportData && previewData?.collection && (
              <div role="status" className="mt-3 p-3 rounded-xl border border-amber-200 bg-amber-50 text-xs text-slate-800">
                <p className="font-semibold">
                  {previewData.collection.below_minimum ? 'Amostra insuficiente'
                    : previewData.collection.limitation_required ? 'Mínimo atingido com limitação'
                      : previewData.collection.target_met ? 'Meta de coleta atingida' : 'Coleta em andamento'}
                </p>
                <p>{previewData.collection.direct_observations} observações de fontes distintas · Mínimo: {previewData.collection.minimum_direct_observations} · Meta: {previewData.collection.target_direct_observations}</p>
                {previewData.limitation && <p>{previewData.limitation}</p>}
              </div>
            )}

            {/* Seleção de Métrica de Referência */}
            {showReportControls && <div className="mt-4 bg-slate-50 p-4 rounded-xl border border-slate-200 flex flex-col sm:flex-row items-start sm:items-center justify-between gap-3 report-metric-row">
              <span className="text-xs font-bold text-slate-700 uppercase">Preço de Referência Escolhido:</span>
              <div className="flex items-center gap-4 text-xs font-medium report-metric-options">
                <label className="flex items-center gap-2 cursor-pointer">
                  <input
                    type="radio"
                    name="metricaRef"
                    value="mediana"
                    checked={metricaRef === 'mediana'}
                    onChange={() => setMetricaRef('mediana')}
                    className="accent-teal-600 w-4 h-4"
                  />
                  <span>Mediana</span>
                </label>

                <label className="flex items-center gap-2 cursor-pointer">
                  <input
                    type="radio"
                    name="metricaRef"
                    value="media"
                    checked={metricaRef === 'media'}
                    onChange={() => setMetricaRef('media')}
                    className="accent-teal-600 w-4 h-4"
                  />
                  <span>Média Aritmética</span>
                </label>
              </div>
            </div>}

            {showReportControls && <div className="mt-3 bg-slate-50 p-4 rounded-xl border border-slate-200 flex flex-col sm:flex-row items-start sm:items-center justify-between gap-3 report-quantity-row">
              <span className="text-xs font-bold text-slate-700 uppercase">
                Quantidade confirmada no Referencial
              </span>
              <div className="flex items-center gap-3 report-quantity-controls">
                <span className="text-sm font-semibold text-slate-800">
                  {selectedTarget?.quantity != null ? selectedTarget.quantity : 'não informada'}
                </span>
                {previewData?.estimated_total != null && (
                  <span className="text-xs font-semibold text-slate-700">
                    Total estimado: R$ {Number(previewData.estimated_total).toLocaleString('pt-BR', {
                      minimumFractionDigits: 2,
                      maximumFractionDigits: 2
                    })}
                  </span>
                )}
              </div>
            </div>}
          </div>

          {qualitative ? (
            <section aria-label="Seleção registrada" className="space-y-2">
              <h3 className="text-sm font-bold text-slate-700 uppercase">Seleção registrada por alvo</h3>
              {evidence.primary_blockers?.length > 0 && (
                <div role="alert" className="p-3 rounded-xl bg-amber-50 text-sm">
                  Cálculo bloqueado: {evidence.primary_blockers.map(row => row.reason).join(", ")}
                </div>
              )}
              {!evidence.observations?.length && (
                <p role="status" className="text-sm text-slate-600">Nenhuma observação de preço registrada para este alvo.</p>
              )}
              {(evidence.observations || []).map(row => (
                <div key={row.id} className="border rounded-lg p-3 text-xs">
                  <p className="font-semibold">{row.description}</p>
                  <p>{row.assessment?.qualitative?.grau} · {row.assessment?.qualitative?.uso} · {money(row.comparable_value)}</p>
                  <p>{row.assessment?.qualitative?.justificativa}</p>
                  <p>{row.assessment?.qualitative?.justificativa_uso}</p>
                  {row.transformation && (
                    <p>
                      Base original: {money(row.transformation.source_value)} ({row.source_unit || "unidade não informada"}).
                      Base comparável: {money(row.comparable_value)} ({row.comparable_unit || "unidade não informada"}).
                      {row.transformation.formula && ` Fórmula: ${row.transformation.formula}.`}
                      {row.transformation.statistical_admission_state === "pending" && " Aceite pendente."}
                    </p>
                  )}
                  <p>{row.primary_sample ? "Incluída no cálculo" : "Fora do cálculo atual"}</p>
                </div>
              ))}
            </section>
          ) : (
          <div>
            <div className="flex items-center justify-between mb-2 report-sample-heading">
              <h3 className="text-sm font-bold text-slate-700 uppercase tracking-wider flex items-center gap-2">
                <span>📋</span> Candidatos para a Amostragem ({selectedIds.length}/{candidates?.length || 0})
              </h3>
              <button
                onClick={handleSelectAll}
                className="text-xs font-semibold text-teal-700 hover:text-teal-900 transition-colors"
              >
                {selectedIds.length === candidates?.length ? 'Desmarcar Todos' : 'Marcar Todos'}
              </button>
            </div>

            <div className="max-h-56 overflow-y-auto border border-slate-200 rounded-xl divide-y divide-slate-100 bg-slate-50/50 report-candidate-list">
              {candidates && candidates.length > 0 ? (
                candidates.map(cand => {
                  const isChecked = selectedIds.includes(cand.id);
                  const isPrioritized = cand.user_disposition === 'prioritized';
                  const isExcluded = cand.user_disposition === 'excluded';
                  const simPct = Math.round((cand.semantic_similarity || 0.5) * 100);

                  return (
                    <label
                      key={cand.id}
                      className={`flex items-center justify-between p-3 hover:bg-slate-100/80 cursor-pointer transition-colors text-xs report-candidate-row ${
                        isChecked ? 'bg-teal-50/40' : 'opacity-75'
                      }`}
                    >
                      <div className="flex items-center gap-3 pr-2 min-w-0 report-candidate-copy">
                        <input
                          type="checkbox"
                          checked={isChecked}
                          onChange={() => handleToggleCandidate(cand.id)}
                          className="accent-teal-600 w-4 h-4 rounded shrink-0"
                        />
                        <div className="truncate">
                          <div className="font-semibold text-slate-800 truncate">
                            {cand.title || cand.numero_controle_pncp}
                          </div>
                          <div className="text-slate-500 text-[11px] truncate">
                            {cand.orgao_nome} ({cand.uf}) • {cand.numero_controle_pncp}
                          </div>
                        </div>
                      </div>

                      <div className="flex items-center gap-3 shrink-0 report-candidate-meta">
                        <span className={`px-2.5 py-0.5 rounded-full font-bold text-[10px] ${
                          isExcluded
                            ? 'bg-amber-100 text-amber-800'
                            : isPrioritized || simPct >= 80
                              ? 'bg-emerald-100 text-emerald-800'
                              : 'bg-slate-100 text-slate-700'
                        }`}>
                          {isExcluded
                            ? 'Excluído pelo usuário'
                            : isPrioritized
                              ? 'Priorizado pelo usuário'
                              : simPct >= 80
                                ? 'Alta similaridade'
                                : 'Amostra Art. 23'}
                        </span>

                        <span className="font-bold text-slate-700">
                          {cand.valor_estimado ? `R$ ${cand.valor_estimado.toLocaleString('pt-BR')}` : 'S/ Valor'}
                        </span>
                      </div>
                    </label>
                  );
                })
              ) : (
                <div className="p-4 text-center text-slate-400">Nenhum candidato encontrado no workspace.</div>
              )}
            </div>
          </div>

          )}

          {/* Prévia da Síntese Executiva / Parecer */}
          {hasReportData && (
            <div className="space-y-3">
              <div>
                <h4 className="text-xs font-bold text-slate-700 uppercase tracking-wider mb-1">
                  📝 Síntese Executiva
                </h4>
                <div className="p-3 bg-slate-50 border border-slate-200 rounded-xl text-xs text-slate-700 leading-relaxed max-h-32 overflow-y-auto">
                  {previewData.sintese_executiva}
                </div>
              </div>

              <div>
                <h4 className="text-xs font-bold text-slate-700 uppercase tracking-wider mb-1">
                  ⚖️ Parecer Técnico Auditável (Art. 23)
                </h4>
                <div className="p-3 bg-slate-50 border border-slate-200 rounded-xl text-xs text-slate-700 leading-relaxed max-h-32 overflow-y-auto">
                  {previewData.parecer_tecnico_auditavel}
                </div>
              </div>
            </div>
          )}

          {/* Observações Customizadas */}
          {showReportControls && <div>
            <label className="block text-xs font-bold text-slate-700 uppercase tracking-wider mb-1">
              💬 Observações / Notas Adicionais do Usuário
            </label>
            <textarea
              value={observacoes}
              onChange={(e) => setObservacoes(e.target.value)}
              placeholder="Adicione ressalvas, regras locais ou observações técnicas adicionais..."
              className="w-full text-xs p-3 border border-slate-200 rounded-xl focus:ring-2 focus:ring-teal-500 focus:border-transparent outline-none resize-none h-20"
            />
          </div>}
          {reportExportError && <p role="alert" className="text-sm text-red-800">{reportExportError}</p>}
        </div>

        {/* Modal Footer / Download Actions */}
        <div className="bg-slate-50 p-4 border-t border-slate-200 flex flex-wrap items-center justify-between gap-3 shrink-0 report-modal-footer">
          <button
            onClick={handleClose}
            className="px-4 py-2 text-xs font-semibold text-slate-600 hover:text-slate-900 hover:bg-slate-200/60 rounded-xl transition-colors"
          >
            Cancelar
          </button>

          <div className="flex flex-wrap items-center gap-2 report-modal-actions">
            <button
              disabled={!canExport}
              onClick={() => handleExport('json')}
              className="px-3 py-2 text-xs font-bold text-slate-700 bg-white border border-slate-300 rounded-xl hover:bg-slate-100 disabled:opacity-50 transition-colors flex items-center gap-1.5"
            >
              <span>📘</span> JSON
            </button>

            <button
              disabled={!canExport}
              onClick={() => handleExport('pdf')}
              className="px-3 py-2 text-xs font-bold text-red-700 bg-red-50 border border-red-200 rounded-xl hover:bg-red-100 disabled:opacity-50 transition-colors flex items-center gap-1.5"
            >
              <span>📕</span> PDF
            </button>

            <button
              disabled={!canExport}
              onClick={() => handleExport('excel')}
              className="px-4 py-2 text-xs font-bold text-white bg-emerald-700 hover:bg-emerald-800 rounded-xl shadow-sm disabled:opacity-50 transition-colors flex items-center gap-2"
            >
              <span>📗</span> Baixar Excel (.xlsx 3 Abas)
            </button>
          </div>
        </div>

      </div>
    </div>
  );
}
