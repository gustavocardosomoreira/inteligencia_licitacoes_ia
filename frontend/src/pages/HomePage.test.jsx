// @vitest-environment jsdom
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { HomePage } from './HomePage';
import { useWorkspaceStore } from '../store/workspaceStore';
import { createHomePreparation } from '../services/homePreparation';

beforeEach(() => {
  vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify([]))));
  useWorkspaceStore.setState({ workspacesHistory: [], currentWorkspace: null, error: null });
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

it('confirms moving a workspace and displays a server block reason', async () => {
  const originalShowModal = Object.getOwnPropertyDescriptor(HTMLDialogElement.prototype, 'showModal');
  Object.defineProperty(HTMLDialogElement.prototype, 'showModal', {
    configurable: true, value() { this.open = true; },
  });
  vi.stubGlobal('fetch', vi.fn(async (url, options) => {
    if (String(url).endsWith('/workspaces')) return json([{ id: 'a', display_title: 'Notebooks' }]);
    if (String(url).endsWith('/workspaces/trash')) return json([]);
    if (options?.method === 'DELETE') return json({ detail: { code: 'busy', message: 'Pesquisa em andamento.' } }, 409);
    throw new Error('Unexpected request');
  }));
  try {
    render(<HomePage />);
    fireEvent.click(await screen.findByRole('button', { name: 'Mover para a lixeira: Notebooks' }));
    expect(screen.getByRole('dialog').textContent).toContain('30 dias');
    fireEvent.click(screen.getByRole('button', { name: 'Confirmar movimento' }));
    expect(await screen.findByRole('alert')).toHaveProperty('textContent', 'Pesquisa em andamento.');
    expect(screen.getByRole('dialog')).toBeTruthy();
  } finally {
    if (originalShowModal) Object.defineProperty(HTMLDialogElement.prototype, 'showModal', originalShowModal);
    else delete HTMLDialogElement.prototype.showModal;
  }
});

it('shows the expiration and restores a workspace from the trash', async () => {
  let restored = false;
  const originalShowModal = Object.getOwnPropertyDescriptor(HTMLDialogElement.prototype, 'showModal');
  Object.defineProperty(HTMLDialogElement.prototype, 'showModal', {
    configurable: true, value() { this.open = true; },
  });
  vi.stubGlobal('fetch', vi.fn(async (url, options) => {
    if (String(url).endsWith('/workspaces')) return json(restored ? [{ id: 'a', display_title: 'Notebooks' }] : []);
    if (String(url).endsWith('/workspaces/trash')) return json(restored ? [] : [{ id: 'a', display_title: 'Notebooks', expires_at: '2027-02-01T12:00:00Z' }]);
    if (String(url).endsWith('/workspace/a/restore') && options.method === 'POST') {
      restored = true;
      return new Response(null, { status: 204 });
    }
    throw new Error('Unexpected request');
  }));
  try {
    render(<HomePage />);
    fireEvent.click(await screen.findByRole('button', { name: /Lixeira/ }));
    expect(await screen.findByText(/Exclusão definitiva em/)).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: 'Restaurar Workspace: Notebooks' }));
    await screen.findByRole('button', { name: 'Abrir Workspace: Notebooks' });
    expect(screen.getByText('Workspace restaurado.')).toBeTruthy();
  } finally {
    if (originalShowModal) Object.defineProperty(HTMLDialogElement.prototype, 'showModal', originalShowModal);
    else delete HTMLDialogElement.prototype.showModal;
  }
});

const proposal = {
  schema_version: 1, modo_operacao: 'pesquisa_precos', titulo_workspace: 'Equipamentos',
  objeto: 'Notebooks para a equipe', fontes: [], termos_busca: ['notebook corporativo'],
  itens: [{ item_key: 'notebook', numero: 1, descricao: 'Notebook corporativo', unidade: 'UN', quantidade: null,
    source_refs: [], incluir_na_pesquisa: true, confirmacao_excepcional: false, base_oficial: null }],
  lacunas: ['Quantidade não informada'], intencao_inicial: null,
};
const snapshot = { preparation_id: 'prep-1', version: 1, state: 'ready', sources: [], proposal: null };
function json(data, status = 200) { return new Response(JSON.stringify(data), { status, headers: { 'Content-Type': 'application/json' } }); }
function preparationTransport({ confirm, prepared = proposal, turnResults = [], uploadedSources = [], retrySource, uploadFailures = {}, proposalError, removedSnapshot } = {}) {
  const requests = [];
  let turnIndex = 0;
  let sessionVersion = 1;
  let uploadIndex = 0;
  const uploadAttempts = new Map();
  vi.stubGlobal('fetch', vi.fn(async (url, options = {}) => {
    const body = options.body instanceof FormData ? options.body : options.body && JSON.parse(options.body);
    requests.push({ url: String(url), ...options, body });
    if (String(url).endsWith('/workspaces') || String(url).endsWith('/workspaces/trash')) return json([]);
    if (String(url).endsWith('/entry-preparations')) return json({ ...snapshot, token: 'private-token' }, 201);
    if (String(url).endsWith('/retry') && options.method === 'POST') {
      sessionVersion += 1;
      const source = typeof retrySource === 'function' ? retrySource() : retrySource;
      return json({ preparation_id: 'prep-1', version: sessionVersion, source });
    }
    if (String(url).includes('/files/') && options.method === 'DELETE') {
      sessionVersion += 1;
      return json({ ...snapshot, version: sessionVersion, proposal: prepared, sources: [], ...removedSnapshot });
    }
    if (String(url).endsWith('/files') && options.method === 'POST') {
      const file = body.get('files');
      const attempt = (uploadAttempts.get(file.name) || 0) + 1;
      uploadAttempts.set(file.name, attempt);
      const failure = uploadFailures[file.name];
      if (failure && attempt <= (failure.attempts || 1)) {
        if (failure.html) return new Response('<html>413 Request Entity Too Large</html>', { status: 413 });
        return json({ detail: { message: failure.message, retryable: failure.retryable !== false } }, failure.status || 503);
      }
      const source = uploadedSources[uploadIndex++] || {
        source_id: `source-${uploadIndex}`,
        name: file.name,
        type: 'pdf',
        state: 'ready',
        size_bytes: file.size,
        coverage: { completa: true, paginas_total: 1, paginas_processadas: 1, limite_paginas: 100 },
        warning: null,
        error: null,
      };
      sessionVersion += 1;
      return json({ preparation_id: 'prep-1', version: sessionVersion, sources: [source] }, 201);
    }
    if (String(url).endsWith('/turns')) {
      const result = turnResults[turnIndex++] || { proposal: prepared, version: sessionVersion + 1 };
      if (result.error) return json({ detail: result.error }, 503);
      sessionVersion = result.version;
      if (result.tableRequired) return new Response(
        `event: table_required\ndata: ${JSON.stringify({ version: result.version })}\n\nevent: terminal\ndata: ${JSON.stringify({ status: 'completed', version: result.version })}\n\n`,
        { headers: { 'Content-Type': 'text/event-stream' } },
      );
      return new Response(
        `event: proposal\r\ndata: ${JSON.stringify({ preparation_id: 'prep-1', version: result.version, terms_need_review: result.termsNeedReview, proposal: { ...result.proposal, version: result.version } })}\r\n\r\nevent: terminal\r\ndata: ${JSON.stringify({ status: 'completed', version: result.version })}\r\n\r\n`,
        { headers: { 'Content-Type': 'text/event-stream' } });
    }
    if (String(url).endsWith('/proposal')) return proposalError
      ? json({ detail: proposalError }, 422)
      : json({ ...snapshot, version: 3, proposal: body.proposal });
    if (String(url).endsWith('/confirm')) return confirm ? confirm(requests) : json({ workspace_id: 81, discovery_status: 'pending' }, 201);
    if (String(url).endsWith('/prep-1')) return json({ ...snapshot, version: 2, proposal: prepared });
    throw new Error(`Unexpected request ${url}`);
  }));
  return requests;
}
async function enter(mode = 'Pesquisa de Preços') {
  fireEvent.change(screen.getByRole('textbox', { name: 'Objeto ou necessidade da contratação' }), { target: { value: 'Notebooks para a equipe' } });
  fireEvent.click(screen.getByRole('radio', { name: mode }));
  fireEvent.click(screen.getByRole('button', { name: 'Criar Workspace' }));
  await screen.findByRole('heading', { name: /Confirme/ });
}

it('requests a table normally, keeps ready documents and resumes from the same entry', async () => {
  const requests = preparationTransport({ turnResults: [
    { tableRequired: true, version: 3 }, { proposal, version: 5 },
  ] });
  const preparation = createHomePreparation();
  preparation.update({ text: 'Relação extensa', mode: 'pesquisa_precos' });
  preparation.addFiles([new File(['pdf'], 'origem.pdf')]);
  render(<HomePage preparation={preparation} />);
  fireEvent.click(screen.getByRole('button', { name: 'Criar Workspace' }));
  await screen.findByText(/Importe a tabela para continuar/);
  expect(preparation.getSnapshot().phase).toBe('entry');
  expect(preparation.getSnapshot().error).toBeNull();
  expect(preparation.getSnapshot().files[0].state).toBe('ready');
  expect(screen.getByRole('textbox', { name: 'Objeto ou necessidade da contratação' }).value).toBe('Relação extensa');
  fireEvent.change(screen.getByLabelText('Anexar tabela de itens'), {
    target: { files: [new File(['csv'], 'itens.csv')] },
  });
  await screen.findByText('itens.csv');
  fireEvent.click(screen.getByRole('button', { name: /Tentar interpretar novamente|Atualizar pesquisa/ }));
  await screen.findByRole('heading', { name: /Confirme/ });
  const referenceFiles = screen.getByRole('region', { name: 'Documentos da entrada' });
  expect(within(referenceFiles).getByText('origem.pdf')).toBeTruthy();
  expect(within(referenceFiles).queryByText('itens.csv')).toBeNull();
  const uploads = requests.filter(request => request.url.endsWith('/files'));
  expect(uploads.map(request => request.body.get('files').name)).toEqual(['origem.pdf', 'itens.csv']);
  expect(uploads[1].body.get('role')).toBe('items');
  expect(requests.filter(request => request.url.endsWith('/entry-preparations'))).toHaveLength(1);
  expect(requests.filter(request => request.url.endsWith('/turns'))[1].body.expected_version).toBe(4);
});

it('shows invalid table errors beside its field and does not invoke interpretation', async () => {
  const requests = preparationTransport({ uploadFailures: {
    'itens.csv': { status: 422, message: 'Corrija a linha 2.', retryable: false },
  } });
  const preparation = createHomePreparation();
  preparation.update({ mode: 'pesquisa_precos', text: 'Objeto' });
  await preparation.setItemTable(new File(['invalid'], 'itens.csv'));
  render(<HomePage preparation={preparation} />);
  fireEvent.click(screen.getByRole('button', { name: 'Criar Workspace' }));
  await screen.findByText('Corrija a linha 2.');
  expect(requests.some(request => request.url.endsWith('/turns'))).toBe(false);
  expect(screen.getByLabelText('Trocar itens.csv').getAttribute('aria-invalid')).toBe('true');
  expect(screen.queryByText('Importe as descrições, unidades e quantidades da sua lista.')).toBeNull();
  expect(screen.queryByText('Arraste uma planilha XLSX ou CSV ·')).toBeNull();
});

it('uses the same review surface for the single full description and table alerts', async () => {
  const prepared = { ...proposal, lacunas: ['Item 1 repetido'], itens: [{
    ...proposal.itens[0], numero: '1.10', descricao: 'Mesa de aço preto, 95 cm; garantia de 5 anos.',
  }] };
  preparationTransport({ prepared });
  render(<HomePage preparation={createHomePreparation()} />);
  await enter();
  expect(screen.getByRole('region', { name: 'Pontos para conferir' }).textContent).toContain('Item 1 repetido');
  expect(screen.getByText('1.10')).toBeTruthy();
  expect(screen.getByText('Mesa de aço preto, 95 cm; garantia de 5 anos.')).toBeTruthy();
  expect(screen.queryByLabelText(/Especificação/)).toBeNull();
});

it('keeps the valid table and reviewed rows when a replacement fails validation', async () => {
  const requests = preparationTransport({ uploadFailures: {
    'invalida.csv': { status: 422, message: 'Tabela inválida', retryable: false },
  } });
  const preparation = createHomePreparation();
  preparation.update({ mode: 'pesquisa_precos', text: 'Objeto' });
  await preparation.setItemTable(new File(['valid'], 'original.csv'));
  await preparation.interpret();
  preparation.updateDraft(draft => ({ ...draft, objeto: 'Objeto revisado' }));
  const before = preparation.getSnapshot();
  expect(await preparation.setItemTable(new File(['invalid'], 'invalida.csv'))).toBe(false);
  expect(preparation.getSnapshot().files).toBe(before.files);
  expect(preparation.getSnapshot().draft).toBe(before.draft);
  expect(preparation.getSnapshot().dirty).toBe(true);
  expect(preparation.getSnapshot().session).toEqual(before.session);
  expect(requests.filter(request => request.url.endsWith('/turns'))).toHaveLength(1);
  const file = preparation.getSnapshot().files[0];
  await preparation.removeFile(file.client_id);
  expect(requests.some(request => request.method === 'DELETE'
    && request.url.endsWith('/files/' + file.source_id))).toBe(true);
  expect(preparation.getSnapshot().tableError).toBeNull();
});

it('preserves excluded rows and allows changing participation before confirmation', async () => {
  const prepared = { ...proposal, lacunas: [], itens: [{
    ...proposal.itens[0], incluir_na_pesquisa: false, quantidade: 1,
  }] };
  const requests = preparationTransport({ prepared });
  render(<HomePage />);
  await enter();
  const row = screen.getByText('Notebook corporativo').closest('[role="row"]');
  const searchToggle = within(row).getByRole('checkbox', { name: 'Pesquisar no PNCP' });
  expect(searchToggle.checked).toBe(false);
  expect(screen.getByRole('button', { name: 'Confirmar pesquisa ampla' }).disabled).toBe(true);
  fireEvent.click(searchToggle);
  expect(searchToggle.checked).toBe(true);
  fireEvent.click(searchToggle);
  expect(searchToggle.checked).toBe(false);
  expect(screen.queryByRole('alertdialog')).toBeNull();
  fireEvent.click(searchToggle);
  fireEvent.click(screen.getByText('Termos de busca', { exact: true }));
  fireEvent.click(screen.getByRole('checkbox', { name: 'Revisei os termos para este objeto' }));
  fireEvent.click(screen.getByRole('button', { name: 'Confirmar pesquisa ampla' }));
  await waitFor(() => expect(requests.some(request => request.url.endsWith('/confirm'))).toBe(true));
  const saved = requests.find(request => request.url.endsWith('/proposal')).body.proposal.itens;
  expect(saved).toHaveLength(1);
  expect(saved[0].incluir_na_pesquisa).toBe(true);
  expect(saved[0].base_oficial).toBeNull();
});

it('validates a dropped table immediately without interpreting or sending queued PDFs', async () => {
  const requests = preparationTransport();
  const preparation = createHomePreparation();
  preparation.update({ text: 'Objeto', mode: 'pesquisa_precos' });
  preparation.addFiles([new File(['pdf'], 'referencia.pdf')]);
  render(<HomePage preparation={preparation} />);
  fireEvent.drop(screen.getByRole('group', { name: 'Área para soltar tabela de itens' }), {
    dataTransfer: { files: [new File(['csv'], 'itens.CSV')] },
  });
  await screen.findByText('itens.CSV');
  expect(requests.filter(request => request.url.endsWith('/files'))).toHaveLength(1);
  expect(requests.find(request => request.url.endsWith('/files')).body.get('role')).toBe('items');
  expect(requests.some(request => request.url.endsWith('/turns'))).toBe(false);
  expect(preparation.getSnapshot().files[0]).toMatchObject({ name: 'referencia.pdf', state: 'queued' });
  expect(screen.getByRole('button', { name: 'Criar Workspace' }).disabled).toBe(false);
});

it('rejects multiple dropped tables and unsupported formats before any request', async () => {
  const requests = preparationTransport();
  const preparation = createHomePreparation();
  render(<HomePage preparation={preparation} />);
  const drop = files => fireEvent.drop(screen.getByRole('group', { name: 'Área para soltar tabela de itens' }), {
    dataTransfer: { files },
  });
  fireEvent.drop(screen.getByRole('textbox', { name: 'Objeto ou necessidade da contratação' }), {
    dataTransfer: { files: [new File(['pdf'], 'fora-do-alvo.pdf')] },
  });
  expect(preparation.getSnapshot().tableError).toBeNull();
  drop([new File(['csv'], 'a.csv'), new File(['csv'], 'b.csv')]);
  expect(screen.getByText('Envie uma única tabela de itens por vez.')).toBeTruthy();
  drop([new File(['pdf'], 'a.pdf')]);
  expect(screen.getByText('Este espaço aceita CSV ou XLSX. Para PDF, use Anexar.')).toBeTruthy();
  expect(requests.some(request => request.url.includes('/entry-preparations'))).toBe(false);
  expect(preparation.getSnapshot().files).toEqual([]);
});

it('blocks interpretation while a table upload is pending and preserves the previous table until success', async () => {
  const requests = preparationTransport();
  const preparation = createHomePreparation();
  preparation.update({ mode: 'pesquisa_precos', text: 'Objeto' });
  await preparation.setItemTable(new File(['csv'], 'anterior.csv'));
  const previous = preparation.getSnapshot().files[0];
  const transport = fetch;
  let finishUpload;
  const gate = new Promise(resolve => { finishUpload = resolve; });
  vi.stubGlobal('fetch', async (...args) => { await gate; return transport(...args); });
  const pending = preparation.setItemTable(new File(['csv'], 'nova.csv'));
  expect(preparation.getSnapshot().fileBusy).toBe(true);
  expect(preparation.getSnapshot().tableUploadingName).toBe('nova.csv');
  expect(preparation.getSnapshot().files[0]).toBe(previous);
  await preparation.interpret();
  expect(requests.some(request => request.url.endsWith('/turns'))).toBe(false);
  finishUpload();
  expect(await pending).toBe(true);
  expect(preparation.getSnapshot().fileBusy).toBe(false);
  expect(preparation.getSnapshot().files).toHaveLength(1);
  expect(preparation.getSnapshot().files[0]).toMatchObject({ name: 'nova.csv', state: 'ready' });
});

it('accepts a table before choosing a mode and sends later input changes before interpreting', async () => {
  const requests = preparationTransport();
  const preparation = createHomePreparation();
  await preparation.setItemTable(new File(['csv'], 'itens.csv'));
  expect(preparation.getSnapshot().mode).toBe('');
  expect(preparation.getSnapshot().interpretationAttempted).toBe(false);
  preparation.update({ mode: 'pesquisa_precos', text: 'Necessidade informada depois' });
  await preparation.interpret();
  const patch = requests.find(request => request.method === 'PATCH');
  expect(patch.body).toMatchObject({ texto: 'Necessidade informada depois', modo_operacao: 'pesquisa_precos' });
  expect(requests.filter(request => request.url.endsWith('/entry-preparations'))).toHaveLength(1);
  expect(requests.filter(request => request.url.endsWith('/files'))).toHaveLength(1);
  expect(preparation.getSnapshot().phase).toBe('review');
  render(<HomePage preparation={preparation} />);
  expect(screen.queryByRole('region', { name: 'Arquivos considerados' })).toBeNull();
});

it('explains a non-JSON proxy 413 without losing other files or supplied text', async () => {
  const requests = preparationTransport({ uploadFailures: { 'large.pdf': { html: true } } });
  const preparation = createHomePreparation();
  preparation.update({ text: 'Meu objeto original', mode: 'pesquisa_precos' });
  preparation.addFiles([new File(['large'], 'large.pdf'), new File(['valid'], 'valid.pdf')]);
  await preparation.interpret();
  const state = preparation.getSnapshot();
  expect(state.text).toBe('Meu objeto original');
  expect(state.files).toHaveLength(2);
  expect(state.files[0].error).toContain('25 MiB');
  expect(state.files[1].state).toBe('ready');
  expect(requests.filter(request => request.url.endsWith('/files'))).toHaveLength(2);
});

it.each(['Limite de 20 arquivos atingido.', 'Limite total de 100 MiB atingido.'])(
  'preserves the specific backend upload rejection: %s', async message => {
    preparationTransport({ uploadFailures: { 'small.pdf': { status: 413, message } } });
    const preparation = createHomePreparation();
    preparation.update({ text: 'Objeto original', mode: 'pesquisa_precos' });
    preparation.addFiles([new File(['small'], 'small.pdf')]);
    await preparation.interpret();
    expect(preparation.getSnapshot().files[0].error).toBe(message);
    expect(preparation.getSnapshot().text).toBe('Objeto original');
  },
);

it('reinterprets an edited object even when unchanged search terms prevent saving it', async () => {
  const editedObject = 'Notebooks com 32 GB de memória para a equipe';
  const revised = { ...proposal, objeto: editedObject, termos_busca: ['notebook 32 GB'] };
  const requests = preparationTransport({
    proposalError: {
      code: 'stale_search_terms',
      message: 'A alteração material do objeto exige nova interpretação ou revisão explícita dos termos de busca.',
    },
    turnResults: [{ proposal, version: 2 }, { proposal: revised, version: 3 }],
  });
  const preparation = createHomePreparation();
  preparation.update({ text: 'Notebooks para a equipe', mode: 'pesquisa_precos' });
  await preparation.interpret();
  preparation.updateDraft(next => ({ ...next, objeto: editedObject }));

  await preparation.iterate('Atualize os itens e os termos conforme o objeto editado');

  expect(preparation.getSnapshot().error).toBeNull();
  expect(preparation.getSnapshot().draft.objeto).toBe(editedObject);
  expect(preparation.getSnapshot().draft.termos_busca).toEqual(['notebook 32 GB']);
  const turns = requests.filter(request => request.url.endsWith('/turns'));
  expect(turns).toHaveLength(2);
  expect(turns[1].body.proposal.objeto).toBe(editedObject);
});

it('updates only terms from the edited object and opens a local review when confirmation needs attention', async () => {
  const editedObject = 'Notebooks com 32 GB de memória para a equipe';
  const revised = { ...proposal, objeto: editedObject, termos_busca: ['notebook 32 GB'] };
  const requests = preparationTransport({ turnResults: [{ proposal, version: 2 }, { proposal: revised, version: 3 }] });
  render(<HomePage preparation={createHomePreparation()} />);
  await enter();
  fireEvent.change(screen.getByRole('textbox', { name: 'Objeto', exact: true }), { target: { value: editedObject } });
  const terms = screen.getByRole('region', { name: 'Termos de busca' });
  expect(within(terms).getByText('Revisar')).toBeTruthy();
  expect(terms.querySelector('details').open).toBe(false);
  fireEvent.click(screen.getByRole('button', { name: 'Confirmar pesquisa ampla' }));
  expect(terms.querySelector('details').open).toBe(true);
  expect(requests.some(request => request.url.endsWith('/confirm'))).toBe(false);
  fireEvent.click(screen.getByRole('button', { name: 'Atualizar termos' }));
  await waitFor(() => expect(screen.queryByText('Revisar')).toBeNull());
  expect(screen.getByRole('textbox', { name: 'Objeto', exact: true }).value).toBe(editedObject);
  expect(requests.filter(request => request.url.endsWith('/turns'))[1].body).toMatchObject({ search_terms_only: true, proposal: { objeto: editedObject } });
});

it('keeps edits and the adjustment instruction after failure and can retry without confirming stale terms', async () => {
  const editedObject = 'Notebooks com 32 GB de memória para a equipe';
  const instruction = 'Atualize também os termos de busca';
  const revised = { ...proposal, objeto: editedObject, termos_busca: ['notebook 32 GB'] };
  const requests = preparationTransport({
    proposalError: { code: 'stale_search_terms', message: 'Termos precisam de revisão.' },
    turnResults: [{ proposal, version: 2 }, { error: 'Agente temporariamente indisponível' },
      { proposal: revised, version: 3 }],
  });
  const preparation = createHomePreparation();
  preparation.update({ text: 'Notebooks', mode: 'pesquisa_precos' });
  await preparation.interpret();
  preparation.updateDraft(next => ({ ...next, objeto: editedObject }));
  await preparation.iterate(instruction);
  expect(preparation.getSnapshot()).toMatchObject({
    phase: 'review', dirty: true, iterationMessage: instruction,
    error: 'Agente temporariamente indisponível', draft: { objeto: editedObject },
  });
  expect(await preparation.confirm()).toBeNull();
  expect(requests.some(request => request.url.endsWith('/confirm'))).toBe(false);
  await preparation.iterate(instruction);
  expect(preparation.getSnapshot()).toMatchObject({
    phase: 'review', dirty: false, error: null, draft: { objeto: editedObject },
  });
});

it('interprets with #174 and confirms actual nullable quantities before opening the returned Workspace', async () => {
  const requests = preparationTransport();
  const loadWorkspace = vi.fn();
  useWorkspaceStore.setState({ loadWorkspace });
  render(<HomePage preparation={createHomePreparation()} />);
  await enter();
  expect(screen.getByText('Notebook corporativo')).toBeTruthy();
  expect(screen.getByText('Não informada')).toBeTruthy();
  expect(requests.find(r => r.url.endsWith('/entry-preparations')).body).toEqual({ texto: 'Notebooks para a equipe', modo_operacao: 'pesquisa_precos' });
  fireEvent.click(screen.getByRole('button', { name: 'Confirmar pesquisa ampla' }));
  await waitFor(() => expect(loadWorkspace).toHaveBeenCalledWith(81));
  const confirmation = requests.find(r => r.url.endsWith('/confirm'));
  expect(confirmation.body).toEqual({ expected_version: 2, escopo_pesquisa: 'ampla' });
  expect(confirmation.headers['X-Preparation-Token']).toBe('private-token');
  expect(confirmation.headers['Idempotency-Key']).toBeTruthy();
});

it('edits Price item cells in place and allows Escape to cancel', async () => {
  preparationTransport();
  render(<HomePage preparation={createHomePreparation()} />);
  await enter();

  expect(screen.getByText('Notebook corporativo')).toBeTruthy();
  fireEvent.click(screen.getByRole('gridcell', { name: 'Notebook corporativo', exact: true }));
  const description = await screen.findByRole('textbox', { name: 'Descrição do item 1' });
  expect(description.tagName).toBe('TEXTAREA');
  expect(description.value).toBe('Notebook corporativo');
  expect(description.rows).toBeGreaterThanOrEqual(2);

  fireEvent.change(description, { target: { value: 'Rascunho descartado' } });
  fireEvent.keyDown(description, { key: 'Escape' });
  expect(screen.getByText('Notebook corporativo')).toBeTruthy();
  expect(screen.queryByText('Rascunho descartado')).toBeNull();

  fireEvent.click(screen.getByRole('gridcell', { name: 'Notebook corporativo', exact: true }));
  const savedDescription = await screen.findByRole('textbox', { name: 'Descrição do item 1' });
  fireEvent.change(savedDescription, {
    target: { value: 'Notebook corporativo salvo' },
  });
  fireEvent.keyDown(savedDescription, { key: 'Tab' });
  await screen.findByText('Notebook corporativo salvo');
  expect(screen.getByText('Notebook corporativo salvo')).toBeTruthy();
});

it('adds a Price item with a Brazilian decimal-comma quantity', async () => {
  preparationTransport();
  render(<HomePage preparation={createHomePreparation()} />);
  await enter();

  fireEvent.click(screen.getByRole('button', { name: 'Adicionar item' }));
  fireEvent.change(screen.getByRole('textbox', { name: 'Descrição' }), {
    target: { value: 'Licença complementar' },
  });
  fireEvent.change(screen.getByRole('textbox', { name: 'Unidade' }), {
    target: { value: 'UN' },
  });
  fireEvent.change(screen.getByRole('textbox', { name: 'Quantidade (opcional)' }), {
    target: { value: '1,5' },
  });
  fireEvent.click(screen.getByRole('button', { name: 'Adicionar à tabela' }));

  expect(screen.getByText('Licença complementar')).toBeTruthy();
  expect(screen.getByText('1.5')).toBeTruthy();
});

it('shows quantity validation instead of silently ignoring an invalid Price item', async () => {
  preparationTransport();
  render(<HomePage preparation={createHomePreparation()} />);
  await enter();

  fireEvent.click(screen.getByRole('button', { name: 'Adicionar item' }));
  fireEvent.change(screen.getByRole('textbox', { name: 'Descrição' }), {
    target: { value: 'Licença inválida' },
  });
  fireEvent.change(screen.getByRole('textbox', { name: 'Unidade' }), {
    target: { value: 'UN' },
  });
  fireEvent.change(screen.getByRole('textbox', { name: 'Quantidade (opcional)' }), {
    target: { value: '0' },
  });
  fireEvent.click(screen.getByRole('button', { name: 'Adicionar à tabela' }));

  expect(screen.getByRole('alert').textContent).toMatch(/quantidade/i);
  expect(screen.getByRole('textbox', { name: 'Quantidade (opcional)' }).value).toBe('0');
  expect(screen.queryByText('Licença inválida')).toBeNull();
});

it('commits an in-place Price item edit before final confirmation', async () => {
  const requests = preparationTransport();
  const loadWorkspace = vi.fn(async id => useWorkspaceStore.setState({ currentWorkspace: { id } }));
  useWorkspaceStore.setState({ loadWorkspace });
  render(<HomePage preparation={createHomePreparation()} />);
  await enter();

  fireEvent.click(screen.getByRole('gridcell', { name: 'Notebook corporativo', exact: true }));
  const description = await screen.findByRole('textbox', { name: 'Descrição do item 1' });
  fireEvent.change(description, {
    target: { value: 'Notebook confirmado após edição' },
  });
  fireEvent.keyDown(description, { key: 'Tab' });
  await waitFor(() => expect(screen.queryByRole('textbox', { name: 'Descrição do item 1' })).toBeNull());
  fireEvent.click(screen.getByText('Termos de busca', { exact: true }));
  fireEvent.click(screen.getByRole('checkbox', { name: 'Revisei os termos para este objeto' }));
  fireEvent.click(screen.getByRole('button', { name: 'Confirmar pesquisa ampla' }));

  await waitFor(() => expect(loadWorkspace).toHaveBeenCalledWith(81));
  expect(requests.find(request => request.url.endsWith('/proposal')).body.proposal.itens[0].descricao).toBe('Notebook confirmado após edição');
  expect(requests.find(request => request.url.endsWith('/confirm')).body).toEqual({
    expected_version: 3,
    escopo_pesquisa: 'ampla',
  });
});

it('commits an in-place Price item edit before asking the preparation for an adjustment', async () => {
  const revised = {
    ...proposal,
    itens: [{ ...proposal.itens[0], descricao: 'Notebook reinterpretado pelo agente' }],
  };
  const requests = preparationTransport({ turnResults: [
    { proposal, version: 2 },
    { proposal: revised, version: 3 },
  ] });
  render(<HomePage preparation={createHomePreparation()} />);
  await enter();

  fireEvent.click(screen.getByRole('gridcell', { name: 'Notebook corporativo', exact: true }));
  const description = await screen.findByRole('textbox', { name: 'Descrição do item 1' });
  fireEvent.change(description, {
    target: { value: 'Notebook revisado pelo usuário' },
  });
  fireEvent.keyDown(description, { key: 'Tab' });
  await waitFor(() => expect(screen.queryByRole('textbox', { name: 'Descrição do item 1' })).toBeNull());
  fireEvent.click(screen.getByRole('button', { name: 'Pedir ajuste à IA' }));
  fireEvent.change(screen.getByRole('textbox', { name: 'O que você deseja ajustar?' }), {
    target: { value: 'Ajuste apenas a especificação' },
  });
  fireEvent.click(screen.getByRole('button', { name: 'Aplicar ajuste' }));

  await waitFor(() => expect(screen.getByText('Notebook reinterpretado pelo agente')).toBeTruthy());
  const turns = requests.filter(request => request.url.endsWith('/turns'));
  expect(turns).toHaveLength(2);
  expect(turns[1].body.expected_version).toBe(2);
  expect(turns[1].body.mensagem).toBe('Ajuste apenas a especificação');
  expect(turns[1].body.proposal.itens[0].descricao).toBe('Notebook revisado pelo usuário');
});

it('keeps retry available after an open failure and resets Home only after the Workspace opens', async () => {
  preparationTransport();
  const recentWorkspace = {
    id: 81,
    display_title: 'Workspace recente preservado',
    total_candidates: 4,
    modo_operacao: 'pesquisa_precos',
    created_at: '2026-10-16T12:00:00-03:00',
  };
  const loadWorkspace = vi.fn()
    .mockRejectedValueOnce(new Error('Falha ao abrir Workspace'))
    .mockImplementationOnce(async id => {
      useWorkspaceStore.setState({ currentWorkspace: { id } });
    });
  useWorkspaceStore.setState({
    loadWorkspace,
    workspacesHistory: [recentWorkspace],
    fetchWorkspacesHistory: vi.fn(),
  });
  render(<HomePage preparation={createHomePreparation()} />);
  await enter();

  fireEvent.click(screen.getByRole('button', { name: 'Confirmar pesquisa ampla' }));
  expect(await screen.findByText('Falha ao abrir Workspace')).toBeTruthy();
  expect(screen.getByRole('heading', { name: 'Workspace criado' })).toBeTruthy();
  fireEvent.click(screen.getByRole('button', { name: 'Abrir Workspace' }));

  await waitFor(() => expect(loadWorkspace).toHaveBeenCalledTimes(2));
  expect(await screen.findByRole('heading', { name: 'Comece uma nova pesquisa' })).toBeTruthy();
  expect(screen.getByRole('button', { name: 'Abrir Workspace: Workspace recente preservado' })).toBeTruthy();
});

it('requires text or documents plus an explicit task on first use', async () => {
  render(<HomePage preparation={createHomePreparation()} />);
  expect(screen.getByRole('heading', { name: 'Comece uma nova pesquisa' })).toBeTruthy();
  expect(screen.getByRole('textbox', { name: 'Objeto ou necessidade da contratação' }).value).toBe('');
  expect(screen.getByRole('button', { name: 'Criar Workspace' }).disabled).toBe(true);
  expect(screen.getByLabelText('Adicionar arquivos').multiple).toBe(true);
  expect(screen.getByText(/até 20 arquivos, 25 MiB por arquivo e 100 MiB no total/)).toBeTruthy();
  fireEvent.click(screen.getByRole('radio', { name: 'Pesquisa de Preços' }));
  expect(screen.getByRole('button', { name: 'Criar Workspace' }).disabled).toBe(true);
  fireEvent.change(screen.getByRole('textbox', { name: 'Objeto ou necessidade da contratação' }), { target: { value: 'Notebooks para a equipe' } });
  expect(screen.getByRole('button', { name: 'Criar Workspace' }).disabled).toBe(false);
  await waitFor(() => expect(screen.getByText(/Seus Workspaces aparecerão aqui/)).toBeTruthy());
});

it('replaces the proposal only after a successful AGY iteration', async () => {
  const revised = { ...proposal, objeto: 'Notebooks corporativos revisados', itens: [{ ...proposal.itens[0], descricao: 'Notebook corporativo revisado' }] };
  const requests = preparationTransport({ turnResults: [
    { proposal, version: 2 },
    { proposal: revised, version: 3 },
  ] });
  render(<HomePage preparation={createHomePreparation()} />);
  await enter();
  fireEvent.click(screen.getByRole('button', { name: 'Pedir ajuste à IA' }));
  fireEvent.change(screen.getByRole('textbox', { name: 'O que você deseja ajustar?' }), { target: { value: 'Inclua a memória maior' } });
  fireEvent.click(screen.getByRole('button', { name: 'Aplicar ajuste' }));
  await waitFor(() => expect(screen.getByText('Notebook corporativo revisado')).toBeTruthy());
  const turns = requests.filter(request => request.url.endsWith('/turns'));
  expect(turns).toHaveLength(2);
  expect(turns[1].body).toEqual({ expected_version: 2, mensagem: 'Inclua a memória maior' });
});

it('switches capability without reinterpreting or losing human edits', async () => {
  const requests = preparationTransport({ turnResults: [{ proposal, version: 2 }] });
  render(<HomePage preparation={createHomePreparation()} />);
  await enter();
  fireEvent.change(screen.getByRole('textbox', { name: 'Objeto' }), { target: { value: 'Objeto corrigido' } });
  fireEvent.click(screen.getByRole('radio', { name: 'Benchmarking' }));
  await screen.findByRole('heading', { name: 'Confirme o objeto do Benchmarking' });
  expect(screen.getByRole('textbox', { name: 'Objeto' }).value).toBe('Objeto corrigido');
  expect(screen.getByText('Notebook corporativo')).toBeTruthy();
  expect(requests.filter(request => request.url.endsWith('/turns'))).toHaveLength(1);
  expect(requests.find(request => request.method === 'PATCH').body.modo_operacao).toBe('benchmarking');
});

it('preserves a corrected object when a document is added before reinterpretation', async () => {
  const requests = preparationTransport();
  const preparation = createHomePreparation();
  preparation.update({ text: 'Objeto original', mode: 'pesquisa_precos' });
  await preparation.interpret();
  preparation.updateDraft(draft => ({ ...draft, objeto: 'Objeto corrigido' }));
  preparation.addFiles([new File(['pdf'], 'tr.pdf')]);
  await preparation.interpret();
  const turns = requests.filter(request => request.url.endsWith('/turns'));
  expect(turns[1].body.proposal.objeto).toBe('Objeto corrigido');
});

it('locks the form while a capability change is pending', async () => {
  preparationTransport();
  const preparation = createHomePreparation();
  preparation.update({ text: 'Objeto', mode: 'pesquisa_precos' });
  await preparation.interpret();
  const transport = globalThis.fetch;
  let release;
  vi.stubGlobal('fetch', vi.fn((url, options) => options?.method === 'PATCH'
    ? new Promise(resolve => { release = () => resolve(json({ version: 3 })); })
    : transport(url, options)));
  const switching = preparation.setMode('benchmarking');
  expect(preparation.getSnapshot().phase).toBe('switching_mode');
  release();
  await switching;
  expect(preparation.getSnapshot().phase).toBe('review');
});

it('requires term review after an interpretation changes an item but keeps the terms', async () => {
  const changed = { ...proposal, itens: [{ ...proposal.itens[0], descricao: 'Notebook de 32 GB' }] };
  preparationTransport({ turnResults: [{ proposal, version: 2 }, { proposal: changed, version: 3 }] });
  const preparation = createHomePreparation();
  preparation.update({ text: 'Objeto', mode: 'pesquisa_precos' });
  await preparation.interpret();
  await preparation.iterate('Ajuste a memória');
  expect(preparation.getSnapshot().termsNeedReview).toBe(true);
  expect(await preparation.confirm()).toBeNull();
});

it.each(['iterate', 'interpret', 'text', 'text and document'])('preserves reviewed metadata through a required table after %s', async operation => {
  const requests = preparationTransport({ turnResults: [
    { proposal, version: 2 }, { tableRequired: true, version: 4 }, { proposal, version: 6 },
  ] });
  const preparation = createHomePreparation();
  preparation.update({ text: 'Objeto', mode: 'pesquisa_precos' });
  await preparation.interpret();
  preparation.updateDraft(draft => ({ ...draft, objeto: 'Objeto revisado pelo usuário',
    titulo_workspace: 'Título humano', itens: [{ ...draft.itens[0], quantidade: 99 }] }));
  if (operation === 'iterate') await preparation.iterate('Considere a relação extensa');
  else {
    if (operation.includes('text')) preparation.update({ text: 'Considere também a relação extensa' });
    if (operation === 'interpret' || operation.includes('document')) preparation.addFiles([new File(['pdf'], 'complemento.pdf')]);
    await preparation.interpret();
  }
  const requested = requests.filter(request => request.url.endsWith('/turns'))[1].body.proposal;
  expect(requested).toMatchObject({ objeto: 'Objeto revisado pelo usuário', titulo_workspace: 'Título humano', itens: [{ quantidade: 99 }] });
  expect(preparation.getSnapshot()).toMatchObject({ phase: 'entry', tableRequired: true, draft: null });
  const transport = globalThis.fetch;
  vi.stubGlobal('fetch', vi.fn(async (url, options) => {
    const response = await transport(url, options);
    if (String(url).endsWith('/files') && options.body?.get('role') === 'items') {
      const payload = await response.json();
      const sourceId = payload.sources[0].source_id;
      return json({ ...payload, proposal: { ...proposal, fontes: [sourceId], itens: [{
        ...proposal.itens[0], item_key: 'imported', descricao: 'Cadeira', quantidade: 8, source_refs: [sourceId],
      }] } });
    }
    return response;
  }));
  expect(await preparation.setItemTable(new File(['csv'], 'itens.csv'))).toBe(true);
  await preparation.interpret();
  const sent = requests.filter(request => request.url.endsWith('/turns'))[2].body.proposal;
  expect(sent).toMatchObject({ objeto: 'Objeto revisado pelo usuário', titulo_workspace: 'Título humano',
    itens: [{ item_key: 'imported', descricao: 'Cadeira', quantidade: 8 }] });
  expect(sent).not.toHaveProperty('version');
});

it('keeps the corrected object when importing a replacement table', async () => {
  const requests = preparationTransport();
  const preparation = createHomePreparation();
  preparation.update({ text: 'Objeto', mode: 'pesquisa_precos' });
  await preparation.interpret();
  preparation.updateDraft(draft => ({ ...draft, objeto: 'Objeto corrigido' }));
  const transport = globalThis.fetch;
  vi.stubGlobal('fetch', vi.fn(async (url, options) => {
    const response = await transport(url, options);
    if (String(url).endsWith('/files') && options.method === 'POST') {
      const payload = await response.json();
      return json({ ...payload, proposal: { ...proposal, fontes: ['source-1'],
        itens: [{ ...proposal.itens[0], descricao: 'Cadeira', source_refs: ['source-1'] }] } });
    }
    return response;
  }));
  await preparation.setItemTable(new File(['csv'], 'itens.csv'));
  await preparation.interpret();
  const sent = requests.filter(request => request.url.endsWith('/turns'))[1].body.proposal;
  expect(sent.objeto).toBe('Objeto corrigido');
  expect(sent.itens[0].descricao).toBe('Cadeira');
});

it.each(['text', 'document', 'text and document'])('preserves reviewed table rows after changing %s and retrying interpretation', async change => {
  const requests = preparationTransport({ turnResults: [
    { proposal, version: 3 },
    { error: 'Falha temporária da interpretação' },
    { proposal, version: 6 },
  ] });
  const preparation = createHomePreparation();
  preparation.update({ text: 'Objeto', mode: 'pesquisa_precos' });
  await preparation.setItemTable(new File(['csv'], 'itens.csv'));
  await preparation.interpret();
  preparation.updateDraft(draft => ({ ...draft, itens: [{ ...draft.itens[0],
    descricao: 'Descrição corrigida pelo usuário', quantidade: 7,
  }] }));
  if (change.includes('text')) preparation.update({ text: 'Objeto esclarecido' });
  if (change.includes('document')) preparation.addFiles([new File(['pdf'], 'complemento.pdf')]);
  await preparation.interpret();
  expect(preparation.getSnapshot().error).toBe('Falha temporária da interpretação');
  await preparation.interpret();
  const turns = requests.filter(request => request.url.endsWith('/turns'));
  expect(turns).toHaveLength(3);
  for (const turn of turns.slice(1)) {
    expect(turn.body.proposal.itens[0]).toMatchObject({
      descricao: 'Descrição corrigida pelo usuário', quantidade: 7,
    });
    expect(turn.body.proposal.version).toBeUndefined();
  }
  expect(preparation.getSnapshot().phase).toBe('review');
});

it('allows Benchmarking confirmation with an optional question left empty', async () => {
  const benchmark = { ...proposal, modo_operacao: 'benchmarking', itens: [], intencao_inicial: null, objeto: 'Serviços continuados de limpeza predial' };
  const requests = preparationTransport({ prepared: benchmark });
  const loadWorkspace = vi.fn();
  useWorkspaceStore.setState({ loadWorkspace });
  render(<HomePage preparation={createHomePreparation()} />);
  await enter('Benchmarking');
  expect(screen.getByRole('heading', { name: 'Confirme o objeto do Benchmarking' })).toBeTruthy();
  expect(screen.getByText(/Nenhuma pergunta específica foi identificada/)).toBeTruthy();
  expect(screen.getByRole('button', { name: /Adicionar pergunta ou objetivo/ })).toBeTruthy();
  fireEvent.click(screen.getByRole('button', { name: 'Confirmar e abrir Workspace' }));
  await waitFor(() => expect(loadWorkspace).toHaveBeenCalledWith(81));
  expect(requests.find(request => request.url.endsWith('/confirm')).body).toEqual({ expected_version: 2, escopo_pesquisa: 'ampla' });
});

it('keeps a new Benchmarking question local until save and discards it on cancel', async () => {
  const benchmark = { ...proposal, modo_operacao: 'benchmarking', itens: [], intencao_inicial: null, objeto: 'Serviços continuados de limpeza predial' };
  const requests = preparationTransport({ prepared: benchmark });
  const loadWorkspace = vi.fn(async id => useWorkspaceStore.setState({ currentWorkspace: { id } }));
  useWorkspaceStore.setState({ loadWorkspace });
  render(<HomePage preparation={createHomePreparation()} />);
  await enter('Benchmarking');

  fireEvent.click(screen.getByRole('button', { name: /Adicionar pergunta ou objetivo/ }));
  fireEvent.change(screen.getByRole('textbox', { name: 'O que você quer descobrir?' }), {
    target: { value: 'Como os órgãos definem a disponibilidade da frota?' },
  });
  expect(screen.getByRole('button', { name: 'Salvar pergunta ou objetivo' })).toBeTruthy();
  fireEvent.click(screen.getByRole('button', { name: 'Cancelar' }));

  expect(screen.getByText(/Nenhuma pergunta específica foi identificada/)).toBeTruthy();
  fireEvent.click(screen.getByRole('button', { name: 'Confirmar e abrir Workspace' }));
  await waitFor(() => expect(loadWorkspace).toHaveBeenCalledWith(81));
  expect(requests.some(request => request.url.endsWith('/proposal'))).toBe(false);
});

it('saves, cancels, and removes an existing Benchmarking question explicitly', async () => {
  const benchmark = {
    ...proposal,
    modo_operacao: 'benchmarking',
    itens: [],
    intencao_inicial: 'Pergunta original',
    objeto: 'Serviços continuados de limpeza predial',
  };
  preparationTransport({ prepared: benchmark });
  render(<HomePage preparation={createHomePreparation()} />);
  await enter('Benchmarking');

  fireEvent.click(screen.getByRole('button', { name: 'Editar pergunta ou objetivo' }));
  fireEvent.change(screen.getByRole('textbox', { name: 'Pergunta ou objetivo' }), { target: { value: 'Rascunho descartado' } });
  fireEvent.click(screen.getByRole('button', { name: 'Cancelar' }));
  expect(screen.getByText('Pergunta original')).toBeTruthy();
  expect(screen.queryByText('Rascunho descartado')).toBeNull();

  fireEvent.click(screen.getByRole('button', { name: 'Editar pergunta ou objetivo' }));
  fireEvent.change(screen.getByRole('textbox', { name: 'Pergunta ou objetivo' }), { target: { value: 'Pergunta salva' } });
  fireEvent.click(screen.getByRole('button', { name: 'Salvar pergunta ou objetivo' }));
  expect(screen.getByText('Pergunta salva')).toBeTruthy();

  fireEvent.click(screen.getByRole('button', { name: 'Editar pergunta ou objetivo' }));
  expect(screen.getByRole('button', { name: 'Remover pergunta ou objetivo' })).toBeTruthy();
  fireEvent.click(screen.getByRole('button', { name: 'Remover pergunta ou objetivo' }));
  expect(screen.getByText(/Nenhuma pergunta específica foi identificada/)).toBeTruthy();
});

it('omits transport version from a manually edited Benchmarking proposal before confirmation', async () => {
  const benchmark = { ...proposal, modo_operacao: 'benchmarking', itens: [], intencao_inicial: null, objeto: 'Serviços continuados de limpeza predial' };
  const requests = preparationTransport({ prepared: benchmark });
  const loadWorkspace = vi.fn();
  useWorkspaceStore.setState({ loadWorkspace });
  render(<HomePage preparation={createHomePreparation()} />);
  await enter('Benchmarking');

  fireEvent.click(screen.getByRole('button', { name: /Adicionar pergunta ou objetivo/ }));
  fireEvent.change(screen.getByRole('textbox', { name: 'O que você quer descobrir?' }), { target: { value: 'Como os órgãos definem a disponibilidade da frota?' } });
  fireEvent.click(screen.getByRole('button', { name: 'Salvar pergunta ou objetivo' }));
  fireEvent.click(screen.getByRole('button', { name: 'Confirmar e abrir Workspace' }));

  await waitFor(() => expect(loadWorkspace).toHaveBeenCalledWith(81));
  const proposalRequest = requests.find(request => request.url.endsWith('/proposal'));
  expect(proposalRequest.body.proposal.intencao_inicial).toBe('Como os órgãos definem a disponibilidade da frota?');
  expect(proposalRequest.body.proposal).not.toHaveProperty('version');
  expect(proposalRequest.body.expected_version).toBe(2);
});

it('asks before re-including an official-cost item and preserves the selected economicity scope across a retry', async () => {
  const official = {
    ...proposal.itens[0], item_key: 'official-100015', numero: 2, descricao: 'Composição de referência',
    unidade: 'M2', incluir_na_pesquisa: false, confirmacao_excepcional: false,
    base_oficial: { sistema: 'SINAPI', codigo: '100015', source_ref: 'source-1' },
  };
  const prepared = { ...proposal, itens: [...proposal.itens, official] };
  let confirmCalls = 0;
  let firstIdempotencyKey;
  const requests = preparationTransport({ prepared, confirm: seen => {
    confirmCalls += 1;
    const request = seen.find(item => item.url.endsWith('/confirm'));
    if (confirmCalls === 1) {
      firstIdempotencyKey = request.headers['Idempotency-Key'];
      return json({ detail: { message: 'Falha de rede temporária' } }, 503);
    }
    expect(request.headers['Idempotency-Key']).toBe(firstIdempotencyKey);
    return json({ workspace_id: 81, discovery_status: 'pending' }, 201);
  } });
  const loadWorkspace = vi.fn();
  useWorkspaceStore.setState({ loadWorkspace });
  render(<HomePage preparation={createHomePreparation()} />);
  await enter();
  expect(screen.getByText('SINAPI 100015')).toBeTruthy();
  const officialRow = screen.getByText('SINAPI 100015').closest('[role="row"]');
  const officialToggle = within(officialRow).getByRole('checkbox', { name: 'Pesquisar no PNCP' });
  fireEvent.click(officialToggle);
  let dialog = screen.getByRole('alertdialog', { name: 'Incluir item fora da pesquisa?' });
  expect(within(dialog).getByText(/art\. 23, § 2º da Lei nº 14\.133\/2021/)).toBeTruthy();
  fireEvent.keyDown(dialog, { key: 'Escape' });
  expect(dialog.dataset.phase).toBe('exiting');
  await waitFor(() => expect(screen.queryByRole('alertdialog')).toBeNull());
  expect(officialToggle.checked).toBe(false);
  fireEvent.click(officialToggle);
  dialog = screen.getByRole('alertdialog', { name: 'Incluir item fora da pesquisa?' });
  fireEvent.click(within(dialog).getByRole('button', { name: 'Incluir na cesta' }));
  await waitFor(() => expect(screen.queryByRole('alertdialog')).toBeNull());
  fireEvent.click(screen.getByRole('button', { name: 'Avaliar economicidade' }));
  fireEvent.click(screen.getByText('Termos de busca', { exact: true }));
  fireEvent.click(screen.getByRole('checkbox', { name: 'Revisei os termos para este objeto' }));
  fireEvent.click(screen.getByRole('button', { name: 'Confirmar e avaliar ata' }));
  await screen.findByText('Falha de rede temporária');
  expect(requests.find(request => request.url.endsWith('/proposal')).body.proposal.itens[1]).toMatchObject({ incluir_na_pesquisa: true, confirmacao_excepcional: true });
  fireEvent.click(screen.getByRole('button', { name: 'Confirmar e avaliar ata' }));
  await waitFor(() => expect(loadWorkspace).toHaveBeenCalledWith(81));
  expect(requests.filter(request => request.url.endsWith('/confirm')).map(request => request.body.escopo_pesquisa)).toEqual(['economicidade_atas', 'economicidade_atas']);
});

it('keeps the official-cost confirmation mounted for its closing transition', async () => {
  const official = {
    ...proposal.itens[0], item_key: 'official-100015', numero: 2, descricao: 'Composição de referência',
    unidade: 'M2', incluir_na_pesquisa: false, confirmacao_excepcional: false,
    base_oficial: { sistema: 'SINAPI', codigo: '100015', source_ref: 'source-1' },
  };
  preparationTransport({ prepared: { ...proposal, itens: [...proposal.itens, official] } });
  render(<HomePage preparation={createHomePreparation()} />);
  await enter();

  const officialRow = screen.getByText('SINAPI 100015').closest('[role="row"]');
  fireEvent.click(within(officialRow).getByRole('checkbox', { name: 'Pesquisar no PNCP' }));
  const dialog = screen.getByRole('alertdialog', { name: 'Incluir item fora da pesquisa?' });
  fireEvent.click(within(dialog).getByRole('button', { name: 'Manter fora da cesta' }));

  expect(screen.getByRole('alertdialog', { name: 'Incluir item fora da pesquisa?' }).dataset.phase).toBe('exiting');
  await waitFor(() => expect(screen.queryByRole('alertdialog')).toBeNull());
});

it('closes the official-cost confirmation immediately when reduced motion is requested', async () => {
  vi.stubGlobal('matchMedia', vi.fn(() => ({ matches: true })));
  const official = {
    ...proposal.itens[0], item_key: 'official-100015', numero: 2, descricao: 'Composição de referência',
    unidade: 'M2', incluir_na_pesquisa: false, confirmacao_excepcional: false,
    base_oficial: { sistema: 'SINAPI', codigo: '100015', source_ref: 'source-1' },
  };
  preparationTransport({ prepared: { ...proposal, itens: [...proposal.itens, official] } });
  render(<HomePage preparation={createHomePreparation()} />);
  await enter();

  const officialRow = screen.getByText('SINAPI 100015').closest('[role="row"]');
  const officialToggle = within(officialRow).getByRole('checkbox', { name: 'Pesquisar no PNCP' });
  fireEvent.click(officialToggle);
  const dialog = screen.getByRole('alertdialog', { name: 'Incluir item fora da pesquisa?' });
  fireEvent.click(within(dialog).getByRole('button', { name: 'Manter fora da cesta' }));

  expect(screen.queryByRole('alertdialog')).toBeNull();
  expect(officialToggle.checked).toBe(false);
});

it('explains how to start sending an attached file instead of suggesting a running upload', async () => {
  const requests = preparationTransport();
  render(<HomePage preparation={createHomePreparation()} />);
  fireEvent.change(screen.getByLabelText('Adicionar arquivos'), { target: { files: [
    new File(['pdf'], 'termo.pdf', { type: 'application/pdf' }),
  ] } });

  expect(screen.getByText('Anexado · envio ainda não iniciado')).toBeTruthy();
  expect(screen.getByText(/Escolha o tipo de pesquisa e clique em “Criar Workspace”/)).toBeTruthy();
  expect(requests.some(request => request.url.endsWith('/files'))).toBe(false);
  fireEvent.click(screen.getByRole('radio', { name: 'Pesquisa de Preços' }));
  expect(screen.getByText('Clique em “Criar Workspace” para enviar e interpretar os arquivos.')).toBeTruthy();
  fireEvent.click(screen.getByRole('button', { name: 'Criar Workspace' }));

  await screen.findByRole('heading', { name: /Confirme/ });
  expect(screen.queryByText(/envio ainda não iniciado/)).toBeNull();
  expect(requests.filter(request => request.url.endsWith('/files'))).toHaveLength(1);
});

it('keeps the same object field and attachments when preparation expands into review', async () => {
  const requests = preparationTransport();
  render(<HomePage preparation={createHomePreparation()} />);
  const input = screen.getByRole('textbox', { name: 'Objeto ou necessidade da contratação' });
  const attachments = screen.getByRole('region', { name: 'Documentos da entrada' });
  await enter();
  expect(screen.getByRole('textbox', { name: 'Objeto', exact: true })).toBe(input);
  expect(screen.getByRole('region', { name: 'Documentos da entrada' })).toBe(attachments);
  expect(input.value).toBe(proposal.objeto);
  expect(screen.getByRole('region', { name: 'Workspaces recentes' })).toBeTruthy();
  expect(screen.queryByRole('textbox', { name: 'O que você deseja ajustar?' })).toBeNull();
  expect(requests.filter(request => request.url.endsWith('/entry-preparations'))).toHaveLength(1);
});

it('requires terms review for descriptions and participation but not quantity or unit edits', async () => {
  preparationTransport();
  const preparation = createHomePreparation();
  preparation.update({ text: 'Texto original', mode: 'pesquisa_precos' });
  await preparation.interpret();
  preparation.updateDraft(next => { next.itens[0].quantidade = 3; next.itens[0].unidade = 'CX'; return next; });
  expect(preparation.getSnapshot().termsNeedReview).toBe(false);
  preparation.updateDraft(next => { next.itens[0].descricao = 'Notebook 32 GB'; return next; });
  expect(preparation.getSnapshot().termsNeedReview).toBe(true);
  preparation.updateDraft(next => { next.termos_busca = ['notebook 32 GB']; return next; });
  expect(preparation.getSnapshot().termsNeedReview).toBe(false);
  preparation.updateDraft(next => { next.itens[0].incluir_na_pesquisa = false; return next; });
  expect(preparation.getSnapshot().termsNeedReview).toBe(true);
  expect(preparation.getSnapshot().text).toBe('Texto original');
});

it('keeps human edits after a failed terms update and allows explicit manual review to confirm', async () => {
  const requests = preparationTransport({ turnResults: [{ proposal, version: 2 }, { error: 'Falha ao atualizar termos' }] });
  const preparation = createHomePreparation();
  preparation.update({ text: 'Texto original', mode: 'pesquisa_precos' });
  await preparation.interpret();
  preparation.updateDraft(next => { next.objeto = 'Objeto revisado'; next.itens[0].quantidade = 8; return next; });
  expect(await preparation.refreshSearchTerms()).toBe(false);
  expect(preparation.getSnapshot()).toMatchObject({ phase: 'review', termsNeedReview: true, draft: { objeto: 'Objeto revisado' } });
  expect(preparation.getSnapshot().draft.itens[0].quantidade).toBe(8);
  expect(await preparation.confirm()).toBeNull();
  expect(requests.some(request => request.url.endsWith('/confirm'))).toBe(false);
  preparation.setTermsReviewed(true);
  await preparation.confirm();
  expect(requests.find(request => request.url.endsWith('/proposal')).body.termos_busca_revisados).toBe(true);
  expect(requests.find(request => request.url.endsWith('/confirm')).body.expected_version).toBe(3);
});

it('accepts multiple files as the only entry and uploads them before the AGY turn', async () => {
  const requests = preparationTransport();
  render(<HomePage preparation={createHomePreparation()} />);
  fireEvent.click(screen.getByRole('radio', { name: 'Pesquisa de Preços' }));
  const fileInput = screen.getByLabelText('Adicionar arquivos');
  const termo = new File(['pdf-a'], 'termo.pdf', { type: 'application/pdf' });
  const anexo = new File(['pdf-b'], 'anexo.pdf', { type: 'application/pdf' });

  fireEvent.change(fileInput, { target: { files: [termo, anexo] } });
  expect(screen.getByText('termo.pdf')).toBeTruthy();
  expect(screen.getByText('anexo.pdf')).toBeTruthy();
  expect(screen.getByRole('button', { name: 'Criar Workspace' }).disabled).toBe(false);
  fireEvent.click(screen.getByRole('button', { name: 'Criar Workspace' }));

  await screen.findByRole('heading', { name: /Confirme/ });
  expect(requests.find(request => request.url.endsWith('/entry-preparations')).body).toEqual({
    texto: '',
    modo_operacao: 'pesquisa_precos',
  });
  const uploads = requests.filter(request => request.url.endsWith('/files'));
  expect(uploads).toHaveLength(2);
  expect(uploads.map(request => request.body.get('files').name)).toEqual(['termo.pdf', 'anexo.pdf']);
  expect(requests.find(request => request.url.endsWith('/turns')).body.expected_version).toBe(3);
});

it('accepts files by drag-and-drop through the same real preparation path', async () => {
  const requests = preparationTransport();
  render(<HomePage preparation={createHomePreparation()} />);
  fireEvent.click(screen.getByRole('radio', { name: 'Pesquisa de Preços' }));
  const dropTarget = screen.getByRole('region', { name: 'Documentos da entrada' });
  const termo = new File(['pdf-drop'], 'termo-arrastado.pdf', { type: 'application/pdf' });

  fireEvent.dragEnter(dropTarget, { dataTransfer: { files: [termo] } });
  expect(dropTarget.classList.contains('is-drop-active')).toBe(true);
  fireEvent.drop(dropTarget, { dataTransfer: { files: [termo] } });

  expect(dropTarget.classList.contains('is-drop-active')).toBe(false);
  expect(screen.getByText('termo-arrastado.pdf')).toBeTruthy();
  fireEvent.click(screen.getByRole('button', { name: 'Criar Workspace' }));
  await screen.findByRole('heading', { name: /Confirme/ });
  expect(requests.filter(request => request.url.endsWith('/files')).map(request => request.body.get('files').name)).toEqual(['termo-arrastado.pdf']);
});

it('removes a queued file without uploading it', async () => {
  const requests = preparationTransport();
  render(<HomePage preparation={createHomePreparation()} />);
  fireEvent.click(screen.getByRole('radio', { name: 'Pesquisa de Preços' }));
  const fileInput = screen.getByLabelText('Adicionar arquivos');
  fireEvent.change(fileInput, { target: { files: [
    new File(['a'], 'manter.pdf', { type: 'application/pdf' }),
    new File(['b'], 'remover.pdf', { type: 'application/pdf' }),
  ] } });

  fireEvent.click(screen.getByRole('button', { name: 'Remover remover.pdf' }));
  expect(screen.queryByText('remover.pdf')).toBeNull();
  fireEvent.click(screen.getByRole('button', { name: 'Criar Workspace' }));

  await screen.findByRole('heading', { name: /Confirme/ });
  expect(requests.filter(request => request.url.endsWith('/files')).map(request => request.body.get('files').name)).toEqual(['manter.pdf']);
});

it('shows truthful partial coverage and failed sources, and retries a failed server source', async () => {
  const partial = {
    source_id: 'source-partial', name: 'longo.pdf', type: 'pdf', state: 'ready', size_bytes: 123,
    coverage: { completa: false, paginas_total: 140, paginas_processadas: 100, limite_paginas: 100 },
    warning: '100 de 140 páginas processadas; a cobertura é parcial.', error: null,
  };
  const failed = {
    source_id: 'source-failed', name: 'vazio.pdf', type: 'pdf', state: 'failed', size_bytes: 42,
    coverage: { completa: false }, warning: null, error: 'Nenhum texto útil pôde ser extraído desta fonte.',
  };
  const retried = { ...failed, state: 'ready', error: null, coverage: { completa: true }, warning: null };
  const requests = preparationTransport({ uploadedSources: [partial, failed], retrySource: retried });
  render(<HomePage preparation={createHomePreparation()} />);
  fireEvent.change(screen.getByRole('textbox', { name: 'Objeto ou necessidade da contratação' }), { target: { value: 'Notebooks' } });
  fireEvent.click(screen.getByRole('radio', { name: 'Pesquisa de Preços' }));
  fireEvent.change(screen.getByLabelText('Adicionar arquivos'), { target: { files: [
    new File(['a'], 'longo.pdf', { type: 'application/pdf' }),
    new File(['b'], 'vazio.pdf', { type: 'application/pdf' }),
  ] } });
  fireEvent.click(screen.getByRole('button', { name: 'Criar Workspace' }));

  await screen.findByRole('heading', { name: /Confirme/ });
  expect(screen.getByText(/100 de 140 páginas processadas/)).toBeTruthy();
  expect(screen.getByText(/Nenhum texto útil pôde ser extraído/)).toBeTruthy();
  expect(screen.getByRole('button', { name: 'Confirmar pesquisa ampla' }).disabled).toBe(true);
  fireEvent.click(screen.getByRole('button', { name: 'Tentar novamente vazio.pdf' }));

  await waitFor(() => expect(screen.queryByText(/Nenhum texto útil pôde ser extraído/)).toBeNull());
  expect(requests.some(request => request.url.endsWith('/files/source-failed/retry'))).toBe(true);
  expect(screen.getByRole('heading', { name: 'Comece uma nova pesquisa' })).toBeTruthy();
  fireEvent.click(screen.getByRole('button', { name: /Tentar interpretar novamente|Atualizar pesquisa/ }));
  await screen.findByRole('heading', { name: /Confirme/ });
  expect(screen.getByRole('button', { name: 'Confirmar pesquisa ampla' }).disabled).toBe(false);
});

it('invalidates the visible proposal when a document is added for a new interpretation', async () => {
  const requests = preparationTransport({ turnResults: [
    { proposal, version: 2 },
    { proposal: { ...proposal, objeto: 'Notebooks com anexo complementar' }, version: 4 },
  ] });
  render(<HomePage preparation={createHomePreparation()} />);
  await enter();
  fireEvent.change(screen.getByLabelText('Adicionar arquivos'), { target: { files: [
    new File(['novo'], 'complemento.pdf', { type: 'application/pdf' }),
  ] } });

  expect(screen.queryByRole('heading', { name: 'Confirme a pesquisa de preços' })).toBeNull();
  const reinterpret = screen.getByRole('button', { name: /Tentar interpretar novamente|Atualizar pesquisa/ });
  fireEvent.click(reinterpret);

  await waitFor(() => expect(screen.getByRole('textbox', { name: 'Objeto', exact: true }).value).toBe('Notebooks com anexo complementar'));
  expect(requests.filter(request => request.url.endsWith('/files'))).toHaveLength(1);
  expect(requests.filter(request => request.url.endsWith('/turns'))).toHaveLength(2);
  expect(requests.filter(request => request.url.endsWith('/turns'))[1].body.expected_version).toBe(3);
});

it('removes a failed server source and keeps the other prepared input available', async () => {
  const failed = {
    source_id: 'source-failed-remove', name: 'falhou.pdf', type: 'pdf', state: 'failed', size_bytes: 42,
    coverage: { completa: false }, warning: null, error: 'Não foi possível extrair texto desta fonte.',
  };
  const requests = preparationTransport({ uploadedSources: [failed] });
  render(<HomePage preparation={createHomePreparation()} />);
  fireEvent.change(screen.getByRole('textbox', { name: 'Objeto ou necessidade da contratação' }), { target: { value: 'Notebooks' } });
  fireEvent.click(screen.getByRole('radio', { name: 'Pesquisa de Preços' }));
  fireEvent.change(screen.getByLabelText('Adicionar arquivos'), { target: { files: [
    new File(['x'], 'falhou.pdf', { type: 'application/pdf' }),
  ] } });
  fireEvent.click(screen.getByRole('button', { name: 'Criar Workspace' }));
  await screen.findByRole('heading', { name: /Confirme/ });

  fireEvent.click(screen.getByRole('button', { name: 'Remover falhou.pdf' }));
  await waitFor(() => expect(screen.queryByText('falhou.pdf')).toBeNull());
  expect(requests.some(request => request.url.endsWith('/files/source-failed-remove') && request.method === 'DELETE')).toBe(true);
  expect(screen.getByRole('button', { name: 'Confirmar pesquisa ampla' }).disabled).toBe(false);
});

it('preserves successful uploads when another upload fails and retries the transient file independently', async () => {
  const requests = preparationTransport({
    uploadFailures: { 'instavel.pdf': { message: 'Falha temporária no envio', status: 503, retryable: true } },
  });
  render(<HomePage preparation={createHomePreparation()} />);
  fireEvent.change(screen.getByRole('textbox', { name: 'Objeto ou necessidade da contratação' }), { target: { value: 'Notebooks' } });
  fireEvent.click(screen.getByRole('radio', { name: 'Pesquisa de Preços' }));
  fireEvent.change(screen.getByLabelText('Adicionar arquivos'), { target: { files: [
    new File(['a'], 'instavel.pdf', { type: 'application/pdf' }),
    new File(['b'], 'valido.pdf', { type: 'application/pdf' }),
  ] } });
  fireEvent.click(screen.getByRole('button', { name: 'Criar Workspace' }));

  await screen.findByRole('heading', { name: /Confirme/ });
  expect(screen.getByText('Falha temporária no envio')).toBeTruthy();
  expect(screen.getByText('valido.pdf')).toBeTruthy();
  expect(screen.getByRole('button', { name: 'Confirmar pesquisa ampla' }).disabled).toBe(true);
  fireEvent.click(screen.getByRole('button', { name: 'Tentar novamente instavel.pdf' }));
  expect(await screen.findByRole('heading', { name: 'Comece uma nova pesquisa' })).toBeTruthy();
  fireEvent.click(screen.getByRole('button', { name: /Tentar interpretar novamente|Atualizar pesquisa/ }));

  await screen.findByRole('heading', { name: /Confirme/ });
  expect(screen.queryByText('Falha temporária no envio')).toBeNull();
  expect(requests.filter(request => request.url.endsWith('/files')).map(request => request.body.get('files').name)).toEqual([
    'instavel.pdf', 'valido.pdf', 'instavel.pdf',
  ]);
  expect(screen.getByRole('button', { name: 'Confirmar pesquisa ampla' }).disabled).toBe(false);
});


it('keeps human edits when switching capability with a queued document', async () => {
  const corrected = { ...proposal, modo_operacao: 'benchmarking', objeto: 'Objeto corrigido',
    itens: [{ ...proposal.itens[0], quantidade: 99 }] };
  const requests = preparationTransport({ turnResults: [
    { proposal, version: 2 }, { proposal: corrected, version: 5 },
  ] });
  const preparation = createHomePreparation();
  preparation.update({ text: 'Objeto original', mode: 'pesquisa_precos' });
  await preparation.interpret();
  preparation.updateDraft(draft => ({ ...draft, objeto: corrected.objeto,
    itens: [{ ...draft.itens[0], quantidade: 99 }] }));
  preparation.addFiles([new File(['pdf'], 'novo.pdf')]);
  await preparation.setMode('benchmarking');
  await preparation.interpret();
  const sent = requests.filter(request => request.url.endsWith('/turns'))[1].body.proposal;
  expect(sent).toMatchObject({ modo_operacao: 'benchmarking', objeto: corrected.objeto,
    itens: [{ quantidade: 99 }] });
});

it.each([true, false])('keeps human edits when recovering a failed attachment (uploaded=%s)', async uploaded => {
  const failed = { source_id: 'failed', state: 'failed', name: 'falho.pdf', error: 'Falha' };
  const requests = preparationTransport(uploaded ? {
    uploadedSources: [failed], retrySource: { ...failed, state: 'ready', error: null },
  } : { uploadFailures: { 'falho.pdf': { message: 'Falha temporária', status: 503 } } });
  const preparation = createHomePreparation();
  preparation.update({ text: 'Objeto original', mode: 'pesquisa_precos' });
  preparation.addFiles([new File(['pdf'], 'falho.pdf')]);
  await preparation.interpret();
  preparation.updateDraft(draft => ({ ...draft, objeto: 'Objeto corrigido',
    itens: [{ ...draft.itens[0], quantidade: 99 }] }));
  expect(await preparation.retryFile(preparation.getSnapshot().files[0].client_id)).toBe(true);
  await preparation.interpret();
  const sent = requests.filter(request => request.url.endsWith('/turns'))[1].body.proposal;
  expect(sent).toMatchObject({ objeto: 'Objeto corrigido', itens: [{ quantidade: 99 }] });
});

it('allows reinterpretation after replacing a document and keeps edits without removed provenance', async () => {
  const original = { ...proposal, fontes: ['old'], itens: [{ ...proposal.itens[0], source_refs: ['old'] }] };
  const requests = preparationTransport({ prepared: original,
    uploadedSources: [{ source_id: 'old', name: 'antigo.pdf', state: 'ready' }],
    removedSnapshot: { proposal: { ...proposal, fontes: [] }, proposal_confirmable: false },
  });
  const preparation = createHomePreparation();
  preparation.update({ text: 'Objeto original', mode: 'pesquisa_precos' });
  preparation.addFiles([new File(['pdf'], 'antigo.pdf')]);
  await preparation.interpret();
  preparation.updateDraft(draft => ({ ...draft, objeto: 'Objeto corrigido',
    itens: [{ ...draft.itens[0], quantidade: 99 }] }));
  preparation.addFiles([new File(['pdf'], 'novo.pdf')]);
  await preparation.removeFile(preparation.getSnapshot().files[0].client_id);
  render(<HomePage preparation={preparation} />);
  const action = screen.getByRole('button', { name: 'Atualizar pesquisa' });
  expect(action.disabled).toBe(false);
  fireEvent.click(action);
  await screen.findByRole('heading', { name: 'Confirme a pesquisa de preços' });
  const sent = requests.filter(request => request.url.endsWith('/turns'))[1].body.proposal;
  expect(sent).toMatchObject({ objeto: 'Objeto corrigido', fontes: [], itens: [{ quantidade: 99, source_refs: [] }] });
});

it('honors the authoritative term-review flag even when the proposal itself is unchanged', async () => {
  preparationTransport({ turnResults: [
    { proposal, version: 2, termsNeedReview: false },
    { proposal, version: 3, termsNeedReview: true },
  ] });
  const preparation = createHomePreparation();
  preparation.update({ text: 'Objeto original', mode: 'pesquisa_precos' });
  await preparation.interpret();
  await preparation.iterate('Confira o documento');
  expect(preparation.getSnapshot().termsNeedReview).toBe(true);
  preparation.updateDraft(draft => ({ ...draft, itens: [{ ...draft.itens[0], quantidade: 99 }] }));
  expect(preparation.getSnapshot().termsNeedReview).toBe(true);
  expect(await preparation.confirm()).toBeNull();
  preparation.setTermsReviewed(true);
  expect(preparation.getSnapshot().termsNeedReview).toBe(false);
});


it('does not confirm an old draft while the input is awaiting reinterpretation', async () => {
  const requests = preparationTransport();
  const preparation = createHomePreparation();
  preparation.update({ text: 'Objeto original', mode: 'pesquisa_precos' });
  await preparation.interpret();
  preparation.update({ text: 'Nova necessidade' });
  expect(await preparation.confirm()).toBeNull();
  expect(requests.some(request => request.url.endsWith('/confirm'))).toBe(false);
});


it('withdraws removed-source provenance and its exceptional consent without discarding the human draft', async () => {
  const item = { ...proposal.itens[0], source_refs: ['base'], incluir_na_pesquisa: true,
    confirmacao_excepcional: true, base_oficial: { sistema: 'SINAPI', codigo: '123', source_ref: 'base' } };
  const original = { ...proposal, fontes: ['base'], itens: [item] };
  const removed = { ...original, fontes: [], itens: [{ ...item, source_refs: [],
    base_oficial: null, incluir_na_pesquisa: false, confirmacao_excepcional: false }] };
  const requests = preparationTransport({ prepared: original,
    uploadedSources: [{ source_id: 'base', name: 'base.pdf', state: 'ready' }],
    removedSnapshot: { proposal: removed, proposal_confirmable: false, terms_need_review: true },
    turnResults: [{ proposal: original, version: 3 }, { proposal: removed, version: 5, termsNeedReview: true }],
  });
  const preparation = createHomePreparation();
  preparation.update({ text: 'Objeto original', mode: 'pesquisa_precos' });
  preparation.addFiles([new File(['pdf'], 'base.pdf')]);
  await preparation.interpret();
  preparation.updateDraft(draft => ({ ...draft, objeto: 'Objeto humano',
    itens: [{ ...draft.itens[0], quantidade: 99 }] }));
  await preparation.removeFile(preparation.getSnapshot().files[0].client_id);
  await preparation.interpret();
  const sent = requests.filter(request => request.url.endsWith('/turns'))[1].body.proposal;
  expect(sent).toMatchObject({ objeto: 'Objeto humano', fontes: [], itens: [{ quantidade: 99,
    source_refs: [], base_oficial: null, incluir_na_pesquisa: false, confirmacao_excepcional: false }] });
  expect(preparation.getSnapshot().termsNeedReview).toBe(true);
});

it.each(['local', 'agent'])('does not treat reordering equivalent terms as review after a changed basis (%s)', async operation => {
  const original = { ...proposal, termos_busca: ['notebook', 'computador portátil'] };
  const changed = { ...original, objeto: 'Equipamentos escolares', termos_busca: ['COMPUTADOR  PORTÁTIL', 'Notebook'] };
  preparationTransport({ turnResults: [{ proposal: original, version: 2 }, { proposal: changed, version: 3 }] });
  const preparation = createHomePreparation();
  preparation.update({ text: 'Objeto', mode: 'pesquisa_precos' });
  await preparation.interpret();
  if (operation === 'local') {
    preparation.updateDraft(draft => ({ ...draft, objeto: changed.objeto }));
    expect(preparation.getSnapshot().termsNeedReview).toBe(true);
    preparation.updateDraft(draft => ({ ...draft, termos_busca: changed.termos_busca }));
  } else await preparation.iterate('Reveja o objeto');
  expect(preparation.getSnapshot().termsNeedReview).toBe(true);
  expect(preparation.getSnapshot().draft.termos_busca).toEqual(changed.termos_busca);
  expect(await preparation.confirm()).toBeNull();
  preparation.setTermsReviewed(true);
  expect(preparation.getSnapshot().termsNeedReview).toBe(false);
});

it('keeps human metadata when a table is imported after text invalidation and a failed turn without a server proposal', async () => {
  const requests = preparationTransport({ turnResults: [
    { proposal, version: 2 }, { error: 'Falha temporária' }, { proposal, version: 5 },
  ] });
  const preparation = createHomePreparation();
  preparation.update({ text: 'Objeto inicial', mode: 'pesquisa_precos' });
  await preparation.interpret();
  preparation.updateDraft(draft => ({ ...draft, objeto: 'Objeto humano', titulo_workspace: 'Título humano' }));
  preparation.update({ text: 'Complemento da necessidade' });
  await preparation.interpret();
  expect(preparation.getSnapshot().error).toBe('Falha temporária');
  const transport = globalThis.fetch;
  vi.stubGlobal('fetch', vi.fn(async (url, options) => {
    const response = await transport(url, options);
    if (String(url).endsWith('/files') && options.body?.get('role') === 'items') {
      const payload = await response.json();
      const sourceId = payload.sources[0].source_id;
      return json({ ...payload, proposal: null, table_items: [{ ...proposal.itens[0],
        item_key: 'imported', descricao: 'Mesa', quantidade: 8, source_refs: [sourceId],
      }] });
    }
    return response;
  }));
  expect(await preparation.setItemTable(new File(['csv'], 'itens.csv'))).toBe(true);
  await preparation.interpret();
  const sent = requests.filter(request => request.url.endsWith('/turns'))[2].body.proposal;
  expect(sent).toMatchObject({ objeto: 'Objeto humano', titulo_workspace: 'Título humano',
    fontes: ['source-1'], itens: [{ item_key: 'imported', quantidade: 8, source_refs: ['source-1'] }] });
});

it('keeps non-table human context while removing a table and then changing text and capability', async () => {
  const source = { source_id: 'table', state: 'ready', name: 'itens.csv' };
  const original = { ...proposal, fontes: ['table'], itens: [{ ...proposal.itens[0], source_refs: ['table'] }] };
  const requests = preparationTransport({ uploadedSources: [source], prepared: original,
    removedSnapshot: { proposal: null, proposal_confirmable: false },
    turnResults: [{ proposal: original, version: 3 }, { proposal: { ...proposal, modo_operacao: 'benchmarking' }, version: 6 }],
  });
  const preparation = createHomePreparation();
  preparation.update({ text: 'Objeto original', mode: 'pesquisa_precos' });
  await preparation.setItemTable(new File(['csv'], 'itens.csv'));
  await preparation.interpret();
  preparation.updateDraft(draft => ({ ...draft, objeto: 'Objeto humano', titulo_workspace: 'Título humano' }));
  expect(await preparation.removeFile(preparation.getSnapshot().files[0].client_id)).toBe(true);
  preparation.update({ text: 'Nova orientação' });
  await preparation.setMode('benchmarking');
  await preparation.interpret();
  const sent = requests.filter(request => request.url.endsWith('/turns'))[1].body.proposal;
  expect(sent).toMatchObject({ modo_operacao: 'benchmarking', objeto: 'Objeto humano', titulo_workspace: 'Título humano',
    fontes: [], itens: [] });
});

it('keeps the pending relation visible but permits reinterpreting Benchmarking without a table', async () => {
  const benchmark = { ...proposal, modo_operacao: 'benchmarking', itens: [], lacunas: ['Relação extensa não estruturada.'] };
  const requests = preparationTransport({ turnResults: [
    { tableRequired: true, version: 2 }, { proposal: benchmark, version: 4 },
  ] });
  const preparation = createHomePreparation();
  preparation.update({ text: 'Relação extensa', mode: 'pesquisa_precos' });
  render(<HomePage preparation={preparation} />);
  fireEvent.click(screen.getByRole('button', { name: 'Criar Workspace' }));
  await screen.findByText(/Importe a tabela para continuar/);
  fireEvent.click(screen.getByRole('radio', { name: 'Benchmarking' }));
  expect(screen.getByText(/Reinterprete sem tabela/)).toBeTruthy();
  fireEvent.click(screen.getByRole('radio', { name: 'Pesquisa de Preços' }));
  expect(screen.getByText(/Importe a tabela para continuar/)).toBeTruthy();
  fireEvent.click(screen.getByRole('radio', { name: 'Benchmarking' }));
  fireEvent.click(screen.getByRole('button', { name: /Tentar interpretar novamente|Atualizar pesquisa/ }));
  await screen.findByRole('heading', { name: /Confirme/ });
  expect(preparation.getSnapshot().tableRequired).toBe(false);
  expect(preparation.getSnapshot().draft.itens).toEqual([]);
  expect(requests.filter(request => request.url.endsWith('/files'))).toHaveLength(0);
});
