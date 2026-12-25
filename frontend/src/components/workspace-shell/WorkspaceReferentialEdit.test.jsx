// @vitest-environment jsdom
import React from 'react';
import { afterEach, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { WorkspaceReferentialDialog } from './WorkspaceReferentialDialog';

const workspace = { id: 'edit-object', nome: 'Pesquisa', active_referential_revision: 'rev-1' };
const base = {
  base_revision: 'rev-1', descricao_necessidade: 'Aquisição de água',
  criterios: { objeto: 'Aquisição de água', sinonimos_tecnicos: ['água mineral'] }, legacy_pending: null,
};
const response = (body, status = 200) => ({ ok: status < 400, status, json: async () => body });
function backend(context = base, confirm = () => response({ revision_id: 'rev-2', changed: true }), sources = () => response({}, 404)) {
  const requests = [];
  const fetch = vi.fn(async (url, options = {}) => {
    if (url.endsWith('/entry-reference')) return response({
      workspace_id: url.split('/').at(-2), referential_revision: 'rev-1',
      objeto: 'Aquisição de água', entry_reference: { itens: [] }, sources: [],
    });
    if (url.endsWith('/referential-edit/sources')) return sources();
    if (url.endsWith('/referential-edit')) return response(typeof context === 'function' ? context() : context);
    if (url.endsWith('/referential-revisions/confirm') && options.method === 'POST') {
      requests.push(JSON.parse(options.body));
      return confirm(requests.at(-1));
    }
    throw new Error(`Unexpected request ${url}`);
  });
  vi.stubGlobal('fetch', fetch);
  return { requests, fetch };
}
function openEditor(ws = workspace, props = {}) {
  const view = render(<WorkspaceReferentialDialog workspace={ws} onClose={() => {}} {...props} />);
  fireEvent.click(screen.getByRole('button', { name: 'Editar referencial' }));
  return view;
}
const edit = async value => fireEvent.change(await screen.findByRole('textbox', { name: 'Objeto / necessidade' }), { target: { value } });
const confirm = () => fireEvent.click(screen.getByRole('button', { name: 'Confirmar revisão' }));
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

it('edits the object locally and sends the complete proposal only after confirmation', async () => {
  const { requests } = backend();
  const onConfirmed = vi.fn(async () => true);
  openEditor(workspace, { onConfirmed });
  await edit('Aquisição de água sem gás');
  expect(requests).toHaveLength(0);
  confirm();
  await waitFor(() => expect(onConfirmed).toHaveBeenCalledWith(workspace.id));
  expect(requests).toEqual([{
    base_revision: 'rev-1', command_id: expect.any(String),
    descricao_necessidade: 'Aquisição de água sem gás',
    criterios: { objeto: 'Aquisição de água sem gás', sinonimos_tecnicos: ['água mineral'] },
  }]);
  await waitFor(() => expect(screen.queryByRole('textbox', { name: 'Objeto / necessidade' })).toBeNull());
});

it('preserves the proposal on a revision conflict and compares before an explicit retry', async () => {
  let current = base;
  const latest = {
    ...base, base_revision: 'rev-2', descricao_necessidade: 'Aquisição de copos',
    criterios: { objeto: 'Aquisição de copos', sinonimos_tecnicos: ['copos descartáveis'] },
  };
  const { requests } = backend(() => current, proposal => {
    if (proposal.base_revision === 'rev-1') {
      current = latest;
      return response({ detail: { code: 'base_revision_changed' } }, 409);
    }
    return response({ revision_id: 'rev-3', changed: true });
  });
  openEditor({ ...workspace, id: 'edit-conflict' });
  await edit('Aquisição de água sem gás');
  confirm();
  expect(await screen.findByText('Objeto vigente (rev-2): Aquisição de copos')).toBeDefined();
  expect(screen.getByRole('textbox', { name: 'Objeto / necessidade' }).value).toBe('Aquisição de água sem gás');
  expect(screen.getByRole('button', { name: 'Confirmar revisão' }).disabled).toBe(true);
  expect(requests).toHaveLength(1);
  fireEvent.click(screen.getByRole('button', { name: 'Usar revisão vigente como base' }));
  expect(screen.getByRole('textbox', { name: 'Objeto / necessidade' }).value).toBe('Aquisição de água sem gás');
  expect(requests).toHaveLength(1);
  confirm();
  await waitFor(() => expect(requests).toHaveLength(2));
  expect(requests[1]).toEqual({
    base_revision: 'rev-2', command_id: expect.any(String),
    descricao_necessidade: 'Aquisição de água sem gás',
    criterios: { objeto: 'Aquisição de água sem gás', sinonimos_tecnicos: ['copos descartáveis'] },
  });
  expect(requests[1].command_id).not.toBe(requests[0].command_id);
  await waitFor(() => expect(screen.queryByRole('textbox', { name: 'Objeto / necessidade' })).toBeNull());
});

it('cancels the proposal locally without writing and reopens the confirmed base', async () => {
  const { requests, fetch } = backend();
  const ws = { ...workspace, id: 'edit-cancel' };
  openEditor(ws);
  await edit('Não confirmar esta alteração');
  fireEvent.click(screen.getByRole('button', { name: 'Cancelar edição' }));
  expect(screen.queryByRole('textbox', { name: 'Objeto / necessidade' })).toBeNull();
  expect(requests).toHaveLength(0);
  expect(fetch.mock.calls.every(([, options]) => !options?.method || options.method === 'GET')).toBe(true);
  fireEvent.click(screen.getByRole('button', { name: 'Editar referencial' }));
  expect((await screen.findByRole('textbox', { name: 'Objeto / necessidade' })).value).toBe(base.descricao_necessidade);
  fireEvent.click(screen.getByRole('button', { name: 'Cancelar edição' }));
});

it('keeps an unconfirmed proposal in memory when the dialog unmounts and isolates another Workspace', async () => {
  const { requests } = backend();
  const storage = vi.spyOn(Storage.prototype, 'setItem');
  try {
    const first = { ...workspace, id: 'edit-first' };
    const second = { ...workspace, id: 'edit-second', modo_operacao: 'benchmarking' };
    const view = openEditor(first);
    await edit('Proposta do primeiro Workspace');
    view.unmount();
    const other = openEditor(second);
    expect((await screen.findByRole('textbox', { name: 'Objeto / necessidade' })).value).toBe(base.descricao_necessidade);
    await edit('Proposta do segundo Workspace');
    fireEvent.click(screen.getByRole('button', { name: 'Cancelar edição' }));
    other.unmount();
    render(<WorkspaceReferentialDialog workspace={{ ...first, modo_operacao: 'benchmarking' }} onClose={() => {}} />);
    expect((await screen.findByRole('textbox', { name: 'Objeto / necessidade' })).value).toBe('Proposta do primeiro Workspace');
    expect(requests).toHaveLength(0);
    expect(storage).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole('button', { name: 'Cancelar edição' }));
  } finally {
    storage.mockRestore();
  }
});

it('reuses the exact command after an uncertain network failure without discarding the proposal', async () => {
  let attempts = 0;
  const { requests } = backend(base, () => {
    if (++attempts === 1) throw new Error('Conexão interrompida');
    return response({ revision_id: 'rev-2', changed: true });
  });
  openEditor({ ...workspace, id: 'edit-retry' });
  await edit('Aquisição de água sem gás');
  confirm();
  expect(await screen.findByRole('alert')).toHaveProperty('textContent', 'Conexão interrompida');
  expect(screen.getByRole('textbox', { name: 'Objeto / necessidade' }).value).toBe('Aquisição de água sem gás');
  confirm();
  await waitFor(() => expect(screen.queryByRole('textbox', { name: 'Objeto / necessidade' })).toBeNull());
  expect(requests).toHaveLength(2);
  expect(requests[1]).toEqual(requests[0]);
});

it('retries only the consultation when the confirmation succeeded but refreshing failed', async () => {
  const { requests } = backend();
  const onConfirmed = vi.fn().mockResolvedValueOnce(false).mockResolvedValueOnce(true);
  openEditor({ ...workspace, id: 'edit-refresh' }, { onConfirmed });
  await edit('Aquisição de água sem gás');
  confirm();
  expect(await screen.findByText('Revisão rev-2 confirmada.')).toBeDefined();
  fireEvent.click(await screen.findByRole('button', { name: 'Atualizar consulta' }));
  await waitFor(() => expect(screen.getByRole('button', { name: 'Editar referencial' })).toBeDefined());
  expect(requests).toHaveLength(1);
});

it('does not allow a historical consultation to start an edit', async () => {
  const { fetch } = backend();
  render(<WorkspaceReferentialDialog workspace={{ ...workspace, id: 'edit-history' }} onClose={() => {}} readOnly />);
  await screen.findByText('Aquisição de água');
  expect(screen.queryByRole('button', { name: 'Editar referencial' })).toBeNull();
  expect(fetch.mock.calls.some(([url]) => url.endsWith('/referential-edit'))).toBe(false);
});

const itemRows = [
  { item_key: 'original-a', numero: '1', descricao: 'Notebook', especificacao: 'SSD 512 GB', unidade: 'UN', quantidade: 4,
    incluir_na_pesquisa: true, source_refs: ['source-a'], base_oficial: null, confirmacao_excepcional: false },
  { item_key: 'original-b', numero: '2', descricao: 'Mesa', unidade: 'UN', quantidade: null,
    incluir_na_pesquisa: false, source_refs: [], base_oficial: null, confirmacao_excepcional: false },
];
const itemBase = { ...base, criterios: { ...base.criterios, entry_reference: { itens: itemRows, fonte_ids: ['source-a'] } } };

it('edits complete item fields locally while preserving identity and provenance in the proposal', async () => {
  const { requests } = backend(itemBase);
  openEditor({ ...workspace, id: 'edit-item-fields' });
  const description = await screen.findByRole('textbox', { name: 'Descrição do item 1' });
  expect(description.value).toBe('Notebook\n\nSSD 512 GB');
  fireEvent.change(description, { target: { value: 'Notebook SSD 1 TB' } });
  fireEvent.change(screen.getByRole('textbox', { name: 'Unidade do item 1' }), { target: { value: 'KIT' } });
  fireEvent.change(screen.getByRole('textbox', { name: 'Quantidade do item 1' }), { target: { value: '8,5' } });
  fireEvent.click(screen.getByRole('checkbox', { name: 'Incluir item 1 na pesquisa' }));
  fireEvent.change(screen.getByRole('textbox', { name: 'Número do item 1' }), { target: { value: '1.2' } });
  expect(requests).toHaveLength(0);
  confirm();
  await waitFor(() => expect(requests).toHaveLength(1));
  expect(requests[0].criterios.entry_reference).toEqual({ fonte_ids: ['source-a'], itens: [
    { item_key: 'original-a', numero: '1.2', descricao: 'Notebook SSD 1 TB', unidade: 'KIT', quantidade: 8.5,
      incluir_na_pesquisa: false, source_refs: ['source-a'], base_oficial: null, confirmacao_excepcional: false },
    itemRows[1],
  ] });
  await waitFor(() => expect(screen.queryByRole('textbox', { name: 'Objeto / necessidade' })).toBeNull());
});

it('includes removes and reorders manual items without reusing existing identities', async () => {
  const { requests } = backend(itemBase);
  openEditor({ ...workspace, id: 'edit-item-structure' });
  fireEvent.click(await screen.findByRole('button', { name: 'Adicionar item' }));
  fireEvent.change(await screen.findByRole('textbox', { name: 'Descrição do item 3' }), { target: { value: 'Cadeira' } });
  fireEvent.change(screen.getByRole('textbox', { name: 'Unidade do item 3' }), { target: { value: 'UN' } });
  fireEvent.click(screen.getByRole('button', { name: 'Mover item 3 para cima' }));
  fireEvent.click(screen.getByRole('button', { name: 'Mover item 3 para cima' }));
  fireEvent.click(screen.getByRole('button', { name: 'Remover item 2' }));
  expect(requests).toHaveLength(0);
  confirm();
  await waitFor(() => expect(requests).toHaveLength(1));
  const rows = requests[0].criterios.entry_reference.itens;
  expect(rows).toEqual([
    { item_key: expect.any(String), numero: '3', descricao: 'Cadeira', unidade: 'UN', quantidade: null,
      incluir_na_pesquisa: true, source_refs: [], base_oficial: null, confirmacao_excepcional: false }, itemRows[0],
  ]);
  expect(rows[0].item_key).not.toBe(itemRows[0].item_key);
  expect(rows[0].item_key).not.toBe(itemRows[1].item_key);
  await waitFor(() => expect(screen.queryByRole('textbox', { name: 'Objeto / necessidade' })).toBeNull());
});

const sourceBase = { ...itemBase, criterios: { ...itemBase.criterios, entry_reference: {
  ...itemBase.criterios.entry_reference, fonte_ids: ['source-a', 'source-b'],
  source_hashes: { 'source-a': 'hash-a', 'source-b': 'hash-b' }, selected_source_ids: ['source-a'],
} } };
const sourceCatalog = { referential_revision: 'rev-1', sources: [
  { source_id: 'source-a', name: 'TR.pdf', selected: true },
  { source_id: 'source-b', name: 'ETP.pdf', selected: false },
] };

it('selects archived referential sources locally without rewriting bindings or item provenance', async () => {
  const { requests } = backend(sourceBase, undefined, () => response(sourceCatalog));
  openEditor({ ...workspace, id: 'edit-sources' });
  const tr = await screen.findByRole('checkbox', { name: 'TR.pdf' });
  const etp = screen.getByRole('checkbox', { name: 'ETP.pdf' });
  expect(tr.checked).toBe(true);
  expect(etp.checked).toBe(false);
  fireEvent.click(tr);
  fireEvent.click(etp);
  expect(requests).toHaveLength(0);
  confirm();
  await waitFor(() => expect(requests).toHaveLength(1));
  expect(requests[0].criterios.entry_reference).toEqual({
    ...sourceBase.criterios.entry_reference, selected_source_ids: ['source-b'],
  });
  await waitFor(() => expect(screen.queryByRole('textbox', { name: 'Objeto / necessidade' })).toBeNull());
});

it('rebases unchanged item and source bases explicitly without losing local structured edits', async () => {
  let latest = sourceBase;
  const { requests } = backend(() => latest, proposal => {
    if (proposal.base_revision === 'rev-1') {
      latest = { ...sourceBase, base_revision: 'rev-2', descricao_necessidade: 'Outro objeto', criterios: {
        ...sourceBase.criterios, objeto: 'Outro objeto', sinonimos_tecnicos: ['novos termos'],
        entry_reference: structuredClone(sourceBase.criterios.entry_reference),
      } };
      return response({ detail: { code: 'base_revision_changed' } }, 409);
    }
    return response({ revision_id: 'rev-3', changed: true });
  }, () => response({ ...sourceCatalog, referential_revision: latest.base_revision }));
  openEditor({ ...workspace, id: 'edit-structured-rebase' });
  fireEvent.change(await screen.findByRole('textbox', { name: 'Descrição do item 1' }), { target: { value: 'Notebook revisado' } });
  fireEvent.click(await screen.findByRole('checkbox', { name: 'ETP.pdf' }));
  confirm();
  await screen.findByText('Objeto vigente (rev-2): Outro objeto');
  const adopt = screen.getByRole('button', { name: 'Usar revisão vigente como base' });
  expect(adopt.disabled).toBe(false);
  fireEvent.click(adopt);
  expect(screen.getByRole('textbox', { name: 'Objeto / necessidade' }).value).toBe('Outro objeto');
  expect(screen.getByRole('textbox', { name: 'Descrição do item 1' }).value).toBe('Notebook revisado');
  expect((await screen.findByRole('checkbox', { name: 'ETP.pdf' })).checked).toBe(true);
  confirm();
  await waitFor(() => expect(requests).toHaveLength(2));
  expect(requests[1].base_revision).toBe('rev-2');
  expect(requests[1].command_id).not.toBe(requests[0].command_id);
  expect(requests[1].criterios.sinonimos_tecnicos).toEqual(['novos termos']);
  expect(requests[1].criterios.entry_reference.itens[0].descricao).toBe('Notebook revisado');
  expect(requests[1].criterios.entry_reference.itens[1]).toEqual(itemRows[1]);
  expect(requests[1].criterios.entry_reference.selected_source_ids).toEqual(['source-a', 'source-b']);
  await waitFor(() => expect(screen.queryByRole('textbox', { name: 'Objeto / necessidade' })).toBeNull());
});

it('rejects an invalid quantity before sending and preserves the other item edits for correction', async () => {
  const { requests } = backend(itemBase);
  openEditor({ ...workspace, id: 'edit-invalid-item' });
  fireEvent.change(await screen.findByRole('textbox', { name: 'Descrição do item 1' }), { target: { value: 'Notebook revisado' } });
  fireEvent.change(screen.getByRole('textbox', { name: 'Quantidade do item 1' }), { target: { value: '0' } });
  confirm();
  expect(await screen.findByRole('alert')).toHaveProperty('textContent', 'Revise a numeração, descrição, unidade e quantidade do item 1.');
  expect(requests).toHaveLength(0);
  expect(screen.getByRole('textbox', { name: 'Descrição do item 1' }).value).toBe('Notebook revisado');
  fireEvent.change(screen.getByRole('textbox', { name: 'Quantidade do item 1' }), { target: { value: '' } });
  confirm();
  await waitFor(() => expect(requests).toHaveLength(1));
  expect(requests[0].criterios.entry_reference.itens[0].quantidade).toBeNull();
  await waitFor(() => expect(screen.queryByRole('textbox', { name: 'Objeto / necessidade' })).toBeNull());
});

it('rejects a source catalog from a different revision and retries without changing the proposal', async () => {
  let calls = 0;
  const { requests } = backend(sourceBase, undefined, () => response(++calls === 1 ? { ...sourceCatalog, referential_revision: 'rev-2' } : sourceCatalog));
  openEditor({ ...workspace, id: 'edit-source-catalog-retry' });
  expect(await screen.findByText('As fontes recebidas não correspondem à revisão-base.')).toBeDefined();
  expect(screen.queryByRole('checkbox', { name: 'TR.pdf' })).toBeNull();
  await edit('Aquisição revisada');
  fireEvent.click(screen.getByRole('button', { name: 'Tentar consultar fontes novamente' }));
  expect((await screen.findByRole('checkbox', { name: 'TR.pdf' })).checked).toBe(true);
  expect(screen.getByRole('textbox', { name: 'Objeto / necessidade' }).value).toBe('Aquisição revisada');
  expect(requests).toHaveLength(0);
  fireEvent.click(screen.getByRole('button', { name: 'Cancelar edição' }));
});

it('preserves overlapping structured edits on conflict until an explicit discard choice', async () => {
  let latest = itemBase;
  const latestRows = [...itemRows, { ...itemRows[1], item_key: 'new-remote', numero: '3', descricao: 'Cadeira da outra sessão' }];
  const { requests } = backend(() => latest, proposal => {
    if (proposal.base_revision === 'rev-1') {
      latest = { ...itemBase, base_revision: 'rev-2', criterios: { ...itemBase.criterios, entry_reference: { ...itemBase.criterios.entry_reference, itens: latestRows } } };
      return response({ detail: { code: 'base_revision_changed' } }, 409);
    }
    return response({ revision_id: 'rev-3', changed: true });
  });
  openEditor({ ...workspace, id: 'edit-overlap' });
  fireEvent.change(await screen.findByRole('textbox', { name: 'Descrição do item 1' }), { target: { value: 'Notebook da minha proposta' } });
  await edit('Objeto local');
  confirm();
  await screen.findByText(/Cadeira da outra sessão/);
  expect(screen.getByRole('textbox', { name: 'Descrição do item 1' }).value).toBe('Notebook da minha proposta');
  expect(screen.getByRole('button', { name: 'Usar revisão vigente como base' }).disabled).toBe(true);
  expect(screen.getByRole('button', { name: 'Confirmar revisão' }).disabled).toBe(true);
  expect(requests).toHaveLength(1);
  fireEvent.click(screen.getByRole('button', { name: 'Descartar alterações locais de itens e fontes e usar base vigente' }));
  expect(screen.getByRole('textbox', { name: 'Objeto / necessidade' }).value).toBe('Objeto local');
  expect((await screen.findByRole('textbox', { name: 'Descrição do item 3' })).value).toBe('Cadeira da outra sessão');
  confirm();
  await waitFor(() => expect(requests).toHaveLength(2));
  expect(requests[1].criterios.entry_reference.itens).toEqual(latestRows);
  await waitFor(() => expect(screen.queryByRole('textbox', { name: 'Objeto / necessidade' })).toBeNull());
});

it('keeps item and source edits during dialog close and discards them only locally on cancellation', async () => {
  const { requests } = backend(sourceBase, undefined, () => response(sourceCatalog));
  const ws = { ...workspace, id: 'edit-structured-session' };
  const view = openEditor(ws);
  fireEvent.change(await screen.findByRole('textbox', { name: 'Descrição do item 1' }), { target: { value: 'Notebook local' } });
  fireEvent.click(await screen.findByRole('checkbox', { name: 'ETP.pdf' }));
  view.unmount();
  render(<WorkspaceReferentialDialog workspace={ws} onClose={() => {}} />);
  expect((await screen.findByRole('textbox', { name: 'Descrição do item 1' })).value).toBe('Notebook local');
  expect(screen.getByRole('checkbox', { name: 'ETP.pdf' }).checked).toBe(true);
  expect(requests).toHaveLength(0);
  fireEvent.click(screen.getByRole('button', { name: 'Cancelar edição' }));
  fireEvent.click(screen.getByRole('button', { name: 'Editar referencial' }));
  expect((await screen.findByRole('textbox', { name: 'Descrição do item 1' })).value).toBe('Notebook\n\nSSD 512 GB');
  expect((await screen.findByRole('checkbox', { name: 'ETP.pdf' })).checked).toBe(false);
  expect(requests).toHaveLength(0);
  fireEvent.click(screen.getByRole('button', { name: 'Cancelar edição' }));
});

it('keeps unrelated source edits when resolving an overlapping item section explicitly', async () => {
  let latest = sourceBase;
  const remoteRows = [{ ...itemRows[0], quantidade: 12 }, itemRows[1]];
  const { requests } = backend(() => latest, proposal => {
    if (proposal.base_revision === 'rev-1') {
      latest = { ...sourceBase, base_revision: 'rev-2', criterios: { ...sourceBase.criterios, entry_reference: {
        ...sourceBase.criterios.entry_reference, itens: remoteRows,
      } } };
      return response({ detail: { code: 'base_revision_changed' } }, 409);
    }
    return response({ revision_id: 'rev-3', changed: true });
  }, () => response({ ...sourceCatalog, referential_revision: latest.base_revision }));
  openEditor({ ...workspace, id: 'edit-resolve-section' });
  fireEvent.change(await screen.findByRole('textbox', { name: 'Descrição do item 1' }), { target: { value: 'Descrição local' } });
  fireEvent.click(await screen.findByRole('checkbox', { name: 'ETP.pdf' }));
  confirm();
  await screen.findByText(/Os itens ou as fontes também mudaram/);
  fireEvent.click(screen.getByRole('button', { name: 'Descartar apenas alterações locais de itens' }));
  expect((await screen.findByRole('checkbox', { name: 'ETP.pdf' })).checked).toBe(true);
  expect(screen.getByRole('textbox', { name: 'Quantidade do item 1' }).value).toBe('12');
  confirm();
  await waitFor(() => expect(requests).toHaveLength(2));
  expect(requests[1].criterios.entry_reference).toMatchObject({ itens: remoteRows, selected_source_ids: ['source-a', 'source-b'] });
  await waitFor(() => expect(screen.queryByRole('textbox', { name: 'Objeto / necessidade' })).toBeNull());
});


it('keeps unrelated item edits when resolving an overlapping source section explicitly', async () => {
  let latest = sourceBase;
  const { requests } = backend(() => latest, proposal => {
    if (proposal.base_revision === 'rev-1') {
      latest = { ...sourceBase, base_revision: 'rev-2', criterios: { ...sourceBase.criterios, entry_reference: {
        ...sourceBase.criterios.entry_reference, selected_source_ids: ['source-b'],
      } } };
      return response({ detail: { code: 'base_revision_changed' } }, 409);
    }
    return response({ revision_id: 'rev-3', changed: true });
  }, () => response(latest.base_revision === 'rev-1' ? sourceCatalog : {
    ...sourceCatalog, referential_revision: 'rev-2', sources: [
      { ...sourceCatalog.sources[0], selected: false }, { ...sourceCatalog.sources[1], selected: true },
    ],
  }));
  openEditor({ ...workspace, id: 'edit-resolve-source-section' });
  fireEvent.change(await screen.findByRole('textbox', { name: 'Descrição do item 1' }), { target: { value: 'Descrição local' } });
  fireEvent.click(await screen.findByRole('checkbox', { name: 'ETP.pdf' }));
  confirm();
  await screen.findByText(/Os itens ou as fontes também mudaram/);
  fireEvent.click(screen.getByRole('button', { name: 'Descartar apenas alterações locais de fontes' }));
  expect((await screen.findByRole('checkbox', { name: 'TR.pdf' })).checked).toBe(false);
  expect(screen.getByRole('checkbox', { name: 'ETP.pdf' }).checked).toBe(true);
  expect(screen.getByRole('textbox', { name: 'Descrição do item 1' }).value).toBe('Descrição local');
  confirm();
  await waitFor(() => expect(requests).toHaveLength(2));
  expect(requests[1].criterios.entry_reference).toMatchObject({
    selected_source_ids: ['source-b'], itens: [{ item_key: 'original-a', descricao: 'Descrição local' }, itemRows[1]],
  });
  await waitFor(() => expect(screen.queryByRole('textbox', { name: 'Objeto / necessidade' })).toBeNull());
});

it('does not overwrite a pending legacy projection through the normal editor', async () => {
  const { requests } = backend({ ...base, legacy_pending: { descricao_necessidade: 'Objeto pendente', criterios: { objeto: 'Objeto pendente' }, fingerprint: 'a'.repeat(64) } });
  openEditor({ ...workspace, id: 'edit-pending-maintenance' });
  expect(await screen.findByText(/Há uma edição legada pendente/)).toBeDefined();
  await edit('Outra proposta');
  expect(screen.getByRole('button', { name: 'Confirmar revisão' }).disabled).toBe(true);
  confirm();
  expect(requests).toHaveLength(0);
  fireEvent.click(screen.getByRole('button', { name: 'Cancelar edição' }));
});

it('shows the Stitch inline diff in the same cells and hides it without an extra confirmation step', async () => {
  const rows = [{ ...itemRows[0], descricao: 'Água mineral com gás, 20 litros', especificacao: null }, itemRows[1]];
  const { requests } = backend({ ...itemBase, criterios: { ...itemBase.criterios, entry_reference: { itens: rows } } });
  openEditor({ ...workspace, id: 'edit-inline-diff' });
  await edit('Aquisição de água sem gás');
  fireEvent.change(screen.getByRole('textbox', { name: 'Descrição do item 1' }), { target: { value: 'Água mineral sem gás, 20 litros' } });
  fireEvent.change(screen.getByRole('textbox', { name: 'Unidade do item 1' }), { target: { value: 'GL' } });
  fireEvent.change(screen.getByRole('textbox', { name: 'Quantidade do item 1' }), { target: { value: '8,5' } });
  const toggle = screen.getByRole('button', { name: /4 alterações.*Mostrar/ });
  expect(screen.getByRole('button', { name: 'Confirmar revisão' }).disabled).toBe(false);
  fireEvent.click(toggle);
  const grid = screen.getByRole('grid', { name: 'Itens editáveis do referencial' });
  await waitFor(() => {
    const description = grid.querySelector('[role="gridcell"][data-field="descricao"]');
    expect(description?.querySelector('del')?.textContent, description?.outerHTML).toBe('com');
    expect(description?.querySelector('ins')?.textContent).toBe('sem');
    expect(description.textContent.match(/Água mineral/g)).toHaveLength(1);
    expect(description.textContent.match(/gás, 20 litros/g)).toHaveLength(1);
    const quantity = grid.querySelector('[role="gridcell"][data-field="quantidade"]');
    expect(quantity?.querySelector('del')?.textContent).toBe('4');
    expect(quantity?.querySelector('ins')?.textContent).toBe('8,5');
    const unit = grid.querySelector('[role="gridcell"][data-field="unidade"]');
    expect(unit?.querySelector('del')?.textContent).toBe('UN');
    expect(unit?.querySelector('ins')?.textContent).toBe('GL');
  });
  expect(screen.getByRole('region', { name: 'Objeto / necessidade — alterações' }).querySelector('ins').textContent).toBe(' sem gás');
  expect(screen.getAllByRole('grid')).toHaveLength(1);
  expect(requests).toHaveLength(0);
  fireEvent.click(screen.getByRole('button', { name: /4 alterações.*Ocultar/ }));
  expect((await screen.findByRole('textbox', { name: 'Quantidade do item 1' })).value).toBe('8,5');
  fireEvent.click(screen.getByRole('button', { name: /4 alterações.*Mostrar/ }));
  confirm();
  await waitFor(() => expect(requests).toHaveLength(1));
  expect(requests[0].criterios.entry_reference.itens[0].quantidade).toBe(8.5);
});

it('shows included and removed rows by stable identity and source selection without a duplicate table', async () => {
  const { requests } = backend(sourceBase, undefined, () => response(sourceCatalog));
  openEditor({ ...workspace, id: 'edit-diff-structure' });
  await screen.findByRole('textbox', { name: 'Descrição do item 1' });
  fireEvent.click(screen.getByRole('button', { name: 'Remover item 2' }));
  fireEvent.click(screen.getByRole('button', { name: 'Adicionar item' }));
  fireEvent.change(await screen.findByRole('textbox', { name: 'Descrição do item 2' }), { target: { value: 'Cadeira' } });
  fireEvent.change(screen.getByRole('textbox', { name: 'Unidade do item 2' }), { target: { value: 'UN' } });
  fireEvent.click(await screen.findByRole('checkbox', { name: 'TR.pdf' }));
  fireEvent.click(screen.getByRole('checkbox', { name: 'ETP.pdf' }));
  fireEvent.click(screen.getByRole('button', { name: /4 alterações.*Mostrar/ }));
  const grid = screen.getByRole('grid', { name: 'Itens editáveis do referencial' });
  await waitFor(() => {
    const removed = grid.querySelector('[data-id="original-b"]');
    expect(removed?.querySelector('[data-field="descricao"] del')?.textContent, removed?.outerHTML).toBe('Mesa');
    expect(removed.textContent).toContain('Item removido');
    const added = Array.from(grid.querySelectorAll('[role="row"]')).find(row => row.textContent.includes('Item incluído'));
    expect(added?.querySelector('[data-field="descricao"] ins')?.textContent).toBe('Cadeira');
    expect(added.dataset.id).not.toBe('original-b');
  });
  const sources = screen.getByRole('region', { name: 'Alterações das fontes referenciais' });
  expect(sources.querySelector('del').textContent).toBe('TR.pdf');
  expect(sources.querySelector('ins').textContent).toBe('ETP.pdf');
  expect(sources.textContent).toContain('Fonte retirada');
  expect(sources.textContent).toContain('Fonte incluída');
  expect(requests).toHaveLength(0);
  fireEvent.click(screen.getByRole('button', { name: /4 alterações.*Ocultar/ }));
  expect((await screen.findByRole('textbox', { name: 'Descrição do item 2' })).value).toBe('Cadeira');
  expect(screen.getByRole('checkbox', { name: 'TR.pdf' }).checked).toBe(false);
  expect(screen.getByRole('checkbox', { name: 'ETP.pdf' }).checked).toBe(true);
  confirm();
  await waitFor(() => expect(requests).toHaveLength(1));
  expect(requests[0].criterios.entry_reference.itens.map(row => row.descricao)).toEqual(['Notebook', 'Cadeira']);
  expect(requests[0].criterios.entry_reference.selected_source_ids).toEqual(['source-b']);
});

it('compares complete descriptions without losing punctuation or spacing and treats equivalent quantities as unchanged', async () => {
  const description = 'Notebook  16 GB,\nSSD 512 GB.';
  const rows = [{ ...itemRows[0], descricao: description, especificacao: null }, itemRows[1]];
  const { requests } = backend({ ...itemBase, criterios: { ...itemBase.criterios, entry_reference: { itens: rows } } });
  openEditor({ ...workspace, id: 'edit-diff-spacing' });
  await screen.findByRole('textbox', { name: 'Descrição do item 1' });
  fireEvent.change(screen.getByRole('textbox', { name: 'Quantidade do item 1' }), { target: { value: '4,0' } });
  expect(screen.queryByRole('button', { name: /alteração.*Mostrar/ })).toBeNull();
  const changed = 'Notebook  16 GB,\nSSD 1 TB.';
  fireEvent.change(screen.getByRole('textbox', { name: 'Descrição do item 1' }), { target: { value: changed } });
  fireEvent.click(screen.getByRole('button', { name: /1 alteração.*Mostrar/ }));
  await waitFor(() => {
    const cell = screen.getByRole('grid', { name: 'Itens editáveis do referencial' }).querySelector('[data-id="original-a"] [data-field="descricao"] [role="group"]');
    expect(cell).not.toBeNull();
    const parts = Array.from(cell.children);
    expect(parts.filter(part => part.tagName !== 'INS').map(part => part.textContent).join('')).toBe(description);
    expect(parts.filter(part => part.tagName !== 'DEL').map(part => part.textContent).join('')).toBe(changed);
    expect(cell.getAttribute('aria-label')).toContain('Anterior:');
  });
  expect(requests).toHaveLength(0);
  fireEvent.click(screen.getByRole('button', { name: 'Cancelar edição' }));
});

it('identifies reordering without falsely marking unchanged cells as inserted or deleted', async () => {
  const { requests } = backend(itemBase);
  openEditor({ ...workspace, id: 'edit-diff-reorder' });
  fireEvent.click(await screen.findByRole('button', { name: 'Mover item 2 para cima' }));
  fireEvent.click(screen.getByRole('button', { name: /1 alteração.*Mostrar/ }));
  const grid = screen.getByRole('grid', { name: 'Itens editáveis do referencial' });
  expect(screen.getByText('Ordem dos itens alterada')).toBeDefined();
  await waitFor(() => {
    expect(Array.from(grid.querySelectorAll('[role="row"][data-id]')).map(row => row.dataset.id)).toEqual(['original-b', 'original-a']);
    expect(grid.querySelector('[data-id="original-a"] [data-field="descricao"] textarea')).toBeNull();
    expect(grid.querySelector('[data-id="original-a"] [data-field="descricao"]')?.textContent).toContain('Notebook');
    expect(grid.querySelector('del, ins')).toBeNull();
  });
  expect(requests).toHaveLength(0);
  fireEvent.click(screen.getByRole('button', { name: 'Cancelar edição' }));
});
