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

const proposal = {
  schema_version: 1, modo_operacao: 'pesquisa_precos', titulo_workspace: 'Equipamentos',
  objeto: 'Notebooks para a equipe', fontes: [], termos_busca: ['notebook corporativo'],
  itens: [{ item_key: 'notebook', numero: 1, descricao: 'Notebook corporativo', unidade: 'UN', quantidade: null,
    source_refs: [], incluir_na_pesquisa: true, confirmacao_excepcional: false, base_oficial: null }],
  lacunas: ['Quantidade não informada'], intencao_inicial: null,
};
const snapshot = { preparation_id: 'prep-1', version: 1, state: 'ready', sources: [], proposal: null };
function json(data, status = 200) { return new Response(JSON.stringify(data), { status, headers: { 'Content-Type': 'application/json' } }); }
function preparationTransport({ confirm, prepared = proposal, turnResults = [] } = {}) {
  const requests = [];
  let turnIndex = 0;
  vi.stubGlobal('fetch', vi.fn(async (url, options = {}) => {
    const body = options.body && JSON.parse(options.body);
    requests.push({ url: String(url), ...options, body });
    if (String(url).endsWith('/workspaces')) return json([]);
    if (String(url).endsWith('/entry-preparations')) return json({ ...snapshot, token: 'private-token' }, 201);
    if (String(url).endsWith('/turns')) {
      const result = turnResults[turnIndex++] || { proposal: prepared, version: turnIndex + 1 };
      if (result.error) return json({ detail: result.error }, 503);
      return new Response(
        `event: proposal\r\ndata: ${JSON.stringify({ preparation_id: 'prep-1', version: result.version, proposal: { ...result.proposal, version: result.version } })}\r\n\r\nevent: terminal\r\ndata: ${JSON.stringify({ status: 'completed', version: result.version })}\r\n\r\n`,
        { headers: { 'Content-Type': 'text/event-stream' } });
    }
    if (String(url).endsWith('/proposal')) return json({ ...snapshot, version: 3, proposal: body.proposal });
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

it('edits a Price item through an explicit local editor with save and cancel', async () => {
  preparationTransport();
  render(<HomePage preparation={createHomePreparation()} />);
  await enter();

  expect(screen.getByText('Notebook corporativo')).toBeTruthy();
  fireEvent.click(screen.getByRole('button', { name: 'Editar item 1' }));
  const description = screen.getByRole('textbox', { name: 'Descrição do item 1' });
  expect(description.tagName).toBe('TEXTAREA');
  expect(description.value).toBe('Notebook corporativo');
  expect(description.rows).toBeGreaterThanOrEqual(2);

  fireEvent.change(description, { target: { value: 'Rascunho descartado' } });
  fireEvent.click(screen.getByRole('button', { name: 'Cancelar edição do item 1' }));
  expect(screen.getByText('Notebook corporativo')).toBeTruthy();
  expect(screen.queryByText('Rascunho descartado')).toBeNull();

  fireEvent.click(screen.getByRole('button', { name: 'Editar item 1' }));
  fireEvent.change(screen.getByRole('textbox', { name: 'Descrição do item 1' }), {
    target: { value: 'Notebook corporativo salvo' },
  });
  fireEvent.click(screen.getByRole('button', { name: 'Salvar alterações do item 1' }));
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

it('does not submit an unsaved Price item edit during final confirmation', async () => {
  const requests = preparationTransport();
  const loadWorkspace = vi.fn(async id => useWorkspaceStore.setState({ currentWorkspace: { id } }));
  useWorkspaceStore.setState({ loadWorkspace });
  render(<HomePage preparation={createHomePreparation()} />);
  await enter();

  fireEvent.click(screen.getByRole('button', { name: 'Editar item 1' }));
  fireEvent.change(screen.getByRole('textbox', { name: 'Descrição do item 1' }), {
    target: { value: 'Rascunho que não deve ser confirmado' },
  });
  fireEvent.click(screen.getByRole('button', { name: 'Confirmar pesquisa ampla' }));

  await waitFor(() => expect(loadWorkspace).toHaveBeenCalledWith(81));
  expect(requests.some(request => request.url.endsWith('/proposal'))).toBe(false);
  expect(requests.find(request => request.url.endsWith('/confirm')).body).toEqual({
    expected_version: 2,
    escopo_pesquisa: 'ampla',
  });
});

it('does not submit an unsaved Price item edit when asking the preparation for an adjustment', async () => {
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

  fireEvent.click(screen.getByRole('button', { name: 'Editar item 1' }));
  fireEvent.change(screen.getByRole('textbox', { name: 'Descrição do item 1' }), {
    target: { value: 'Rascunho que não deve ir ao agente' },
  });
  fireEvent.change(screen.getByRole('textbox', { name: 'Pedir um ajuste à preparação (opcional)' }), {
    target: { value: 'Ajuste apenas a especificação' },
  });
  fireEvent.click(screen.getByRole('button', { name: 'Pedir ajuste' }));

  await waitFor(() => expect(screen.getByText('Notebook reinterpretado pelo agente')).toBeTruthy());
  expect(requests.some(request => request.url.endsWith('/proposal'))).toBe(false);
  const turns = requests.filter(request => request.url.endsWith('/turns'));
  expect(turns).toHaveLength(2);
  expect(turns[1].body).toEqual({ expected_version: 2, mensagem: 'Ajuste apenas a especificação' });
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

it('requires text and an explicit task, with an honest text-only first-use state', async () => {
  render(<HomePage preparation={createHomePreparation()} />);
  expect(screen.getByRole('heading', { name: 'Comece uma nova pesquisa' })).toBeTruthy();
  expect(screen.getByRole('textbox', { name: 'Objeto ou necessidade da contratação' }).value).toBe('');
  expect(screen.getByRole('button', { name: 'Criar Workspace' }).disabled).toBe(true);
  expect(screen.getByText(/entrada aceita somente texto/)).toBeTruthy();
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
  fireEvent.change(screen.getByRole('textbox', { name: 'Pedir um ajuste à preparação (opcional)' }), { target: { value: 'Inclua a memória maior' } });
  fireEvent.click(screen.getByRole('button', { name: 'Pedir ajuste' }));
  await waitFor(() => expect(screen.getByText('Notebook corporativo revisado')).toBeTruthy());
  const turns = requests.filter(request => request.url.endsWith('/turns'));
  expect(turns).toHaveLength(2);
  expect(turns[1].body).toEqual({ expected_version: 2, mensagem: 'Inclua a memória maior' });
});

it('returns to entry without rendering a stale proposal when re-interpretation fails', async () => {
  const requests = preparationTransport({ turnResults: [
    { proposal, version: 2 },
    { error: 'Falha temporária da interpretação' },
  ] });
  render(<HomePage preparation={createHomePreparation()} />);
  await enter();
  fireEvent.click(screen.getByRole('button', { name: 'Editar entrada' }));
  fireEvent.change(screen.getByRole('textbox', { name: 'Objeto ou necessidade da contratação' }), { target: { value: 'Notebooks atualizados para a equipe' } });
  fireEvent.click(screen.getByRole('button', { name: 'Reinterpretar entrada' }));
  expect(await screen.findByText('Falha temporária da interpretação')).toBeTruthy();
  expect(screen.getByRole('textbox', { name: 'Objeto ou necessidade da contratação' }).value).toBe('Notebooks atualizados para a equipe');
  expect(screen.queryByRole('heading', { name: 'Confirme a pesquisa de preços' })).toBeNull();
  expect(requests.filter(request => request.url.endsWith('/turns'))).toHaveLength(2);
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
  const officialRow = screen.getByText('SINAPI 100015').closest('tr');
  fireEvent.click(within(officialRow).getByRole('button', { name: 'Incluir na cesta' }));
  let dialog = screen.getByRole('alertdialog', { name: 'Incluir item fora da pesquisa?' });
  expect(within(dialog).getByText(/art\. 23, § 2º da Lei nº 14\.133\/2021/)).toBeTruthy();
  fireEvent.keyDown(dialog, { key: 'Escape' });
  expect(dialog.dataset.phase).toBe('exiting');
  await waitFor(() => expect(screen.queryByRole('alertdialog')).toBeNull());
  expect(within(officialRow).getByText('Fora da pesquisa')).toBeTruthy();
  fireEvent.click(within(officialRow).getByRole('button', { name: 'Incluir na cesta' }));
  dialog = screen.getByRole('alertdialog', { name: 'Incluir item fora da pesquisa?' });
  fireEvent.click(within(dialog).getByRole('button', { name: 'Incluir na cesta' }));
  await waitFor(() => expect(screen.queryByRole('alertdialog')).toBeNull());
  fireEvent.click(screen.getByRole('button', { name: 'Avaliar economicidade' }));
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

  const officialRow = screen.getByText('SINAPI 100015').closest('tr');
  fireEvent.click(within(officialRow).getByRole('button', { name: 'Incluir na cesta' }));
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

  const officialRow = screen.getByText('SINAPI 100015').closest('tr');
  fireEvent.click(within(officialRow).getByRole('button', { name: 'Incluir na cesta' }));
  const dialog = screen.getByRole('alertdialog', { name: 'Incluir item fora da pesquisa?' });
  fireEvent.click(within(dialog).getByRole('button', { name: 'Manter fora da cesta' }));

  expect(screen.queryByRole('alertdialog')).toBeNull();
  expect(within(officialRow).getByText('Fora da pesquisa')).toBeTruthy();
});

it('does not enable file upload in the text-only Home flow', () => {
  render(<HomePage preparation={createHomePreparation()} />);
  expect(document.querySelector('input[type="file"]')).toBeNull();
  expect(screen.getByText(/entrada aceita somente texto/)).toBeTruthy();
});
