import React, { useRef, useState } from 'react';
import { HelpCircle, X } from 'lucide-react';
import { useDialogFocusTrap } from '../hooks/useDialogFocusTrap';

const DEFAULT_OPTIONS = [
  { id: 'expandir', label: 'Aceitar Parciais (50%+)', desc: 'Inclui itens análogos na amostragem legal do Art. 23' },
  { id: 'apenas_100', label: 'Manter Apenas MATCH 100%', desc: 'Descarta parciais e restringe a candidatos idênticos' },
  { id: 'redirecionar', label: 'Redirecionar Foco da Pesquisa', desc: 'Especificar critérios ou filtros adicionais por texto livre' },
];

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
  const options = Array.isArray(checkpoint?.opcoes) && checkpoint.opcoes.length
    ? checkpoint.opcoes.map((option, index) => typeof option === 'string'
      ? { id: option, label: option }
      : { ...option, id: option?.id || option?.value || `option-${index}`,
          label: option?.label || option?.text || option?.value || option?.id || `Opção ${index + 1}` })
    : DEFAULT_OPTIONS;
  const [selected, setSelected] = useState(options[0]?.id || 'expandir');
  const [customText, setCustomText] = useState('');
  return (
    <>
      <div className="maestro-decision-body">
        <p>{checkpoint?.mensagem || checkpoint?.pergunta || checkpoint?.question || 'Há dúvidas de compatibilidade em itens parciais para fechar o quórum legal. Como deseja prosseguir?'}</p>
        <OptionList options={options} value={selected} onChange={setSelected} />
        {selected === 'redirecionar' && (
          <input className="maestro-decision-custom" type="text" aria-label="Critérios adicionais"
            placeholder="Ex: Priorize modelos 4x4 ou editais da região Sul..."
            value={customText} onChange={(event) => setCustomText(event.target.value)} autoFocus />
        )}
      </div>
      <div className="maestro-decision-footer">
        <button onClick={onClose} className="codex-pill-btn codex-pill-btn-secondary interactive-btn">Pular</button>
        <button onClick={() => onAction(selected, selected === 'apenas_100' ? 'ALTO' : null, customText, checkpoint)}
          className="codex-pill-btn interactive-btn maestro-decision-confirm">Confirmar Decisão</button>
      </div>
    </>
  );
}

export function MaestroCheckpointDialog({ isOpen, checkpointData, onClose, onAction }) {
  const renderedCheckpointRef = useRef(null);
  if (checkpointData) renderedCheckpointRef.current = checkpointData;
  else if (!isOpen) renderedCheckpointRef.current = null;
  const checkpoint = checkpointData || renderedCheckpointRef.current;
  const dialogRef = useDialogFocusTrap(isOpen, onClose);
  if (!isOpen) return null;
  return (
    <div data-testid="agy-question-modal-overlay" className="maestro-question-overlay">
      <div ref={dialogRef} className="maestro-question-dialog" role="dialog" aria-modal="true"
        aria-labelledby="maestro-question-title" tabIndex={-1}>
        <div className="maestro-decision-header">
          <HelpCircle size={17} aria-hidden="true" />
          <span id="maestro-question-title">AGY 2.0 • Decisão do Usuário (HITL)</span>
          <button onClick={onClose} className="interactive-btn" aria-label="Fechar modal de decisão"><X size={16} /></button>
        </div>
        <CheckpointChoice key={checkpoint?.checkpoint_id || 'default'} checkpoint={checkpoint} onClose={onClose} onAction={onAction} />
      </div>
    </div>
  );
}
