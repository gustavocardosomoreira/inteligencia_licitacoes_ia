// @vitest-environment jsdom
import { afterEach, describe, expect, it } from 'vitest';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { CandidateFavoriteButton } from './CandidateFavoriteButton';
import { CandidateCard } from './CandidateCard';
import { AtaCard } from './AtaCard';
import { useWorkspaceStore } from '../store/workspaceStore';

const initialState = useWorkspaceStore.getState();

afterEach(() => {
  cleanup();
  useWorkspaceStore.setState(initialState, true);
});

describe('candidate favorite control', () => {
  it('toggles a session-only favorite scoped to the current Workspace', () => {
    useWorkspaceStore.setState({
      currentWorkspace: { id: 'workspace-one' },
      candidateFavoriteIdsByWorkspace: {},
    });
    const { rerender } = render(<CandidateFavoriteButton candidateId={42} />);

    const addFavorite = screen.getByRole('button', { name: 'Adicionar aos favoritos' });
    expect(addFavorite.getAttribute('aria-pressed')).toBe('false');
    fireEvent.click(addFavorite);
    expect(screen.getByRole('button', { name: 'Remover dos favoritos' }).getAttribute('aria-pressed')).toBe('true');
    expect(useWorkspaceStore.getState().candidateFavoriteIdsByWorkspace).toEqual({ 'workspace-one': ['42'] });

    useWorkspaceStore.setState({ currentWorkspace: { id: 'workspace-two' } });
    rerender(<CandidateFavoriteButton candidateId={42} />);
    expect(screen.getByRole('button', { name: 'Adicionar aos favoritos' }).getAttribute('aria-pressed')).toBe('false');

    useWorkspaceStore.setState({ currentWorkspace: { id: 'workspace-one' } });
    rerender(<CandidateFavoriteButton candidateId={42} />);
    fireEvent.click(screen.getByRole('button', { name: 'Remover dos favoritos' }));
    expect(useWorkspaceStore.getState().candidateFavoriteIdsByWorkspace).toEqual({ 'workspace-one': [] });
  });

  it('is available on Edital cards and stops the card click from opening details', () => {
    useWorkspaceStore.setState({
      currentWorkspace: { id: 'workspace-one' },
      candidateFavoriteIdsByWorkspace: {},
    });
    render(<CandidateCard candidate={{ id: 42, title: 'Pregão 42/2026', description: 'Objeto teste' }} />);

    fireEvent.click(screen.getByRole('button', { name: 'Adicionar aos favoritos' }));

    expect(screen.getByRole('button', { name: 'Remover dos favoritos' }).getAttribute('aria-pressed')).toBe('true');
    expect(useWorkspaceStore.getState().isPreviewOpen).toBe(false);
  });

  it('uses the canonical parent candidate favorite on Ata cards', () => {
    useWorkspaceStore.setState({
      currentWorkspace: { id: 'workspace-one' },
      candidateFavoriteIdsByWorkspace: { 'workspace-one': ['42'] },
    });
    render(<AtaCard ata={{
      candidate_id: 42,
      ata_pncp_id: 'ata-pncp-42',
      numero_ata: 'Ata RP-42/2026',
      data_atualizacao: null,
      orgao_nome: 'Órgão de teste',
      local: 'Niterói/RJ',
      permite_adesao: true,
      objeto: 'Objeto da Ata',
      resource_state: 'fresh',
    }} />);

    expect(screen.getByRole('button', { name: 'Remover dos favoritos' }).getAttribute('aria-pressed')).toBe('true');
  });
});
