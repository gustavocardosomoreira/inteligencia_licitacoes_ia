import React, { useCallback, useEffect, useState } from 'react';
import {
  ComposerPrimitive,
  unstable_useLiveCompletionAdapter,
  unstable_useSlashCommandAdapter,
} from '@assistant-ui/react';

const SKILLS = [
  { id: 'goal', command: '/goal', desc: 'Ativa o modo Autônomo e focado' },
  { id: 'schedule', command: '/schedule', desc: 'Agenda uma tarefa periódica' },
  { id: 'grill', command: '/grill-me', desc: 'Agente Maestro fará perguntas' },
  { id: 'relatorio', command: '/relatorio', desc: 'Gera relatório da conversa' },
];

const PLAIN_TEXT_FORMATTER = {
  serialize: (item) => item.label,
  parse: (text) => [{ kind: 'text', text }],
};

function referenceFromTriggerItem(item) {
  const metadata = item.metadata || {};
  const candidateId = Number(metadata.candidateId);
  if (!Number.isInteger(candidateId) || candidateId < 1) return null;
  return {
    candidateId,
    reference: typeof metadata.reference === 'string' ? metadata.reference : `@candidate-${candidateId}`,
    title: typeof metadata.title === 'string' ? metadata.title : item.label,
    ataPncpId: typeof metadata.ataPncpId === 'string' ? metadata.ataPncpId : null,
    ataNumero: typeof metadata.ataNumero === 'string' ? metadata.ataNumero : null,
  };
}

function resultToTriggerItem(item) {
  const candidateId = Number(item.candidate_id ?? item.id);
  if (!Number.isInteger(candidateId) || candidateId < 1) return null;
  const ataPncpId = item.ata_pncp_id || null;
  const title = item.title || item.razao_social || `Candidato ${candidateId}`;
  const ataNumero = item.ata_numero || null;
  return {
    id: `candidate-${candidateId}:${ataPncpId || 'candidate'}`,
    type: 'candidate',
    label: ataPncpId ? `Ata ${ataNumero || ataPncpId}` : title,
    description: ataPncpId
      ? `${title} · ${ataPncpId}`
      : (item.numero_controle_pncp || `ID: ${candidateId}`),
    metadata: {
      candidateId,
      reference: item.reference || `@candidate-${candidateId}`,
      title,
      ataPncpId,
      ataNumero,
    },
  };
}

// Keep the experimental library adapters behind this product boundary.
// eslint-disable-next-line react/only-export-components
export function useMaestroComposerExtensions({
  draft,
  setDraft,
  isRunning,
  searchBrowserReferences,
  inputRef,
  handleSendMessage,
  cacheKey,
  conversationKey,
}) {
  const [selectedReferences, setSelectedReferences] = useState([]);
  useEffect(() => {
    setSelectedReferences([]);
  }, [conversationKey]);
  const referenceFetcher = useCallback(async (query) => {
    if (!searchBrowserReferences) return [];
    const results = await searchBrowserReferences(query);
    return (Array.isArray(results) ? results : []).map(resultToTriggerItem).filter(Boolean);
  }, [searchBrowserReferences]);
  const mentions = unstable_useLiveCompletionAdapter({
    fetcher: referenceFetcher,
    cacheKey,
    debounceMs: 0,
    enabled: Boolean(searchBrowserReferences),
  });
  const slash = unstable_useSlashCommandAdapter({
    commands: SKILLS.map((skill) => ({
      id: skill.id,
      label: skill.command,
      description: skill.desc,
      execute: () => {},
    })),
    removeOnExecute: false,
  });

  const insertReference = useCallback((item) => {
    const reference = referenceFromTriggerItem(item);
    if (!reference) return;
    setSelectedReferences((current) => (
      current.some((entry) => entry.candidateId === reference.candidateId)
        ? current
        : [...current, reference]
    ));
    inputRef.current?.focus();
  }, [inputRef]);

  const removeReference = useCallback((candidateId) => {
    setSelectedReferences((current) => current.filter((entry) => entry.candidateId !== candidateId));
    inputRef.current?.focus();
  }, [inputRef]);

  const usesMaestroTransport = true; // NORMAL admission precedes runtime.append.
  const handleSubmit = useCallback((event) => {
    if (!usesMaestroTransport) return;
    event.preventDefault();
    const referenceText = selectedReferences.map((reference) => {
      if (!reference.ataPncpId) return reference.reference;
      const readableAta = reference.ataNumero || reference.ataPncpId;
      return `${reference.reference} [Ata ${readableAta} · ${reference.ataPncpId}]`;
    }).join(' ');
    const submittedText = [referenceText, draft.trim()].filter(Boolean).join(' ').trim();
    if (!submittedText) return;
    handleSendMessage(selectedReferences.length > 0
      ? {
          text: submittedText,
          candidateIds: selectedReferences.map((reference) => reference.candidateId),
        }
      : submittedText);
    setDraft('');
    setSelectedReferences([]);
  }, [draft, handleSendMessage, selectedReferences, setDraft, usesMaestroTransport]);

  const handleRunningKeyDown = useCallback((event) => {
    if (event.defaultPrevented || !isRunning || event.key !== 'Enter' || event.shiftKey || event.nativeEvent.isComposing) return;
    event.preventDefault();
    event.currentTarget.closest('form')?.requestSubmit();
  }, [isRunning]);

  return {
    handleRunningKeyDown,
    handleSubmit,
    insertReference,
    mentions,
    removeReference,
    selectedReferences,
    slash,
    usesMaestroTransport,
  };
}

export function MaestroReferenceChips({ references, onRemove }) {
  if (references.length === 0) return null;
  return (
    <div aria-label="Referências selecionadas" className="maestro-reference-chips">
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
            className="maestro-reference-chip interactive-btn"
          >
            {label} ×
          </button>
        );
      })}
    </div>
  );
}

function TriggerItems() {
  return (
    <ComposerPrimitive.TriggerPopoverItems className="maestro-autocomplete-items">
      {(items) => items.map((item, index) => (
        <ComposerPrimitive.TriggerPopoverItem
          key={item.id}
          item={item}
          index={index}
          className="maestro-autocomplete-item interactive-btn"
        >
          <span className="maestro-autocomplete-label">{item.label}</span>
          {item.description && <span className="maestro-autocomplete-description">{item.description}</span>}
        </ComposerPrimitive.TriggerPopoverItem>
      ))}
    </ComposerPrimitive.TriggerPopoverItems>
  );
}

export function MaestroComposerTriggers({ extensions }) {
  const { mentions, slash, insertReference } = extensions;
  return (
    <>
      <ComposerPrimitive.TriggerPopover
        char="@"
        adapter={mentions.adapter}
        isLoading={mentions.isLoading}
        aria-label="Referências do workspace"
        className="maestro-autocomplete"
      >
        <ComposerPrimitive.TriggerPopover.Action onExecute={insertReference} removeOnExecute />
        {mentions.isLoading && <div className="maestro-autocomplete-loading" role="status">Buscando referências…</div>}
        <TriggerItems />
      </ComposerPrimitive.TriggerPopover>
      <ComposerPrimitive.TriggerPopover
        char="/"
        adapter={slash.adapter}
        aria-label="Comandos do Maestro"
        className="maestro-autocomplete"
      >
        <ComposerPrimitive.TriggerPopover.Action
          {...slash.action}
          formatter={PLAIN_TEXT_FORMATTER}
        />
        <TriggerItems />
      </ComposerPrimitive.TriggerPopover>
    </>
  );
}
