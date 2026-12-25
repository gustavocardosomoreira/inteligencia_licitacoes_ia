import React, { useState, useEffect, useCallback, useRef } from 'react';
import { useWorkspaceStore } from '../store/workspaceStore';
import { useDialogFocusTrap } from '../hooks/useDialogFocusTrap';

const PRIMARY_REASON_LABELS = {
  duplicate_source: 'Há mais de uma referência da mesma fonte na seleção principal.',
  no_target_basis_unit_value: 'Falta comprovar o preço unitário na base do alvo, a unidade ou a transformação aplicável.',
  estimated_before_explicit_supplementation: 'O uso de preços estimados publicados ainda precisa ser autorizado.',
  primary_population_blocked: 'Outra referência impede a conclusão do cálculo.',
  excluded_from_report_sample: 'Desmarcada para este relatório.',
  outside_primary_sample: 'Uso registrado fora da amostra principal.',
  not_primary_eligible: 'A referência não atende aos requisitos da amostra principal.',
  missing_indispensable_field: 'Falta preencher um dado indispensável.',
};

function primaryReasonLabel(reason) {
  return PRIMARY_REASON_LABELS[reason] || 'Há uma pendência na seleção que precisa ser verificada.';
}

export function ReportModal() {
  const {
    currentWorkspace,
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
    issuedReportHistory,
    issuedReportHistoryError,
    isFetchingIssuedReportHistory,
    fetchIssuedReportHistory,
    downloadIssuedReport,
    invalidateReportPreview,
    clearReportState,
    fetchReportPreview,
    exportReport
  } = useWorkspaceStore();

  const [metricaRef, setMetricaRef] = useState('mediana');
  const [observacoes, setObservacoes] = useState('');
  const [targetSelection, setTargetSelection] = useState(null);
  const [manualSelection, setManualSelection] = useState({});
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

  const selectedTargetKey = selectedTarget?.key;
  const selectedIds = manualSelection[selectedTargetKey] ?? null;

  useEffect(() => {
    if (!isReportModalOpen || !workspaceId) return undefined;
    setTargetSelection(null);
    setManualSelection({});
    setIsExporting(false);
    fetchReportTargets();
    fetchIssuedReportHistory();
    return () => clearReportState();
  }, [isReportModalOpen, workspaceId, fetchReportTargets, fetchIssuedReportHistory, clearReportState]);

  // A prévia usa a seleção registrada até o primeiro ajuste manual por alvo.
  useEffect(() => {
    if (isReportModalOpen && !isClosing && workspaceId && selectedTargetKey) {
      fetchReportPreview(
        metricaRef,
        observacoes,
        selectedTargetKey,
        ...(selectedIds === null ? [] : [selectedIds])
      );
    }
  }, [isReportModalOpen, isClosing, workspaceId, selectedTargetKey,
    metricaRef, observacoes, selectedIds, fetchReportPreview]);

  if (!isReportModalOpen) return null;

  const handleExport = async (format) => {
    if (!canExport) return;
    setIsExporting(true);
    try {
      await exportReport(metricaRef, observacoes, format, selectedTarget.key,
        ...(selectedIds === null ? [] : [selectedIds]));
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
    && JSON.stringify(request.body.report_observation_ids ?? null) === JSON.stringify(selectedIds);
  const previewData = previewIsCurrent ? reportPreviewData : null;
  const stats = previewData?.estatisticas || {};
  const evidence = previewData?.price_evidence;
  const qualitative = evidence?.qualitative;
  const registeredIds = evidence?.registered_primary_observation_ids
    ?? evidence?.intended_primary_observation_ids ?? [];
  const selectableIds = evidence?.report_selectable_observation_ids ?? registeredIds;
  const checkedIds = selectedIds ?? registeredIds;
  const toggleObservation = id => {
    setManualSelection(previous => {
      const current = previous[selectedTargetKey] ?? registeredIds;
      return { ...previous, [selectedTargetKey]: current.includes(id)
        ? current.filter(item => item !== id) : [...current, id] };
    });
  };
  const previewEligible = Array.isArray(evidence?.preview_eligible)
    ? new Set(evidence.preview_eligible.map(String)) : null;
  const primaryBlockers = evidence?.primary_blockers || [];
  const analysisCriteria = previewData?.analysis_criteria;
  const appliedCriteria = (analysisCriteria?.applied ?? []).filter(group => group.phrases.length > 0);
  const criteriaReviewIds = new Set(analysisCriteria?.review_observation_ids ?? []);
  const blockersByObservation = new Map(primaryBlockers.map(row => [String(row.observation_id), row.reason]));
  const money = value => value == null ? "—" : value.toLocaleString("pt-BR", { style: "currency", currency: "BRL" });
  const targetsLoading = isFetchingReportTargets || (!targetsReady && !reportTargetsError);
  const canExport = Boolean(previewData && qualitative && !isFetchingReportPreview
    && !reportPreviewError && !reportTargetsError && !isExporting && !isClosing);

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
                  onClick={() => fetchReportPreview(metricaRef, observacoes, selectedTarget.key,
                    ...(selectedIds === null ? [] : [selectedIds]))}
                  className="ml-3 underline"
                >Tentar novamente</button>
              </div>
            ) : isFetchingReportPreview || !previewData ? (
              <div className="p-8 text-center bg-slate-50 rounded-xl border border-slate-200 text-slate-500 animate-pulse">
                Calculando estatísticas e sintetizando dados da amostra...
              </div>
            ) : (
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 report-stats-grid">
                <div className="bg-teal-50 border border-teal-200 rounded-xl p-3 text-center">
                  <div className="text-xs text-teal-700 font-semibold uppercase">Amostras no cálculo</div>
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

            {previewData?.collection && (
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
            <div className="mt-4 bg-slate-50 p-4 rounded-xl border border-slate-200 flex flex-col sm:flex-row items-start sm:items-center justify-between gap-3 report-metric-row">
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
            </div>

            <div className="mt-3 bg-slate-50 p-4 rounded-xl border border-slate-200 flex flex-col sm:flex-row items-start sm:items-center justify-between gap-3">
              <span className="text-xs font-bold text-slate-700 uppercase">
                Quantidade confirmada no Referencial
              </span>
              <div className="flex items-center gap-3">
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
            </div>
          </div>

          {selectedIds !== null && !qualitative && !isFetchingReportPreview && (
            <button type="button" className="text-sm font-semibold text-teal-700" onClick={() => setManualSelection(previous => ({ ...previous, [selectedTargetKey]: null }))}>Restaurar seleção registrada</button>
          )}
          {qualitative && (
            <section aria-label="Seleção registrada" className="space-y-2">
              <h3 className="text-sm font-bold text-slate-700 uppercase">Seleção registrada por alvo</h3>
              <p className="text-xs text-slate-600">As observações principais vêm marcadas. Você também pode selecionar as complementares para compor a amostra deste relatório. As avaliações registradas pelo Maestro permanecem intactas.</p>
              <div className="flex flex-wrap gap-3 text-xs">
                <button type="button" className="font-semibold text-teal-700" onClick={() => setManualSelection(previous => ({ ...previous, [selectedTargetKey]: checkedIds.length ? [] : selectableIds }))}>
                  {checkedIds.length ? 'Desmarcar todas' : 'Marcar todas'}
                </button>
                <button type="button" className="font-semibold text-teal-700" onClick={() => setManualSelection(previous => ({ ...previous, [selectedTargetKey]: null }))}>
                  Restaurar seleção registrada
                </button>
              </div>
              {previewEligible !== null && (
                <p className="text-sm text-slate-700">
                  Referências aptas na prévia: <strong>{previewEligible.size}</strong>.
                  A inclusão definitiva depende da seleção validada.
                </p>
              )}
              {primaryBlockers.length > 0 && (
                <div role="alert" className="p-3 rounded-xl bg-amber-50 text-sm">
                  Cálculo bloqueado: {Array.from(new Set(primaryBlockers.map(row => primaryReasonLabel(row.reason)))).join(' ')}
                </div>
              )}
              {(appliedCriteria.length > 0 || analysisCriteria?.unknown_assessment_ids?.length > 0) && (
                <section aria-label="Critérios de análise aplicados à amostra" className="space-y-1 text-xs text-slate-700">
                  <h4 className="font-semibold">Critérios de análise aplicados à amostra</h4>
                  {appliedCriteria.map(group => (
                    <p key={group.version} className="whitespace-pre-line break-words">
                      <strong>Versão {group.version}</strong>{'\n'}{group.phrases.join('\n')}
                    </p>
                  ))}
                  {analysisCriteria?.unknown_assessment_ids?.length > 0 && (
                    <p>Há avaliações na amostra cuja versão de critérios é desconhecida.</p>
                  )}
                </section>
              )}
              {criteriaReviewIds.size > 0 && (
                <div role="alert" className="p-3 rounded-xl bg-amber-50 text-sm">
                  Confira o efeito da mudança de critérios nas referências sinalizadas.
                </div>
              )}
              {!evidence.observations?.length && (
                <p role="status" className="text-sm text-slate-600">Nenhuma observação de preço registrada para este alvo.</p>
              )}
              {(evidence.observations || []).map(row => {
                const isPreviewEligible = previewEligible?.has(String(row.id));
                const reason = blockersByObservation.get(String(row.id)) || row.primary_exclusion_reason;
                return (
                  <div key={row.id} className="border rounded-lg p-3 text-xs">
                    <label className="flex items-center gap-2 font-semibold">
                      <input type="checkbox" className="accent-teal-600" checked={checkedIds.includes(row.id)}
                        disabled={!selectableIds.includes(row.id)}
                        onChange={() => toggleObservation(row.id)} />
                      {row.description}
                    </label>
                    <p>{row.assessment?.qualitative?.grau} · {row.assessment?.qualitative?.uso} · {money(row.comparable_value)}</p>
                    <p>{row.assessment?.qualitative?.justificativa}</p>
                    <p>{row.assessment?.qualitative?.justificativa_uso}</p>
                    {row.notes && <p>Observações do preço: {row.notes}</p>}
                    {row.transformation && (
                      <p>
                        Base original: {money(row.transformation.source_value)} ({row.source_unit || "unidade não informada"}).
                        Base comparável: {money(row.comparable_value)} ({row.comparable_unit || "unidade não informada"}).
                        {row.transformation.formula && ` Fórmula: ${row.transformation.formula}.`}
                        {row.transformation.rationale && ` Justificativa: ${row.transformation.rationale}.`}
                      </p>
                    )}
                    {previewEligible !== null && (
                      <p className={isPreviewEligible ? 'font-semibold text-teal-800' : 'font-semibold text-slate-700'}>
                        {isPreviewEligible ? 'Apta para a prévia'
                          : reason === 'excluded_from_report_sample' ? 'Desmarcada para este relatório'
                          : reason === 'outside_primary_sample' ? 'Fora da seleção principal'
                            : `Aguardando ajuste: ${primaryReasonLabel(reason)}`}
                      </p>
                    )}
                    <p>{row.primary_sample ? "Incluída no cálculo" : "Fora do cálculo atual"}</p>
                    {criteriaReviewIds.has(row.id) && <p className="text-amber-800">Critérios a conferir nesta avaliação.</p>}
                  </div>
                );
              })}
            </section>
          )}

          <section aria-label="Histórico de PDFs emitidos" className="space-y-2">
            <div className="flex items-center justify-between gap-3">
              <h3 className="text-sm font-bold text-slate-700 uppercase">PDFs emitidos</h3>
              <button
                type="button"
                onClick={fetchIssuedReportHistory}
                disabled={isFetchingIssuedReportHistory}
                className="text-xs font-semibold text-slate-600 hover:text-slate-900 disabled:opacity-50"
              >
                Atualizar
              </button>
            </div>
            {issuedReportHistoryError && (
              <p role="alert" className="text-sm text-red-800">{issuedReportHistoryError}</p>
            )}
            {isFetchingIssuedReportHistory ? (
              <p role="status" className="text-sm text-slate-600">Carregando PDFs emitidos...</p>
            ) : issuedReportHistory.length === 0 ? (
              <p className="text-sm text-slate-600">Nenhum PDF foi emitido neste workspace.</p>
            ) : (
              <div className="space-y-2">
                {issuedReportHistory.map(report => (
                  <div key={report.id} className="border border-slate-200 rounded-lg p-3 text-xs">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div>
                        <p className="font-semibold text-slate-800">{report.filename}</p>
                        <p className="text-slate-600">
                          {report.created_at ? new Date(report.created_at).toLocaleString('pt-BR') : 'data não informada'}
                          {' · '}ID {report.id}
                        </p>
                        <p className="text-slate-600">
                          Workspace {report.workspace_id}
                          {' · '}Consulta: {report.query?.reference_target_key || 'alvo padrão'}
                          {' · '}{report.query?.metrica_referencia || 'mediana'}
                        </p>
                      </div>
                      <button
                        type="button"
                        onClick={() => downloadIssuedReport(report.id, report.filename)}
                        className="px-3 py-2 rounded-lg border border-slate-300 bg-white font-semibold hover:bg-slate-50"
                      >
                        Baixar original
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </section>

          {/* Prévia da Síntese Executiva / Parecer */}
          {previewData && (
            <div className="space-y-3">
              <div>
                <h4 className="text-xs font-bold text-slate-700 uppercase tracking-wider mb-1">
                  📝 Síntese Executiva Gerada pelo Maestro LLM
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
          <div>
            <label className="block text-xs font-bold text-slate-700 uppercase tracking-wider mb-1">
              💬 Observações / Notas Adicionais do Usuário
            </label>
            <textarea
              value={observacoes}
              onChange={(e) => setObservacoes(e.target.value)}
              placeholder="Adicione ressalvas, regras locais ou observações técnicas adicionais..."
              className="w-full text-xs p-3 border border-slate-200 rounded-xl focus:ring-2 focus:ring-teal-500 focus:border-transparent outline-none resize-none h-20"
            />
          </div>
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
