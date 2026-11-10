// @vitest-environment jsdom
import { afterEach, beforeEach, describe, it, expect, vi } from 'vitest';
import { act, cleanup, render, screen, fireEvent, waitFor } from '@testing-library/react';
import { CandidateCard } from './CandidateCard';
import { useWorkspaceStore } from '../store/workspaceStore';
import { PreviewPanel } from './PreviewPanel';

const openMore = () => fireEvent.click(screen.getByRole('button', { name: 'Mais opções' }));

const initialStoreState = useWorkspaceStore.getState();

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
    vi.useRealTimers();
    vi.unstubAllGlobals();
    useWorkspaceStore.setState(initialStoreState, true);
  });

  beforeEach(() => {
    useWorkspaceStore.setState({
      ...initialStoreState,
      expandedCandidateId: null,
      isPreviewOpen: false,
      isFetchingDetail: false,
      selectedCandidateDetail: null,
    });
  });

  it.each(['normal', 'clean'])('keeps secondary actions behind the menu in %s appearance and restores focus on Escape', (appearance) => {
    const openCandidateDetail = vi.fn();
    useWorkspaceStore.setState({ currentWorkspace: { id: 'workspace-test' }, openCandidateDetail });
    render(<CandidateCard candidate={dummyCandidateA} appearance={appearance} />);
    expect(screen.queryByText('Avaliação semântica:')).toBeNull();
    expect(screen.queryByRole('button', { name: 'Priorizar' })).toBeNull();
    const trigger = screen.getByRole('button', { name: 'Mais opções' });
    trigger.focus();
    fireEvent.click(trigger);
    expect(screen.getByRole('dialog', { name: 'Mais opções' })).toBeDefined();
    expect(trigger.getAttribute('aria-expanded')).toBe('true');
    expect(screen.getByRole('dialog', { name: 'Mais opções' }).contains(document.activeElement)).toBe(true);
    fireEvent.keyDown(document.activeElement, { key: 'Escape' });
    expect(screen.queryByRole('dialog', { name: 'Mais opções' })).toBeNull();
    expect(document.activeElement).toBe(trigger);
    expect(trigger.getAttribute('aria-expanded')).toBe('false');
    expect(openCandidateDetail).not.toHaveBeenCalled();
  });

  it('dismisses secondary actions on outside interaction and keeps missing PNCP identity honest', () => {
    render(<CandidateCard candidate={dummyCandidateA} />);
    expect(screen.getByText('Id contratação PNCP:').parentElement.textContent).toContain('Não informado');
    openMore();
    expect(screen.queryByRole('link', { name: 'Abrir no PNCP' })).toBeNull();
    fireEvent.pointerDown(document.body);
    expect(screen.queryByRole('dialog', { name: 'Mais opções' })).toBeNull();
  });

  it('uses the supplied PNCP identity for the external action', () => {
    render(<CandidateCard candidate={{ ...dummyCandidateA, numero_controle_pncp: '29138550000105-1-000012/2026' }} />);
    openMore();
    expect(screen.getByRole('link', { name: 'Abrir no PNCP' }).getAttribute('href'))
      .toBe('https://pncp.gov.br/app/editais/29138550000105/2026/12');
  });

  it('shows SRP in the summary and applies secrecy to both procurement values', () => {
    render(<CandidateCard candidate={{
      ...dummyCandidateA,
      modalidade_nome: 'Pregão - Eletrônico',
      srp: true,
      sigiloso: true,
      valor_estimado: null,
      valor_homologado: null,
      data_publicacao: '2026-10-02T13:00:00',
    }} />);

    expect(screen.getByText('SRP:').parentElement.textContent).toContain('Sim');
    expect(screen.getByText('Valor Estimado:').parentElement.textContent).toContain('Sigiloso');
    expect(screen.getByText('Valor Homologado:').parentElement.textContent).toContain('Sigiloso');
  });

  it.each([
    ['neutral', 'Excluir', 'excluded', 'Excluído pelo usuário da fila automática e da amostra padrão'],
    ['prioritized', 'Excluir', 'excluded', 'Excluído pelo usuário da fila automática e da amostra padrão'],
    ['prioritized', 'Neutralizar', 'neutral', 'Prioridade removida pelo usuário'],
  ])('preserves the %s → %s decision from the menu', async (initial, label, disposition, reason) => {
    const setCandidateDisposition = vi.fn().mockResolvedValue({});
    useWorkspaceStore.setState({
      setCandidateDisposition,
      candidateDecisionStates: { 1: { user_disposition: initial, current_referential_revision: 'rev-7' } },
    });
    render(<CandidateCard candidate={dummyCandidateA} />);
    openMore();
    await act(async () => fireEvent.click(screen.getByRole('button', { name: label })));
    expect(setCandidateDisposition).toHaveBeenCalledWith(1, disposition, reason);
  });

  it('keeps decisions unavailable until a referential revision exists', () => {
    useWorkspaceStore.setState({ candidateDecisionStates: {} });
    render(<CandidateCard candidate={dummyCandidateA} />);
    openMore();
    expect(screen.getByRole('button', { name: 'Priorizar' }).disabled).toBe(true);
    expect(screen.getByRole('button', { name: 'Excluir' }).disabled).toBe(true);
  });

  it('can cancel an opening detail without sending another request or reviving it on late completion', async () => {
    let resolveDetail;
    const fetchDetail = vi.fn(() => new Promise((resolve) => { resolveDetail = resolve; }));
    vi.stubGlobal('fetch', fetchDetail);
    useWorkspaceStore.setState({ currentWorkspace: { id: 'workspace-test' } });
    render(<><CandidateCard candidate={dummyCandidateA} /><PreviewPanel embedded /></>);

    const control = screen.getByRole('button', { name: /Detalhes & Arquivos/i });
    fireEvent.click(control);
    expect(screen.getByText('Abrindo detalhes…')).toBeDefined();
    fireEvent.click(control);
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(control.getAttribute('aria-expanded')).toBe('false');
    await act(async () => {
      resolveDetail({ ok: true, json: async () => ({ candidate: dummyCandidateA }) });
    });
    expect(fetchDetail).toHaveBeenCalledTimes(1);
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(screen.queryByText('Detalhes abertos')).toBeNull();
  });

  it('explores and closes candidates while clearing competing item expansion and preserving Maestro intent and disposition', async () => {
    vi.stubGlobal('fetch', vi.fn(async (url) => ({
      ok: true,
      json: async () => ({ candidate: url.includes('/candidate/2') ? dummyCandidateB : dummyCandidateA, arquivos: [], items: [] }),
    })));
    const intent = { kind: 'deep_analysis', candidate_ids: [1] };
    useWorkspaceStore.setState({
      currentWorkspace: { id: 'workspace-test' }, pendingMaestroIntent: intent,
      highlightedCandidateId: 1, expandedCandidateId: 1,
      candidateDecisionStates: { 1: { user_disposition: 'prioritized' } },
    });
    render(<><CandidateCard candidate={dummyCandidateA} /><CandidateCard candidate={dummyCandidateB} /><PreviewPanel embedded /></>);
    expect(screen.getByTestId('items-section')).toBeDefined();
    fireEvent.click(screen.getByRole('button', { name: dummyCandidateB.title }));
    await waitFor(() => expect(useWorkspaceStore.getState().selectedCandidateDetail?.candidate?.id).toBe(2));
    expect(screen.queryByTestId('items-section')).toBeNull();
    expect(screen.getAllByTestId('candidate-preview-panel')).toHaveLength(1);
    vi.useFakeTimers();
    fireEvent.keyDown(screen.getByTestId('candidate-preview-panel'), { key: 'Escape' });
    expect(useWorkspaceStore.getState()).toMatchObject({
      pendingMaestroIntent: intent, highlightedCandidateId: 1, expandedCandidateId: null,
      candidateDecisionStates: { 1: { user_disposition: 'prioritized' } },
    });
    expect(screen.getByTestId('candidate-preview-panel').dataset.phase).toBe('exiting');
    act(() => vi.advanceTimersByTime(180));
    expect(screen.queryByRole('dialog')).toBeNull();
  });

  it('renders Candidate A items from the explicit item disclosure', () => {
    const { unmount } = render(<CandidateCard candidate={dummyCandidateA} isHighlighted={false} variant="B" />);
    openMore();
    fireEvent.click(screen.getByRole('button', { name: 'Ver itens' }));

    expect(screen.getByText(/Camiseta Algodão/i)).toBeDefined();
    expect(screen.queryByText(/Notebook High-End/i)).toBeNull();
    unmount();
  });

  it('provides an explicit keyboard-accessible control to expand candidate items', () => {
    render(<CandidateCard candidate={dummyCandidateA} isHighlighted={false} variant="B" />);

    openMore();
    const expandButton = screen.getByRole('button', { name: 'Ver itens' });
    expect(expandButton.getAttribute('aria-expanded')).toBe('false');
    fireEvent.click(expandButton);

    expect(screen.getByText(/Camiseta Algodão/i)).toBeDefined();
    openMore();
    expect(screen.getByRole('button', { name: 'Recolher itens' }).getAttribute('aria-expanded')).toBe('true');
  });

  it('keeps a long analyzed object reachable when there is no item disclosure', () => {
    const analyzedCandidate = {
      ...dummyCandidateA,
      description: 'Contratação continuada de solução corporativa '.repeat(20),
      analise_profunda_json: JSON.stringify({}),
    };
    render(<CandidateCard candidate={analyzedCandidate} />);

    expect(screen.queryByRole('button', { name: 'Ver itens' })).toBeNull();
    openMore();
    const objectDisclosure = screen.getByRole('button', { name: 'Ver objeto completo' });
    expect(objectDisclosure.getAttribute('aria-expanded')).toBe('false');

    fireEvent.click(objectDisclosure);

    openMore();
    expect(screen.getByRole('button', { name: 'Recolher objeto' }).getAttribute('aria-expanded')).toBe('true');
    expect(screen.queryByRole('button', { name: 'Ver itens' })).toBeNull();
  });

  it('keeps item reading and explicit controls independent from detail activation', () => {
    const openCandidateDetail = vi.fn();
    useWorkspaceStore.setState({ openCandidateDetail });
    render(<CandidateCard candidate={dummyCandidateA} />);
    openMore();
    fireEvent.click(screen.getByRole('button', { name: 'Ver itens' }));
    fireEvent.click(screen.getByText('Camiseta Algodão'));
    expect(openCandidateDetail).not.toHaveBeenCalled();
  });

  it('renders Candidate B unique items from the explicit item disclosure', () => {
    const { unmount } = render(<CandidateCard candidate={dummyCandidateB} isHighlighted={false} variant="B" />);
    openMore();
    fireEvent.click(screen.getByRole('button', { name: 'Ver itens' }));

    expect(screen.getByText(/Notebook High-End 16GB RAM/i)).toBeDefined();
    expect(screen.queryByText(/Camiseta Algodão/i)).toBeNull();
    unmount();
  });

  it('does not repeat Candidate A items for Candidate C with null metadata', () => {
    const { unmount } = render(<CandidateCard candidate={dummyCandidateC} isHighlighted={false} variant="B" />);
    openMore();
    fireEvent.click(screen.getByRole('button', { name: 'Ver itens' }));

    expect(screen.queryByText(/Camiseta Algodão/i)).toBeNull();
    expect(screen.getByText(/Nenhum item cadastrado ou em processo de carregamento/i)).toBeDefined();
    unmount();
  });

  it('shows a disabled deep-analysis placeholder while the feature gate is off', () => {
    const startDeepAnalysis = vi.fn();
    useWorkspaceStore.setState({ startDeepAnalysis });

    render(<CandidateCard candidate={dummyCandidateA} isHighlighted={false} variant="B" />);

    openMore();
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

    const moreButtons = screen.getAllByRole('button', { name: 'Mais opções' });
    fireEvent.click(moreButtons[0]);
    fireEvent.click(screen.getByRole('button', { name: 'Ver itens' }));
    expect(screen.getByText(/Camiseta Algodão/i)).toBeDefined();

    fireEvent.click(moreButtons[1]);
    fireEvent.click(screen.getByRole('button', { name: 'Ver itens' }));
    expect(screen.getByText(/Notebook High-End 16GB RAM/i)).toBeDefined();
    expect(screen.queryByText(/Camiseta Algodão/i)).toBeNull();
  });

  it.each(['normal', 'clean'])('keeps detail state accessible and shows the explored badge only in CleanPNCP (%s)', async (appearance) => {
    const startDeepAnalysis = vi.fn();
    const openCandidateDetail = vi.fn(async (candidateId) => {
      useWorkspaceStore.setState({
        isPreviewOpen: true,
        isFetchingDetail: false,
        selectedCandidateDetail: { candidate: { id: candidateId, title: dummyCandidateA.title } },
      });
    });
    useWorkspaceStore.setState({ openCandidateDetail, startDeepAnalysis });

    render(<CandidateCard candidate={dummyCandidateA} appearance={appearance} />);
    fireEvent.click(screen.getByRole('button', { name: /Detalhes & Arquivos/i }));

    if (appearance === 'clean') expect(await screen.findByText('Detalhes abertos')).toBeDefined();
    else expect(screen.queryByText('Detalhes abertos')).toBeNull();
    expect(screen.getByTestId('single-card-container').dataset.detailState).toBe('open');
    expect(screen.getByRole('button', { name: /Detalhes & Arquivos/i }).getAttribute('aria-expanded')).toBe('true');
    expect(openCandidateDetail).toHaveBeenCalledWith(1);
    expect(startDeepAnalysis).not.toHaveBeenCalled();
  });

  it('closes the explored detail when its source card is activated again', async () => {
    const closeCandidateDetail = vi.fn(() => {
      useWorkspaceStore.setState({ isPreviewOpen: false, selectedCandidateDetail: null });
    });
    useWorkspaceStore.setState({
      isPreviewOpen: true,
      isFetchingDetail: false,
      selectedCandidateDetail: { candidate: { id: 1, title: dummyCandidateA.title } },
      closeCandidateDetail,
    });

    render(<CandidateCard candidate={dummyCandidateA} appearance="clean" />);
    expect(screen.getByText('Detalhes abertos')).toBeDefined();

    fireEvent.click(screen.getByRole('button', { name: /Detalhes & Arquivos/i }));

    expect(closeCandidateDetail).toHaveBeenCalledTimes(1);
    expect(screen.queryByText('Detalhes abertos')).toBeNull();
    expect(screen.getByTestId('single-card-container').dataset.detailState).toBe('idle');
  });

  it('moves the explored state to a newly opened card without changing Maestro context', async () => {
    const startDeepAnalysis = vi.fn();
    const openCandidateDetail = vi.fn(async (candidateId) => {
      useWorkspaceStore.setState({
        isPreviewOpen: true,
        isFetchingDetail: false,
        selectedCandidateDetail: { candidate: { id: candidateId } },
      });
    });
    useWorkspaceStore.setState({
      openCandidateDetail,
      startDeepAnalysis,
      pendingMaestroIntent: { kind: 'existing-intent' },
    });

    render(
      <>
        <CandidateCard candidate={dummyCandidateA} appearance="normal" />
        <CandidateCard candidate={dummyCandidateB} appearance="normal" />
      </>
    );

    const detailButtons = screen.getAllByRole('button', { name: /Detalhes & Arquivos/i });
    fireEvent.click(detailButtons[0]);
    expect((await screen.findAllByTestId('single-card-container'))[0].dataset.detailState).toBe('open');

    fireEvent.click(detailButtons[1]);
    const cards = screen.getAllByTestId('single-card-container');
    expect(cards[0].dataset.detailState).toBe('idle');
    expect(cards[1].dataset.detailState).toBe('open');
    expect(useWorkspaceStore.getState().pendingMaestroIntent).toEqual({ kind: 'existing-intent' });
    expect(startDeepAnalysis).not.toHaveBeenCalled();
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

    openMore();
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

    openMore();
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
