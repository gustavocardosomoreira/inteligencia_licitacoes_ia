// @vitest-environment jsdom
import { describe, it, expect, afterEach } from 'vitest';
import { cleanup, render, screen } from '@testing-library/react';
import { PreviewPanel } from './PreviewPanel';
import { useWorkspaceStore } from '../store/workspaceStore';

afterEach(() => {
  cleanup();
  useWorkspaceStore.setState({
    isPreviewOpen: false,
    isFetchingDetail: false,
    isFetchingFiles: false,
    selectedCandidateDetail: null,
  });
});

describe('PreviewPanel Component (No Classification Badges TDD)', () => {
  it('should NOT render Resultado da Triagem IA or Classificação: MATCH text', () => {
    render(<PreviewPanel />);
    expect(screen.queryByText(/Resultado da Triagem IA/i)).toBeNull();
    expect(screen.queryByText(/Classificação:/i)).toBeNull();
  });

  it('shows basic details while annexes continue loading', () => {
    useWorkspaceStore.setState({
      isPreviewOpen: true,
      isFetchingDetail: false,
      isFetchingFiles: true,
      selectedCandidateDetail: {
        candidate: { id: 1, numero_controle_pncp: 'PNCP-1', title: 'Edital', valor_estimado: 10 },
        metadata: { itens: [] },
        arquivos: [],
      },
    });

    render(<PreviewPanel />);

    expect(screen.getByRole('heading', { name: 'Edital' })).toBeDefined();
    expect(screen.getByText('Carregando anexos do PNCP...')).toBeDefined();
  });
});
