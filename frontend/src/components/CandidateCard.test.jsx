// @vitest-environment jsdom
import { beforeEach, describe, it, expect } from 'vitest';
import { render, screen, fireEvent } from '@testing-library/react';
import { CandidateCard } from './CandidateCard';
import { useWorkspaceStore } from '../store/workspaceStore';

const dummyCandidateA = {
  id: 1,
  title: 'Pregão 10/2026 - Licitação de Vestuário',
  description: 'Contratação de empresa para fornecimento de uniformes',
  orgao_nome: 'PREFEITURA DE ARACAJU',
  uf: 'SE',
  valor_estimado: 50000.0,
  data_publicacao: '2026-07-30',
  metadata_json: JSON.stringify({
    itens: [
      { descricao: 'Camiseta Algodão', quantidade: 100, valor_unitario: 50.0, valor_total: 5000.0 }
    ]
  })
};

const dummyCandidateB = {
  id: 2,
  title: 'Pregão 20/2026 - Licitação de TI',
  description: 'Equipamentos de informática',
  orgao_nome: 'GOVERNO DE SERGIPE',
  uf: 'SE',
  valor_estimado: 120000.0,
  data_publicacao: '2026-07-31',
  metadata_json: JSON.stringify({
    itens: [
      { descricao: 'Notebook High-End 16GB RAM', quantidade: 10, valor_unitario: 12000.0, valor_total: 120000.0 }
    ]
  })
};

const dummyCandidateC = {
  id: 3,
  title: 'Pregão 30/2026 - Licitação Sem Itens',
  description: 'Sem metadados',
  orgao_nome: 'MINISTÉRIO DA SAÚDE',
  uf: 'DF',
  valor_estimado: 80000.0,
  data_publicacao: '2026-08-01',
  metadata_json: null
};

describe('CandidateCard Component - Scope Isolation TDD', () => {
  beforeEach(() => {
    useWorkspaceStore.setState({ expandedCandidateId: null });
  });

  it('should render Candidate A items when card is clicked', () => {
    const { unmount } = render(<CandidateCard candidate={dummyCandidateA} isHighlighted={false} variant="B" />);
    const cardContainer = screen.getByTestId('single-card-container');
    fireEvent.click(cardContainer);

    expect(screen.getByText(/Camiseta Algodão/i)).toBeDefined();
    expect(screen.queryByText(/Notebook High-End/i)).toBeNull();
    unmount();
  });

  it('should render Candidate B unique items when card is clicked', () => {
    const { unmount } = render(<CandidateCard candidate={dummyCandidateB} isHighlighted={false} variant="B" />);
    const cardContainer = screen.getByTestId('single-card-container');
    fireEvent.click(cardContainer);

    expect(screen.getByText(/Notebook High-End 16GB RAM/i)).toBeDefined();
    expect(screen.queryByText(/Camiseta Algodão/i)).toBeNull();
    unmount();
  });

  it('should NOT repeat Candidate A items for Candidate C with null metadata when clicked', () => {
    const { unmount } = render(<CandidateCard candidate={dummyCandidateC} isHighlighted={false} variant="B" />);
    const cardContainer = screen.getByTestId('single-card-container');
    fireEvent.click(cardContainer);

    expect(screen.queryByText(/Camiseta Algodão/i)).toBeNull();
    expect(screen.getByText(/Nenhum item cadastrado ou em processo de carregamento/i)).toBeDefined();
    unmount();
  });

  it('collapses the previously expanded card when another card opens', () => {
    render(
      <>
        <CandidateCard candidate={dummyCandidateA} isHighlighted={false} variant="B" />
        <CandidateCard candidate={dummyCandidateB} isHighlighted={false} variant="B" />
      </>
    );

    const [cardA, cardB] = screen.getAllByTestId('single-card-container');
    fireEvent.click(cardA);
    expect(screen.getByText(/Camiseta Algodão/i)).toBeDefined();

    fireEvent.click(cardB);
    expect(screen.getByText(/Notebook High-End 16GB RAM/i)).toBeDefined();
    expect(screen.queryByText(/Camiseta Algodão/i)).toBeNull();
  });
});
