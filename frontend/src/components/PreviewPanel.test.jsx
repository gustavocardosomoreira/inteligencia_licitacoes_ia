// @vitest-environment jsdom
import { describe, it, expect, afterEach, vi } from 'vitest';
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react';
import { PreviewPanel } from './PreviewPanel';
import { useWorkspaceStore } from '../store/workspaceStore';

const originalMatchMedia = window.matchMedia;
const originalAnimateDescriptor = Object.getOwnPropertyDescriptor(HTMLElement.prototype, 'animate');
const initialStoreState = useWorkspaceStore.getState();

function detailFixture(id = 7, title = `Edital ${id}`) {
  return {
    candidate: {
      id,
      numero_controle_pncp: `00394411000109-1-0000${id}/2026`,
      title,
      description: `Objeto ${id}`,
      orgao_nome: 'Município de Maricá',
      uf: 'RJ',
      valor_estimado: 1000,
      valor_homologado: null,
    },
    metadata: {
      itens: [{ numeroItem: 1, descricao: `Item ${id}`, quantidade: 2, valorUnitarioEstimado: 50, valorTotal: 100 }],
    },
    items: [{ numeroItem: 1, descricao: `Item ${id}`, quantidade: 2, valorUnitarioEstimado: 50, valorTotal: 100 }],
    arquivos: [{ id: `doc-${id}`, titulo: `Documento ${id}`, url: `https://files.example/${id}.pdf` }],
    atas: [{ numeroControlePNCP: `00394411000109-1-0000${id}/2026-000001`, objeto: `Ata vinculada ${id}` }],
    contratos: [{ numeroControlePNCP: `00394411000109-2-0000${id}/2026`, objeto: `Contrato vinculado ${id}` }],
    sections: {
      items: { state: 'fresh', total_count: 1 },
      files: { state: 'fresh', total_count: 1 },
      atas: { state: 'fresh', total_count: 1 },
      contratos: { state: 'fresh', total_count: 1 },
    },
  };
}

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  Object.defineProperty(window, 'matchMedia', {
    configurable: true,
    writable: true,
    value: originalMatchMedia,
  });
  if (originalAnimateDescriptor) {
    Object.defineProperty(HTMLElement.prototype, 'animate', originalAnimateDescriptor);
  } else {
    delete HTMLElement.prototype.animate;
  }
  useWorkspaceStore.setState({
    ...initialStoreState,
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
    vi.useFakeTimers();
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

    expect(screen.getByTestId('candidate-preview-panel').dataset.phase).toBe('exiting');
    expect(useWorkspaceStore.getState().isPreviewOpen).toBe(true);
    act(() => vi.advanceTimersByTime(180));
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

  it('exposes the four real detail projections as accessible tabs', () => {
    useWorkspaceStore.setState({
      isPreviewOpen: true,
      isFetchingDetail: false,
      isFetchingFiles: false,
      selectedCandidateDetail: detailFixture(),
    });

    render(<PreviewPanel embedded />);

    const itemsTab = screen.getByRole('tab', { name: /Itens \(1\)/i });
    const documentsTab = screen.getByRole('tab', { name: /Documentos \(1\)/i });
    const atasTab = screen.getByRole('tab', { name: /Atas \(1\)/i });
    const contractsTab = screen.getByRole('tab', { name: /Contratos \(1\)/i });
    expect(itemsTab.getAttribute('aria-selected')).toBe('true');
    expect(screen.getByText('Item 7')).toBeDefined();

    fireEvent.click(documentsTab);
    expect(documentsTab.getAttribute('aria-selected')).toBe('true');
    expect(screen.getByText('Documento 7')).toBeDefined();

    fireEvent.click(atasTab);
    expect(screen.getByText('Ata vinculada 7')).toBeDefined();

    fireEvent.click(contractsTab);
    expect(screen.getByText('Contrato vinculado 7')).toBeDefined();
  });

  it('animates the selected tab projection and bypasses motion when requested', () => {
    const cancel = vi.fn();
    const animate = vi.fn(() => ({ cancel }));
    Object.defineProperty(HTMLElement.prototype, 'animate', {
      configurable: true,
      value: animate,
    });
    window.matchMedia = vi.fn(() => ({ matches: false, addEventListener: vi.fn(), removeEventListener: vi.fn() }));
    useWorkspaceStore.setState({ isPreviewOpen: true, selectedCandidateDetail: detailFixture() });
    render(<PreviewPanel embedded />);

    fireEvent.click(screen.getByRole('tab', { name: /Documentos/i }));

    expect(animate).toHaveBeenLastCalledWith(
      [{ opacity: 0.7 }, { opacity: 1 }],
      { duration: 180, easing: 'ease-out' },
    );
    expect(screen.getByText('Documento 7')).toBeDefined();
    expect(screen.getByRole('tab', { name: /Documentos/i }).getAttribute('aria-selected')).toBe('true');
  });

  it('does not animate detail tabs when reduced motion is enabled', () => {
    const animate = vi.fn();
    Object.defineProperty(HTMLElement.prototype, 'animate', { configurable: true, value: animate });
    window.matchMedia = vi.fn(() => ({ matches: true, addEventListener: vi.fn(), removeEventListener: vi.fn() }));
    useWorkspaceStore.setState({ isPreviewOpen: true, selectedCandidateDetail: detailFixture() });
    render(<PreviewPanel embedded />);

    fireEvent.click(screen.getByRole('tab', { name: /Documentos/i }));

    expect(animate).not.toHaveBeenCalled();
    expect(screen.getByText('Documento 7')).toBeDefined();
  });

  it('preserves readable data during replacement and progressive file refresh', () => {
    useWorkspaceStore.setState({ isPreviewOpen: true, selectedCandidateDetail: detailFixture() });
    render(<PreviewPanel embedded />);
    const scroll = screen.getByTestId('candidate-detail-scroll');
    fireEvent.click(screen.getByRole('tab', { name: /Documentos/i }));
    act(() => useWorkspaceStore.setState({ isFetchingDetail: true }));
    expect(screen.getByText('Trocando detalhes…')).toBeDefined();
    expect(screen.getByText('Documento 7')).toBeDefined();
    act(() => useWorkspaceStore.setState({ isFetchingDetail: false, isFetchingFiles: true, selectedCandidateDetail: detailFixture(8) }));
    expect(screen.getByText('Carregando anexos do PNCP...')).toBeDefined();
    expect(screen.getByText('Documento 8')).toBeDefined();
    expect(screen.queryByText('Documento 7')).toBeNull();
    expect(screen.getByTestId('candidate-detail-scroll')).toBe(scroll);
  });

  it('uses roving tab focus, wrapping arrows, Home and End with connected panels', () => {
    useWorkspaceStore.setState({ isPreviewOpen: true, selectedCandidateDetail: detailFixture() });
    render(<PreviewPanel embedded />);
    const tabs = screen.getAllByRole('tab');
    tabs[0].focus();
    fireEvent.keyDown(tabs[0], { key: 'ArrowLeft' });
    expect(document.activeElement).toBe(tabs[3]);
    expect(tabs[3].tabIndex).toBe(0);
    expect(tabs[0].tabIndex).toBe(-1);
    expect(screen.getByRole('tabpanel').id).toBe(tabs[3].getAttribute('aria-controls'));
    fireEvent.keyDown(tabs[3], { key: 'Home' });
    expect(document.activeElement).toBe(tabs[0]);
    fireEvent.keyDown(tabs[0], { key: 'End' });
    expect(document.activeElement).toBe(tabs[3]);
  });

  it('restores focus to the explored card after closing an embedded detail with Escape', () => {
    vi.useFakeTimers();
    useWorkspaceStore.setState({ isPreviewOpen: true, selectedCandidateDetail: detailFixture() });
    render(<><article id="candidate-card-7"><button data-candidate-title-control="true">Explorar edital 7</button></article><PreviewPanel embedded /></>);
    screen.getByRole('tab', { name: /Itens/i }).focus();
    fireEvent.keyDown(document.activeElement, { key: 'Escape' });
    const panel = screen.getByTestId('candidate-preview-panel');
    expect(panel.dataset.phase).toBe('exiting');
    act(() => vi.advanceTimersByTime(180));
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(document.activeElement).toBe(screen.getByRole('button', { name: 'Explorar edital 7' }));
  });

  it('keeps an embedded detail open when Escape belongs to another workspace control', () => {
    useWorkspaceStore.setState({ isPreviewOpen: true, selectedCandidateDetail: detailFixture() });
    render(<><input aria-label="Mensagem ao Maestro" /><PreviewPanel embedded /></>);
    const composer = screen.getByRole('textbox', { name: 'Mensagem ao Maestro' });
    composer.focus();
    fireEvent.keyDown(composer, { key: 'Escape' });
    expect(screen.getByRole('dialog')).toBeDefined();
    expect(document.activeElement).toBe(composer);
  });

  it('supports keyboard tab navigation and preserves the chosen tab and scroll while replacing the card', () => {
    useWorkspaceStore.setState({
      isPreviewOpen: true,
      isFetchingDetail: false,
      isFetchingFiles: false,
      selectedCandidateDetail: detailFixture(7),
    });

    render(<PreviewPanel embedded />);
    const itemsTab = screen.getByRole('tab', { name: /Itens \(1\)/i });
    fireEvent.keyDown(itemsTab, { key: 'ArrowRight' });
    expect(screen.getByRole('tab', { name: /Documentos \(1\)/i }).getAttribute('aria-selected')).toBe('true');

    fireEvent.click(screen.getByRole('tab', { name: /Atas \(1\)/i }));
    const scrollRegion = screen.getByTestId('candidate-detail-scroll');
    scrollRegion.scrollTop = 87;

    act(() => {
      useWorkspaceStore.setState({ selectedCandidateDetail: detailFixture(8) });
    });

    expect(screen.getByRole('tab', { name: /Atas \(1\)/i }).getAttribute('aria-selected')).toBe('true');
    expect(screen.getByText('Ata vinculada 8')).toBeDefined();
    expect(scrollRegion.scrollTop).toBe(87);
  });

  it('keeps useful partial data visible with the real section failure reason', () => {
    const detail = detailFixture();
    detail.sections.atas = {
      state: 'partial',
      total_count: 1,
      errors: ['ata discovery refresh failed'],
    };
    useWorkspaceStore.setState({
      isPreviewOpen: true,
      isFetchingDetail: false,
      isFetchingFiles: false,
      selectedCandidateDetail: detail,
    });

    render(<PreviewPanel embedded />);
    fireEvent.click(screen.getByRole('tab', { name: /Atas \(1\)/i }));

    expect(screen.getByText('Ata vinculada 7')).toBeDefined();
    expect(screen.getByText(/Dados parciais.*ata discovery refresh failed/i)).toBeDefined();
  });

  it('distinguishes unavailable sections from confirmed empty and discloses bounded item results', () => {
    const detail = detailFixture();
    detail.items = Array.from({ length: 11 }, (_, index) => ({ descricao: `Item projetado ${index + 1}`, quantidade: 0 }));
    detail.sections.items = { state: 'partial', total_count: 15, omitted_count: 4 };
    detail.atas = [];
    detail.sections.atas = { state: 'deferred', total_count: 0, errors: ['pncp_pending'] };
    detail.contratos = [];
    detail.sections.contratos = { state: 'empty', total_count: 0 };
    useWorkspaceStore.setState({ isPreviewOpen: true, selectedCandidateDetail: detail });
    render(<PreviewPanel embedded />);
    expect(screen.getByRole('tab', { name: 'Itens (15)' })).toBeDefined();
    expect(screen.getByText('Item projetado 11')).toBeDefined();
    expect(screen.getByText(/4 omitidos nesta projeção/i)).toBeDefined();
    expect(screen.getAllByText('Qtd: 0')).toHaveLength(11);
    fireEvent.click(screen.getByRole('tab', { name: /Atas/i }));
    expect(screen.getByRole('tabpanel').textContent).toContain('Carregamento pendente: pncp_pending');
    expect(screen.getByRole('tabpanel').textContent).not.toContain('Nenhum registro informado');
    fireEvent.click(screen.getByRole('tab', { name: /Contratos/i }));
    expect(screen.getByRole('tabpanel').textContent).toContain('Nenhum registro informado');
  });

  it('closes the detail immediately when reduced motion is requested', () => {
    Object.defineProperty(window, 'matchMedia', {
      configurable: true,
      writable: true,
      value: vi.fn().mockImplementation(() => ({
        matches: true,
        addEventListener: vi.fn(),
        removeEventListener: vi.fn(),
      })),
    });
    useWorkspaceStore.setState({
      isPreviewOpen: true,
      isFetchingDetail: false,
      isFetchingFiles: false,
      selectedCandidateDetail: detailFixture(),
    });

    render(<PreviewPanel embedded />);
    expect(screen.getByTestId('candidate-preview-panel')).toBeDefined();
    fireEvent.click(screen.getByRole('button', { name: 'Fechar' }));

    expect(useWorkspaceStore.getState().isPreviewOpen).toBe(false);
    expect(screen.queryByTestId('candidate-preview-panel')).toBeNull();
  });

  it('keeps the candidate detail mounted until its close animation finishes', () => {
    vi.useFakeTimers();
    useWorkspaceStore.setState({
      isPreviewOpen: true,
      isFetchingDetail: false,
      isFetchingFiles: false,
      selectedCandidateDetail: detailFixture(),
    });

    render(<PreviewPanel embedded />);
    const panel = screen.getByTestId('candidate-preview-panel');
    fireEvent.click(screen.getByRole('button', { name: 'Fechar' }));

    expect(panel.dataset.phase).toBe('exiting');
    expect(useWorkspaceStore.getState().isPreviewOpen).toBe(true);
    act(() => vi.advanceTimersByTime(180));

    expect(useWorkspaceStore.getState().isPreviewOpen).toBe(false);
    expect(screen.queryByTestId('candidate-preview-panel')).toBeNull();
  });

  it('does not let an old close timer clear a newly requested candidate detail', async () => {
    vi.useFakeTimers();
    let resolveDetail;
    const pendingDetail = new Promise(resolve => { resolveDetail = resolve; });
    vi.stubGlobal('fetch', vi.fn()
      .mockImplementationOnce(() => pendingDetail)
      .mockResolvedValueOnce({ ok: true, json: async () => detailFixture(8) }));
    useWorkspaceStore.setState({
      currentWorkspace: { id: 'workspace-test' },
      detailRequestId: 0,
      isPreviewOpen: true,
      isFetchingDetail: false,
      isFetchingFiles: false,
      selectedCandidateDetail: detailFixture(7),
    });

    render(<PreviewPanel embedded />);
    fireEvent.click(screen.getByRole('button', { name: 'Fechar' }));
    const openingCandidateB = useWorkspaceStore.getState().openCandidateDetail(8);

    act(() => vi.advanceTimersByTime(180));
    expect(useWorkspaceStore.getState().isPreviewOpen).toBe(true);
    expect(useWorkspaceStore.getState().detailRequestId).toBe(1);

    resolveDetail({ ok: true, json: async () => detailFixture(8) });
    await act(async () => { await openingCandidateB; });

    expect(useWorkspaceStore.getState().isPreviewOpen).toBe(true);
    expect(useWorkspaceStore.getState().detailRequestId).toBe(1);
    expect(useWorkspaceStore.getState().selectedCandidateDetail?.candidate?.id).toBe(8);
  });
});
