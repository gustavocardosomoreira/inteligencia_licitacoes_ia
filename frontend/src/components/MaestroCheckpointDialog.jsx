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

// The adapter exposes all questions in each interrupt. Submit one native resume
// entry per interrupt; never synthesize tool results or a new user message.
function NativeCheckpointChoice({ checkpoint, onClose, onAction }) {
  const questions = checkpoint.interrupts.flatMap(interrupt =>
    (interrupt.metadata?.questions || [{ question: interrupt.message, options: [] }])
      .map((question, index) => ({ ...question, interruptId: interrupt.id, key: `${interrupt.id}:${index}` })));
  const [answers, setAnswers] = useState({});
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState(null);
  const answer = question => answers[question.key] || { ids: [], text: '' };
  const update = (question, patch) => setAnswers(previous => ({ ...previous, [question.key]: { ...answer(question), ...patch } }));
  const confirm = async () => {
    setSubmitting(true);
    setError(null);
    try {
      await onAction(checkpoint.interrupts.map(interrupt => ({
        interruptId: interrupt.id, status: 'resolved', payload: { responses: questions.filter(q => q.interruptId === interrupt.id).map(q => {
          const { ids, text } = answer(q);
          return text.trim() ? { freeform_response: text.trim() } : ids.length ? { selected_option_ids: ids } : { skipped: true };
        }) },
      })), null, checkpoint);
    } catch (err) { setError(err.message); }
    finally { setSubmitting(false); }
  };
  return <>
    <div className="maestro-decision-body">
      {questions.map(question => <fieldset key={question.key} disabled={submitting}>
        <legend>{question.question}</legend>
        <div className="maestro-decision-options">
          {(question.options || []).map(option => <label key={option.id} className="maestro-decision-option">
            <input type={question.is_multi_select ? 'checkbox' : 'radio'} name={question.key}
              checked={answer(question).ids.includes(option.id)} onChange={event => update(question, {
                ids: question.is_multi_select ? (event.target.checked ? [...answer(question).ids, option.id] : answer(question).ids.filter(id => id !== option.id)) : [option.id],
              })} />
            <span>{option.text}</span>
          </label>)}
        </div>
        <input className="maestro-decision-custom" aria-label="Critérios adicionais" value={answer(question).text}
          onChange={event => update(question, { text: event.target.value })} />
      </fieldset>)}
      {error && <p role="alert">{error}</p>}
    </div>
    <div className="maestro-decision-footer">
      <button onClick={onClose} className="codex-pill-btn codex-pill-btn-secondary interactive-btn">Pular</button>
      <button disabled={submitting || !questions.some(q => answer(q).ids.length || answer(q).text.trim())}
        onClick={confirm} className="codex-pill-btn interactive-btn maestro-decision-confirm">Confirmar Decisão</button>
    </div>
  </>;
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
        {checkpoint.interrupts ? <NativeCheckpointChoice key={checkpoint.checkpoint_id} checkpoint={checkpoint} onClose={onClose} onAction={onAction} />
          : <CheckpointChoice key={checkpoint.checkpoint_id} checkpoint={checkpoint} onClose={onClose} onAction={onAction} />}
      </div>
    </div>
  );
}
