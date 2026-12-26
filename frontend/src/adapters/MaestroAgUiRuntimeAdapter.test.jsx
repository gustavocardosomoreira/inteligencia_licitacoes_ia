// @vitest-environment jsdom
import React from 'react';
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { useAgUiInterrupts } from '@assistant-ui/react-ag-ui';
import { MaestroWorkspaceRuntimes } from '../components/MaestroWorkspaceRuntimes';
import ChatComposer from '../components/ChatComposer';
import { CandidateQueue } from '../components/CandidateQueue';
import navigationParameters from './interfaceNavegar.schema.json';
import { AgentChatWindow } from '../components/AgentChatWindow';
import { WorkspaceReferentialDialog } from '../components/workspace-shell/WorkspaceReferentialDialog';
import { useReferentialEditStore } from '../store/referentialEditStore';
import { useWorkspaceStore } from '../store/workspaceStore';

const original = useWorkspaceStore.getState();
const text = (message) => message.content.filter(part => part.type === 'text').map(part => part.text).join('');
const json = value => new Response(JSON.stringify(value), { headers: { 'Content-Type': 'application/json' } });

function transport({ beforeCatalog, beforeHistory, beforeCreate, beforeFetch, cancelledHistory = [] } = {}) {
  const runs = [];
  const cancels = [];
  const creates = [];
  const fetch = vi.fn(async (url, options = {}) => {
    const path = new URL(url, 'http://maestro.test').pathname.replace(/^\/api/, '');
    const conversation = path.match(/conversations\/([^/]+)/)?.[1];
    if (path.endsWith('/conversations')) {
      if (options.method === 'POST') {
        const id = creates.length ? `new-conversation-${creates.length + 1}` : 'new-conversation';
        creates.push(id);
        await beforeCreate;
        return json({ id, title: 'Nova Conversa' });
      }
      await beforeCatalog;
      return json([{ id: 'a', title: 'A' }, { id: 'b', title: 'B' }]);
    }
    if (path.endsWith('/agui/history')) {
      await beforeHistory;
      return json({ threadId: conversation, messages: cancels.length ? cancelledHistory : [], running: false });
    }
    if (path.endsWith('/cancel')) {
      cancels.push(path);
      return json({ cancelled: true });
    }
    if (path.endsWith('/agui/run')) {
      const body = JSON.parse(options.body);
      let controller;
      const stream = new ReadableStream({ start(c) { controller = c; } });
      const run = {
        body, conversation, cancelled: false,
        emit(event) { controller.enqueue(new TextEncoder().encode('data: ' + JSON.stringify(event) + '\n\n')); },
        finish(outcome) { this.emit({ type: 'RUN_FINISHED', threadId: body.threadId, runId: body.runId, outcome }); controller.close(); },
      };
      options.signal?.addEventListener('abort', () => {
        run.cancelled = true;
        controller.error(new DOMException('Aborted', 'AbortError'));
      }, { once: true });
      runs.push(run);
      run.emit({ type: 'RUN_STARTED', threadId: body.threadId, runId: body.runId });
      return new Response(stream, { headers: { 'Content-Type': 'text/event-stream' } });
    }
    if (conversation && path.endsWith('/' + conversation)) {
      await beforeFetch;
      return json({ id: conversation, title: conversation });
    }
    throw new Error('Unexpected request: ' + path);
  });
  return { fetch, runs, cancels, creates };
}

function NativeInterrupts() {
  const interrupts = useAgUiInterrupts();
  return <output data-testid="native-interrupts">{interrupts.map(i => i.id).join(',')}</output>;
}

function mount({ withComposer = false, withBrowser = false, withReferential = false } = {}) {
  let adapter;
  render(<MaestroWorkspaceRuntimes workspaceId="ws" apiBase="http://maestro.test">
    {current => { adapter = current; return withReferential ? <WorkspaceReferentialDialog workspace={{ id: 'ws', nome: 'Pesquisa', active_referential_revision: 'rev-1' }} onClose={() => {}} /> : withBrowser ? <CandidateQueue /> : withComposer ? <><ChatComposer handleSendMessage={current.onNewMessage} isRunning={current.isRunning} /><NativeInterrupts /></> : null; }}
  </MaestroWorkspaceRuntimes>);
  return () => adapter;
}

beforeEach(() => useWorkspaceStore.setState({ ...original, currentWorkspace: { id: 'ws' },
  activeThreadId: 'a', threads: [{ id: 'a', activity: [], turns: [] }],
  conversationsLoadedForWorkspace: null, showThinking: false }));
afterEach(() => { cleanup(); vi.unstubAllGlobals(); useWorkspaceStore.setState(original, true); });

describe('Maestro native AG-UI bridge', () => {
  it('admits a programmatic send before catalog and history load, with captured references', async () => {
    let releaseCatalog, releaseHistory;
    const http = transport({ beforeCatalog: new Promise(r => { releaseCatalog = r; }),
      beforeHistory: new Promise(r => { releaseHistory = r; }) });
    vi.stubGlobal('fetch', http.fetch);
    const current = mount();
    const ids = [4];
    let sending;
    act(() => { sending = current().onNewMessage({ text: 'Early A', candidateIds: ids }); });
    ids.push(99);
    await act(async () => { releaseCatalog(); });
    expect(http.runs).toHaveLength(0);
    await act(async () => { releaseHistory(); });
    await waitFor(() => expect(http.runs).toHaveLength(1));
    await sending;
    expect(http.runs[0].body).toMatchObject({ threadId: 'a', forwardedProps: { runConfig: { candidate_ids: [4] } } });
    expect(http.fetch.mock.calls.map(([url]) => String(url))).not.toEqual(expect.arrayContaining([expect.stringMatching(/\/(chat|queue|activity)(\/|\?|$)/)]));
    await act(async () => http.runs[0].finish());
  });
  it('renders the actual checkpoint dialog and resumes the native question without a new user message', async () => {
    const http = transport();
    vi.stubGlobal('fetch', http.fetch);
    render(<AgentChatWindow />);
    fireEvent.click(screen.getByTestId('resting-chat-pill'));
    await waitFor(() => expect(http.fetch.mock.calls.some(([url]) => String(url).includes('/agui/history'))).toBe(true));
    const composer = await screen.findByTestId('chat-composer-input', {}, { timeout: 10000 });
    expect(screen.getByTestId('active-chat-window').dataset.maestroUi).toBe('assistant');
    fireEvent.change(composer, { target: { value: 'Ask me' } });
    await waitFor(() => expect(screen.getByTestId('chat-send').disabled).toBe(false));
    fireEvent.click(screen.getByTestId('chat-send'));
    await waitFor(() => expect(http.runs).toHaveLength(1));
    await act(async () => http.runs[0].finish({ type: 'interrupt', interrupts: [{
      id: 'question-1', reason: 'ask_question', message: 'Qual caminho?',
      metadata: { questions: [{ question: 'Qual caminho?', is_multi_select: false, options: [{ id: 'a', text: 'Alpha' }, { id: 'b', text: 'Beta' }] }] },
    }] }));
    await screen.findByRole('dialog');
    fireEvent.click(screen.getByRole('radio', { name: 'Beta' }));
    fireEvent.click(screen.getByRole('button', { name: 'Confirmar Decisão' }));
    await waitFor(() => expect(http.runs).toHaveLength(2));
    expect(http.runs[1].body.resume).toEqual([{ interruptId: 'question-1', status: 'resolved', payload: { responses: [{ selected_option_ids: ['b'] }] } }]);
    expect(http.runs[1].body.messages.filter(m => m.role === 'user').map(m => m.content)).toEqual(['Ask me']);
    await act(async () => http.runs[1].finish());
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
  }, 15000);

  it('keeps private reasoning silent and keeps public turn activity behind one persistent disclosure', async () => {
    let releaseHistory;
    const http = transport({ beforeHistory: new Promise(resolve => { releaseHistory = resolve; }) });
    vi.stubGlobal('fetch', http.fetch);
    render(<AgentChatWindow />);
    fireEvent.click(screen.getByTestId('resting-chat-pill'));
    await waitFor(() => expect(http.fetch.mock.calls.some(([url]) => String(url).includes('/agui/history'))).toBe(true));
    await act(async () => { releaseHistory(); });
    const composer = await screen.findByTestId('chat-composer-input', {}, { timeout: 10000 });
    fireEvent.change(composer, { target: { value: 'Teste de visibilidade' } });
    await waitFor(() => expect(screen.getByTestId('chat-send').disabled).toBe(false));
    fireEvent.click(screen.getByTestId('chat-send'));
    await waitFor(() => expect(http.runs).toHaveLength(1));

    await act(async () => {
      const run = http.runs[0];
      run.emit({ type: 'TEXT_MESSAGE_START', messageId: 'speech-a', role: 'assistant' });
      run.emit({ type: 'TEXT_MESSAGE_CONTENT', messageId: 'speech-a', delta: 'Primeira fala do turno.' });
      run.emit({ type: 'TEXT_MESSAGE_END', messageId: 'speech-a' });
      run.emit({ type: 'REASONING_MESSAGE_START', messageId: 'reasoning-a', role: 'reasoning' });
      run.emit({ type: 'REASONING_MESSAGE_CONTENT', messageId: 'reasoning-a', delta: 'COT SECRETO A' });
    });

    const activitySelector = '[data-slot="run-activity"]';
    const liveTrigger = await screen.findByRole('button', { name: 'Trabalhando' });
    expect(screen.queryByText('Primeira fala do turno.')).toBeNull();
    fireEvent.click(liveTrigger);
    expect(await within(liveTrigger.closest(activitySelector)).findByText('Primeira fala do turno.')).toBeDefined();
    expect(screen.queryByText('Pensando…')).toBeNull();
    expect(screen.queryByText(/COT SECRETO/)).toBeNull();

    await act(async () => {
      const run = http.runs[0];
      run.emit({ type: 'REASONING_MESSAGE_END', messageId: 'reasoning-a' });
      run.emit({ type: 'TEXT_MESSAGE_START', messageId: 'speech-b', role: 'assistant' });
      run.emit({ type: 'TEXT_MESSAGE_CONTENT', messageId: 'speech-b', delta: 'Segunda fala do turno.' });
      run.emit({ type: 'TEXT_MESSAGE_END', messageId: 'speech-b' });
      run.emit({ type: 'REASONING_MESSAGE_START', messageId: 'reasoning-b', role: 'reasoning' });
      run.emit({ type: 'REASONING_MESSAGE_CONTENT', messageId: 'reasoning-b', delta: 'COT SECRETO B' });
    });

    const currentTrigger = screen.getByRole('button', { name: 'Trabalhando' });
    expect(currentTrigger.getAttribute('aria-expanded')).toBe('true');
    expect(await within(currentTrigger.closest(activitySelector)).findByText('Segunda fala do turno.')).toBeDefined();
    expect(screen.queryByText(/COT SECRETO/)).toBeNull();
    expect(document.querySelectorAll(activitySelector)).toHaveLength(1);

    await act(async () => {
      const run = http.runs[0];
      run.emit({ type: 'REASONING_MESSAGE_END', messageId: 'reasoning-b' });
      run.emit({ type: 'TEXT_MESSAGE_START', messageId: 'speech-final', role: 'assistant' });
      run.emit({ type: 'TEXT_MESSAGE_CONTENT', messageId: 'speech-final', delta: 'Resposta final preservada.' });
      run.emit({ type: 'TEXT_MESSAGE_END', messageId: 'speech-final' });
      run.finish();
    });

    await waitFor(() => expect(screen.getByText('Resposta final preservada.')).toBeDefined());
    await waitFor(() => expect(screen.queryByText('Primeira fala do turno.')).toBeNull());
    expect(screen.queryByText('Segunda fala do turno.')).toBeNull();
    expect(screen.queryByText(/COT SECRETO/)).toBeNull();
    const activity = document.querySelector(activitySelector);
    expect(activity).toBeDefined();
    const trigger = within(activity).getByRole('button', { name: /Trabalhou por/ });
    fireEvent.click(trigger);
    expect(await screen.findByText('Primeira fala do turno.')).toBeDefined();
    expect(screen.getByText('Segunda fala do turno.')).toBeDefined();
    expect(screen.queryByText(/COT SECRETO/)).toBeNull();
  }, 15000);

  it('initializes a real conversation before sending from a new thread', async () => {
    const http = transport();
    vi.stubGlobal('fetch', http.fetch);
    const current = mount();
    await waitFor(() => expect(current().runtime.thread.getState().isSendDisabled).toBe(false));
    await act(async () => {
      await current().prepareNewThread();
    });
    await waitFor(() => expect(current().runtime.threads.mainItem.getState().remoteId).toBe('new-conversation'));
    await waitFor(() => expect(current().runtime.thread.getState().isSendDisabled).toBe(false));
    await act(async () => { await current().onNewMessage('First instruction'); });
    await waitFor(() => expect(http.runs).toHaveLength(1));
    expect(http.runs[0].body.threadId).toBe('new-conversation');
    await act(async () => http.runs[0].finish());
  });
  it('binds a programmatic send immediately after new-conversation intent to the new thread', async () => {
    let releaseCreate;
    const http = transport({ beforeCreate: new Promise(resolve => { releaseCreate = resolve; }) });
    vi.stubGlobal('fetch', http.fetch);
    const current = mount();
    await waitFor(() => expect(current().runtime.thread.getState().isSendDisabled).toBe(false));
    const ids = [9];
    let sending;
    act(() => {
      current().prepareNewThread();
      sending = current().onNewMessage({ text: 'New immediately', candidateIds: ids });
    });
    ids.push(99);
    await waitFor(() => expect(http.fetch.mock.calls.some(([url, options]) => String(url).endsWith('/conversations') && options?.method === 'POST')).toBe(true));
    expect(http.runs).toHaveLength(0);
    await act(async () => releaseCreate());
    await waitFor(() => expect(http.runs).toHaveLength(1));
    expect(await sending).toBe(true);
    expect(http.runs[0].body).toMatchObject({ threadId: 'new-conversation', forwardedProps: { runConfig: { candidate_ids: [9] } } });
    await act(async () => {
      const run = http.runs[0];
      run.emit({ type: 'TEXT_MESSAGE_START', messageId: 'new-answer', role: 'assistant' });
      run.emit({ type: 'TEXT_MESSAGE_CONTENT', messageId: 'new-answer', delta: 'Visible new reply' });
      run.emit({ type: 'TEXT_MESSAGE_END', messageId: 'new-answer' });
      run.finish();
    });
    expect(http.creates).toEqual(['new-conversation']);
    expect(useWorkspaceStore.getState().activeThreadId).toBe(http.runs[0].body.threadId);
    expect(current().runtime.threads.mainItem.getState().remoteId).toBe(http.runs[0].body.threadId);
    expect(current().runtime.thread.getState().messages.map(text)).toContain('Visible new reply');
  });
  it('does not create a conversation while the persisted selection is still loading', async () => {
    let releaseFetch;
    const http = transport({ beforeFetch: new Promise(resolve => { releaseFetch = resolve; }) });
    vi.stubGlobal('fetch', http.fetch);
    const current = mount();
    await act(async () => { await current().runtime.threads.getLoadThreadsPromise(); });
    expect(http.creates).toEqual([]);
    await act(async () => releaseFetch());
    await waitFor(() => expect(current().runtime.threads.mainItem.getState().remoteId).toBe('a'));
    await waitFor(() => expect(current().runtime.thread.getState().isSendDisabled).toBe(false));
    expect(http.creates).toEqual([]);
    let sending;
    act(() => {
      current().prepareNewThread();
      sending = current().onNewMessage('First instruction in new conversation');
    });
    await act(async () => expect(await sending).toBe(true));
    await waitFor(() => expect(http.runs).toHaveLength(1));
    expect(http.creates).toEqual(['new-conversation']);
    expect(http.runs[0].body.threadId).toBe('new-conversation');
    expect(current().runtime.threads.mainItem.getState().remoteId).toBe('new-conversation');
    expect(http.fetch.mock.calls.filter(([url]) => String(url).endsWith('/new-conversation/agui/history'))).toHaveLength(1);
    await act(async () => http.runs[0].finish());
  });
  it('does not retain a completed new-thread initialization when another thread is selected', async () => {
    const http = transport();
    vi.stubGlobal('fetch', http.fetch);
    const current = mount();
    await waitFor(() => expect(current().runtime.thread.getState().isSendDisabled).toBe(false));
    await act(async () => { await current().prepareNewThread(); });
    await act(async () => { await current().runtime.threads.switchToThread('b'); });
    await waitFor(() => expect(current().runtime.thread.getState().isSendDisabled).toBe(false));
    await act(async () => { await current().onNewMessage('B after creating a draft'); });
    await waitFor(() => expect(http.runs).toHaveLength(1));
    expect(http.runs[0].body.threadId).toBe('b');
    await act(async () => http.runs[0].finish());
  });
  it('resumes a frontend tool result as a tool message, not a question response', async () => {
    const http = transport();
    vi.stubGlobal('fetch', http.fetch);
    const current = mount();
    await waitFor(() => expect(current().runtime.thread.getState().isSendDisabled).toBe(false));
    await act(async () => { await current().onNewMessage('Use client tool'); });
    await waitFor(() => expect(http.runs).toHaveLength(1));
    await act(async () => {
      http.runs[0].emit({ type: 'TOOL_CALL_START', toolCallId: 'client-tool', toolCallName: 'client_lookup' });
      http.runs[0].emit({ type: 'TOOL_CALL_ARGS', toolCallId: 'client-tool', delta: '{}' });
      http.runs[0].emit({ type: 'TOOL_CALL_END', toolCallId: 'client-tool' });
      http.runs[0].finish({ type: 'success', pendingToolCallIds: ['client-tool'] });
    });
    const thread = current().runtime.thread;
    const message = () => thread.getState().messages.find(m => m.content.some(p => p.toolCallId === 'client-tool'));
    await waitFor(() => expect(message()).toBeDefined());
    await act(async () => thread.getMessageById(message().id).getMessagePartByToolCallId('client-tool').addToolResult({ found: true }));
    await waitFor(() => expect(http.runs).toHaveLength(2));
    expect(http.runs[1].body.resume ?? []).toEqual([]);
    expect(http.runs[1].body.messages).toEqual(expect.arrayContaining([expect.objectContaining({ role: 'tool', toolCallId: 'client-tool' })]));
    await act(async () => http.runs[1].finish());
  });
  it('executes interface_navegar through the native frontend tool and resumes with its canonical result', async () => {
    const http = transport();
    useWorkspaceStore.setState({ activeTab: 'workspace', hydrationLifecycle: 'idle_complete',
      browserView: 'editais', browserTotals: { editais: 1, atas: 0, filtered: 1 },
      candidates: [{ id: 7, title: 'Elevadores' }] });
    vi.stubGlobal('fetch', async (url, options) => {
      if (String(url).includes('/browser?')) return json({ rows: [{ candidate_id: 7, title: 'Elevadores' }],
        offset: 0, total: 1, total_candidates: 1, total_atas: 0 });
      return http.fetch(url, options);
    });
    const current = mount({ withBrowser: true });
    await waitFor(() => expect(current().runtime.thread.getState().isSendDisabled).toBe(false));
    await act(async () => { await current().onNewMessage('Restaurar acervo'); });
    await waitFor(() => expect(http.runs).toHaveLength(1));
    expect(http.runs[0].body.tools).toEqual(expect.arrayContaining([
      expect.objectContaining({ name: 'interface_navegar', parameters: navigationParameters }),
    ]));
    await act(async () => {
      http.runs[0].emit({ type: 'TOOL_CALL_START', toolCallId: 'navigate-1', toolCallName: 'interface_navegar' });
      http.runs[0].emit({ type: 'TOOL_CALL_ARGS', toolCallId: 'navigate-1',
        delta: JSON.stringify({ destino: { acao: 'restaurar_acervo' } }) });
      http.runs[0].emit({ type: 'TOOL_CALL_END', toolCallId: 'navigate-1' });
      http.runs[0].finish({ type: 'success', pendingToolCallIds: ['navigate-1'] });
    });
    await waitFor(() => expect(http.runs).toHaveLength(2));
    const messages = http.runs[1].body.messages;
    expect(messages.filter(message => message.role === 'user')).toHaveLength(1);
    const result = messages.find(message => message.role === 'tool' && message.toolCallId === 'navigate-1');
    expect(JSON.parse(result.content)).toMatchObject({ estado: 'sucesso', dados: { entrega: 'aplicada' },
      impedimentos: [], recibo: null });
    expect(screen.getByText('Elevadores')).toBeTruthy();
    await act(async () => http.runs[1].finish());
  });
  it.each([false, true])('parks a native referential proposal and resumes the same call with the confirmation receipt (structured=%s)', async (structured) => {
    const http = transport();
    const commands = [];
    const originalItem = { item_key: 'stable-native', numero: '1', descricao: 'Água', unidade: 'GL', quantidade: 2,
      incluir_na_pesquisa: true, source_refs: ['source-a'], base_oficial: null, confirmacao_excepcional: false };
    const editedItem = { item_key: 'stable-native', numero: '1', descricao: 'Água', unidade: 'GL', quantidade: 4 };
    const hiddenItem = { item_key: 'hidden-native', numero: '2', descricao: 'Item oculto', unidade: 'UN',
      quantidade: 1, pesquisar: false, source_refs: ['source-b'] };
    const reference = { itens: [originalItem, hiddenItem], source_hashes: { 'source-a': 'hash-a', 'source-b': 'hash-b' }, selected_source_ids: ['source-a'] };
    useReferentialEditStore.getState().cancel('ws');
    useWorkspaceStore.setState({ activeTab: 'workspace', isLoadingWorkspace: false,
      currentWorkspace: { id: 'ws', active_referential_revision: 'rev-1' } });
    vi.stubGlobal('fetch', async (url, options) => {
      if (String(url).endsWith('/referential-edit')) return json({ base_revision: 'rev-1', descricao_necessidade: 'Objeto original',
        criterios: { objeto: 'Objeto original', ...(structured ? { entry_reference: reference } : {}) }, projection_conflict: false });
      if (String(url).endsWith('/referential-edit/sources')) return json({ referential_revision: 'rev-1', sources: [
        { source_id: 'source-a', name: 'TR.pdf', selected: true }, { source_id: 'source-b', name: 'ETP.pdf', selected: false },
      ] });
      if (String(url).endsWith('/entry-reference')) return json({ workspace_id: 'ws', referential_revision: 'rev-1',
        objeto: 'Objeto original', entry_reference: { itens: [] }, sources: [] });
      if (String(url).endsWith('/referential-revisions/confirm')) {
        commands.push(JSON.parse(options.body));
        return json({ revision_id: 'rev-2', changed: true });
      }
      return http.fetch(url, options);
    });
    const current = mount({ withReferential: true });
    await waitFor(() => expect(current().runtime.thread.getState().isSendDisabled).toBe(false));
    await act(async () => { await current().onNewMessage('Altere o objeto'); });
    await waitFor(() => expect(http.runs).toHaveLength(1));
    expect(http.runs[0].body.tools).toEqual(expect.arrayContaining([
      expect.objectContaining({ name: 'interface_navegar', parameters: navigationParameters }),
    ]));
    await act(async () => {
      const run = http.runs[0];
      run.emit({ type: 'TOOL_CALL_START', toolCallId: 'referential-1', toolCallName: 'interface_navegar' });
      run.emit({ type: 'TOOL_CALL_ARGS', toolCallId: 'referential-1', delta: JSON.stringify({ destino: {
        acao: 'propor_revisao_referencial', base_revision: 'rev-1', descricao_necessidade: 'Objeto revisado',
        ...(structured ? { itens: [editedItem], selected_source_ids: ['source-b'] } : {}),
      } }) });
      run.emit({ type: 'TOOL_CALL_END', toolCallId: 'referential-1' });
      run.finish({ type: 'success', pendingToolCallIds: ['referential-1'] });
    });
    await screen.findByRole('region', { name: 'Objeto / necessidade — alterações' });
    if (structured) {
      const sources = await screen.findByRole('region', { name: 'Alterações das fontes referenciais' });
      expect(sources.querySelector('del')?.textContent).toBe('TR.pdf');
      expect(sources.querySelector('ins')?.textContent).toBe('ETP.pdf');
      await waitFor(() => {
        const quantity = screen.getByRole('grid', { name: 'Itens editáveis do referencial' }).querySelector('[data-id="stable-native"] [data-field="quantidade"]');
        expect(quantity?.querySelector('del')?.textContent).toBe('2');
        expect(quantity?.querySelector('ins')?.textContent).toBe('4');
      });
    }
    expect(http.runs).toHaveLength(1);
    expect(commands).toHaveLength(0);
    fireEvent.click(screen.getByRole('button', { name: 'Confirmar' }));
    await waitFor(() => expect(http.runs).toHaveLength(2));
    const messages = http.runs[1].body.messages;
    expect(http.runs[1].conversation).toBe('a');
    expect(messages.filter(message => message.role === 'user')).toHaveLength(1);
    const message = messages.find(message => message.role === 'tool' && message.toolCallId === 'referential-1');
    expect(JSON.parse(message.content)).toMatchObject({ estado: 'sucesso', dados: { entrega: 'aplicada',
      resultado_revisao: 'confirmada', revisao_confirmada: { revision_id: 'rev-2', changed: true } } });
    expect(commands).toHaveLength(1);
    if (structured) expect(commands[0].criterios.entry_reference).toEqual({ ...reference,
      itens: [{ ...originalItem, quantidade: 4 }, hiddenItem], selected_source_ids: ['source-b'] });
    await act(async () => http.runs[1].finish());
  });
  it('materializes native AG-UI subagents as nested assistant-ui messages', async () => {
    const http = transport();
    vi.stubGlobal('fetch', http.fetch);
    const current = mount();
    await waitFor(() => expect(current().runtime.thread.getState().isSendDisabled).toBe(false));
    await act(async () => { await current().onNewMessage('Delegue a análise'); });
    await waitFor(() => expect(http.runs).toHaveLength(1));

    await act(async () => {
      const run = http.runs[0];
      run.emit({ type: 'TOOL_CALL_START', toolCallId: 'invoke-child', toolCallName: 'invoke_subagent' });
      run.emit({ type: 'TOOL_CALL_ARGS', toolCallId: 'invoke-child', delta: '{}' });
      run.emit({ type: 'TOOL_CALL_END', toolCallId: 'invoke-child' });
      run.emit({
        type: 'SUBAGENT_STARTED',
        subagentRunId: 'native-child-run',
        name: 'Analista documental',
        description: 'Confere o edital',
        parentToolCallId: 'invoke-child',
      });
      run.emit({
        type: 'TEXT_MESSAGE_START', messageId: 'child-answer', role: 'assistant',
        subagentRunId: 'native-child-run',
      });
      run.emit({
        type: 'TEXT_MESSAGE_CONTENT', messageId: 'child-answer', delta: 'Resultado do subagente',
        subagentRunId: 'native-child-run',
      });
      run.emit({ type: 'TEXT_MESSAGE_END', messageId: 'child-answer', subagentRunId: 'native-child-run' });
      run.emit({ type: 'SUBAGENT_FINISHED', subagentRunId: 'native-child-run', result: { ok: true } });
      run.emit({ type: 'TOOL_CALL_RESULT', toolCallId: 'invoke-child', content: 'Delegação concluída' });
      run.finish();
    });

    const parentPart = current().runtime.thread.getState().messages
      .flatMap(message => message.content)
      .find(part => part.type === 'tool-call' && part.toolCallId === 'invoke-child');
    expect(parentPart?.messages).toHaveLength(1);
    expect(parentPart.messages[0]).toMatchObject({
      id: 'native-child-run',
      role: 'assistant',
      metadata: {
        custom: {
          agui: {
            name: 'Analista documental',
            description: 'Confere o edital',
            result: { ok: true },
          },
        },
      },
    });
    expect(text(parentPart.messages[0])).toBe('Resultado do subagente');
  });
  it('isolates active streams, messages and immutable queued context across thread switching', async () => {
    const http = transport();
    vi.stubGlobal('fetch', http.fetch);
    const current = mount();
    await waitFor(() => expect(current().runtime.thread.getState().isSendDisabled).toBe(false));
    await act(async () => { await current().onNewMessage('A'); });
    await waitFor(() => expect(http.runs).toHaveLength(1));
    const a = http.runs[0];
    await act(async () => {
      a.emit({ type: 'TEXT_MESSAGE_START', messageId: 'answer-a', role: 'assistant' });
      a.emit({ type: 'TEXT_MESSAGE_CONTENT', messageId: 'answer-a', delta: 'partial A' });
    });
    await waitFor(() => expect(current().runtime.thread.getState().messages.map(text)).toContain('partial A'));
    const ids = [4, 7];
    await act(async () => { await current().onNewMessage({ text: 'queued A', candidateIds: ids, investigationId: 42 }); });
    ids.push(99);
    useWorkspaceStore.setState({ showThinking: false });
    await act(async () => { await current().runtime.threads.switchToThread('b'); });
    await waitFor(() => expect(current().runtime.thread.getState().isSendDisabled).toBe(false));
    await act(async () => { await current().onNewMessage({ text: 'B', candidateIds: [8] }); });
    await waitFor(() => expect(http.runs).toHaveLength(2));
    expect(http.runs[1].body.threadId).toBe('b');
    expect(http.runs[1].body.messages.map(m => m.content)).not.toContain('A');
    expect(a.cancelled).toBe(false);
    expect(http.cancels).toEqual([]);
    await act(async () => { http.runs[1].finish(); await current().runtime.threads.switchToThread('a'); });
    await waitFor(() => expect(current().runtime.thread.getState().messages.map(text)).toContain('partial A'));
    await act(async () => { a.emit({ type: 'TEXT_MESSAGE_END', messageId: 'answer-a' }); a.finish(); });
    await waitFor(() => expect(http.runs).toHaveLength(3));
    expect(http.runs[2].body).toMatchObject({ threadId: 'a', forwardedProps: { runConfig: {
      workspace_id: 'ws', conversation_id: 'a', candidate_ids: [4, 7], investigation_id: 42,
      client_message_id: expect.any(String),
    } } });
    await act(async () => http.runs[2].finish());
  });
  it('cancels A and keeps B paused until a later send C, then runs B before C', async () => {
    const http = transport();
    vi.stubGlobal('fetch', http.fetch);
    const current = mount({ withComposer: true });
    await waitFor(() => expect(current().runtime.thread.getState().isSendDisabled).toBe(false));
    await act(async () => { await current().onNewMessage('A'); });
    await waitFor(() => expect(http.runs).toHaveLength(1));
    await act(async () => { await current().onNewMessage('B'); });
    await waitFor(() => expect(current().runtime.thread.composer.getState().queue).toHaveLength(1));
    expect(screen.getByLabelText('Mensagens pendentes').textContent).toContain('B');
    await act(async () => { await current().cancelTurn(); });
    await waitFor(() => expect(http.runs[0].cancelled).toBe(true));
    expect(http.cancels).toEqual([`/workspace/ws/conversations/a/agui/runs/${http.runs[0].body.runId}/cancel`]);
    expect(http.runs).toHaveLength(1);
    expect(current().runtime.thread.composer.getState().queue).toHaveLength(1);
    await act(async () => { await current().onNewMessage('C'); });
    await waitFor(() => expect(http.runs).toHaveLength(2));
    expect(http.runs[1].body.messages.filter(m => m.role === 'user').at(-1).content).toBe('B');
    await act(async () => http.runs[1].finish());
    await waitFor(() => expect(http.runs).toHaveLength(3));
    expect(http.runs[2].body.messages.filter(m => m.role === 'user').at(-1).content).toBe('C');
    await act(async () => http.runs[2].finish());
  });
  it('cancels a parked HITL run without draining its queued message', async () => {
    const http = transport({ cancelledHistory: [
      { id: 'durable-a', role: 'user', content: 'A' },
      { id: 'durable-answer', role: 'assistant', content: 'Saved partial answer' },
    ] });
    vi.stubGlobal('fetch', http.fetch);
    const current = mount({ withComposer: true });
    await waitFor(() => expect(current().runtime.thread.getState().isSendDisabled).toBe(false));
    await act(async () => { await current().onNewMessage('A'); });
    await waitFor(() => expect(http.runs).toHaveLength(1));
    await act(async () => { await current().onNewMessage('B'); });
    await waitFor(() => expect(current().runtime.thread.composer.getState().queue).toHaveLength(1));
    await act(async () => http.runs[0].finish({
      type: 'interrupt',
      interrupts: [{
        id: 'question-parked',
        reason: 'ask_question',
        message: 'Continuar?',
        metadata: { questions: [{ question: 'Continuar?', is_multi_select: false, options: [{ id: 'yes', text: 'Sim' }] }] },
      }],
    }));
    await waitFor(() => expect(current().runtime.thread.getState().isRunning).toBe(false));
    await waitFor(() => expect(screen.getByTestId('native-interrupts').textContent).toBe('question-parked'));
    const threadId = current().runtime.threads.mainItem.getState().id;
    const queued = current().runtime.thread.composer.getState().queue;

    await act(async () => { await current().cancelTurn(); });
    await act(async () => { await new Promise(resolve => setTimeout(resolve, 0)); });

    expect(http.cancels).toEqual([`/workspace/ws/conversations/a/agui/runs/${http.runs[0].body.runId}/cancel`]);
    expect(screen.getByTestId('native-interrupts').textContent).toBe('');
    expect(current().runtime.thread.getState().messages.map(text)).toContain('Saved partial answer');
    expect(current().runtime.threads.mainItem.getState().id).toBe(threadId);
    expect(http.runs).toHaveLength(1);
    expect(current().runtime.thread.composer.getState().queue).toEqual(queued);
    expect(screen.getByLabelText('Mensagens pendentes').textContent).toContain('B');
    await act(async () => { await current().onNewMessage('C'); });
    await waitFor(() => expect(http.runs).toHaveLength(2));
    expect(http.runs[1].body.messages.filter(m => m.role === 'user').at(-1).content).toBe('B');
    await act(async () => http.runs[1].finish());
    await waitFor(() => expect(http.runs).toHaveLength(3));
    expect(http.runs[2].body.messages.filter(m => m.role === 'user').at(-1).content).toBe('C');
    await act(async () => http.runs[2].finish());
  });
});
