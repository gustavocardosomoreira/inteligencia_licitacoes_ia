// @vitest-environment jsdom
import React from 'react';
import { afterEach, expect, it, vi } from 'vitest';
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react';
import { WorkspaceResearchPanel } from './WorkspaceResearchPanel';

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

it('shows the confirmed items, quantity, exclusions and specifications without using draft criteria or inventing prices', async () => {
  const fetch = vi.fn().mockResolvedValue(response());
  vi.stubGlobal('fetch', fetch);
  render(<WorkspaceResearchPanel workspace={{ ...workspace, criterios_json: JSON.stringify({ entry_reference: { itens: [{ descricao: 'Rascunho antigo' }] } }) }} browserQuery="Filtro local" />);
  expect(await screen.findByText('Notebook 16 GB')).toBeDefined();
  expect(fetch.mock.calls[0][0]).toBe('/api/workspace/ws-1/entry-reference');
  expect(screen.getByText(/Qtd\. 4/)).toBeDefined();
  expect(screen.getByText(/Quantidade não informada/)).toBeDefined();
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
