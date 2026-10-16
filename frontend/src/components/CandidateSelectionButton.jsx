import React from 'react';
import { Check } from 'lucide-react';
import { useWorkspaceStore } from '../store/workspaceStore';
import './CandidateSelection.css';

export function CandidateSelectionButton({ candidateId, candidateTitle }) {
  const currentWorkspace = useWorkspaceStore((state) => state.currentWorkspace);
  const candidateSelectionByWorkspace = useWorkspaceStore((state) => state.candidateSelectionByWorkspace);
  const toggleCandidateSelection = useWorkspaceStore((state) => state.toggleCandidateSelection);
  const workspaceId = currentWorkspace?.id;
  const selected = Boolean(
    workspaceId !== null
    && workspaceId !== undefined
    && (candidateSelectionByWorkspace?.[String(workspaceId)] || [])
      .some((entry) => entry.candidateId === String(candidateId))
  );
  const title = candidateTitle || `Contratação ${candidateId}`;

  return (
    <button
      type="button"
      className="candidate-selection-button"
      data-selected={selected ? 'true' : 'false'}
      aria-pressed={selected}
      aria-label={selected
        ? `Remover contratação ${title} da seleção`
        : `Selecionar contratação ${title}`}
      title={selected ? 'Remover da seleção' : 'Adicionar à seleção'}
      onClick={(event) => {
        event.stopPropagation();
        toggleCandidateSelection(workspaceId, { candidateId, title });
      }}
    >
      <Check size={14} aria-hidden="true" />
    </button>
  );
}
