import React, { useRef, useState } from 'react';
import { HelpCircle, X } from 'lucide-react';
import { useDialogFocusTrap } from '../hooks/useDialogFocusTrap';

// Reduced Option List composition (assistant-ui Elements): option rows and a
// separate confirmation. Native radios preserve staged single-choice HITL;
// the catalog's immediate single-pick commit would change this protocol.
function OptionList({ options, value, onChange }) {
  return (
    <div className="maestro-decision-options" role="radiogroup" aria-label="Alternativas da decisão" data-slot="option-list">
      {options.map((option) => (
        <label key={option.id} className="maestro-decision-option" data-selected={value === option.id}>
          <input type="radio" name="hitl_choice" checked={value === option.id}
            onChange={() => onChange(option.id)} />
          <span><strong>{option.label}</strong>{option.desc && <small>{option.desc}</small>}</span>
        </label>
      ))}
    </div>
  );
}

function CheckpointChoice({ checkpoint, onClose, onAction }) {
  const options = (checkpoint.opcoes || []).map((option) => typeof option === 'string'
    ? { id: option, label: option }
    : { ...option, id: option.id || option.value, label: option.label || option.value || option.id })
    .filter((option) => option.id && option.label);
  const [selected, setSelected] = useState(options[0]?.id || '');
  const [customText, setCustomText] = useState('');
  return (
    <>
      <div className="maestro-decision-body">
        <p>{checkpoint.pergunta}</p>
        <OptionList options={options} value={selected} onChange={setSelected} />
        {
          <input className="maestro-decision-custom" type="text" aria-label="Critérios adicionais"
            placeholder="Ex: Priorize modelos 4x4 ou editais da região Sul..."
            value={customText} onChange={(event) => setCustomText(event.target.value)} />
        }
      </div>
      <div className="maestro-decision-footer">
        <button onClick={onClose} className="codex-pill-btn codex-pill-btn-secondary interactive-btn">Pular</button>
        <button disabled={!selected && !customText.trim()} onClick={() => onAction(selected, customText, checkpoint)}
          className="codex-pill-btn interactive-btn maestro-decision-confirm">Confirmar Decisão</button>
      </div>
    </>
  );
}

export function MaestroCheckpointDialog({ isOpen, checkpointData, onClose, onAction }) {
  const renderedCheckpointRef = useRef(null);
  if (!isOpen) renderedCheckpointRef.current = null;
  else if (!renderedCheckpointRef.current && checkpointData) renderedCheckpointRef.current = checkpointData;
  const checkpoint = renderedCheckpointRef.current;
  const dialogRef = useDialogFocusTrap(isOpen, onClose);
  if (!isOpen || !checkpoint) return null;
  return (
    <div data-testid="agy-question-modal-overlay" className="maestro-question-overlay">
      <div ref={dialogRef} className="maestro-question-dialog" role="dialog" aria-modal="true"
        aria-labelledby="maestro-question-title" tabIndex={-1}>
        <div className="maestro-decision-header">
          <HelpCircle size={17} aria-hidden="true" />
          <span id="maestro-question-title">AGY 2.0 • Decisão do Usuário (HITL)</span>
          <button onClick={onClose} className="interactive-btn" aria-label="Fechar modal de decisão"><X size={16} /></button>
        </div>
        <CheckpointChoice key={checkpoint.checkpoint_id} checkpoint={checkpoint} onClose={onClose} onAction={onAction} />
      </div>
    </div>
  );
}
