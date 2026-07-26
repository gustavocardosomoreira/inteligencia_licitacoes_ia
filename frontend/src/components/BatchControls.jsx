import React from 'react';
import { useWorkspaceStore } from '../store/workspaceStore';
import { Bot, Play, Sparkles, Loader2, Archive, Layers } from 'lucide-react';

export function BatchControls() {
  const currentWorkspace = useWorkspaceStore((state) => state.currentWorkspace);
  const candidates = useWorkspaceStore((state) => state.candidates);
  const evaluateBatch = useWorkspaceStore((state) => state.evaluateBatch);
  const toggleAutoTriage = useWorkspaceStore((state) => state.toggleAutoTriage);
  const toggleLlmBatch = useWorkspaceStore((state) => state.toggleLlmBatch);
  const isEvaluatingBatch = useWorkspaceStore((state) => state.isEvaluatingBatch);
  const downloadAllFilesZip = useWorkspaceStore((state) => state.downloadAllFilesZip);
  const isDownloadingZip = useWorkspaceStore((state) => state.isDownloadingZip);

  if (!currentWorkspace) return null;

  const evaluatedCount = candidates.filter((c) => (c.triagem_resultado ?? c.slm_tier) !== null && (c.triagem_resultado ?? c.slm_tier) !== undefined).length;
  const pendingCount = candidates.length - evaluatedCount;
  const isAutoTriageOn = !!currentWorkspace.auto_triage_enabled;
  const isLlmBatchOn = !!currentWorkspace.llm_batch_enabled;
  const llmBatchSize = currentWorkspace.llm_batch_size || 10;

  return (
    <div style={{ padding: '4px 10px', backgroundColor: 'var(--color-surface)', border: '1px solid var(--color-border)', borderRadius: 'var(--radius-card)', marginBottom: '6px', display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: '8px', flexWrap: 'wrap' }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
        <Bot size={16} color="var(--color-primary)" />
        <span style={{ fontSize: '12px', fontWeight: '600', color: 'var(--color-text)', fontFamily: 'var(--font-display)' }}>
          Triagem Lote:
        </span>
        <span style={{ fontSize: '11px', color: 'var(--color-text-secondary)' }}>
          {evaluatedCount} avaliados | <strong style={{ color: 'var(--color-primary)' }}>{pendingCount} pendentes</strong>
        </span>
      </div>

      <div style={{ display: 'flex', alignItems: 'center', gap: '6px', flexWrap: 'wrap' }}>
        {/* Download All Files ZIP Button */}
        <button
          onClick={downloadAllFilesZip}
          disabled={isDownloadingZip}
          className="codex-pill-btn codex-pill-btn-secondary"
          style={{ padding: '3px 8px', fontSize: '11px', display: 'flex', alignItems: 'center', gap: '4px' }}
          title="Baixar e compactar em formato ZIP todos os anexos e editais"
        >
          {isDownloadingZip ? (
            <>
              <Loader2 size={11} className="animate-spin" /> Baixando...
            </>
          ) : (
            <>
              <Archive size={11} /> Baixar Anexos ZIP
            </>
          )}
        </button>

        {/* Toggle LLM Prompt Batching */}
        <div style={{ display: 'flex', alignItems: 'center', gap: '2px' }}>
          <button
            onClick={() => toggleLlmBatch(!isLlmBatchOn, llmBatchSize)}
            className={`codex-pill-btn ${isLlmBatchOn ? '' : 'codex-pill-btn-secondary'}`}
            style={{ padding: '3px 8px', fontSize: '11px', display: 'flex', alignItems: 'center', gap: '4px' }}
            title="Agrupar múltiplos candidatos em 1 único prompt LLM"
          >
            <Layers size={11} /> Lote LLM: {isLlmBatchOn ? 'ON' : 'OFF'}
          </button>

          {isLlmBatchOn && (
            <select
              value={llmBatchSize}
              onChange={(e) => toggleLlmBatch(true, parseInt(e.target.value, 10))}
              style={{
                padding: '2px 4px',
                fontSize: '11px',
                borderRadius: 'var(--radius-sm)',
                border: '1px solid var(--color-border)',
                backgroundColor: 'var(--color-surface)',
                color: 'var(--color-text)',
                cursor: 'pointer'
              }}
              title="Tamanho do lote por chamada LLM"
            >
              <option value={5}>5</option>
              <option value={10}>10</option>
              <option value={15}>15</option>
              <option value={20}>20</option>
            </select>
          )}
        </div>

        {/* Toggle Auto-Triagem */}
        <button
          onClick={() => toggleAutoTriage(!isAutoTriageOn)}
          className={`codex-pill-btn ${isAutoTriageOn ? '' : 'codex-pill-btn-secondary'}`}
          style={{ padding: '3px 8px', fontSize: '11px' }}
          title="Ativar triagem contínua automática"
        >
          ⚡ Auto: {isAutoTriageOn ? 'ON' : 'OFF'}
        </button>

        {isEvaluatingBatch ? (
          <div style={{ display: 'flex', alignItems: 'center', gap: '6px', fontSize: '11px', fontWeight: '600', color: 'var(--color-primary)', fontFamily: 'var(--font-mono)' }}>
            <Loader2 size={13} className="animate-spin" /> Triando...
          </div>
        ) : (
          <>
            <button
              onClick={() => evaluateBatch(20)}
              disabled={pendingCount === 0}
              className="codex-pill-btn"
              style={{ padding: '3px 8px', fontSize: '11px' }}
            >
              <Play size={11} /> Triar 20
            </button>

            <button
              onClick={() => evaluateBatch(50)}
              disabled={pendingCount === 0}
              className="codex-pill-btn"
              style={{ padding: '3px 8px', fontSize: '11px' }}
            >
              <Play size={11} /> Triar 50
            </button>

            <button
              onClick={() => evaluateBatch(100)}
              disabled={pendingCount === 0}
              className="codex-pill-btn codex-pill-btn-secondary"
              style={{ padding: '3px 8px', fontSize: '11px' }}
            >
              <Sparkles size={11} /> Auto-100
            </button>
          </>
        )}
      </div>
    </div>
  );
}

