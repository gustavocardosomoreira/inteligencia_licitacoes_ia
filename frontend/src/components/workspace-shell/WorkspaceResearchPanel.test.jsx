// @vitest-environment jsdom
import React from 'react';
import { afterEach, expect, it, vi } from 'vitest';
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react';
import { WorkspaceResearchPanel } from './WorkspaceResearchPanel';
import { WorkspaceReferentialDialog } from './WorkspaceReferentialDialog';

const workspace = { id: 'ws-1', active_referential_revision: 'rev-2' };
const projection = {
  workspace_id: 'ws-1', referential_revision: 'rev-2', sinonimos_tecnicos: ['notebook corporativo'],
  entry_reference: { itens: [
    { item_key: 'a', descricao: 'Notebook 16 GB', unidade: 'UN', quantidade: 4, incluir_na_pesquisa: true, especificacao: 'SSD de 512 GB' },
    { item_key: 'b', descricao: 'Mesa auxiliar', unidade: 'UN', quantidade: null, incluir_na_pesquisa: false },
  ] },
};
const response = (body = projection, status = 200) => ({ ok: status < 400, status, json: async () => body });
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

it('shows the confirmed Benchmarking object and initial question instead of draft criteria or price items', async () => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(response({
    ...projection, objeto: 'Compra de notebooks',
    entry_reference: { itens: [], intencao_inicial: 'Quais garantias os órgãos exigem?' },
  })));
  render(<WorkspaceResearchPanel workspace={{ ...workspace, modo_operacao: 'benchmarking', criterios_json: JSON.stringify({ entry_reference: { intencao_inicial: 'Pergunta em edição' } }) }} />);
  expect(await screen.findByText('Quais garantias os órgãos exigem?')).toBeDefined();
  expect(screen.getByText('Compra de notebooks')).toBeDefined();
  expect(screen.getByText('Referencial rev-2')).toBeDefined();
  expect(screen.queryByText('Pergunta em edição')).toBeNull();
  expect(screen.queryByText('Nenhum item estruturado neste referencial.')).toBeNull();
});

it('shows an honest empty question when Benchmarking started with only an object', async () => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(response({
    ...projection, objeto: 'Compra de notebooks', entry_reference: { itens: [], intencao_inicial: null },
  })));
  render(<WorkspaceResearchPanel workspace={{ ...workspace, modo_operacao: 'benchmarking' }} />);
  expect(await screen.findByText('Compra de notebooks')).toBeDefined();
  expect(screen.getByText('Nenhuma pergunta ou objetivo foi definido na Início.')).toBeDefined();
});

it('retries a failed Benchmarking base read without claiming the question is absent', async () => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValueOnce(response({}, 503)).mockResolvedValueOnce(response({
    ...projection, objeto: 'Compra de notebooks', entry_reference: { itens: [], intencao_inicial: 'Qual prazo de garantia?' },
  })));
  render(<WorkspaceResearchPanel workspace={{ ...workspace, modo_operacao: 'benchmarking' }} />);
  expect(await screen.findByRole('alert')).toBeDefined();
  expect(screen.queryByText('Nenhuma pergunta ou objetivo foi definido na Início.')).toBeNull();
  fireEvent.click(screen.getByRole('button', { name: 'Tentar carregar base novamente' }));
  expect(await screen.findByText('Qual prazo de garantia?')).toBeDefined();
});

it('shows the confirmed items, quantity, exclusions and specifications without using draft criteria or inventing prices', async () => {
  const fetch = vi.fn().mockResolvedValue(response());
  vi.stubGlobal('fetch', fetch);
  render(<WorkspaceResearchPanel workspace={{ ...workspace, criterios_json: JSON.stringify({ entry_reference: { itens: [{ descricao: 'Rascunho antigo' }] } }) }} browserQuery="Filtro local" />);
  expect(await screen.findByText('Notebook 16 GB')).toBeDefined();
  expect(fetch.mock.calls[0][0]).toBe('/api/workspace/ws-1/entry-reference');
  expect(screen.getByRole('gridcell', { name: '4', exact: true })).toBeDefined();
  expect(screen.getByLabelText('Quantidade não informada')).toBeDefined();
  expect(screen.getByText('Fora da pesquisa')).toBeDefined();
  expect(screen.getByText('SSD de 512 GB')).toBeDefined();
  expect(screen.getByText('notebook corporativo')).toBeDefined();
  expect(screen.getByText('Filtro local')).toBeDefined();
  expect(screen.queryByText('Rascunho antigo')).toBeNull();
  expect(document.body.textContent).not.toContain('R$');
});

it('keeps legacy terms honest when a Workspace has no confirmed structured entry', async () => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(response({}, 404)));
  render(<WorkspaceResearchPanel workspace={{ ...workspace, criterios_json: JSON.stringify({ objeto: 'Objeto legado', sinonimos_tecnicos: ['computador'] }) }} />);
  expect(await screen.findByText(/não possui uma base de entrada/)).toBeDefined();
  expect(screen.getByText('computador')).toBeDefined();
  expect(screen.queryByText('Objeto legado')).toBeNull();
  expect(document.querySelector('details')).toBeNull();
});

it('shows a recoverable failure instead of claiming that a failed read has no items', async () => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValueOnce(response({}, 503)).mockResolvedValueOnce(response()));
  render(<WorkspaceResearchPanel workspace={workspace} />);
  expect(await screen.findByRole('alert')).toBeDefined();
  expect(screen.queryByText(/Nenhum item estruturado/)).toBeNull();
  fireEvent.click(screen.getByRole('button', { name: 'Tentar carregar itens novamente' }));
  expect(await screen.findByText('Notebook 16 GB')).toBeDefined();
});

it('rejects a projection from a different referential revision', async () => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(response({ ...projection, referential_revision: 'rev-1' })));
  render(<WorkspaceResearchPanel workspace={workspace} />);
  expect(await screen.findByRole('alert')).toBeDefined();
  expect(screen.queryByText('Notebook 16 GB')).toBeNull();
});

it('aborts an old Workspace read and ignores its late response after the keyed panel changes', async () => {
  let resolveFirst;
  const first = new Promise(resolve => { resolveFirst = resolve; });
  const fetch = vi.fn().mockReturnValueOnce(first).mockResolvedValueOnce(response({ ...projection, workspace_id: 'ws-2', entry_reference: { itens: [] } }));
  vi.stubGlobal('fetch', fetch);
  const view = render(<WorkspaceResearchPanel key="ws-1" workspace={workspace} />);
  view.rerender(<WorkspaceResearchPanel key="ws-2" workspace={{ ...workspace, id: 'ws-2' }} />);
  await screen.findByText('Nenhum item estruturado neste referencial.');
  expect(fetch.mock.calls[0][1].signal.aborted).toBe(true);
  await act(async () => { resolveFirst(response()); await first; });
  expect(screen.queryByText('Notebook 16 GB')).toBeNull();
});

it.each(['pesquisa_precos', 'benchmarking'])('shows sources, confirmed items and initial question together in %s', async (modo_operacao) => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(response({
    ...projection, objeto: 'Compra de notebooks',
    sources: [{ source_id: 'tr/1', name: 'TR.pdf', type: 'pdf' }],
    entry_reference: { ...projection.entry_reference, intencao_inicial: 'Quais garantias os órgãos exigem?' },
  })));
  render(<WorkspaceResearchPanel workspace={{ ...workspace, modo_operacao }} />);
  expect(await screen.findByText('Compra de notebooks')).toBeDefined();
  const source = screen.getByRole('link', { name: 'TR.pdf' });
  expect(source.getAttribute('href')).toBe('/api/workspace/ws-1/entry-sources/tr%2F1');
  const table = screen.getByRole('grid', { name: 'Itens do referencial' });
  const question = screen.getByText('Quais garantias os órgãos exigem?');
  expect(table.textContent).toContain('Notebook 16 GB');
  expect(table.textContent).toContain('SSD de 512 GB');
  expect(table.textContent).toContain('Fora da pesquisa');
  expect(source.compareDocumentPosition(table) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  expect(table.compareDocumentPosition(question) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  expect(screen.queryByRole('heading', { name: 'Critérios de análise' })).toBeNull();
});

 it('provides a read-only referential grid with its revision and item range', async () => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(response()));
  render(<WorkspaceResearchPanel workspace={workspace} />);
  const grid = await screen.findByRole('grid', { name: 'Itens do referencial' });
  expect(grid.getAttribute('aria-colcount')).toBe('4');
  expect(screen.getByText('Referencial rev-2')).toBeDefined();
  expect(screen.getByText('1–2 de 2')).toBeDefined();
  expect(screen.queryByRole('textbox')).toBeNull();
});

it('keeps complete descriptions, units and quantities legible on a narrow screen', async () => {
  vi.stubGlobal('matchMedia', vi.fn().mockImplementation(query => ({ matches: query === '(max-width: 560px)', media: query, addEventListener() {}, removeEventListener() {} })));
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(response()));
  render(<WorkspaceResearchPanel workspace={workspace} />);
  const grid = await screen.findByRole('grid', { name: 'Itens do referencial' });
  expect(grid.getAttribute('aria-colcount')).toBe('2');
  expect(screen.getByText('Notebook 16 GB')).toBeDefined();
  expect(screen.getAllByText('Unid.: UN')).toHaveLength(2);
  expect(screen.getByText('Qtd.: 4')).toBeDefined();
  expect(screen.getByLabelText('Quantidade não informada')).toBeDefined();
});

it('places explicitly supplied analysis criteria after items and before investigation questions, without editing the text', async () => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(response({ ...projection, entry_reference: { ...projection.entry_reference, intencao_inicial: 'Qual prazo de garantia?' } })));
  render(<WorkspaceResearchPanel workspace={workspace} analysisCriteriaText={'Aceitar referências comparáveis.\nPriorizar editais homologados.'} />);
  const grid = await screen.findByRole('grid', { name: 'Itens do referencial' });
  const criteria = screen.getByRole('region', { name: 'Critérios de análise' });
  const question = screen.getByText('Qual prazo de garantia?');
  expect(criteria.textContent).toContain('Aceitar referências comparáveis.');
  expect(criteria.textContent).toContain('Priorizar editais homologados.');
  expect(grid.compareDocumentPosition(criteria) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  expect(criteria.compareDocumentPosition(question) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  expect(screen.queryByRole('textbox')).toBeNull();
});


it('renders the three referential accordions with the requested defaults', async () => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(response({
    ...projection, entry_reference: { ...projection.entry_reference, intencao_inicial: 'Qual garantia?' },
  })));
  render(<WorkspaceReferentialDialog workspace={workspace} onClose={() => {}} analysisCriteriaText={'Aceitar itens comparáveis.\nExcluir valores sem mão de obra.'} />);
  const criterion = await screen.findByText('Aceitar itens comparáveis.');
  const criteria = criterion.closest('details');
  const question = screen.getByText('Qual garantia?').closest('details');
  const items = screen.getByRole('grid', { name: 'Itens do referencial' }).closest('details');
  expect(criteria.open).toBe(false);
  expect(question.open).toBe(true);
  expect(items.open).toBe(true);
  expect(screen.getByText('Excluir valores sem mão de obra.')).toBeDefined();
  expect(criterion.compareDocumentPosition(screen.getByText('Qual garantia?')) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
});

it('omits accordions without content', async () => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(response({
    ...projection, entry_reference: { itens: [], intencao_inicial: '  ' },
  })));
  const { container } = render(<WorkspaceResearchPanel workspace={workspace} analysisCriteriaText={' \n '} />);
  await screen.findByText('Nenhum item estruturado neste referencial.');
  expect(container.querySelector('details')).toBeNull();
});
