// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { WorkspacePage } from './WorkspacePage';
import { useWorkspaceStore } from '../store/workspaceStore';

vi.mock('../components/CriteriaPanel', () => ({
  CriteriaPanel: () => <div data-testid="criteria-panel">Critérios</div>,
}));
vi.mock('../components/BatchControls', () => ({ BatchControls: () => null }));
vi.mock('../components/CandidateQueue', () => ({ CandidateQueue: () => null }));
vi.mock('../components/AgentChatWindow', () => ({ AgentChatWindow: () => null }));
vi.mock('../components/PreviewPanel', () => ({ PreviewPanel: () => null }));
vi.mock('../components/ReportModal', () => ({ ReportModal: () => null }));

describe('WorkspacePage mobile filters drawer', () => {
  const initialState = useWorkspaceStore.getState();

  beforeEach(() => {
    useWorkspaceStore.setState({
      ...initialState,
      currentWorkspace: {
        id: 'workspace-mobile-drawer',
        descricao_necessidade: 'Workspace de teste',
        total_candidates: 1,
      },
      candidates: [],
    });
  });

  afterEach(() => {
    cleanup();
    useWorkspaceStore.setState(initialState, true);
  });

  it('abre pelo botão móvel e fecha pelo mesmo botão, scrim e botão de fechar', () => {
    const { container } = render(<WorkspacePage />);
    const toggle = container.querySelector('.workspace-filters-mobile');

    expect(toggle).toBeTruthy();
    fireEvent.click(toggle);
    expect(screen.getByRole('dialog', { name: 'Filtros e critérios' })).toBeTruthy();
    expect(screen.getByTestId('criteria-panel')).toBeTruthy();

    fireEvent.click(toggle);
    expect(screen.queryByRole('dialog', { name: 'Filtros e critérios' })).toBeNull();

    fireEvent.click(toggle);
    fireEvent.click(container.querySelector('.workspace-mobile-drawer-scrim'));
    expect(screen.queryByRole('dialog', { name: 'Filtros e critérios' })).toBeNull();

    fireEvent.click(toggle);
    fireEvent.click(container.querySelector('.workspace-mobile-drawer-close'));
    expect(screen.queryByRole('dialog', { name: 'Filtros e critérios' })).toBeNull();
  });
});
