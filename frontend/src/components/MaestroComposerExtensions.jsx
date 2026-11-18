import React, { useEffect, useMemo, useState } from 'react';

const SKILLS = [
  { id: 'goal', command: '/goal', desc: 'Ativa o modo Autônomo e focado' },
  { id: 'schedule', command: '/schedule', desc: 'Agenda uma tarefa periódica' },
  { id: 'grill', command: '/grill-me', desc: 'Agente Maestro fará perguntas' },
  { id: 'relatorio', command: '/relatorio', desc: 'Gera relatório da conversa' },
];

export function useMaestroComposerExtensions({
  draft,
  setDraft,
  isRunning,
  searchBrowserReferences,
  inputRef,
  handleSendMessage,
}) {
  const [showPopover, setShowPopover] = useState(false);
  const [popoverType, setPopoverType] = useState(null);
  const [filterText, setFilterText] = useState('');
  const [selectedIndex, setSelectedIndex] = useState(0);
  const [referenceSuggestions, setReferenceSuggestions] = useState([]);
  const [selectedReferences, setSelectedReferences] = useState([]);

  useEffect(() => {
    const matchCommand = draft.match(/(?:^|\s)(\/[^\s]*)$/);
    const matchTag = draft.match(/(?:^|\s)(@[^\s]*)$/);

    if (matchCommand) {
      setPopoverType('skills');
      setFilterText(matchCommand[1].toLowerCase());
      setShowPopover(true);
      setSelectedIndex(0);
    } else if (matchTag) {
      setPopoverType('candidates');
      setFilterText(matchTag[1].substring(1).toLowerCase());
      setShowPopover(true);
      setSelectedIndex(0);
    } else {
      setShowPopover(false);
    }
  }, [draft]);

  useEffect(() => {
    if (popoverType !== 'candidates' || !showPopover || !searchBrowserReferences) {
      setReferenceSuggestions([]);
      return undefined;
    }
    let active = true;
    Promise.resolve(searchBrowserReferences(filterText))
      .then((results) => {
        if (active) setReferenceSuggestions(Array.isArray(results) ? results : []);
      })
      .catch(() => {
        if (active) setReferenceSuggestions([]);
      });
    return () => {
      active = false;
    };
  }, [filterText, popoverType, searchBrowserReferences, showPopover]);

  const filteredItems = useMemo(() => {
    if (!popoverType) return [];
    return popoverType === 'skills'
      ? SKILLS.filter((skill) => skill.command.startsWith(filterText))
      : referenceSuggestions;
  }, [filterText, popoverType, referenceSuggestions]);

  const itemIdentity = (item) => (
    popoverType === 'skills'
      ? item.id
      : `${item.candidate_id ?? item.id}:${item.ata_pncp_id || 'candidate'}`
  );

  const applyCompletion = (item) => {
    if (popoverType === 'skills') {
      const replaced = draft.replace(/(?:^|\s)(\/[^\s]*)$/, ` ${item.command} `);
      setDraft(replaced.trimStart());
    } else {
      const candidateId = item.candidate_id ?? item.id;
      if (candidateId === null || candidateId === undefined) return;
      setSelectedReferences((current) => (
        current.some((reference) => String(reference.candidateId) === String(candidateId))
          ? current
          : [
              ...current,
              {
                candidateId,
                reference: item.reference || `@candidate-${candidateId}`,
                title: item.title || item.razao_social || `Candidato ${candidateId}`,
                ataPncpId: item.ata_pncp_id || null,
                ataNumero: item.ata_numero || null,
              },
            ]
      ));
      const replaced = draft.replace(/(?:^|\s)(@[^\s]*)$/, ' ');
      setDraft(replaced.trimStart());
    }

    setShowPopover(false);
    inputRef.current?.focus();
  };

  const removeReference = (candidateId) => {
    setSelectedReferences((current) => current.filter(
      (reference) => String(reference.candidateId) !== String(candidateId),
    ));
    inputRef.current?.focus();
  };

  const handleKeyDown = (event) => {
    if (!showPopover || filteredItems.length === 0) {
      if (isRunning && event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
        event.preventDefault();
        event.currentTarget.closest('form')?.requestSubmit();
      }
      return;
    }

    if (event.key === 'ArrowDown') {
      event.preventDefault();
      setSelectedIndex((current) => (current < filteredItems.length - 1 ? current + 1 : current));
    } else if (event.key === 'ArrowUp') {
      event.preventDefault();
      setSelectedIndex((current) => (current > 0 ? current - 1 : 0));
    } else if (event.key === 'Enter' || event.key === 'Tab') {
      event.preventDefault();
      if (filteredItems[selectedIndex]) applyCompletion(filteredItems[selectedIndex]);
    } else if (event.key === 'Escape') {
      event.preventDefault();
      setShowPopover(false);
    }
  };

  const usesMaestroTransport = isRunning || selectedReferences.length > 0;

  const handleSubmit = (event) => {
    if (!usesMaestroTransport) return;
    event.preventDefault();
    const referenceText = selectedReferences.map((reference) => {
      if (!reference.ataPncpId) return reference.reference;
      const readableAta = reference.ataNumero || reference.ataPncpId;
      return `${reference.reference} [Ata ${readableAta} · ${reference.ataPncpId}]`;
    }).join(' ');
    const submittedText = [referenceText, draft.trim()].filter(Boolean).join(' ').trim();
    if (!submittedText) return;

    if (selectedReferences.length > 0) {
      handleSendMessage({
        text: submittedText,
        candidateIds: selectedReferences.map((reference) => reference.candidateId),
      });
    } else {
      handleSendMessage(submittedText);
    }
    setDraft('');
    setSelectedReferences([]);
  };

  const activeDescendantId = showPopover && filteredItems[selectedIndex]
    ? `autocomplete-opt-${popoverType}-${itemIdentity(filteredItems[selectedIndex])}`
    : undefined;

  return {
    activeDescendantId,
    applyCompletion,
    filteredItems,
    handleKeyDown,
    handleSubmit,
    itemIdentity,
    popoverType,
    removeReference,
    selectedIndex,
    selectedReferences,
    setSelectedIndex,
    showPopover,
    usesMaestroTransport,
  };
}

export function MaestroReferenceChips({ references, onRemove }) {
  if (references.length === 0) return null;
  return (
    <div
      aria-label="Referências selecionadas"
      style={{ display: 'flex', flexWrap: 'wrap', gap: '6px', padding: '6px 12px 0' }}
    >
      {references.map((reference) => {
        const label = reference.ataPncpId
          ? `Ata ${reference.ataNumero || reference.ataPncpId} · ${reference.title}`
          : reference.title;
        return (
          <button
            key={String(reference.candidateId)}
            type="button"
            aria-label={`Remover referência ${label}`}
            title={reference.ataPncpId || reference.reference}
            onClick={() => onRemove(reference.candidateId)}
            className="interactive-btn"
            style={{
              border: '1px solid rgba(56, 189, 248, 0.35)',
              borderRadius: '999px',
              background: 'rgba(56, 189, 248, 0.1)',
              color: '#e2e8f0',
              padding: '4px 8px',
              fontSize: '11px',
            }}
          >
            {label} ×
          </button>
        );
      })}
    </div>
  );
}

export function MaestroComposerAutocomplete({
  showPopover,
  filteredItems,
  popoverType,
  selectedIndex,
  setSelectedIndex,
  itemIdentity,
  applyCompletion,
}) {
  if (!showPopover || filteredItems.length === 0) return null;
  return (
    <div
      id="autocomplete-listbox"
      role="listbox"
      aria-label="Sugestões de autocompletar"
      className="maestro-autocomplete"
      style={{
        position: 'absolute',
        bottom: '100%',
        left: '12px',
        marginBottom: '8px',
        backgroundColor: '#0f172a',
        border: '1px solid rgba(255, 255, 255, 0.15)',
        borderRadius: '8px',
        padding: '6px',
        minWidth: '240px',
        maxHeight: '200px',
        overflowY: 'auto',
        boxShadow: '0 -4px 20px rgba(0,0,0,0.5)',
        zIndex: 100,
      }}
    >
      {filteredItems.map((item, index) => (
        <button
          key={itemIdentity(item)}
          id={`autocomplete-opt-${popoverType}-${itemIdentity(item)}`}
          role="option"
          aria-selected={index === selectedIndex}
          onClick={(event) => { event.preventDefault(); applyCompletion(item); }}
          style={{
            width: '100%',
            textAlign: 'left',
            padding: '6px 10px',
            backgroundColor: index === selectedIndex ? 'rgba(56, 189, 248, 0.15)' : 'transparent',
            border: 'none',
            borderRadius: '4px',
            cursor: 'pointer',
            display: 'flex',
            flexDirection: 'column',
            gap: '2px',
            marginBottom: '2px',
          }}
          className="interactive-btn"
          onMouseEnter={() => setSelectedIndex(index)}
        >
          <div style={{ color: index === selectedIndex ? '#38bdf8' : '#e2e8f0', fontSize: '12px', fontWeight: '600' }}>
            {popoverType === 'skills'
              ? item.command
              : item.ata_pncp_id
                ? `Ata ${item.ata_numero || item.ata_pncp_id}`
                : item.title || item.razao_social || `Candidato ${item.candidate_id ?? item.id}`}
          </div>
          <div style={{ color: '#94a3b8', fontSize: '10px' }}>
            {popoverType === 'skills'
              ? item.desc
              : item.ata_pncp_id
                ? `${item.title || 'Contratação'} · ${item.ata_pncp_id}`
                : `${item.numero_controle_pncp || `ID: ${item.candidate_id ?? item.id}`}`}
          </div>
        </button>
      ))}
    </div>
  );
}
