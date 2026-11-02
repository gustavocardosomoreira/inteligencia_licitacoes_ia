// @vitest-environment jsdom
import { describe, it, expect, afterEach, vi } from 'vitest';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react';
import { PreviewPanel } from './PreviewPanel';
import { useWorkspaceStore } from '../store/workspaceStore';

const originalMatchMedia = window.matchMedia;
// Vitest stubs CSS imports; load the real sheet to catch a disconnected entrance.
const previewStyles = readFileSync(resolve(process.cwd(), 'src/components/PreviewPanel.css'), 'utf8');
const originalViewportWidth = window.innerWidth;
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
  vi.unstubAllGlobals();
  Object.defineProperty(window, 'innerWidth', { configurable: true, writable: true, value: originalViewportWidth });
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
  it('renders retry after an initial request fails without any section data', () => {
    useWorkspaceStore.setState({ isPreviewOpen: true, selectedCandidateDetail: {
      candidate: { id: 7, title: 'Edital' },
      request_error: 'Não foi possível atualizar os detalhes do PNCP. Tente novamente.',
    } });
    render(<PreviewPanel embedded />);
    expect(screen.getByRole('tab', { name: 'Itens (quantidade indisponível)' })).toBeDefined();
    expect(screen.getByRole('button', { name: 'Tentar novamente' })).toBeDefined();
  });

  it('shows unknown counts and offers retry after an item acquisition failure', () => {
    const detail = detailFixture();
    detail.items = [];
    detail.metadata.itens = [];
    detail.sections.items = { state: 'failed', total_count: 0, errors: ['Falha de transporte PNCP'] };
    const retry = vi.fn();
    useWorkspaceStore.setState({ isPreviewOpen: true, selectedCandidateDetail: detail, openCandidateDetail: retry });
    render(<PreviewPanel embedded />);
    expect(screen.getByRole('tab', { name: 'Itens (quantidade indisponível)' })).toBeDefined();
    expect(screen.queryByRole('tab', { name: 'Itens (0)' })).toBeNull();
    expect(screen.getByRole('tabpanel').textContent).toContain('Falha ao carregar');
    expect(screen.getByRole('tabpanel').textContent).not.toContain('Nenhum registro informado');
    fireEvent.click(screen.getByRole('button', { name: 'Tentar novamente' }));
    expect(retry).toHaveBeenCalledWith(detail.candidate.id);
  });

  it('retains known counts when stale rows were omitted by the projection budget', () => {
    const detail = detailFixture();
    detail.items = [];
    detail.sections.items = { state: 'stale', total_count: 50, omitted_count: 50 };
    useWorkspaceStore.setState({ isPreviewOpen: true, selectedCandidateDetail: detail });
    render(<PreviewPanel embedded />);
    expect(screen.getByRole('tab', { name: 'Itens (50)' })).toBeDefined();
  });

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

  it.each(['normal', 'clean'])('keeps the real lateral context clickable in %s appearance', (appearance) => {
    const revealCandidate = vi.fn().mockResolvedValue(true);
    const detail = detailFixture();
    detail.candidate.municipio = 'Maricá';
    detail.candidate.valor_homologado = 0;
    Object.defineProperty(window, 'innerWidth', { configurable: true, writable: true, value: 1440 });
    useWorkspaceStore.setState({
      isPreviewOpen: true, selectedCandidateDetail: detail, workspaceDetailPlacement: 'side',
      workspaceBrowserAppearance: appearance, revealCandidate,
    });
    render(<PreviewPanel embedded />);

    const context = screen.getByRole('button', { name: 'Voltar ao card de Edital 7' });
    expect(context.textContent).toContain('Município de Maricá');
    expect(context.textContent).toContain('Maricá/RJ');
    expect(context.textContent.replace(/\s/g, ' ')).toContain('Valor Estimado: R$ 1.000,00');
    expect(context.textContent.replace(/\s/g, ' ')).toContain('Valor Homologado: R$ 0,00');
    fireEvent.click(context);
    expect(revealCandidate).toHaveBeenCalledExactlyOnceWith(7, { expandItems: false });
    expect(useWorkspaceStore.getState().isPreviewOpen).toBe(true);
    expect(screen.getByTestId('candidate-preview-panel').dataset.cardAppearance).toBe(appearance);
    expect(screen.queryByRole('heading', { name: 'Detalhes do Edital' })).toBeNull();
    expect(screen.getByRole('button', { name: 'Fechar' })).toBeDefined();
  });

  it.each([true, false])('keeps a compact embedded close control before detail arrives (loading=%s)', (loading) => {
    vi.useFakeTimers();
    useWorkspaceStore.setState({ isPreviewOpen: true, isFetchingDetail: loading, selectedCandidateDetail: null });
    render(<PreviewPanel embedded />);
    fireEvent.click(screen.getByRole('button', { name: 'Fechar' }));
    expect(screen.getByTestId('candidate-preview-panel').dataset.phase).toBe('exiting');
    act(() => vi.advanceTimersByTime(180));
    expect(screen.queryByRole('dialog')).toBeNull();
  });

  it('keeps the embedded CSS entrance connected and lets closing replace it', () => {
    vi.useFakeTimers();
    useWorkspaceStore.setState({ isPreviewOpen: true, selectedCandidateDetail: detailFixture() });
    render(<><style>{previewStyles}</style><PreviewPanel embedded /></>);
    const panel = screen.getByTestId('candidate-preview-panel');
    expect(window.getComputedStyle(panel).animation).toMatch(/detailReveal 180ms ease-out/);
    fireEvent.click(screen.getByRole('button', { name: 'Fechar' }));
    expect(window.getComputedStyle(panel).animation).not.toContain('detailReveal');
    expect(panel.dataset.phase).toBe('exiting');
    expect(screen.getByText('Item 7')).toBeDefined();
    act(() => vi.advanceTimersByTime(180));
    expect(screen.queryByRole('dialog')).toBeNull();
  });

  it('uses actual document metadata, URL and ZIP action without inventing missing metadata', () => {
    const downloadCandidateFilesZip = vi.fn();
    const detail = detailFixture();
    detail.arquivos = [
      { id: 'edital', titulo: 'Edital completo', url: 'https://files.example/edital.pdf?download=1', paginas: 84, size_bytes: 2516582, tipo_documento_nome: 'Edital' },
      { id: 'pending', titulo: 'Anexo sem URL', size_bytes: null },
    ];
    useWorkspaceStore.setState({ isPreviewOpen: true, selectedCandidateDetail: detail, downloadCandidateFilesZip });
    render(<PreviewPanel embedded />);
    fireEvent.click(screen.getByRole('tab', { name: /Documentos/i }));
    const file = screen.getByRole('link', { name: /Edital completo/i });
    expect(file.getAttribute('href')).toBe('https://files.example/edital.pdf?download=1');
    expect(file.textContent).toContain('PDF');
    expect(file.textContent).toContain('Edital · 84 páginas · 2,4 MB');
    expect(screen.queryByRole('link', { name: /Anexo sem URL/i })).toBeNull();
    expect(screen.queryByText('0 B')).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: /Baixar todos \(ZIP\)/i }));
    expect(downloadCandidateFilesZip).toHaveBeenCalledExactlyOnceWith(7);
    act(() => useWorkspaceStore.setState({ downloadingCandidateZipIds: [7] }));
    expect(screen.getByRole('button', { name: /Baixando/i }).disabled).toBe(true);
  });

  it('opens the real related ata in the PNCP portal', () => {
    useWorkspaceStore.setState({ isPreviewOpen: true, selectedCandidateDetail: detailFixture() });
    render(<PreviewPanel embedded />);
    fireEvent.click(screen.getByRole('tab', { name: /Atas/i }));
    expect(screen.getByRole('link', { name: 'Abrir ata' }).getAttribute('href'))
      .toBe('https://pncp.gov.br/atas/00394411000109/2026/7/1');
  });

  it.each(['side', 'below'])('keeps the PNCP portal action distinct from the source-system action (%s)', (placement) => {
    Object.defineProperty(window, 'innerWidth', { configurable: true, writable: true, value: 1440 });
    useWorkspaceStore.setState({
      workspaceDetailPlacement: placement,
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

  it('bridges only vertical wheel boundaries of a fixed side detail without cancelling the event', () => {
    Object.defineProperty(window, 'innerWidth', { configurable: true, value: 1440 });
    useWorkspaceStore.setState({ workspaceDetailPlacement: 'side', isPreviewOpen: true, selectedCandidateDetail: detailFixture() });
    const { container } = render(
      <div className="workspace-browser-list">
        <div className="workspace-inline-preview" style={{ position: 'fixed' }}><PreviewPanel embedded /></div>
      </div>,
    );
    const list = container.querySelector('.workspace-browser-list');
    list.scrollBy = vi.fn();
    const content = screen.getByTestId('candidate-detail-scroll');
    Object.defineProperties(content, { clientHeight: { value: 100 }, scrollHeight: { value: 300 } });
    content.scrollTop = 50;
    fireEvent.wheel(content, { deltaY: 40 });
    expect(list.scrollBy).not.toHaveBeenCalled();
    content.scrollTop = 200;
    expect(fireEvent.wheel(content, { deltaY: 40 })).toBe(true);
    expect(list.scrollBy).toHaveBeenLastCalledWith({ top: 40 });
    list.scrollBy.mockClear();
    fireEvent.wheel(content, { deltaX: 100, deltaY: 2 });
    fireEvent.wheel(content, { deltaY: 40, ctrlKey: true });
    expect(list.scrollBy).not.toHaveBeenCalled();
    content.scrollTop = 0;
    expect(fireEvent.wheel(content, { deltaY: -40 })).toBe(true);
    expect(list.scrollBy).toHaveBeenLastCalledWith({ top: -40 });
    list.scrollBy.mockClear();
    container.querySelector('.workspace-inline-preview').style.position = 'relative';
    fireEvent.wheel(content, { deltaY: -40 });
    expect(list.scrollBy).not.toHaveBeenCalled();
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

  it('returns focus from the compact close control only after exit completes', () => {
    vi.useFakeTimers();
    const closeCandidateDetail = vi.fn(initialStoreState.closeCandidateDetail);
    useWorkspaceStore.setState({ isPreviewOpen: true, selectedCandidateDetail: detailFixture(), closeCandidateDetail });
    render(<><article id="candidate-card-7"><button data-candidate-title-control="true">Explorar edital 7</button></article><PreviewPanel embedded /></>);
    const close = screen.getByRole('button', { name: 'Fechar' });
    close.focus();
    fireEvent.click(close);
    fireEvent.click(close);
    expect(document.activeElement).toBe(close);
    expect(closeCandidateDetail).not.toHaveBeenCalled();
    act(() => vi.advanceTimersByTime(180));
    expect(closeCandidateDetail).toHaveBeenCalledTimes(1);
    expect(document.activeElement).toBe(screen.getByRole('button', { name: 'Explorar edital 7' }));
  });

  it('does not let an old exit clear a newer request for the same candidate', () => {
    vi.useFakeTimers();
    const closeCandidateDetail = vi.fn(initialStoreState.closeCandidateDetail);
    useWorkspaceStore.setState({ isPreviewOpen: true, detailRequestId: 10, selectedCandidateDetail: detailFixture(), closeCandidateDetail });
    render(<PreviewPanel embedded />);
    fireEvent.click(screen.getByRole('button', { name: 'Fechar' }));
    act(() => useWorkspaceStore.setState({ detailRequestId: 11, isFetchingDetail: true }));
    act(() => vi.advanceTimersByTime(180));
    expect(closeCandidateDetail).not.toHaveBeenCalled();
    expect(screen.getByTestId('candidate-preview-panel').dataset.phase).toBe('open');
    expect(useWorkspaceStore.getState().selectedCandidateDetail.candidate.id).toBe(7);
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
