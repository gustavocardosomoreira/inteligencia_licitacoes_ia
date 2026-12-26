// @vitest-environment jsdom
import React from 'react';
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { z } from 'zod';
import contracts from '../../../backend/app/domain/maestro_tool_contracts.schemas.json';
import { createInterfaceNavegarTool } from './interfaceNavegar';
import { CandidateQueue } from '../components/CandidateQueue';
import { useWorkspaceStore } from '../store/workspaceStore';
import { navigationDeliveryLabel } from '../components/MaestroActivity';

const initial = useWorkspaceStore.getState();
const rows = [1, 2, 3, 4].map((candidate_id, position) => ({
  candidate_id, position, title: candidate_id === 2 ? 'Outro objeto' : 'Elevadores ' + candidate_id,
}));
const json = data => new Response(JSON.stringify(data));
const tool = createInterfaceNavegarTool('ws');
const output = z.fromJSONSchema({ ...contracts.$defs.interface_navegar_output, $defs: contracts.$defs });
const visible = () => Array.from(document.querySelectorAll('[data-maestro-highlighted][data-candidate-id]'),
  row => Number(row.dataset.candidateId));
async function execute(destino, instance = tool) {
  let result;
  act(() => { void instance.execute({ destino }).then(value => { result = value; }); });
  await waitFor(() => expect(result).toBeDefined(), { timeout: 2000 });
  expect(output.safeParse(result).success).toBe(true);
  return result;
}

beforeEach(() => {
  useWorkspaceStore.setState({ ...initial, currentWorkspace: { id: 'ws', total_candidates: 4 },
    activeThreadId: 'a', activeTab: 'workspace', candidates: [{ id: 1, title: 'Elevadores 1' }],
    browserRows: [rows[0]], browserPageSize: 2, browserTotals: { editais: 4, atas: 0, filtered: 4 },
    hydrationLifecycle: 'idle_complete' }, true);
  vi.stubGlobal('fetch', vi.fn(async url => {
    const parsed = new URL(url, 'http://test');
    const params = parsed.searchParams;
    if (parsed.pathname.endsWith('/browser')) {
      const filtered = rows.filter(row => row.title.toLowerCase().includes((params.get('q') || '').toLowerCase()));
      const id = params.get('target_candidate_id');
      const limit = Number(params.get('limit'));
      const index = filtered.findIndex(row => String(row.candidate_id) === id);
      const offset = index >= 0 ? Math.floor(index / limit) * limit : Number(params.get('offset'));
      return json({ rows: filtered.slice(offset, offset + limit), offset, total: filtered.length,
        total_candidates: rows.length, total_atas: 0,
        ...(id ? { target: { found: rows.some(row => String(row.candidate_id) === id),
          hidden_by_filter: index < 0 } } : {}) });
    }
    const id = Number(parsed.pathname.split('/').at(-1));
    return json({ candidate: { id, title: rows.find(row => row.candidate_id === id)?.title }, arquivos: [] });
  }));
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  useWorkspaceStore.setState(initial, true);
});

it('advertises the exact canonical input schema', () => {
  expect(tool.parameters).toEqual(contracts.$defs.interface_navegar_input);
  expect(tool.description).toBe(contracts['x-tool-descriptions'].interface_navegar);
});

it.each(['incluir_na_pesquisa', 'confirmacao_excepcional', 'base_oficial', 'source_refs'])(
  'rejects %s in an explicit Maestro item proposal',
  async field => {
    const result = await execute({ acao: 'propor_revisao_referencial', base_revision: 'rev-1', itens: [
      { item_key: 'item-1', numero: '1', descricao: 'Elevador', unidade: 'UN', quantidade: 1, [field]: true },
    ] });
    expect(result.dados.entrega).toBe('indisponivel');
    expect(fetch).not.toHaveBeenCalled();
  },
);

it('highlights an off-page card and opens the actual preview', async () => {
  render(<CandidateQueue />);
  expect((await execute({ acao: 'destacar_contratacao', contratacao: '@candidate-4' })).dados.entrega).toBe('aplicada');
  expect(document.querySelector('[data-maestro-highlighted="true"]').dataset.candidateId).toBe('4');
  expect((await execute({ acao: 'abrir_contratacao', contratacao: '@candidate-3' })).dados.entrega).toBe('aplicada');
  expect(screen.getByTestId('candidate-preview-panel').dataset.candidateId).toBe('3');
});

it('intersects off-page references with search, paginates, and restores', async () => {
  render(<CandidateQueue />);
  expect((await execute({ acao: 'filtrar_acervo', busca: 'Elevadores',
    contratacoes: ['@candidate-4', '@candidate-2', '@candidate-3', '@candidate-1'] })).dados.entrega).toBe('aplicada');
  expect(visible()).toEqual([1, 3]);
  fireEvent.click(screen.getByRole('button', { name: 'Próxima' }));
  await waitFor(() => expect(visible()).toEqual([4]));
  expect((await execute({ acao: 'restaurar_acervo' })).dados.entrega).toBe('aplicada');
  expect(visible()).toEqual([1, 2]);
  expect(screen.getByRole('searchbox').value).toBe('');
  expect(useWorkspaceStore.getState().browserContractFilter).toBeNull();
});

it('confirms a genuine empty result and rejects foreign or malformed references', async () => {
  render(<CandidateQueue />);
  expect(await execute({ acao: 'filtrar_acervo', busca: 'Inexistente', contratacoes: [] }))
    .toMatchObject({ estado: 'vazio', dados: { entrega: 'aplicada' } });
  expect(visible()).toEqual([]);
  expect((await execute({ acao: 'abrir_contratacao', contratacao: '@candidate-99' })).dados.entrega).toBe('indisponivel');
  expect((await execute({ acao: 'restaurar_acervo', extra: true })).dados.entrega).toBe('indisponivel');
  expect(visible()).toEqual([]);
});

it('rejects a hidden workspace or a call from a different conversation', async () => {
  render(<CandidateQueue />);
  const other = createInterfaceNavegarTool('ws', {
    threads: { mainItem: { getState: () => ({ remoteId: 'b' }) } },
  });
  expect((await execute({ acao: 'restaurar_acervo' }, other)).dados.entrega).toBe('indisponivel');
  act(() => useWorkspaceStore.setState({ activeTab: 'config' }));
  expect((await execute({ acao: 'restaurar_acervo' })).dados.entrega).toBe('indisponivel');
  expect(fetch).not.toHaveBeenCalled();
});

it('distinguishes an issued action from a presentation that did not commit', async () => {
  render(<section data-maestro-browser-workspace="ws" />);
  const result = await execute({ acao: 'restaurar_acervo' });
  expect(result.dados.entrega).toBe('emitida');
  expect(navigationDeliveryLabel({ toolName: 'interface_navegar', result })).toBe('Emitida — aplicação não confirmada');
  expect(navigationDeliveryLabel({ toolName: 'interface_navegar',
    result: JSON.stringify({ dados: { entrega: 'indisponivel' } }) })).toBe('Indisponível');
});
