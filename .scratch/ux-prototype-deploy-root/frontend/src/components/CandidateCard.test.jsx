// @vitest-environment jsdom
import { afterEach, beforeEach, describe, it, expect, vi } from 'vitest';
import { cleanup, render, screen, fireEvent } from '@testing-library/react';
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
  afterEach(() => {
    cleanup();
  });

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

  it('provides an explicit keyboard-accessible control to expand candidate items', () => {
    render(<CandidateCard candidate={dummyCandidateA} isHighlighted={false} variant="B" />);

    const expandButton = screen.getByRole('button', { name: 'Ver itens' });
    expect(expandButton.getAttribute('aria-expanded')).toBe('false');
    fireEvent.click(expandButton);

    expect(screen.getByText(/Camiseta Algodão/i)).toBeDefined();
    expect(screen.getByRole('button', { name: 'Recolher itens' }).getAttribute('aria-expanded')).toBe('true');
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

  it('shows a disabled deep-analysis placeholder while the feature gate is off', () => {
    const startDeepAnalysis = vi.fn();
    useWorkspaceStore.setState({ startDeepAnalysis });

    render(<CandidateCard candidate={dummyCandidateA} isHighlighted={false} variant="B" />);

    const button = screen.getByRole('button', { name: /Análise profunda em implementação/i });
    expect(button.disabled).toBe(true);
    fireEvent.click(button);
    expect(startDeepAnalysis).not.toHaveBeenCalled();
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

  it('shows only canonical candidate assessment state', () => {
    const setCandidateDisposition = vi.fn().mockResolvedValue({});
    useWorkspaceStore.setState({
      setCandidateDisposition,
      candidateDecisionStates: {
        1: {
          candidate_id: 1,
          semantic_triage: 'MATCH',
          quick_viability: 'discarded',
          user_disposition: 'excluded',
          current_referential_revision: 'rev-7',
        },
      },
    });

    render(
      <CandidateCard
        candidate={{
          ...dummyCandidateA,
          semantic_triage: 'MATCH',
          user_disposition: 'excluded',
        }}
        isHighlighted={false}
        variant="B"
      />
    );

    expect(screen.getByText('Avaliação semântica:')).toBeDefined();
    expect(screen.getByText('MATCH')).toBeDefined();
    expect(screen.getByText(/Viabilidade rápida:/i)).toBeDefined();
    expect(screen.getByText(/Excluído pelo usuário/i)).toBeDefined();

    fireEvent.click(screen.getByRole('button', { name: /Reintroduzir/i }));
    expect(setCandidateDisposition).toHaveBeenCalledWith(
      1,
      'neutral',
      'Reintroduzido pelo usuário na fila de pesquisa',
    );
  });

  it('allows a candidate without prior state to use the workspace active revision', () => {
    const setCandidateDisposition = vi.fn().mockResolvedValue({});
    useWorkspaceStore.setState({
      setCandidateDisposition,
      candidateDecisionStates: {
        2: {
          candidate_id: 2,
          current_referential_revision: 'rev-shared',
          user_disposition: 'neutral',
        },
      },
    });

    render(
      <CandidateCard
        candidate={{ ...dummyCandidateA, user_disposition: 'neutral' }}
        isHighlighted={false}
        variant="B"
      />
    );

    const prioritizeButton = screen.getByRole('button', { name: /Priorizar/i });
    expect(prioritizeButton.disabled).toBe(false);
    fireEvent.click(prioritizeButton);
    expect(setCandidateDisposition).toHaveBeenCalledWith(
      1,
      'prioritized',
      'Priorizado pelo usuário para pesquisa',
    );
  });
});
