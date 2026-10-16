import { Star } from 'lucide-react';
import { useWorkspaceStore } from '../store/workspaceStore';
import './CandidateFavoriteButton.css';

const EMPTY_FAVORITES = [];

export function CandidateFavoriteButton({ candidateId }) {
  const workspaceId = useWorkspaceStore((state) => state.currentWorkspace?.id);
  const favorites = useWorkspaceStore((state) => (
    state.candidateFavoriteIdsByWorkspace?.[String(state.currentWorkspace?.id)] || EMPTY_FAVORITES
  ));
  const toggleCandidateFavorite = useWorkspaceStore((state) => state.toggleCandidateFavorite);
  const isFavorite = favorites.includes(String(candidateId));
  const hasIdentity = workspaceId !== null && workspaceId !== undefined
    && candidateId !== null && candidateId !== undefined;

  return (
    <button
      type="button"
      className="candidate-favorite-button"
      aria-label={isFavorite ? 'Remover dos favoritos' : 'Adicionar aos favoritos'}
      aria-pressed={isFavorite}
      title={isFavorite ? 'Remover dos favoritos deste Workspace' : 'Adicionar aos favoritos deste Workspace'}
      data-favorite={String(isFavorite)}
      disabled={!hasIdentity}
      onClick={(event) => {
        event.stopPropagation();
        toggleCandidateFavorite(workspaceId, candidateId);
      }}
    >
      <Star size={17} aria-hidden="true" fill={isFavorite ? 'currentColor' : 'none'} />
    </button>
  );
}
