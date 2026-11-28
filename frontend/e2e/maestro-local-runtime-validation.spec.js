import { test, expect } from '@playwright/test';
import fs from 'node:fs';
import path from 'node:path';

const artifactDir = path.resolve(process.cwd(), '../.scratch/maestro-agentic-migration/local-runtime-browser-validation', process.env.MAESTRO_VALIDATION_LABEL || '.');
const workspaceA = 'browser-ws-a';
const workspaceB = 'browser-ws-b';
const conversationA = 'browser-conversation-a';
const conversationB = 'browser-conversation-b';

function installStreamHarness() {
  const nativeFetch = window.fetch.bind(window);
  window.__maestroStreams = [];
  window.__maestroNextStreamStatus = null;
  window.fetch = async (input, init = {}) => {
    const url = typeof input === 'string' ? input : input.url;
    if (!String(url).endsWith('/chat/stream')) return nativeFetch(input, init);

    if (window.__maestroNextStreamStatus) {
      const status = window.__maestroNextStreamStatus;
      window.__maestroNextStreamStatus = null;
      return new Response('', { status });
    }

    const record = {
      url: String(url),
      body: JSON.parse(init.body || '{}'),
      aborted: false,
      controller: null,
    };
    window.__maestroStreams.push(record);
    const body = new ReadableStream({
      start(controller) {
        record.controller = controller;
        if (init.signal) {
          const abort = () => {
            record.aborted = true;
            try { controller.error(new DOMException('Aborted', 'AbortError')); } catch {}
          };
          if (init.signal.aborted) abort();
          else init.signal.addEventListener('abort', abort, { once: true });
        }
      },
    });
    return new Response(body, { headers: { 'Content-Type': 'text/event-stream' } });
  };
  window.__maestroEmit = (index, event, data) => {
    const record = window.__maestroStreams[index];
    record.controller.enqueue(new TextEncoder().encode(`event: ${event}\ndata: ${JSON.stringify(data)}\n\n`));
  };
  window.__maestroFinish = (index) => window.__maestroStreams[index].controller.close();
}

function makeFixture() {
  const workspaces = new Map([
    [workspaceA, {
      conversationId: conversationA,
      title: 'Conversa A',
      secondConversationId: `${conversationA}-second`,
      secondTitle: 'Conversa A secundária',
      secondHistory: [
        { id: 'persisted-user-a2', role: 'user', content: 'Pergunta persistida secundária' },
        { id: 'persisted-assistant-a2', role: 'assistant', content: 'Resposta persistida secundária' },
      ],
      history: [
        { id: 'persisted-user-a', role: 'user', content: 'Pergunta persistida A' },
        { id: 'persisted-assistant-a', role: 'assistant', content: 'Resposta persistida A' },
      ],
      activity: { activity: [], turns: [], has_more: false, next_cursor: null },
      queue: { paused: false, blocking_turn: null, items: [] },
    }],
    [workspaceB, {
      conversationId: conversationB,
      title: 'Conversa B',
      history: [{ id: 'persisted-user-b', role: 'user', content: 'Pergunta persistida B' }],
      activity: { activity: [], turns: [], has_more: false, next_cursor: null },
      queue: { paused: false, blocking_turn: null, items: [] },
    }],
  ]);
  return { workspaces, requests: [] };
}

async function installApiFixture(page, fixture) {
  await page.route('**/api/**', async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    const pathName = url.pathname;
    const method = request.method();
    let body = null;
    try { body = request.postDataJSON(); } catch {}
    fixture.requests.push({ method, path: pathName, body });

    const workspaceMatch = pathName.match(/\/workspace\/([^/]+)/);
    const workspaceId = workspaceMatch?.[1];
    const workspace = fixture.workspaces.get(workspaceId);
    let payload = {};

    if (pathName.endsWith('/config/llm')) payload = { status: 'ok', provider: 'fixture' };
    else if (pathName.endsWith('/workspaces')) payload = [];
    else if (pathName.endsWith('/browser/references')) {
      payload = { results: [
        { candidate_id: 37, title: 'Elevador de teste', reference: '@candidate-37' },
        { candidate_id: 41, title: 'Plataforma de teste', reference: '@candidate-41' },
      ] };
    } else if (pathName.endsWith('/browser')) payload = { rows: [], total: 0 };
    else if (pathName.endsWith('/candidate-decisions')) payload = [];
    else if (pathName.endsWith('/conversations') && method === 'GET' && workspace) {
      payload = [
        { id: workspace.conversationId, title: workspace.title },
        ...(workspace.secondConversationId
          ? [{ id: workspace.secondConversationId, title: workspace.secondTitle }]
          : []),
      ];
    } else if (pathName.endsWith('/conversations') && method === 'POST' && workspace) {
      payload = { id: `new-${workspaceId}`, title: body?.title || 'Nova Conversa' };
    } else if (pathName.endsWith('/activity') && workspace) {
      payload = workspace.activity;
    } else if (pathName.endsWith('/queue') && workspace && method === 'GET') {
      payload = workspace.queue;
    } else if (pathName.endsWith('/queue') && workspace && method === 'POST') {
      const admitted = {
        client_message_id: body.client_message_id,
        envelope: {
          message: body.message,
          candidate_ids: body.candidate_ids || [],
          ...(body.show_reasoning === true ? { show_reasoning: true } : {}),
        },
      };
      workspace.queue = { ...workspace.queue, items: [...workspace.queue.items, admitted] };
      payload = admitted;
    } else if (/\/conversations\/[^/]+\/chat$/.test(pathName) && workspace) {
      const conversationId = pathName.match(/\/conversations\/([^/]+)\/chat$/)?.[1];
      payload = { messages: conversationId === workspace.secondConversationId
        ? workspace.secondHistory
        : workspace.history };
    } else if (/\/conversations\/[^/]+$/.test(pathName) && workspace) {
      const conversationId = pathName.match(/\/conversations\/([^/]+)$/)?.[1];
      payload = conversationId === workspace.secondConversationId
        ? { id: conversationId, title: workspace.secondTitle }
        : { id: workspace.conversationId, title: workspace.title };
    } else if (pathName.endsWith('/cancel')) {
      payload = { status: 'stopped' };
    } else if (/\/turns\/[^/]+\/input$/.test(pathName) && method === 'POST') {
      const turnId = pathName.match(/\/turns\/([^/]+)\/input$/)?.[1];
      payload = { status: 'accepted', turn_id: turnId };
    } else if (pathName.endsWith('/capability')) {
      payload = { capability: 'pesquisa_precos' };
    } else if (pathName.endsWith('/candidates')) payload = [];

    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify(payload),
    });
  });
}

async function seedWorkspace(page, workspaceId, conversationId) {
  await page.evaluate(async ({ workspaceId, conversationId }) => {
    const storeUrl = performance.getEntriesByType('resource').map((entry) => entry.name)
      .find((name) => new URL(name).pathname.endsWith('/src/store/workspaceStore.js'));
    if (!storeUrl) throw new Error('workspaceStore.js não apareceu entre os recursos carregados.');
    const { useWorkspaceStore } = await import(storeUrl);
    window.__maestroWorkspaceStore = useWorkspaceStore;
    useWorkspaceStore.setState({
      activeTab: 'workspace',
      currentWorkspace: {
        id: workspaceId,
        nome: workspaceId === 'browser-ws-a' ? 'Workspace A' : 'Workspace B',
        descricao_necessidade: 'Validação local do Maestro',
        modo_operacao: 'pesquisa_precos',
        total_candidates: 0,
      },
      activeThreadId: conversationId,
      conversationsLoadedForWorkspace: workspaceId,
      threads: [{ id: conversationId, activity: [], turns: [], analysisStatus: 'idle' }],
      candidates: [],
      browserRows: [],
      defaultChatLayout: 'floating',
    });
  }, { workspaceId, conversationId });
  const launcher = page.getByTestId('resting-chat-pill');
  if (await launcher.isVisible()) await launcher.click();
  await expect(page.getByTestId('active-chat-window')).toBeVisible();
}

async function openWorkspace(page, fixture, workspaceId = workspaceA, conversationId = conversationA) {
  await page.setViewportSize({ width: 1440, height: 1000 });
  await page.addInitScript(installStreamHarness);
  await installApiFixture(page, fixture);
  await page.goto('/');
  await seedWorkspace(page, workspaceId, conversationId);
}

async function emitAndFinish(page, index, turnId, text) {
  await page.evaluate(({ index, turnId, text }) => {
    window.__maestroEmit(index, 'message', { text, delta: true, turn_id: turnId });
    window.__maestroEmit(index, 'pipeline_step', {
      step: 'agent_run', status: 'completed', turn_id: turnId,
    });
    window.__maestroEmit(index, 'execution_readiness', {
      turn_id: turnId, outcome_status: 'completed', ready_for_next_run: true,
    });
    window.__maestroFinish(index);
  }, { index, turnId, text });
}

test.beforeAll(() => fs.mkdirSync(artifactDir, { recursive: true }));

test('LocalRuntime: carrega histórico persistido e envia referência pelo composer real', async ({ page }) => {
  const fixture = makeFixture();
  await openWorkspace(page, fixture);
  await expect(page.getByText('Pergunta persistida A', { exact: true })).toBeVisible();
  await expect(page.getByText('Resposta persistida A', { exact: true })).toBeVisible();

  const input = page.getByTestId('chat-composer-input');
  await input.fill('@ele');
  await expect(page.getByRole('option', { name: /Elevador de teste/ })).toBeVisible();
  await page.getByRole('option', { name: /Elevador de teste/ }).click();
  await expect(page.getByRole('button', { name: /Remover referência Elevador/ })).toBeVisible();
  await input.fill('Compare o equipamento referenciado');
  await page.getByTestId('chat-send').click();

  await expect.poll(() => page.evaluate(() => window.__maestroStreams.length)).toBe(1);
  const sent = await page.evaluate(() => window.__maestroStreams[0].body);
  expect(sent.message).toContain('@candidate-37');
  expect(sent.message).toContain('Compare o equipamento referenciado');
  expect(sent.candidate_ids).toEqual([37]);
  expect(sent.conversation_id).toBe(conversationA);
  await page.screenshot({ path: path.join(artifactDir, 'persisted-history-and-reference-send.png') });

  await emitAndFinish(page, 0, 'turn-reference', 'Resposta da referência');
  await expect(page.getByText('Resposta da referência', { exact: true })).toBeVisible();
  await expect(page.getByTestId('chat-stop')).toHaveCount(0);
});

test('LocalRuntime: trocar de conversa durante A mantém o parcial ao voltar', async ({ page }) => {
  const fixture = makeFixture();
  await openWorkspace(page, fixture);
  const input = page.getByTestId('chat-composer-input');
  await input.fill('A ainda está em andamento');
  await page.getByTestId('chat-send').click();
  await expect.poll(() => page.evaluate(() => window.__maestroStreams.length)).toBe(1);
  await page.evaluate(() => window.__maestroEmit(0, 'message', {
    text: 'Parcial A retido', delta: true, turn_id: 'turn-conversation-a',
  }));
  await expect(page.getByText('Parcial A retido', { exact: true })).toBeVisible();
  await page.screenshot({ path: path.join(artifactDir, 'conversation-a-stream-before-switch.png') });

  const switcher = page.locator('summary[aria-label="Selecionar ou criar conversa"]');
  await switcher.click();
  await expect(page.getByText('Conversa A secundária', { exact: true })).toBeVisible();
  await page.locator('.maestro-thread-item').filter({ hasText: 'Conversa A secundária' }).click();
  await expect(page.getByText('Resposta persistida secundária', { exact: true })).toBeVisible();
  expect(await page.evaluate(() => window.__maestroStreams[0].aborted)).toBe(false);
  await page.screenshot({ path: path.join(artifactDir, 'conversation-a-second-selected.png') });

  await switcher.click();
  await page.locator(`.maestro-thread-item[data-thread-id="${conversationA}"]`).click();
  await expect(page.getByText('Parcial A retido', { exact: true })).toBeVisible();
  expect(await page.evaluate(() => window.__maestroStreams[0].aborted)).toBe(false);
  await page.screenshot({ path: path.join(artifactDir, 'conversation-a-after-return-partial-retained.png') });
});

test('LocalRuntime: fila B, cancelamento, reload pausado, ordem B antes de C e histórico final', async ({ page }) => {
  const fixture = makeFixture();
  const workspace = fixture.workspaces.get(workspaceA);
  await openWorkspace(page, fixture);

  const input = page.getByTestId('chat-composer-input');
  await input.fill('A execução longa');
  await page.getByTestId('chat-send').click();
  await expect.poll(() => page.evaluate(() => window.__maestroStreams.length)).toBe(1);
  await page.evaluate(() => window.__maestroEmit(0, 'message', {
    text: 'Parcial de A', delta: true, turn_id: 'turn-a',
  }));
  await expect(page.getByText('Parcial de A', { exact: true })).toBeVisible();
  await page.evaluate(({ conversationId }) => {
    const url = performance.getEntriesByType('resource').map((entry) => entry.name)
      .find((name) => new URL(name).pathname.endsWith('/src/store/workspaceStore.js'));
    return import(url).then(({ useWorkspaceStore }) => {
      useWorkspaceStore.getState().updateThreadState(conversationId, {
        turns: [{ id: 'turn-a', outcome_status: 'running', ready_for_next_run: false }],
        analysisStatus: 'analisando',
      });
    });
  }, { conversationId: conversationA });

  await input.fill('B pausada');
  await page.getByTestId('chat-send').click();
  await expect.poll(() => fixture.requests.filter((request) => (
    request.method === 'POST' && request.path.endsWith('/queue')
  )).length).toBe(1);
  expect(fixture.requests.find((request) => request.method === 'POST' && request.path.endsWith('/queue')).body.message)
    .toBe('B pausada');
  await expect(page.getByLabel('Mensagens pendentes').getByText('B pausada', { exact: true })).toBeVisible({ timeout: 5000 });
  await expect(page.getByRole('log').getByText('B pausada', { exact: true })).toHaveCount(0);
  await page.screenshot({ path: path.join(artifactDir, 'queue-b-while-a-runs.png') });

  workspace.activity = {
    activity: [],
    turns: [{ id: 'turn-a', outcome_status: 'stopped', ready_for_next_run: true }],
    has_more: false,
    next_cursor: null,
  };
  workspace.queue = {
    paused: true,
    blocking_turn: { id: 'turn-a', outcome_status: 'stopped', ready_for_next_run: true },
    items: [{
      client_message_id: 'client-b',
      envelope: { message: 'B pausada', candidate_ids: [] },
      delivery_state: 'paused',
    }],
  };
  await page.getByTestId('chat-stop').click();
  await expect(page.getByTestId('chat-stop')).toHaveCount(0);
  await expect.poll(() => fixture.requests.some((request) => request.method === 'POST' && request.path.endsWith('/cancel')))
    .toBe(true);

  await page.reload({ waitUntil: 'domcontentloaded' });
  await seedWorkspace(page, workspaceA, conversationA);
  await expect(page.getByText('Pergunta persistida A', { exact: true })).toBeVisible();
  await expect.poll(() => fixture.requests.filter((request) => request.method === 'GET' && request.path.endsWith('/queue')).length)
    .toBeGreaterThan(1);
  expect(await page.evaluate(() => window.__maestroStreams.length)).toBe(0);
  await expect(page.getByLabel('Mensagens pendentes').getByText('B pausada', { exact: true })).toBeVisible({ timeout: 5000 });
  await expect(page.getByRole('log').getByText('B pausada', { exact: true })).toHaveCount(0);
  await page.screenshot({ path: path.join(artifactDir, 'queue-b-after-reload-paused.png') });
  await page.setViewportSize({ width: 390, height: 844 });
  await expect(page.getByLabel('Mensagens pendentes').getByText('B pausada', { exact: true })).toBeVisible();
  await page.screenshot({ path: path.join(artifactDir, 'queue-b-mobile.png') });
  await page.setViewportSize({ width: 1440, height: 1000 });

  await input.fill('C normal');
  await page.getByTestId('chat-send').click();
  await expect.poll(() => page.evaluate(() => window.__maestroStreams.length)).toBe(1);
  const firstAfterReload = await page.evaluate(() => window.__maestroStreams[0].body.message);
  expect(firstAfterReload).toBe('B pausada');
  await emitAndFinish(page, 0, 'turn-b', 'Resposta final B');
  await expect(page.getByText('Resposta final B', { exact: true })).toBeVisible();

  await expect.poll(() => page.evaluate(() => window.__maestroStreams.length)).toBe(2);
  const secondAfterReload = await page.evaluate(() => window.__maestroStreams[1].body.message);
  expect(secondAfterReload).toBe('C normal');
  await emitAndFinish(page, 1, 'turn-c', 'Resposta final C');
  await expect(page.getByText('Resposta final C', { exact: true })).toBeVisible();
  await expect(page.getByLabel('Mensagens pendentes')).toHaveCount(0);

  workspace.history = [
    { id: 'persisted-user-a', role: 'user', content: 'Pergunta persistida A' },
    { id: 'persisted-assistant-a', role: 'assistant', content: 'Resposta persistida A' },
    { id: 'persisted-user-b', role: 'user', content: 'B pausada' },
    { id: 'persisted-assistant-b', role: 'assistant', content: 'Resposta final B' },
    { id: 'persisted-user-c', role: 'user', content: 'C normal' },
    { id: 'persisted-assistant-c', role: 'assistant', content: 'Resposta final C' },
  ];
  workspace.activity = {
    activity: [],
    turns: [
      { id: 'turn-a', outcome_status: 'stopped', ready_for_next_run: true },
      { id: 'turn-b', outcome_status: 'completed', ready_for_next_run: true },
      { id: 'turn-c', outcome_status: 'completed', ready_for_next_run: true },
    ],
    has_more: false,
    next_cursor: null,
  };
  workspace.queue = { paused: false, blocking_turn: null, items: [] };
  await page.reload({ waitUntil: 'domcontentloaded' });
  await seedWorkspace(page, workspaceA, conversationA);
  await expect(page.getByText('Resposta final B', { exact: true })).toBeVisible();
  await expect(page.getByText('Resposta final C', { exact: true })).toBeVisible();
  await page.screenshot({ path: path.join(artifactDir, 'history-after-final-response-reload.png') });
});

test('LocalRuntime: 409 concorrente fica visível e a conversa continua reutilizável', async ({ page }) => {
  const fixture = makeFixture();
  await openWorkspace(page, fixture);
  const input = page.getByTestId('chat-composer-input');

  await page.evaluate(() => { window.__maestroNextStreamStatus = 409; });
  await input.fill('Mensagem que recebe 409');
  await page.getByTestId('chat-send').click();

  await expect(page.getByRole('alert')).toContainText(/interação em andamento|aguarde/i);
  expect(await page.evaluate(() => window.__maestroStreams.length)).toBe(0);

  await input.fill('Mensagem depois do 409');
  await page.getByTestId('chat-send').click();
  await expect.poll(() => page.evaluate(() => window.__maestroStreams.length)).toBe(1);
  expect(await page.evaluate(() => window.__maestroStreams[0].body.message)).toBe('Mensagem depois do 409');
  await emitAndFinish(page, 0, 'turn-after-409', 'Resposta depois do 409');
  await expect(page.getByText('Resposta depois do 409', { exact: true })).toBeVisible();
});

test('LocalRuntime: responder HITL não drena a NORMAL B pausada', async ({ page }) => {
  const fixture = makeFixture();
  const workspace = fixture.workspaces.get(workspaceA);
  await openWorkspace(page, fixture);
  const input = page.getByTestId('chat-composer-input');

  await input.fill('A aguardará decisão');
  await page.getByTestId('chat-send').click();
  await expect.poll(() => page.evaluate(() => window.__maestroStreams.length)).toBe(1);
  await page.evaluate(({ conversationId }) => {
    window.__maestroEmit(0, 'pipeline_step', {
      step: 'agent_run', status: 'running', turn_id: 'turn-hitl',
    });
    const url = performance.getEntriesByType('resource').map((entry) => entry.name)
      .find((name) => new URL(name).pathname.endsWith('/src/store/workspaceStore.js'));
    return import(url).then(({ useWorkspaceStore }) => {
      useWorkspaceStore.getState().updateThreadState(conversationId, {
        turns: [{ id: 'turn-hitl', outcome_status: 'waiting_for_input', ready_for_next_run: false }],
        analysisStatus: 'analisando',
      });
    });
  }, { conversationId: conversationA });

  await input.fill('B pausada por HITL');
  await page.getByTestId('chat-send').click();
  await expect.poll(() => fixture.requests.filter((request) => (
    request.method === 'POST' && request.path.endsWith('/queue')
  )).length).toBe(1);
  workspace.queue = {
    paused: true,
    blocking_turn: { id: 'turn-hitl', outcome_status: 'waiting_for_input', ready_for_next_run: false },
    items: workspace.queue.items.map((item) => ({ ...item, delivery_state: 'paused' })),
  };
  await expect(page.getByLabel('Mensagens pendentes').getByText('B pausada por HITL', { exact: true })).toBeVisible();

  await page.evaluate(() => window.__maestroEmit(0, 'checkpoint', {
    checkpoint_id: 'checkpoint-live',
    turn_id: 'turn-hitl',
    pergunta: 'Continuar a execução?',
    opcoes: ['continuar'],
  }));
  await expect(page.getByRole('dialog')).toBeVisible();
  await expect(page.getByText('Continuar a execução?', { exact: true })).toBeVisible();
  await page.getByRole('button', { name: 'Confirmar Decisão' }).click();

  await expect.poll(() => fixture.requests.filter((request) => (
    request.method === 'POST' && /\/turns\/turn-hitl\/input$/.test(request.path)
  )).length).toBe(1);
  await expect(page.getByRole('dialog')).toHaveCount(0);
  await expect(page.getByLabel('Mensagens pendentes').getByText('B pausada por HITL', { exact: true })).toBeVisible();
  expect(await page.evaluate(() => window.__maestroStreams.length)).toBe(1);
  expect(fixture.requests.filter((request) => request.method === 'POST' && request.path.endsWith('/queue'))).toHaveLength(1);
});

test('LocalRuntime: navegar para outro workspace desmonta a página e interrompe o stream local', async ({ page }) => {
  const fixture = makeFixture();
  await openWorkspace(page, fixture);
  const input = page.getByTestId('chat-composer-input');
  await input.fill('Resposta parcial que ainda não foi persistida');
  await page.getByTestId('chat-send').click();
  await expect.poll(() => page.evaluate(() => window.__maestroStreams.length)).toBe(1);
  await page.evaluate(() => window.__maestroEmit(0, 'message', {
    text: 'Parcial de A durante a navegação', delta: true, turn_id: 'turn-nav-a',
  }));
  await expect(page.getByText('Parcial de A durante a navegação', { exact: true })).toBeVisible();
  await page.screenshot({ path: path.join(artifactDir, 'workspace-a-stream-before-navigation.png') });

  await page.evaluate(() => {
    window.__maestroWorkspaceStore.setState({
      currentWorkspace: {
        id: 'browser-ws-b', nome: 'Workspace B', descricao_necessidade: 'Validação local',
        modo_operacao: 'pesquisa_precos', total_candidates: 0,
      },
      activeTab: 'workspace',
      activeThreadId: 'browser-conversation-b',
      conversationsLoadedForWorkspace: 'browser-ws-b',
      threads: [{ id: 'browser-conversation-b', activity: [], turns: [], analysisStatus: 'idle' }],
    });
  });
  await expect(page.getByRole('heading', { name: 'Workspace B', exact: true })).toBeVisible();
  await expect.poll(() => page.evaluate(() => window.__maestroStreams.filter((stream) => stream.aborted).length))
    .toBe(1);
  await page.getByTestId('resting-chat-pill').click();
  await expect(page.getByText('Pergunta persistida B', { exact: true })).toBeVisible();

  await page.evaluate(() => {
    window.__maestroWorkspaceStore.setState({
      currentWorkspace: {
        id: 'browser-ws-a', nome: 'Workspace A', descricao_necessidade: 'Validação local',
        modo_operacao: 'pesquisa_precos', total_candidates: 0,
      },
      activeTab: 'workspace',
      activeThreadId: 'browser-conversation-a',
      conversationsLoadedForWorkspace: 'browser-ws-a',
      threads: [{ id: 'browser-conversation-a', activity: [], turns: [], analysisStatus: 'idle' }],
    });
  });
  await expect(page.getByRole('heading', { name: 'Workspace A', exact: true })).toBeVisible();
  await page.getByTestId('resting-chat-pill').click();
  await expect(page.getByText('Resposta persistida A', { exact: true })).toBeVisible();
  await expect(page.getByText('Parcial de A durante a navegação', { exact: true })).toHaveCount(0);
  await page.screenshot({ path: path.join(artifactDir, 'workspace-a-after-return-partial-lost.png') });
});
