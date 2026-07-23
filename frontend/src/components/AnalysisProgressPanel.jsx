import React, { useState } from 'react';
import { Loader2, CheckCircle2, AlertCircle, Play, XOctagon, Filter, CornerDownRight, Sparkles } from 'lucide-react';

export function AnalysisProgressPanel({
  status, // 'idle' | 'iniciando' | 'varredura' | 'analisando' | 'checkpoint' | 'concluido' | 'erro'
  progresso, // { atual, total }
  mensagemStatus,
  checkpointData, // { checkpoint_id, mensagem, opcoes }
  onResponderCheckpoint, // (payload) => void
  onCancelar // () => void
}) {
  const [customText, setCustomText] = useState('');
  const [showRedirectInput, setShowRedirectInput] = useState(false);

  if (!status || status === 'idle') return null;

  const handleRedirectSubmit = (e) => {
    e.preventDefault();
    onResponderCheckpoint({
      acao: 'redirecionar',
      mensagem_livre: customText
    });
    setCustomText('');
    setShowRedirectInput(false);
  };

  const getStatusColor = () => {
    switch (status) {
      case 'checkpoint': return '#eab308';
      case 'concluido': return '#22c55e';
      case 'erro': return '#ef4444';
      default: return 'var(--color-primary)';
    }
  };

  return (
    <div
      style={{
        position: 'sticky',
        top: 0,
        zIndex: 100,
        marginBottom: '16px',
        borderRadius: 'var(--radius-md)',
        border: `1.5px solid ${getStatusColor()}`,
        backgroundColor: 'var(--color-surface, #1e1e2d)',
        boxShadow: '0 8px 24px rgba(0, 0, 0, 0.25)',
        padding: '16px 20px',
        transition: 'all 0.3s ease'
      }}
    >
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
          {status === 'analisando' || status === 'iniciando' ? (
            <Loader2 size={20} color="var(--color-primary)" className="animate-spin" />
          ) : status === 'checkpoint' ? (
            <Sparkles size={20} color="#eab308" />
          ) : status === 'concluido' ? (
            <CheckCircle2 size={20} color="#22c55e" />
          ) : (
            <AlertCircle size={20} color="#ef4444" />
          )}

          <div>
            <h4 style={{ fontSize: '14px', fontWeight: '700', color: 'var(--color-text)', display: 'flex', alignItems: 'center', gap: '8px' }}>
              🧠 Agente Maestro — Análise Profunda
              {progresso?.total > 0 && (
                <span style={{ fontSize: '12px', fontFamily: 'var(--font-mono)', fontWeight: '600', color: 'var(--color-text-secondary)' }}>
                  [{progresso.atual || 0}/{progresso.total}]
                </span>
              )}
            </h4>
            <p style={{ fontSize: '12px', color: 'var(--color-text-secondary)', marginTop: '2px' }}>
              {mensagemStatus || 'Processando varredura de PDFs e metadados...'}
            </p>
          </div>
        </div>

        {status === 'analisando' && onCancelar && (
          <button
            onClick={onCancelar}
            className="codex-pill-btn codex-pill-btn-secondary"
            style={{ padding: '4px 12px', fontSize: '12px', color: '#ef4444', borderColor: '#ef4444' }}
          >
            <XOctagon size={13} /> Interromper
          </button>
        )}
      </div>

      {/* Progress Bar */}
      {progresso?.total > 0 && (
        <div style={{ marginTop: '12px', width: '100%', height: '6px', backgroundColor: 'rgba(255, 255, 255, 0.1)', borderRadius: '3px', overflow: 'hidden' }}>
          <div
            style={{
              height: '100%',
              width: `${Math.min(100, ((progresso.atual || 0) / progresso.total) * 100)}%`,
              backgroundColor: getStatusColor(),
              transition: 'width 0.4s ease'
            }}
          />
        </div>
      )}

      {/* Checkpoint HITL Panel */}
      {status === 'checkpoint' && (
        <div style={{ marginTop: '16px', paddingTop: '14px', borderTop: '1px solid rgba(255, 255, 255, 0.1)' }}>
          <p style={{ fontSize: '13px', fontWeight: '500', color: 'var(--color-text)', marginBottom: '12px' }}>
            💬 <strong>Maestro:</strong> {checkpointData?.mensagem || 'Aguardando sua confirmação para prosseguir.'}
          </p>

          {!showRedirectInput ? (
            <div style={{ display: 'flex', gap: '10px', flexWrap: 'wrap' }}>
              <button
                onClick={() => onResponderCheckpoint({ acao: 'expandir' })}
                className="codex-pill-btn"
                style={{ padding: '6px 16px', fontSize: '12px', backgroundColor: '#22c55e', color: '#fff' }}
              >
                <Play size={13} /> ✅ Continuar / Expandir
              </button>

              <button
                onClick={() => setShowRedirectInput(true)}
                className="codex-pill-btn codex-pill-btn-secondary"
                style={{ padding: '6px 16px', fontSize: '12px' }}
              >
                <Filter size={13} /> 🔀 Redirecionar Foco
              </button>

              <button
                onClick={() => onResponderCheckpoint({ acao: 'parar' })}
                className="codex-pill-btn codex-pill-btn-secondary"
                style={{ padding: '6px 16px', fontSize: '12px', color: '#ef4444' }}
              >
                <XOctagon size={13} /> ⏹️ Parar Aqui
              </button>
            </div>
          ) : (
            <form onSubmit={handleRedirectSubmit} style={{ display: 'flex', gap: '8px', alignItems: 'center' }}>
              <input
                type="text"
                className="codex-input"
                placeholder="Ex: Priorizar contratações com TR completo ou de SP..."
                value={customText}
                onChange={(e) => setCustomText(e.target.value)}
                style={{ flex: 1, fontSize: '12px' }}
                autoFocus
              />
              <button type="submit" className="codex-pill-btn" style={{ padding: '6px 14px', fontSize: '12px' }}>
                <CornerDownRight size={13} /> Enviar
              </button>
              <button
                type="button"
                onClick={() => setShowRedirectInput(false)}
                className="codex-pill-btn codex-pill-btn-secondary"
                style={{ padding: '6px 10px', fontSize: '12px' }}
              >
                Cancelar
              </button>
            </form>
          )}
        </div>
      )}
    </div>
  );
}
