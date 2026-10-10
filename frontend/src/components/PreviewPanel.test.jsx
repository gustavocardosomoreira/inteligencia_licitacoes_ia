// @vitest-environment jsdom
import { describe, it, expect, afterEach, vi } from 'vitest';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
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

    expect(screen.getByRole('dialog', { name: 'Detalhes do Edital' })).toBeDefined();
    expect(screen.getByRole('heading', { name: 'Edital' })).toBeDefined();
    expect(screen.getByText('Carregando anexos do PNCP...')).toBeDefined();
  });

  it('closes with Escape so keyboard users are not trapped in the preview', () => {
    useWorkspaceStore.setState({
      isPreviewOpen: true,
      isFetchingDetail: false,
      isFetchingFiles: false,
      selectedCandidateDetail: {
        candidate: { id: 1, numero_controle_pncp: 'PNCP-1', title: 'Edital' },
        metadata: { itens: [] },
        arquivos: [],
      },
    });

    render(<PreviewPanel />);
    fireEvent.keyDown(document, { key: 'Escape' });

    expect(useWorkspaceStore.getState().isPreviewOpen).toBe(false);
  });

  it.each([
    [1920, 'side'],
    [1440, 'side'],
    [1080, 'below'],
    [540, 'below'],
    [390, 'below'],
    [320, 'below'],
  ])('uses responsive detail placement at %ipx without changing the stored preference', (width, expected) => {
    Object.defineProperty(window, 'innerWidth', { configurable: true, writable: true, value: width });
    useWorkspaceStore.setState({
      workspaceDetailPlacement: 'side',
      isPreviewOpen: true,
      isFetchingDetail: false,
      isFetchingFiles: false,
      revealCandidate: () => Promise.resolve(true),
      selectedCandidateDetail: {
        candidate: { id: 7, numero_controle_pncp: 'PNCP-7', title: 'Edital 7' },
        metadata: { itens: [] },
        arquivos: [],
      },
    });

    render(<PreviewPanel embedded />);

    expect(screen.getByRole('dialog', { name: 'Detalhes do Edital' }).dataset.detailPlacement).toBe(expected);
    expect(useWorkspaceStore.getState().workspaceDetailPlacement).toBe('side');
  });

  it('uses the shared reveal path from the embedded focal header', () => {
    const revealCandidate = vi.fn().mockResolvedValue(true);
    useWorkspaceStore.setState({
      workspaceDetailPlacement: 'below',
      isPreviewOpen: true,
      isFetchingDetail: false,
      isFetchingFiles: false,
      revealCandidate,
      selectedCandidateDetail: {
        candidate: { id: 7, numero_controle_pncp: 'PNCP-7', title: 'Edital 7' },
        metadata: { itens: [] },
        arquivos: [],
      },
    });

    render(<PreviewPanel embedded />);
    fireEvent.click(screen.getByRole('button', { name: /Voltar ao card/i }));
    expect(revealCandidate).toHaveBeenCalledWith(7);
  });

  it('keeps the PNCP portal action distinct from the source-system action', () => {
    useWorkspaceStore.setState({
      isPreviewOpen: true,
      isFetchingDetail: false,
      isFetchingFiles: false,
      selectedCandidateDetail: {
        candidate: {
          id: 7,
          numero_controle_pncp: '00394411000109-1-000042/2026',
          title: 'Edital 7',
          link_sistema_origem: 'https://origem.example/editais/7',
        },
        metadata: { itens: [] },
        arquivos: [],
      },
    });

    render(<PreviewPanel embedded />);

    expect(screen.getByRole('link', { name: /Ver Edital no PNCP/i }).getAttribute('href'))
      .toBe('https://pncp.gov.br/app/editais/00394411000109/2026/42');
    expect(screen.getByRole('link', { name: /Sistema de origem/i }).getAttribute('href'))
      .toBe('https://origem.example/editais/7');
  });
});
