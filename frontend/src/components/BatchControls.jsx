import React from 'react';
import { useWorkspaceStore } from '../store/workspaceStore';
import { Bot, Play, Sparkles, Loader2 } from 'lucide-react';

export function BatchControls() {
  const currentWorkspace = useWorkspaceStore((state) => state.currentWorkspace);
  const candidates = useWorkspaceStore((state) => state.candidates);
  const evaluateBatch = useWorkspaceStore((state) => state.evaluateBatch);
  const toggleAutoTriage = useWorkspaceStore((state) => state.toggleAutoTriage);
  const isEvaluatingBatch = useWorkspaceStore((state) => state.isEvaluatingBatch);

  if (!currentWorkspace) return null;

  const evaluatedCount = candidates.filter((c) => c.slm_tier !== null && c.slm_tier !== undefined).length;
  const pendingCount = candidates.length - evaluatedCount;
  const isAutoTriageOn = !!currentWorkspace.auto_triage_enabled;

  return (
    <div style={{ padding: '12px 16px', backgroundColor: 'var(--color-surface-subtle)', border: '1px solid var(--color-border)', borderRadius: 'var(--radius-card)', marginBottom: '16px', display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: '16px' }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
        <Bot size={20} color="var(--color-primary)" />
        <div>
          <h4 style={{ fontSize: '14px', fontWeight: '600', color: 'var(--color-text)' }}>
            Triagem por SLM em Blocos
          </h4>
          <p style={{ fontSize: '12px', color: 'var(--color-text-secondary)' }}>
            {evaluatedCount} avaliados | <strong style={{ color: 'var(--color-primary)' }}>{pendingCount} pendentes</strong> na fila
          </p>
        </div>
      </div>

      <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
        {/* Toggle Auto-Triagem */}
        <button
          onClick={() => toggleAutoTriage(!isAutoTriageOn)}
          className={`codex-pill-btn ${isAutoTriageOn ? '' : 'codex-pill-btn-secondary'}`}
          style={{ padding: '6px 12px', fontSize: '12px', borderColor: isAutoTriageOn ? 'var(--color-primary)' : 'var(--color-border)' }}
          title="Ativar triagem contínua automática em background ao interagir com a fila"
        >
          ⚡ Auto-Triagem: {isAutoTriageOn ? 'LIGADA' : 'DESLIGADA'}
        </button>

        {isEvaluatingBatch ? (
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px', fontSize: '13px', fontWeight: '600', color: 'var(--color-primary)', fontFamily: 'var(--font-mono)' }}>
            <Loader2 size={16} className="animate-spin" /> Buscando metadados e triando bloco...
          </div>
        ) : (
          <>
            <button
              onClick={() => evaluateBatch(20)}
              disabled={pendingCount === 0}
              className="codex-pill-btn"
              style={{ padding: '6px 14px', fontSize: '12px' }}
            >
              <Play size={13} /> Triar 20
            </button>

            <button
              onClick={() => evaluateBatch(50)}
              disabled={pendingCount === 0}
              className="codex-pill-btn"
              style={{ padding: '6px 14px', fontSize: '12px' }}
            >
              <Play size={13} /> Triar 50
            </button>

            <button
              onClick={() => evaluateBatch(100)}
              disabled={pendingCount === 0}
              className="codex-pill-btn codex-pill-btn-secondary"
              style={{ padding: '6px 14px', fontSize: '12px' }}
            >
              <Sparkles size={13} /> Auto-100
            </button>
          </>
        )}
      </div>
    </div>
  );
}

