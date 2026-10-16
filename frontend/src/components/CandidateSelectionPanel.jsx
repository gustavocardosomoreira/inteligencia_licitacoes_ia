import React from 'react';
import { X } from 'lucide-react';
import { useWorkspaceStore } from '../store/workspaceStore';
import './CandidateSelection.css';

export function CandidateSelectionPanel({ workspaceId, entries }) {
  const removeCandidateSelection = useWorkspaceStore((state) => state.removeCandidateSelection);
  const clearCandidateSelection = useWorkspaceStore((state) => state.clearCandidateSelection);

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
          onClick={() => clearCandidateSelection(workspaceId)}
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
              onClick={() => removeCandidateSelection(workspaceId, entry.candidateId)}
            >
              <X size={13} aria-hidden="true" />
            </button>
          </li>
        ))}
      </ul>

      <div className="workspace-selection-actions" aria-describedby="workspace-selection-unavailable">
        <button type="button" disabled>Usar seleção no Maestro</button>
        <button type="button" disabled>Baixar documentos selecionados</button>
      </div>
      <p id="workspace-selection-unavailable" className="workspace-selection-unavailable">
        Ações coletivas ainda não possuem um fluxo suportado nesta versão.
      </p>
    </aside>
  );
}
