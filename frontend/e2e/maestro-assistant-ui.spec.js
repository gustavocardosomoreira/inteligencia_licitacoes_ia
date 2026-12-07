import { test, expect } from '@playwright/test';

const workspaceId = 'assistant-ui-preview';
const conversationId = 'assistant-ui-conversation';
const answer = `Comparei as fontes disponíveis para os equipamentos.

| Fonte | Descrição | Valor unitário | Situação |
| --- | --- | ---: | --- |
| Cascavel/PR | Elevador de capacidade similar | R$ 685.000,00 | Comparável |
| Curitiba/PR | Equipamento com manutenção incluída | R$ 712.500,00 | Revisar escopo |

**Próximo passo:** confira as condições de fornecimento antes de concluir a pesquisa.

[Documento.pdf] · [Portal PNCP](https://pncp.gov.br)

\`\`\`json
{"fontes": 2, "verificar": true}
\`\`\``;

async function patchStore(page, patch) {
  await page.evaluate(async (patch) => {
    const url = performance.getEntriesByType('resource').map((entry) => entry.name)
      .find((name) => new URL(name).pathname.endsWith('/src/store/workspaceStore.js'));
    const { useWorkspaceStore } = await import(url);
    useWorkspaceStore.setState(patch);
  }, patch);
}

async function openChat(page, { width = 1440, layout = 'floating', long = false, empty = false, variant = 'current' } = {}) {
  await page.setViewportSize({ width, height: 1000 });
  await page.emulateMedia({ reducedMotion: 'reduce' });
  const messages = empty ? [] : [
    { id: 'question', role: 'user', content: 'Compare os preços e apresente as fontes.' },
    { id: 'answer', role: 'assistant', content: answer },
    ...(long ? Array.from({ length: 20 }, (_, i) => ({ id: `old-${i}`, role: 'assistant', content: `Registro ${i + 1}. ${'Análise documental e comparação das condições de fornecimento. '.repeat(5)}` })) : []),
  ];
  const remoteCatalog = [
    { id: conversationId, title: 'Comparação de preços' },
    { id: 'qa-second-thread', title: 'Segunda conversa de QA' },
    { id: 'contrast-inactive', title: 'Conversa inativa' },
  ];
  await page.route('**/api/**', async (route) => {
    const path = new URL(route.request().url()).pathname;
    let payload = [];
    if (path.endsWith('/conversations')) payload = remoteCatalog;
    const conversationMatch = path.match(/\/conversations\/([^/]+)$/);
    if (conversationMatch) {
      payload = remoteCatalog.find((conversation) => conversation.id === decodeURIComponent(conversationMatch[1]))
        || { detail: 'Conversa não encontrada' };
    }
    if (path.endsWith('/agui/history')) payload = { threadId: conversationId, messages, running: false };
    if (path.endsWith('/activity')) payload = { activity: [], turns: [], has_more: false, next_cursor: null };
    if (path.endsWith('/chat')) payload = { messages: [] };
    if (path.endsWith('/browser')) payload = { rows: [], total: 0 };
    if (path.endsWith('/references')) {
      const query = new URL(route.request().url()).searchParams.get('q')?.toLowerCase() || '';
      const results = [
        { candidate_id: 37, title: 'Elevador de teste', reference: '@candidate-37' },
        { candidate_id: 41, title: 'Plataforma de teste', reference: '@candidate-41' },
      ];
      payload = { results: results.filter((item) => item.title.toLowerCase().includes(query)) };
    }
    await route.fulfill({ json: payload });
  });
  await page.goto(variant === 'assistant' ? '/?maestro-ui=assistant' : '/?maestro-ui=current');
  await patchStore(page, {
    activeTab: 'workspace', currentWorkspace: { id: workspaceId, nome: 'Pesquisa de preços — equipamentos', modo_operacao: 'pesquisa_precos' },
    activeThreadId: conversationId, conversationsLoadedForWorkspace: workspaceId,
    threads: [{ id: conversationId, messages, activity: [], turns: [], analysisStatus: 'idle' }],
    candidates: [], browserRows: [], defaultChatLayout: layout,
  });
  await page.getByTestId('resting-chat-pill').click();
  await expect(page.getByTestId('active-chat-window')).toBeVisible();
}

async function contrastRatios(table) {
  return table.evaluate((table) => {
    const luminance = (color) => {
      if (color.startsWith('oklch(')) {
        const [L, C, h] = color.match(/[\d.]+/g).slice(0, 3).map(Number);
        const radians = h * Math.PI / 180;
        const a = C * Math.cos(radians), b = C * Math.sin(radians);
        const l_ = L + .3963377774 * a + .2158037573 * b;
        const m_ = L - .1055613458 * a - .0638541728 * b;
        const s_ = L - .0894841775 * a - 1.291485548 * b;
        const l = l_ ** 3, m = m_ ** 3, s = s_ ** 3;
        const r = 4.0767416621 * l - 3.3077115913 * m + .2309699292 * s;
        const g = -1.2684380046 * l + 2.6097574011 * m - .3413193965 * s;
        const blue = -.0041960863 * l - .7034186147 * m + 1.707614701 * s;
        return .2126 * r + .7152 * g + .0722 * blue;
      }
      const rgb = color.match(/[\d.]+/g).slice(0, 3).map(Number);
      return rgb.map((channel) => {
        const c = channel / 255;
        return c <= .04045 ? c / 12.92 : ((c + .055) / 1.055) ** 2.4;
      }).reduce((sum, channel, i) => sum + channel * [.2126, .7152, .0722][i], 0);
    };
    return [...table.querySelectorAll('th, td')].map((cell) => {
      let surface = cell;
      while (getComputedStyle(surface).backgroundColor === 'rgba(0, 0, 0, 0)') surface = surface.parentElement;
      const text = luminance(getComputedStyle(cell).color), background = luminance(getComputedStyle(surface).backgroundColor);
      return (Math.max(text, background) + .05) / (Math.min(text, background) + .05);
    });
  });
}

for (const options of [
  { width: 1440, layout: 'floating', variant: 'current' },
  { width: 1440, layout: 'drawer', variant: 'current' },
  { width: 768, variant: 'current' },
  { width: 390, variant: 'current' },
  { width: 320, variant: 'current' },
  { width: 1440, layout: 'floating', variant: 'assistant' },
  { width: 768, variant: 'assistant' },
  { width: 390, variant: 'assistant' },
  { width: 320, variant: 'assistant' },
]) {
  test(`Assistant UI: ${options.variant} visual, table contrast, copy and multiline at ${options.width}/${options.layout || 'mobile'}`, async ({ page, context }, testInfo) => {
    const errors = [];
    page.on('pageerror', (error) => errors.push(error.message));
    await context.grantPermissions(['clipboard-read', 'clipboard-write']);
    await openChat(page, options);
    await expect(page.getByTestId('active-chat-window')).toHaveAttribute('data-maestro-ui', options.variant);
    await expect(page.getByTestId('chat-composer-input')).toHaveCount(1);
    const table = page.getByRole('table');
    await expect(table).toBeVisible();
    for (const ratio of await contrastRatios(table)) expect(ratio).toBeGreaterThanOrEqual(4.5);
    const input = page.getByTestId('chat-composer-input');
    await input.fill('Conferir condições');
    await input.press('Shift+Enter');
    await input.pressSequentially('e prazo de entrega');
    await expect(input).toHaveValue('Conferir condições\ne prazo de entrega');
    await page.getByTitle('Minimizar para Botão Ícone').click();
    await page.getByTestId('resting-chat-pill').click();
    await expect(input).toHaveValue('Conferir condições\ne prazo de entrega');
    await expect(input).toBeFocused();
    await page.getByRole('button', { name: 'Copiar', exact: true }).click();
    expect((await page.evaluate(() => navigator.clipboard.readText())).replace(/\r\n/g, '\n')).toBe(answer);
    const tableScroller = options.variant === 'assistant'
      ? page.locator('.aui-md-table-wrapper')
      : page.getByRole('region', { name: 'Tabela da resposta' });
    if (options.variant !== 'assistant') await tableScroller.focus();
    expect(await tableScroller.evaluate((el) => el.scrollWidth >= el.clientWidth)).toBe(true);
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    await page.screenshot({ path: testInfo.outputPath(`conversation-${options.variant}.png`) });
    expect(errors).toEqual([]);
  });
}

test('Assistant UI: reading position survives streaming and jump-to-latest works', async ({ page }) => {
  await openChat(page, { long: true });
  const feed = page.getByRole('log');
  await feed.evaluate((el) => el.scrollTo({ top: el.scrollHeight }));
  await expect.poll(() => feed.evaluate((el) => el.scrollTop)).toBeGreaterThan(100);
  await feed.dispatchEvent('pointerdown');
  await feed.evaluate((el) => el.scrollTo({ top: 100 }));
  await expect(page.getByRole('button', { name: 'Ir para a última mensagem' })).toBeVisible();
  await page.evaluate(async () => {
    const url = performance.getEntriesByType('resource').map((e) => e.name).find((name) => new URL(name).pathname.endsWith('/src/store/workspaceStore.js'));
    const { useWorkspaceStore } = await import(url);
    const thread = useWorkspaceStore.getState().threads[0];
    useWorkspaceStore.getState().updateThreadState(thread.id, { messages: [...thread.messages, { id: 'streamed', role: 'assistant', status: { type: 'in_progress' }, content: 'Novo conteúdo recebido.' }] });
  });
  await expect(page.getByText('Novo conteúdo recebido.', { exact: true })).toBeAttached();
  expect(await feed.evaluate((el) => el.scrollTop)).toBe(100);
  await page.getByRole('button', { name: 'Ir para a última mensagem' }).click();
  await expect.poll(() => feed.evaluate((el) => el.scrollHeight - el.scrollTop - el.clientHeight)).toBeLessThan(2);
});

test('Assistant UI: native send and successive steering keep one SSE turn', async ({ page }) => {
  await openChat(page, { variant: 'assistant' });
  await page.evaluate(() => {
    const originalFetch = window.fetch;
    window.__streamStarts = 0;
    window.__steering = [];
    window.fetch = async (url, options = {}) => {
      if (String(url).endsWith('/chat/stream')) {
        window.__streamStarts += 1;
        return new Response(new ReadableStream({ start(controller) { window.__streamController = controller; } }), { headers: { 'Content-Type': 'text/event-stream' } });
      }
      if (String(url).endsWith('/steering')) {
        window.__steering.push(JSON.parse(options.body));
        return Response.json({ id: `steering-${window.__steering.length}`, status: 'applied' });
      }
      return originalFetch(url, options);
    };
    window.__frame = (event, data) => window.__streamController.enqueue(new TextEncoder().encode(`event: ${event}\ndata: ${JSON.stringify(data)}\n\n`));
  });
  const input = page.getByTestId('chat-composer-input');
  await input.fill('Inicie a pesquisa');
  await input.press('Enter');
  await expect.poll(() => page.evaluate(() => window.__streamStarts)).toBe(1);
  await page.evaluate(() => window.__frame('message', { text: 'Pesquisando. ', delta: true, turn_id: 'live-turn' }));
  await expect(page.getByText('Pesquisando.', { exact: true })).toBeVisible();
  for (const instruction of ['Priorize capacidade similar', 'Considere o prazo de entrega']) {
    await input.fill(instruction);
    await input.press('Enter');
    await expect(input).toHaveValue('');
  }
  expect(await page.evaluate(() => window.__streamStarts)).toBe(1);
  expect(await page.evaluate(() => window.__steering.map((item) => item.message))).toEqual(['Priorize capacidade similar', 'Considere o prazo de entrega']);
  await page.evaluate(() => {
    window.__frame('message', { text: 'Fontes comparadas.', delta: true, turn_id: 'live-turn' });
    window.__frame('pipeline_step', { step: 'agent_run', status: 'completed', turn_id: 'live-turn' });
    window.__streamController.close();
  });
  await expect(page.getByText('Pesquisando. Fontes comparadas.', { exact: true })).toBeVisible();
  await expect(page.getByTestId('chat-stop')).toHaveCount(0);
  for (const instruction of ['Priorize capacidade similar', 'Considere o prazo de entrega']) {
    await expect(page.getByRole('log').getByText(instruction, { exact: true })).toHaveCount(1);
  }
});

test('Assistant UI: mobile VisualViewport keeps the single composer above a synthetic keyboard', async ({ page }) => {
  await page.addInitScript(() => {
    const listeners = { resize: new Set(), scroll: new Set() };
    const viewport = {
      width: 390,
      height: 1000,
      offsetTop: 0,
      offsetLeft: 0,
      pageTop: 0,
      pageLeft: 0,
      scale: 1,
      addEventListener(type, handler) { listeners[type]?.add(handler); },
      removeEventListener(type, handler) { listeners[type]?.delete(handler); },
    };
    Object.defineProperty(window, 'visualViewport', { configurable: true, value: viewport });
    window.__setTestVisualViewport = (height, offsetTop = 0) => {
      viewport.height = height;
      viewport.offsetTop = offsetTop;
      for (const handler of listeners.resize) handler(new Event('resize'));
    };
  });

  await openChat(page, { width: 390, variant: 'assistant' });
  const panel = page.getByTestId('active-chat-window');
  const composer = page.locator('.aui-composer-root');
  await expect(panel).toHaveAttribute('data-keyboard-open', 'false');

  await page.evaluate(() => window.__setTestVisualViewport(620));
  await expect(panel).toHaveAttribute('data-keyboard-open', 'true');
  await expect(composer).toBeVisible();
  await expect(page.getByTestId('chat-send')).toBeVisible();
  await expect(page.getByTestId('chat-composer-input')).toBeVisible();
  await expect(page.locator('.maestro-mobile-drag-handle')).toBeHidden();

  const panelBox = await panel.boundingBox();
  expect(panelBox.y).toBeGreaterThanOrEqual(-1);
  expect(panelBox.y + panelBox.height).toBeLessThanOrEqual(621);

  await page.evaluate(() => window.__setTestVisualViewport(1000));
  await expect(panel).toHaveAttribute('data-keyboard-open', 'false');
  await expect(page.locator('.maestro-mobile-drag-handle')).toBeVisible();
});


test('Assistant UI: two streamed runs keep distinct ordered activity, grouped tools and safe failures', async ({ page }) => {
  await openChat(page);
  await patchStore(page, { showThinking: true });
  await page.evaluate(() => {
    const original = window.fetch;
    window.__runs = [];
    window.fetch = async (url, options = {}) => {
      if (String(url).endsWith('/chat/stream')) {
        window.__runs.push(JSON.parse(options.body));
        return new Response(new ReadableStream({ start(controller) { window.__controller = controller; } }),
          { headers: { 'Content-Type': 'text/event-stream' } });
      }
      return original(url, options);
    };
    window.__emit = (event, payload) => window.__controller.enqueue(
      new TextEncoder().encode(`event: ${event}\ndata: ${JSON.stringify(payload)}\n\n`));
  });
  const input = page.getByTestId('chat-composer-input');
  for (const turn of ['turn-one', 'turn-two']) {
    await input.fill(`Pesquisar ${turn}`);
    await input.press('Enter');
    await expect.poll(() => page.evaluate(() => window.__runs.length)).toBe(turn === 'turn-one' ? 1 : 2);
    await page.evaluate((turn) => {
      const emit = (event, data) => window.__emit(event, { ...data, turn_id: turn });
      emit('thought', { summary: 'O agente atualizou o raciocínio.', private_payload: 'PRIVATE_SENTINEL' });
      emit('tool_call', { tool_name: 'buscar_pncp', step_id: 'search', activity_id: 'search-1', args: { token: 'PRIVATE_SENTINEL' } });
      emit('tool_result', { tool_name: 'buscar_pncp', step_id: 'search', activity_id: 'search-1', result: 'PRIVATE_SENTINEL' });
      emit('thought', { summary: 'O agente atualizou o raciocínio.' });
      emit('tool_call', { tool_name: 'ferramenta_nova', step_id: 'unknown', activity_id: 'unknown-1' });
      emit('tool_result', { tool_name: 'ferramenta_nova', step_id: 'unknown', activity_id: 'unknown-1', status: 'error', error: 'PRIVATE_SENTINEL' });
      emit('tool_call', { tool_name: 'buscar_pncp', step_id: 'search', activity_id: 'search-2' });
      emit('tool_result', { tool_name: 'buscar_pncp', step_id: 'search', activity_id: 'search-2' });
      emit('message', { text: `Final ${turn}`, delta: false });
      emit('pipeline_step', { step: 'agent_run', status: 'completed' });
      window.__controller.close();
    }, turn);
    await expect(page.getByTestId('chat-stop')).toHaveCount(0);
    const message = page.locator(`[data-testid="chat-message"][data-turn-id="${turn}"][data-message-role="assistant"]`);
    await expect(message.getByText(`Final ${turn}`, { exact: true })).toBeVisible();
    const run = message.getByTestId('run-activity');
    await expect(run).toHaveCount(1);
    await run.getByRole('button', { name: 'Execução concluída' }).click();
    const order = await run.locator('[data-testid="run-reasoning"], [data-testid="run-tool-call"]').evaluateAll(
      (nodes) => nodes.map((node) => node.dataset.toolName || 'reasoning'));
    expect(order).toEqual(['reasoning', 'buscar_pncp', 'reasoning', 'ferramenta_nova', 'buscar_pncp']);
    await expect(run.getByTestId('run-tool-group').last().getByTestId('run-tool-call')).toHaveCount(2);
    await expect(run.getByRole('alert')).toContainText('falhou');
    await expect(run.getByText(`Final ${turn}`, { exact: true })).toHaveCount(0);
    await expect(message).not.toContainText('PRIVATE_SENTINEL');
  }
  await expect(page.getByTestId('run-activity')).toHaveCount(2);
});

test('Assistant UI: mentions and slash commands use accessible keyboard selection', async ({ page }) => {
  await openChat(page, { width: 320 });
  const input = page.getByTestId('chat-composer-input');
  await input.fill('@ele');
  const option = page.getByRole('option', { name: /Elevador de teste/ });
  await expect(option).toBeVisible();
  await expect(input).toHaveAttribute('aria-controls', await page.getByRole('listbox', { name: 'Referências do workspace' }).getAttribute('id'));
  await input.press('ArrowDown');
  await input.press('Enter');
  await expect(page.getByRole('button', { name: /Remover referência Elevador/ })).toBeVisible();
  await page.getByRole('button', { name: /Remover referência Elevador/ }).click();
  await input.fill('/gri');
  await expect(page.getByRole('option', { name: /grill-me/ })).toBeVisible();
  await input.press('ArrowDown');
  await input.press('Enter');
  await expect(input).toHaveValue('/grill-me ');
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
});


test('Assistant UI: checkpoint option list keeps the persisted decision protocol on mobile', async ({ page }, testInfo) => {
  await openChat(page, { width: 320 });
  const responses = [];
  await page.route('**/turns/turn-checkpoint/input', async (route) => {
    responses.push(route.request().postDataJSON());
    await route.fulfill({ json: { status: 'accepted' } });
  });
  await page.evaluate(async () => {
    const url = performance.getEntriesByType('resource').map((entry) => entry.name)
      .find((name) => new URL(name).pathname.endsWith('/src/store/workspaceStore.js'));
    const { useWorkspaceStore } = await import(url);
    const state = useWorkspaceStore.getState();
    state.updateThreadState(state.activeThreadId, {
      analysisStatus: 'checkpoint',
      checkpointData: { checkpoint_id: 'checkpoint-mobile', turn_id: 'turn-checkpoint',
        pergunta: 'Qual prioridade devo usar?', opcoes: [
          { id: 'prazo', label: 'Prazo de entrega', desc: 'Priorize entregas mais rápidas.' },
          { id: 'preco', label: 'Preço unitário', desc: 'Priorize o menor preço comparável.' },
        ] },
      turns: [{ id: 'turn-checkpoint', outcome_status: 'awaiting_input' }],
    });
  });
  const dialog = page.getByRole('dialog', { name: /Decisão do Usuário/ });
  await expect(dialog).toBeVisible();
  await dialog.getByRole('radio', { name: /Preço unitário/ }).check();
  expect(responses).toHaveLength(0);
  // The same contrast helper covers the solid option surfaces and confirm CTA.
  const pairs = await dialog.locator('.maestro-decision-option strong, .maestro-decision-option small, .maestro-decision-confirm')
    .evaluateAll((nodes) => nodes.map((node) => {
      const rgb = (value) => value.match(/[\d.]+/g).slice(0, 3).map(Number);
      const luminance = (value) => rgb(value).map((n) => { const c = n / 255; return c <= .04045 ? c / 12.92 : ((c + .055) / 1.055) ** 2.4; })
        .reduce((sum, n, i) => sum + n * [.2126, .7152, .0722][i], 0);
      let surface = node;
      while (getComputedStyle(surface).backgroundColor === 'rgba(0, 0, 0, 0)') surface = surface.parentElement;
      const a = luminance(getComputedStyle(node).color), b = luminance(getComputedStyle(surface).backgroundColor);
      return (Math.max(a, b) + .05) / (Math.min(a, b) + .05);
    }));
  for (const ratio of pairs) expect(ratio).toBeGreaterThanOrEqual(4.5);
  await page.screenshot({ path: testInfo.outputPath('checkpoint.png') });
  await dialog.getByRole('button', { name: 'Confirmar Decisão' }).click();
  await expect.poll(() => responses).toEqual([{ checkpoint_id: 'checkpoint-mobile', selected_option_ids: ['preco'] }]);
  await expect(dialog).toHaveCount(0);
});

for (const variant of ['current', 'assistant']) {
  test(`Assistant UI: ${variant} visual QA matrix covers empty, long, activity, references, slash, threads and checkpoint`, async ({ page }, testInfo) => {
    await openChat(page, { width: 390, empty: true, variant });
    await page.screenshot({ path: testInfo.outputPath(`qa-${variant}-empty.png`) });

    await page.evaluate(async () => {
      const url = performance.getEntriesByType('resource').map((entry) => entry.name)
        .find((name) => new URL(name).pathname.endsWith('/src/store/workspaceStore.js'));
      const { useWorkspaceStore } = await import(url);
      const state = useWorkspaceStore.getState();
      const messages = [
        { id: 'qa-question', role: 'user', content: 'Faça uma comparação longa e documentada.' },
        ...Array.from({ length: 18 }, (_, index) => ({
          id: `qa-long-${index}`,
          role: 'assistant',
          status: { type: 'complete' },
          content: `Registro visual ${index + 1}. ${'Análise documental, condição de fornecimento e preço comparável. '.repeat(4)}`,
          metadata: { custom: { turn_id: `qa-long-turn-${index}` } },
        })),
      ];
      state.updateThreadState(state.activeThreadId, { messages, activity: [], turns: [] });
    });
    await expect(page.getByText('Registro visual 18.', { exact: false })).toBeAttached();
    await page.getByRole('log').evaluate((node) => node.scrollTo({ top: node.scrollHeight }));
    await page.screenshot({ path: testInfo.outputPath(`qa-${variant}-long.png`) });

    await page.evaluate(async () => {
      const url = performance.getEntriesByType('resource').map((entry) => entry.name)
        .find((name) => new URL(name).pathname.endsWith('/src/store/workspaceStore.js'));
      const { useWorkspaceStore } = await import(url);
      const state = useWorkspaceStore.getState();
      useWorkspaceStore.setState({ showThinking: true });
      state.updateThreadState(state.activeThreadId, {
        messages: [
          { id: 'qa-activity-question', role: 'user', content: 'Pesquise e compare os preços.' },
          {
            id: 'qa-activity-answer',
            role: 'assistant',
            status: { type: 'complete' },
            content: 'Concluí a comparação com as fontes disponíveis.',
            metadata: { custom: { turn_id: 'qa-activity-turn' } },
          },
        ],
        activity: [
          {
            id: 'qa-reasoning',
            turn_id: 'qa-activity-turn',
            sequence: 1,
            event_type: 'reasoning',
            status: 'completed',
            summary: 'Conferi escopo, capacidade e condições de fornecimento.',
            metadata: {},
          },
          {
            id: 'qa-tool-1',
            turn_id: 'qa-activity-turn',
            sequence: 2,
            event_type: 'tool',
            status: 'completed',
            summary: 'Três fontes comparáveis localizadas.',
            metadata: { tool_name: 'buscar_pncp' },
          },
          {
            id: 'qa-tool-2',
            turn_id: 'qa-activity-turn',
            sequence: 3,
            event_type: 'tool',
            status: 'completed',
            summary: 'Documentos de referência conferidos.',
            metadata: { tool_name: 'ler_documentos' },
          },
        ],
        turns: [{ id: 'qa-activity-turn', outcome_status: 'completed' }],
      });
    });
    const activity = page.getByTestId('run-activity');
    await expect(activity).toBeVisible();
    await activity.getByRole('button', { name: 'Execução concluída' }).click();
    await expect(activity.getByTestId('run-tool-call')).toHaveCount(2);
    await page.screenshot({ path: testInfo.outputPath(`qa-${variant}-activity.png`) });

    const input = page.getByTestId('chat-composer-input');
    await input.fill('@ele');
    await page.getByRole('option', { name: /Elevador de teste/ }).click();
    await input.fill('@pla');
    await page.getByRole('option', { name: /Plataforma de teste/ }).click();
    await expect(page.getByRole('button', { name: /Remover referência Elevador/ })).toBeVisible();
    await expect(page.getByRole('button', { name: /Remover referência Plataforma/ })).toBeVisible();
    await page.screenshot({ path: testInfo.outputPath(`qa-${variant}-references.png`) });

    await input.fill('/');
    await expect(page.getByRole('listbox', { name: 'Comandos do Maestro' })).toBeVisible();
    await page.screenshot({ path: testInfo.outputPath(`qa-${variant}-slash.png`) });
    await input.press('Escape');

    await page.locator('summary[aria-label="Selecionar ou criar conversa"]').click();
    await expect(page.getByText('Segunda conversa de QA', { exact: true })).toBeVisible();
    const threadList = page.locator('.maestro-thread-listbox');
    const threadListBox = await threadList.boundingBox();
    expect(threadListBox).not.toBeNull();
    expect(await page.evaluate(({ x, y }) => {
      const topmost = document.elementFromPoint(x, y);
      return Boolean(topmost?.closest('.maestro-thread-listbox'));
    }, { x: threadListBox.x + 12, y: threadListBox.y + 12 })).toBe(true);
    await page.screenshot({ path: testInfo.outputPath(`qa-${variant}-threads.png`) });
    await page.keyboard.press('Escape');

    await page.evaluate(async (variant) => {
      const url = performance.getEntriesByType('resource').map((entry) => entry.name)
        .find((name) => new URL(name).pathname.endsWith('/src/store/workspaceStore.js'));
      const { useWorkspaceStore } = await import(url);
      const state = useWorkspaceStore.getState();
      state.updateThreadState(state.activeThreadId, {
        analysisStatus: 'checkpoint',
        checkpointData: {
          checkpoint_id: `qa-checkpoint-${variant}`,
          turn_id: 'qa-activity-turn',
          pergunta: 'Qual critério deve orientar a próxima etapa?',
          opcoes: [
            { id: 'prazo', label: 'Prazo de entrega', desc: 'Priorize a execução mais rápida.' },
            { id: 'preco', label: 'Preço unitário', desc: 'Priorize o menor preço comparável.' },
          ],
        },
        turns: [{ id: 'qa-activity-turn', outcome_status: 'awaiting_input' }],
      });
    }, variant);
    await expect(page.getByRole('dialog', { name: /Decisão do Usuário/ })).toBeVisible();
    await page.screenshot({ path: testInfo.outputPath(`qa-${variant}-checkpoint.png`) });
  });
}

for (const variant of ['current', 'assistant']) {
  for (const width of [390, 320]) {
    test(`Assistant UI: ${variant} thread contrast and activity touch target at ${width}`, async ({ page }) => {
      await openChat(page, { width, empty: true, variant });
      await patchStore(page, {
        activeThreadId: conversationId,
        showThinking: true,
        threads: [
          {
            id: conversationId,
            messages: [
              { id: 'contrast-question', role: 'user', content: 'Confira o andamento.' },
              {
                id: 'contrast-answer',
                role: 'assistant',
                status: { type: 'complete' },
                content: 'Execução concluída.',
                metadata: { custom: { turn_id: 'contrast-turn' } },
              },
            ],
            activity: [{
              id: 'contrast-reasoning',
              turn_id: 'contrast-turn',
              sequence: 1,
              event_type: 'reasoning',
              status: 'completed',
              summary: 'Validação concluída.',
              metadata: {},
            }],
            turns: [{ id: 'contrast-turn', outcome_status: 'completed' }],
            analysisStatus: 'idle',
          },
          {
            id: 'contrast-inactive',
            messages: [],
            activity: [],
            turns: [],
            analysisStatus: 'idle',
          },
        ],
      });

      const switcher = page.locator('summary[aria-label="Selecionar ou criar conversa"]');
      await switcher.click();
      const activeRow = page.locator('.maestro-thread-item[data-active]');
      const inactiveRow = page.locator('.maestro-thread-item[data-thread-id="contrast-inactive"]');
      await expect(activeRow).toBeVisible();
      await expect(inactiveRow).toBeVisible();

      for (const row of [activeRow, inactiveRow]) {
        const actions = row.locator('.maestro-thread-action');
        await expect(actions).toHaveCount(2);
        for (let index = 0; index < 2; index += 1) {
          const metric = await contrastMetric(actions.nth(index));
          expect(metric.ratio).toBeGreaterThanOrEqual(4.5);
          expect(metric.foreground).toBe(
            variant === 'assistant' ? 'rgb(93, 97, 88)' : 'rgb(148, 163, 184)',
          );
        }
      }

      await activeRow.getByRole('button', { name: /Renomear/ }).click();
      const activeInput = activeRow.getByRole('textbox', { name: 'Título da conversa' });
      await activeInput.fill('   ');
      await activeInput.press('Enter');
      const activeErrorMetric = await contrastMetric(activeRow.getByRole('alert'));
      expect(activeErrorMetric.ratio).toBeGreaterThanOrEqual(4.5);
      expect(activeErrorMetric.foreground).toBe(
        variant === 'assistant' ? 'rgb(166, 27, 27)' : 'rgb(252, 165, 165)',
      );
      await activeInput.press('Escape');

      if (!(await page.locator('.maestro-thread-switcher').evaluate((node) => node.open))) await switcher.click();
      const reopenedInactiveRow = page.locator('.maestro-thread-item[data-thread-id="contrast-inactive"]');
      await reopenedInactiveRow.getByRole('button', { name: /Renomear/ }).click();
      const inactiveInput = reopenedInactiveRow.getByRole('textbox', { name: 'Título da conversa' });
      await inactiveInput.fill('   ');
      await inactiveInput.press('Enter');
      const inactiveErrorMetric = await contrastMetric(reopenedInactiveRow.getByRole('alert'));
      expect(inactiveErrorMetric.ratio).toBeGreaterThanOrEqual(4.5);
      expect(inactiveErrorMetric.foreground).toBe(
        variant === 'assistant' ? 'rgb(166, 27, 27)' : 'rgb(252, 165, 165)',
      );
      await inactiveInput.press('Escape');

      const runTrigger = page.getByTestId('run-activity').getByRole('button', { name: 'Execução concluída' });
      await expect(runTrigger).toBeVisible();
      expect((await runTrigger.boundingBox()).height).toBeGreaterThanOrEqual(44);
    });
  }
}

async function contrastMetric(locator) {
  return locator.evaluate((node) => {
    const rgba = (value) => {
      const channels = value.match(/[\d.]+/g).map(Number);
      return [channels[0], channels[1], channels[2], channels[3] ?? 1];
    };
    const blend = (foreground, background) => {
      const alpha = foreground[3] + background[3] * (1 - foreground[3]);
      if (!alpha) return [0, 0, 0, 0];
      return [0, 1, 2].map((index) => (
        (foreground[index] * foreground[3]
          + background[index] * background[3] * (1 - foreground[3])) / alpha
      )).concat(alpha);
    };
    const luminance = (value) => value.slice(0, 3).map((channel) => {
      const c = channel / 255;
      return c <= .04045 ? c / 12.92 : ((c + .055) / 1.055) ** 2.4;
    }).reduce((sum, channel, index) => sum + channel * [.2126, .7152, .0722][index], 0);
    let background = [0, 0, 0, 0];
    let surface = node;
    while (surface) {
      background = blend(background, rgba(getComputedStyle(surface).backgroundColor));
      if (background[3] >= .999) break;
      surface = surface.parentElement;
    }
    const foreground = getComputedStyle(node).color;
    if (background[3] < .999) background = blend(background, [255, 255, 255, 1]);
    const a = luminance(rgba(foreground));
    const b = luminance(background);
    return {
      foreground,
      background: `rgb(${background.slice(0, 3).map((value) => Math.round(value)).join(', ')})`,
      ratio: (Math.max(a, b) + .05) / (Math.min(a, b) + .05),
    };
  });
}


test('Maestro AG-UI: contextual welcome follows the workspace without adding a message', async ({ page }, testInfo) => {
  await openChat(page, { empty: true, variant: 'assistant' });
  await expect(page.getByText('Maestro · Pesquisa de Preços', { exact: true })).toBeVisible();
  await patchStore(page, { currentWorkspace: {
    id: workspaceId, modo_operacao: 'benchmarking', descricao_necessidade: 'Obra de construção de calçada',
  } });
  await expect(page.getByText('Maestro · Benchmarking', { exact: true })).toBeVisible();
  await expect(page.getByTestId('active-chat-window').getByText('Obra de construção de calçada', { exact: true })).toBeVisible();
  await expect(page.locator('[data-slot="aui_message-group"]')).toBeEmpty();
  await expect(page.getByTestId('chat-composer-input')).toBeVisible();
  await page.screenshot({ path: testInfo.outputPath('welcome-desktop.png') });
  await page.setViewportSize({ width: 390, height: 844 });
  await expect(page.getByTestId('chat-composer-input')).toBeVisible();
  await page.screenshot({ path: testInfo.outputPath('welcome-mobile.png') });
});

test('Maestro AG-UI: public activity persists across live frames and completion', async ({ page }) => {
  await openChat(page, { empty: true, variant: 'assistant' });
  await expect(page.getByText('Maestro · Pesquisa de Preços', { exact: true })).toBeVisible();
  await page.evaluate(() => {
    Object.defineProperty(navigator, 'clipboard', { configurable: true, value: {
      async writeText(value) { window.__copiedAnswer = value; },
    } });
    const original = window.fetch.bind(window);
    window.fetch = async (url, options) => {
      if (!String(url).endsWith('/agui/run')) return original(url, options);
      const input = JSON.parse(options.body);
      window.__runInput = input;
      return new Response(new ReadableStream({ start(controller) {
        window.__emitAgUi = event => controller.enqueue(new TextEncoder().encode(`data: ${JSON.stringify(event)}\n\n`));
        window.__finishAgUi = () => {
          window.__emitAgUi({ type: 'RUN_FINISHED', threadId: input.threadId, runId: input.runId });
          controller.close();
        };
        window.__emitAgUi({ type: 'RUN_STARTED', threadId: input.threadId, runId: input.runId });
      } }), { headers: { 'Content-Type': 'text/event-stream' } });
    };
  });
  await page.getByTestId('chat-composer-input').fill('Consulte duas vezes e diga oi.');
  await page.getByTestId('chat-composer-input').press('Enter');
  await expect.poll(() => page.evaluate(() => Boolean(window.__emitAgUi))).toBe(true);
  const emit = events => page.evaluate(events => events.forEach(window.__emitAgUi), events);
  const activity = page.locator('[data-slot="run-activity"]');
  const trigger = activity.getByRole('button', { name: 'Trabalhando' });
  await emit([
    { type: 'TEXT_MESSAGE_START', messageId: 'comment', role: 'assistant' },
    { type: 'TEXT_MESSAGE_CONTENT', messageId: 'comment', delta: 'Vou verificar a fonte adicional.' },
    { type: 'TEXT_MESSAGE_END', messageId: 'comment' },
  ]);
  await expect(trigger).toBeVisible();
  await expect(trigger).not.toContainText('Processando');
  await expect(page.getByText('Vou verificar a fonte adicional.', { exact: true })).toHaveCount(0);
  await emit([
    { type: 'REASONING_MESSAGE_START', messageId: 'private', role: 'reasoning' },
    { type: 'REASONING_MESSAGE_CONTENT', messageId: 'private', delta: 'PRIVATE_SENTINEL' },
    { type: 'REASONING_MESSAGE_END', messageId: 'private' },
    { type: 'TOOL_CALL_START', toolCallId: 'one', toolCallName: 'buscar_pncp' },
    { type: 'TOOL_CALL_ARGS', toolCallId: 'one', delta: '{"query":"calçada","secret":"PRIVATE_SENTINEL"}' },
    { type: 'TOOL_CALL_END', toolCallId: 'one' },
  ]);
  await expect(activity).toHaveCount(1);
  await expect(trigger).toContainText('Buscando “calçada”');
  await trigger.click();
  await expect(activity.getByText('Vou verificar a fonte adicional.', { exact: true })).toBeVisible();
  await expect(activity.getByTestId('run-tool-call').getByText('Em andamento', { exact: true })).toBeVisible();
  await trigger.click();
  await emit([
    { type: 'TOOL_CALL_RESULT', toolCallId: 'one', messageId: 'r-one', role: 'tool', content: 'PRIVATE_SENTINEL' },
    { type: 'TEXT_MESSAGE_START', messageId: 'between', role: 'assistant' },
    { type: 'TEXT_MESSAGE_CONTENT', messageId: 'between', delta: 'Encontrei uma segunda referência.' },
    { type: 'TEXT_MESSAGE_END', messageId: 'between' },
  ]);
  await expect(trigger).toContainText('Buscando “calçada”');
  await expect(page.getByText('Encontrei uma segunda referência.', { exact: true })).toHaveCount(0);
  await emit([
    { type: 'TOOL_CALL_START', toolCallId: 'two', toolCallName: 'buscar_pncp' },
    { type: 'TOOL_CALL_ARGS', toolCallId: 'two', delta: '{"query":"pavimentação"}' },
    { type: 'TOOL_CALL_END', toolCallId: 'two' },
  ]);
  await expect(trigger).toContainText('Buscando “pavimentação”');
  await trigger.click();
  await expect(activity.getByTestId('run-tool-call')).toHaveCount(2);
  await expect(activity.getByText('Encontrei uma segunda referência.', { exact: true })).toBeVisible();
  await emit([
    { type: 'TOOL_CALL_RESULT', toolCallId: 'two', messageId: 'r-two', role: 'tool', content: 'PRIVATE_SENTINEL' },
    { type: 'TEXT_MESSAGE_START', messageId: 'final', role: 'assistant' },
    { type: 'TEXT_MESSAGE_CONTENT', messageId: 'final', delta: 'oi' },
    { type: 'TEXT_MESSAGE_END', messageId: 'final' },
  ]);
  await expect(activity.getByText('oi', { exact: true })).toBeVisible();
  await expect(page.getByText('oi', { exact: true })).toHaveCount(1);
  await trigger.click();
  await expect(trigger).toContainText('Buscando “pavimentação”');
  await expect(page.getByText('oi', { exact: true })).toHaveCount(0);
  await trigger.click();
  await expect(activity.getByText('oi', { exact: true })).toBeVisible();
  await page.evaluate(() => window.__finishAgUi());
  await expect(activity.getByRole('button', { name: /Trabalhou por/ })).toBeVisible();
  await expect(activity.getByTestId('run-tool-call')).toHaveCount(0);
  await expect(page.getByText('oi', { exact: true })).toBeVisible();
  await page.getByRole('button', { name: 'Copiar', exact: true }).click();
  await expect.poll(() => page.evaluate(() => window.__copiedAnswer)).toBe('oi');
  await activity.getByRole('button').click();
  await expect(activity.getByTestId('run-tool-call')).toHaveCount(2);
  await expect(activity.getByText('oi', { exact: true })).toHaveCount(0);
  await expect(activity.getByText('Concluída', { exact: true })).toHaveCount(2);
  await expect(page.locator('body')).not.toContainText('PRIVATE_SENTINEL');
  await expect(page.getByText('Pensando…', { exact: true })).toHaveCount(0);
});
