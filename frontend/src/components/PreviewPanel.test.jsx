// @vitest-environment jsdom
import { describe, it, expect, vi } from 'vitest';
import React from 'react';
import { render, screen } from '@testing-library/react';
import { PreviewPanel } from './PreviewPanel';

// Mock workspace store
vi.mock('../store/workspaceStore', () => ({
  useWorkspaceStore: (selector) => {
    const mockState = {
      isPreviewOpen: true,
      isFetchingDetail: false,
      selectedCandidateDetail: {
        candidate: {
          id: 201,
          title: 'Edital nº 20/2026',
          description: 'Aquisição de papel A4',
          orgao_nome: 'PREFEITURA DE ARACAJU',
          uf: 'SE',
          valor_estimado: 15000,
          data_publicacao: '30/07/2026',
          triagem_resultado: 'MATCH',
          triagem_justificativa: 'Atende 100% aos critérios'
        },
        metadata: {
          itens: [
            { descricao: 'Papel A4 Reciclato', quantidade: 100, valorUnitarioEstimado: 30, valorTotal: 3000 }
          ]
        },
        arquivos: []
      },
      closeCandidateDetail: vi.fn(),
      downloadCandidateFilesZip: vi.fn(),
      downloadingCandidateZipIds: []
    };
    return typeof selector === 'function' ? selector(mockState) : mockState;
  }
}));

describe('PreviewPanel Component (No Classification Badges TDD)', () => {
  it('should NOT render Resultado da Triagem IA or Classificação: MATCH text', () => {
    render(<PreviewPanel />);
    expect(screen.queryByText(/Resultado da Triagem IA/i)).toBeNull();
    expect(screen.queryByText(/Classificação:/i)).toBeNull();
  });

  it('should render Informações da Compra and Itens da Contratação', () => {
    render(<PreviewPanel />);
    expect(screen.getByText(/Informações da Compra/i)).toBeDefined();
    expect(screen.getByText(/Itens da Contratação/i)).toBeDefined();
  });
});
