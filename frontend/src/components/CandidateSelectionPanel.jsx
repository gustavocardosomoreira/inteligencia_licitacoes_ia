import React from 'react';
import { X } from 'lucide-react';
import { useWorkspaceStore } from '../store/workspaceStore';
import './CandidateSelection.css';

function focusCandidateSelectionControl(candidateId) {
  if (candidateId === null || candidateId === undefined) return;
  const candidateKey = String(candidateId);
  const container = Array.from(document.querySelectorAll('[data-candidate-id]'))
    .find((element) => (
      element.getAttribute('data-candidate-id') === candidateKey
      && element.querySelector('.candidate-selection-button')
    ));
  container?.querySelector('.candidate-selection-button')?.focus({ preventScroll: true });
}

export function CandidateSelectionPanel({ workspaceId, entries }) {
  const removeCandidateSelection = useWorkspaceStore((state) => state.removeCandidateSelection);
  const clearCandidateSelection = useWorkspaceStore((state) => state.clearCandidateSelection);
  const downloadSelectedFilesZip = useWorkspaceStore((state) => state.downloadSelectedFilesZip);
  const isDownloadingSelectedZip = useWorkspaceStore((state) => state.isDownloadingSelectedZip);
  const selectedZipDownloadError = useWorkspaceStore((state) => state.selectedZipDownloadError);

  const removeEntry = (entry) => {
    const focusEntry = entries.find((candidate) => candidate.candidateId !== entry.candidateId);
    focusCandidateSelectionControl(focusEntry?.candidateId);
    removeCandidateSelection(workspaceId, entry.candidateId);
  };

  const clearEntries = () => {
    focusCandidateSelectionControl(entries[0]?.candidateId);
    clearCandidateSelection(workspaceId);
  };

  if (!workspaceId || entries.length < 2) return null;

  return (
    <aside
      className="workspace-selection-panel"
      role="region"
      aria-label="Candidatos selecionados"
    >
      <div className="workspace-selection-panel-header">
        <div>
          <span className="workspace-selection-eyebrow">MULTISSELEÇÃO</span>
          <strong>{entries.length} contratações</strong>
        </div>
        <button
          type="button"
          className="workspace-selection-clear"
          aria-label="Limpar seleção"
          onClick={clearEntries}
        >
          Limpar
        </button>
      </div>

      <p className="workspace-selection-description">
        Conjunto de trabalho desta sessão. A seleção não é enviada ao Maestro automaticamente.
      </p>

      <ul className="workspace-selection-list">
        {entries.map((entry) => (
          <li key={entry.candidateId}>
            <span>{entry.title}</span>
            <button
              type="button"
              aria-label={`Remover ${entry.title} da seleção`}
              onClick={() => removeEntry(entry)}
            >
              <X size={13} aria-hidden="true" />
            </button>
          </li>
        ))}
      </ul>

      <div className="workspace-selection-actions" aria-describedby="workspace-selection-unavailable">
        <button type="button" disabled>Usar seleção no Maestro</button>
        <button
          type="button"
          disabled={isDownloadingSelectedZip}
          onClick={() => downloadSelectedFilesZip(entries.map((entry) => entry.candidateId))}
        >
          {isDownloadingSelectedZip ? 'Preparando ZIP…' : 'Baixar documentos selecionados'}
        </button>
      </div>
      <p id="workspace-selection-unavailable" className="workspace-selection-unavailable">
        O envio em lote ao Maestro ainda não está disponível.
      </p>
      {selectedZipDownloadError && (
        <p className="workspace-selection-download-error" role="alert">
          {selectedZipDownloadError}
        </p>
      )}
    </aside>
  );
}
