// @vitest-environment jsdom
import { describe, it, expect, vi } from 'vitest';
import React from 'react';
import { render, screen, fireEvent } from '@testing-library/react';
import { CandidateCard } from './CandidateCard';

// Mock workspace store
vi.mock('../store/workspaceStore', () => ({
  useWorkspaceStore: (selector) => {
    const mockState = {
      flagCandidate: vi.fn(),
      openCandidateDetail: vi.fn(),
      evaluatingCandidateIds: [],
      downloadCandidateFilesZip: vi.fn(),
      downloadingCandidateZipIds: [],
      startDeepAnalysis: vi.fn(),
      currentWorkspace: { id: 'ws-1' }
    };
    return typeof selector === 'function' ? selector(mockState) : mockState;
  }
}));

describe('CandidateCard Component (Whole-Card Click Expansion TDD)', () => {
  const dummyCandidateA = {
    id: 101,
    title: 'Edital nº 15/2026',
    description: 'AQUISIÇÃO DE CAMISETAS DE ALGODÃO BRANCA TAMANHO M PARA OS SERVIDORES DO MUNICIPIO DE CRISTINAPOLIS EM SERGIPE',
    orgao_nome: 'MUNICIPIO DE CRISTINAPOLIS',
    municipio: 'Cristinápolis',
    uf: 'SE',
    valor_estimado: 25000.0,
    data_publicacao: '30/07/2026',
    triagem_resultado: 'MATCH',
    metadata_json: JSON.stringify({
      itens: [
        { numeroItem: 1, descricao: 'Camiseta Algodão Branca M', quantidade: 500, unidadeMedida: 'UN', valorUnitarioEstimado: 30, valorTotal: 15000 }
      ]
    })
  };

  const dummyCandidateB = {
    id: 102,
    title: 'Edital nº 16/2026',
    description: 'AQUISIÇÃO DE NOTEBOOKS INTEL I7',
    orgao_nome: 'PREFEITURA DE ARACAJU',
    municipio: 'Aracaju',
    uf: 'SE',
    valor_estimado: 120000.0,
    data_publicacao: '30/07/2026',
    triagem_resultado: 'MATCH',
    metadata_json: JSON.stringify({
      itens: [
        { numeroItem: 1, descricao: 'Notebook High-End 16GB RAM', quantidade: 20, unidadeMedida: 'UN', valorUnitarioEstimado: 6000, valorTotal: 120000 }
      ]
    })
  };

  const dummyCandidateC = {
    id: 103,
    title: 'Edital nº 17/2026',
    description: 'SERVIÇOS DE LIMPEZA URBANA',
    orgao_nome: 'PREFEITURA DE SOCORRO',
    municipio: 'Nossa Senhora do Socorro',
    uf: 'SE',
    valor_estimado: 50000.0,
    data_publicacao: '30/07/2026',
    triagem_resultado: 'MATCH',
    metadata_json: null // Missing metadata
  };

  it('should NOT render any handlebar (-) element', () => {
    render(<CandidateCard candidate={dummyCandidateA} isHighlighted={false} variant="B" />);
    expect(screen.queryByTestId('folder-handle-bar')).toBeNull();
  });

  it('should expand BOTH description and items section when clicking anywhere on the card', () => {
    const { container } = render(<CandidateCard candidate={dummyCandidateA} isHighlighted={false} variant="B" />);
    
    // Before click: items table not visible
    expect(screen.queryByText(/Camiseta Algodão Branca M/i)).toBeNull();

    // Click anywhere on the card container
    const cardContainer = screen.getByTestId('single-card-container');
    fireEvent.click(cardContainer);

    // After click: items table is visible inside the card
    expect(screen.getByText(/Camiseta Algodão Branca M/i)).toBeDefined();
    const itemsSection = container.querySelector('[data-testid="items-section"]');
    expect(itemsSection).not.toBeNull();
  });

  it('should render Candidate B unique items when card is clicked', () => {
    render(<CandidateCard candidate={dummyCandidateB} isHighlighted={false} variant="B" />);
    const cardContainer = screen.getByTestId('single-card-container');
    fireEvent.click(cardContainer);

    expect(screen.getByText(/Notebook High-End 16GB RAM/i)).toBeDefined();
    expect(screen.queryByText(/Camiseta Algodão/i)).toBeNull();
  });

  it('should NOT repeat Candidate A items for Candidate C with null metadata when clicked', () => {
    render(<CandidateCard candidate={dummyCandidateC} isHighlighted={false} variant="B" />);
    const cardContainer = screen.getByTestId('single-card-container');
    fireEvent.click(cardContainer);

    expect(screen.queryByText(/Camiseta Algodão/i)).toBeNull();
    expect(screen.getByText(/Nenhum item cadastrado ou em processo de carregamento/i)).toBeDefined();
  });
});
