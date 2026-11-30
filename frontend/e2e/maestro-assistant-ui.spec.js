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

async function openChat(page, { width = 1440, layout = 'floating', long = false } = {}) {
  await page.setViewportSize({ width, height: 1000 });
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await page.route('**/api/**', async (route) => {
    const path = new URL(route.request().url()).pathname;
    let payload = [];
    if (path.endsWith('/activity')) payload = { activity: [], turns: [] };
    if (path.endsWith('/chat')) payload = { messages: [] };
    if (path.endsWith('/browser')) payload = { rows: [], total: 0 };
    if (path.endsWith('/references')) payload = [{ candidate_id: 37, title: 'Elevador de teste', reference: '@candidate-37' }];
    await route.fulfill({ json: payload });
  });
  await page.goto('/');
  const messages = [
    { id: 'question', role: 'user', content: 'Compare os preços e apresente as fontes.' },
    { id: 'answer', role: 'assistant', status: { type: 'complete' }, content: answer, metadata: { custom: { turn_id: 'completed-turn' } } },
    ...(long ? Array.from({ length: 20 }, (_, i) => ({ id: `old-${i}`, role: 'assistant', status: { type: 'complete' }, content: `Registro ${i + 1}. ${'Análise documental e comparação das condições de fornecimento. '.repeat(5)}` })) : []),
  ];
  await patchStore(page, {
    activeTab: 'workspace', currentWorkspace: { id: workspaceId, nome: 'Pesquisa de preços — equipamentos', modo_operacao: 'pesquisa_precos' },
    activeThreadId: conversationId, conversationsLoadedForWorkspace: workspaceId,
    threads: [{ id: conversationId, title: 'Comparação de preços', messages, activity: [], turns: [], analysisStatus: 'idle' }],
    candidates: [], browserRows: [], defaultChatLayout: layout,
  });
  await page.getByTestId('resting-chat-pill').click();
  await expect(page.getByTestId('active-chat-window')).toBeVisible();
}

async function contrastRatios(table) {
  return table.evaluate((table) => {
    const rgb = (s) => s.match(/[\d.]+/g).slice(0, 3).map(Number);
    const luminance = (color) => rgb(color).map((channel) => {
      const c = channel / 255;
      return c <= .04045 ? c / 12.92 : ((c + .055) / 1.055) ** 2.4;
    }).reduce((sum, channel, i) => sum + channel * [.2126, .7152, .0722][i], 0);
    return [...table.querySelectorAll('th, td')].map((cell) => {
      let surface = cell;
      while (getComputedStyle(surface).backgroundColor === 'rgba(0, 0, 0, 0)') surface = surface.parentElement;
      const text = luminance(getComputedStyle(cell).color), background = luminance(getComputedStyle(surface).backgroundColor);
      return (Math.max(text, background) + .05) / (Math.min(text, background) + .05);
    });
  });
}

for (const options of [{ width: 1440, layout: 'floating' }, { width: 1440, layout: 'drawer' }, { width: 390 }, { width: 320 }]) {
  test(`Assistant UI: table contrast, copy and multiline at ${options.width}/${options.layout || 'mobile'}`, async ({ page, context }, testInfo) => {
    const errors = [];
    page.on('pageerror', (error) => errors.push(error.message));
    await context.grantPermissions(['clipboard-read', 'clipboard-write']);
    await openChat(page, options);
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
    await page.getByRole('button', { name: 'Copiar resposta', exact: true }).click();
    expect((await page.evaluate(() => navigator.clipboard.readText())).replace(/\r\n/g, '\n')).toBe(answer);
    const region = page.getByRole('region', { name: 'Tabela da resposta' });
    await region.focus();
    expect(await region.evaluate((el) => el.scrollWidth >= el.clientWidth)).toBe(true);
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    await page.screenshot({ path: testInfo.outputPath('conversation.png') });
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
  await openChat(page);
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
