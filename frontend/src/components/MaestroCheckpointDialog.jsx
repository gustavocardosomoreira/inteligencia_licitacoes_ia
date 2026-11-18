import React, { useEffect, useRef, useState } from 'react';
import { HelpCircle, X } from 'lucide-react';
import { useDialogFocusTrap } from '../hooks/useDialogFocusTrap';

/**
 * AGY 2.0 Question Modal Dialog (Rendered on top of chat for HITL decisions).
 */
export function MaestroCheckpointDialog({ isOpen, checkpointData, onClose, onAction }) {
  const renderedCheckpointRef = useRef(null);
  if (checkpointData) {
    renderedCheckpointRef.current = checkpointData;
  } else if (!isOpen) {
    renderedCheckpointRef.current = null;
  }
  const modalCheckpoint = checkpointData
    ? checkpointData
    : renderedCheckpointRef.current;
  const defaultOptions = [
    { id: 'expandir', label: 'Aceitar Parciais (50%+)', desc: 'Inclui itens análogos na amostragem legal do Art. 23' },
    { id: 'apenas_100', label: 'Manter Apenas MATCH 100%', desc: 'Descarta parciais e restringe a candidatos idênticos' },
    { id: 'redirecionar', label: 'Redirecionar Foco da Pesquisa', desc: 'Especificar critérios ou filtros adicionais por texto livre' },
  ];
  const dynamicOptions = modalCheckpoint?.opcoes && Array.isArray(modalCheckpoint.opcoes) && modalCheckpoint.opcoes.length > 0
    ? modalCheckpoint.opcoes.map((option, index) => {
        if (typeof option === 'string') return { id: option, label: option };
        return {
          ...option,
          id: option?.id || option?.value || `option-${index}`,
          label: option?.label || option?.text || option?.value || option?.id || `Opção ${index + 1}`,
        };
      })
    : defaultOptions;

  const [selectedOption, setSelectedOption] = useState(dynamicOptions[0]?.id || 'expandir');
  const [customText, setCustomText] = useState('');
  const dialogRef = useDialogFocusTrap(isOpen, onClose);

  useEffect(() => {
    setSelectedOption(dynamicOptions[0]?.id || 'expandir');
    setCustomText('');
  }, [modalCheckpoint?.checkpoint_id]);

  if (!isOpen) return null;

  return (
    <div
      data-testid="agy-question-modal-overlay"
      className="maestro-question-overlay"
      style={{
        position: 'absolute',
        inset: 0,
        backgroundColor: 'rgba(5, 10, 20, 0.86)',
        backdropFilter: 'blur(16px)',
        zIndex: 1200,
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        padding: '16px',
        animation: 'fadeIn 0.2s ease'
      }}
    >
      <div
        ref={dialogRef}
        className="maestro-question-dialog"
        role="dialog"
        aria-modal="true"
        aria-labelledby="maestro-question-title"
        tabIndex={-1}
        style={{
          width: '100%',
          maxWidth: '460px',
          backgroundColor: '#0f172a',
          border: '1px solid rgba(234, 179, 8, 0.45)',
          borderRadius: '16px',
          boxShadow: '0 25px 60px rgba(0, 0, 0, 0.8), 0 0 30px rgba(234, 179, 8, 0.15)',
          display: 'flex',
          flexDirection: 'column',
          overflow: 'hidden',
          color: '#ffffff',
          animation: 'spring-pop-modal 0.32s cubic-bezier(0.16, 1, 0.3, 1)'
        }}
      >
        <div style={{ padding: '12px 16px', backgroundColor: 'rgba(234, 179, 8, 0.12)', borderBottom: '1px solid rgba(234, 179, 8, 0.25)', display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
            <HelpCircle size={17} color="#fde047" />
            <span id="maestro-question-title" style={{ fontSize: '12.5px', fontWeight: '700', color: '#fef08a' }}>
              AGY 2.0 • Decisão do Usuário (HITL)
            </span>
          </div>
          <button onClick={onClose} className="interactive-btn" aria-label="Fechar modal de decisão" style={{ background: 'none', border: 'none', color: '#94a3b8', cursor: 'pointer', padding: '8px', minWidth: '36px', minHeight: '36px', display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
            <X size={16} />
          </button>
        </div>

        <div style={{ padding: '16px', display: 'flex', flexDirection: 'column', gap: '12px' }}>
          <div style={{ fontSize: '12px', fontWeight: '600', color: '#f8fafc', lineHeight: '1.45' }}>
            {modalCheckpoint?.mensagem || modalCheckpoint?.pergunta || modalCheckpoint?.question || 'Há dúvidas de compatibilidade em itens parciais para fechar o quórum legal. Como deseja prosseguir?'}
          </div>

          <div style={{ display: 'flex', flexDirection: 'column', gap: '8px' }}>
            {dynamicOptions.map((opt) => (
              <label
                key={opt.id}
                onClick={() => setSelectedOption(opt.id)}
                className="interactive-chip"
                style={{
                  display: 'flex',
                  alignItems: 'flex-start',
                  gap: '10px',
                  padding: '12px 14px',
                  minHeight: '44px',
                  borderRadius: '8px',
                  backgroundColor: selectedOption === opt.id ? 'rgba(56, 189, 248, 0.14)' : 'rgba(255, 255, 255, 0.04)',
                  border: selectedOption === opt.id ? '1px solid #38bdf8' : '1px solid rgba(255, 255, 255, 0.08)',
                  cursor: 'pointer'
                }}
              >
                <input
                  type="radio"
                  name="hitl_choice"
                  checked={selectedOption === opt.id}
                  onChange={() => setSelectedOption(opt.id)}
                  style={{ marginTop: '2px', accentColor: '#38bdf8' }}
                />
                <div>
                  <div style={{ fontSize: '11.5px', fontWeight: '700', color: selectedOption === opt.id ? '#38bdf8' : '#ffffff' }}>
                    {opt.label || opt.text || opt.value || opt.id}
                  </div>
                  {opt.desc && <div style={{ fontSize: '10.5px', color: '#94a3b8', marginTop: '2px' }}>{opt.desc}</div>}
                </div>
              </label>
            ))}
          </div>

          {selectedOption === 'redirecionar' && (
            <input
              type="text"
              placeholder="Ex: Priorize modelos 4x4 ou editais da região Sul..."
              value={customText}
              onChange={(e) => setCustomText(e.target.value)}
              style={{ width: '100%', padding: '10px 12px', fontSize: '12px', minHeight: '40px', borderRadius: '6px', border: '1px solid #eab308', backgroundColor: 'rgba(0,0,0,0.3)', color: '#fff', outline: 'none' }}
              autoFocus
            />
          )}
        </div>

        <div style={{ padding: '12px 16px', borderTop: '1px solid rgba(255, 255, 255, 0.1)', backgroundColor: 'rgba(0, 0, 0, 0.3)', display: 'flex', justifyContent: 'flex-end', gap: '8px' }}>
          <button onClick={onClose} className="codex-pill-btn codex-pill-btn-secondary interactive-btn" style={{ padding: '8px 16px', minHeight: '36px', fontSize: '11.5px', color: '#94a3b8' }}>
            Pular
          </button>
          <button
            onClick={() => onAction(
              selectedOption,
              selectedOption === 'apenas_100' ? 'ALTO' : null,
              customText,
              modalCheckpoint,
            )}
            className="codex-pill-btn interactive-btn"
            style={{ padding: '8px 18px', minHeight: '36px', fontSize: '12px', fontWeight: '600', backgroundColor: '#0284c7', color: '#fff', border: 'none' }}
          >
            Confirmar Decisão
          </button>
        </div>
      </div>
    </div>
  );
}
