import { test, expect } from '@playwright/test';

const item = { item_key: 'item-1', numero: '1.10', descricao: 'Banco com estofado, estrutura de aço galvanizado, capacidade 150 kg.',
  unidade: 'UN', quantidade: 1, incluir_na_pesquisa: true, base_oficial: null, confirmacao_excepcional: false, source_refs: [] };
const base = { schema_version: 1, modo_operacao: 'pesquisa_precos', titulo_workspace: 'Mobiliário',
  objeto: 'Aquisição de banco para alojamento', fontes: [], itens: [item], termos_busca: ['banco estofado'], lacunas: [], intencao_inicial: null };

async function setup(page, { count = 1, mode = 'pesquisa_precos' } = {}) {
  const requests = [];
  const saved = [];
  let version = 1;
  const proposal = { ...base, modo_operacao: mode, itens: mode === 'benchmarking' ? []
    : Array.from({ length: count }, (_, index) => ({ ...item, item_key: `item-${index}`, numero: `${index + 1}.10` })) };
  await page.route('**/api/**', route => route.fulfill({ json: [] }));
  await page.route('**/api/entry-preparations', route => route.fulfill({ status: 201,
    json: { preparation_id: 'transition', token: 'fixture-only', version } }));
  await page.route('**/api/entry-preparations/transition/turns', route => {
    const body = route.request().postDataJSON(); requests.push(body); version += 1;
    const next = body.search_terms_only ? { ...body.proposal, termos_busca: ['banco aço galvanizado'] } : proposal;
    return route.fulfill({ contentType: 'text/event-stream', body:
      `event: proposal\ndata: ${JSON.stringify({ proposal: next, version })}\n\nevent: terminal\ndata: {"status":"completed","version":${version}}\n\n` });
  });
  await page.route('**/api/entry-preparations/transition/proposal', route => {
    const body = route.request().postDataJSON(); saved.push(body.proposal); version += 1;
    return route.fulfill({ json: { version, proposal: body.proposal } });
  });
  await page.route('**/api/entry-preparations/transition/confirm', route => route.fulfill({ status: 201,
    json: { workspace_id: 81, discovery_status: 'pending' } }));
  await page.goto('/');
  const object = page.getByRole('textbox', { name: 'Objeto ou necessidade da contratação' });
  await object.fill('Preciso de bancos para o alojamento. Texto original com condições de entrega.');
  await page.getByRole('radio', { name: mode === 'benchmarking' ? 'Benchmarking' : 'Pesquisa de Preços' }).check();
  return { object, requests, saved };
}

for (const width of [320, 1440]) {
  test(`continuous review, grid editing and terms update at ${width}px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 });
    const { object, requests } = await setup(page);
    await object.evaluate(element => { element.dataset.continuity = 'same-field'; });
    await page.screenshot({ path: `test-results/issue183/transition-entry-${width}.png`, fullPage: true });
    await page.getByRole('button', { name: 'Criar Workspace' }).click();
    await expect(page.getByRole('heading', { name: 'Confirme a pesquisa de preços' })).toBeVisible();
    await expect(page.locator('#home-text')).toHaveAttribute('data-continuity', 'same-field');
    await expect(page.getByRole('textbox', { name: 'Objeto', exact: true })).toHaveValue(base.objeto);
    expect(parseFloat(await page.locator('#home-text').evaluate(element => getComputedStyle(element).fontSize)))
      .toBeCloseTo(13.3333, 1);
    await expect(page.getByRole('region', { name: 'Workspaces recentes' })).toBeVisible();
    expect(await page.locator('label[for="home-text"]').evaluate(element => getComputedStyle(element).fontSize)).toBe('14px');
    expect(await page.locator('.home-search-terms').getAttribute('open')).toBeNull();
    await expect(page.getByRole('textbox', { name: 'O que você deseja ajustar?' })).toHaveCount(0);
    await page.getByRole('gridcell', { name: item.descricao }).click();
    const editor = page.getByRole('textbox', { name: 'Descrição do item 1.10' });
    await editor.fill('Banco com encosto e estrutura de aço galvanizado.');
    await editor.press('Tab');
    await expect(page.getByRole('gridcell', { name: 'Banco com encosto e estrutura de aço galvanizado.' })).toBeVisible();
    await expect(page.getByText('Revisar', { exact: true })).toBeVisible();
    await page.getByRole('button', { name: 'Confirmar pesquisa ampla' }).click();
    await expect(page.getByText('Atualize os termos ou confirme que os revisou antes de continuar.')).toBeVisible();
    await page.getByRole('button', { name: 'Atualizar termos' }).click();
    await expect(page.getByText('Revisar', { exact: true })).toHaveCount(0);
    expect(requests[1].search_terms_only).toBe(true);
    expect(requests[1].proposal.itens[0].descricao).toBe('Banco com encosto e estrutura de aço galvanizado.');
    await expect(page.getByRole('textbox', { name: 'Termo 1' })).toHaveValue('banco aço galvanizado');
    await page.getByRole('button', { name: 'Pedir ajuste à IA' }).click();
    await expect(page.getByRole('textbox', { name: 'O que você deseja ajustar?' })).toBeVisible();
    await page.getByRole('button', { name: 'Cancelar', exact: true }).click();
    await page.getByRole('button', { name: 'Atualizar termos' }).scrollIntoViewIfNeeded();
    const termsButton = await page.getByRole('button', { name: 'Atualizar termos' }).boundingBox();
    expect(termsButton.x).toBeGreaterThanOrEqual(0);
    expect(termsButton.x + termsButton.width).toBeLessThanOrEqual(width);
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    await page.screenshot({ path: `test-results/issue183/transition-review-${width}.png`, fullPage: true });
  });
}

test('hundreds of imported rows stay in a bounded grid with all pages accessible', async ({ page }) => {
  await setup(page, { count: 220 });
  await page.getByRole('button', { name: 'Criar Workspace' }).click();
  await expect(page.getByRole('grid')).toBeVisible();
  expect(await page.locator('.home-item-grid').evaluate(element => element.getBoundingClientRect().height)).toBeLessThanOrEqual(440);
  await page.getByRole('button', { name: /próxima página/i }).click();
  await page.getByRole('button', { name: /próxima página/i }).click();
  await page.locator('.MuiDataGrid-virtualScroller').evaluate(element => { element.scrollTop = element.scrollHeight; });
  await expect(page.getByRole('gridcell', { name: '220.10', exact: true })).toBeVisible();
  await expect(page.getByRole('region', { name: 'Workspaces recentes' })).toBeVisible();
});

test('switching capability preserves the reviewed items without another interpretation', async ({ page }) => {
  const { requests } = await setup(page);
  const patches = [];
  await page.route('**/api/entry-preparations/transition', route => {
    patches.push(route.request().postDataJSON());
    return route.fulfill({ json: { version: 3 } });
  });
  await page.getByRole('button', { name: 'Criar Workspace' }).click();
  await page.getByRole('textbox', { name: 'Objeto', exact: true }).fill('Objeto corrigido');
  await page.getByRole('radio', { name: 'Benchmarking' }).click();
  await expect(page.getByRole('heading', { name: 'Confirme o objeto do Benchmarking' })).toBeVisible();
  await expect(page.getByRole('textbox', { name: 'Objeto', exact: true })).toHaveValue('Objeto corrigido');
  await expect(page.getByRole('gridcell', { name: item.descricao })).toBeVisible();
  expect(patches[0].modo_operacao).toBe('benchmarking');
  expect(requests).toHaveLength(1);
});

test('Benchmarking expands its optional question and shared items', async ({ page }) => {
  await setup(page, { mode: 'benchmarking' });
  await page.getByRole('button', { name: 'Criar Workspace' }).click();
  await expect(page.getByRole('heading', { name: 'O que você quer descobrir?' })).toBeVisible();
  await expect(page.getByRole('grid')).toHaveCount(1);
  await expect(page.getByRole('button', { name: 'Avaliar economicidade' })).toHaveCount(0);
  await expect(page.getByRole('button', { name: 'Confirmar e abrir Workspace' })).toBeVisible();
  await expect(page.getByRole('radio', { name: 'Benchmarking' })).toBeChecked();
});

test('clicking confirm commits the active quantity cell before sending the proposal', async ({ page }) => {
  const { saved } = await setup(page);
  await page.getByRole('button', { name: 'Criar Workspace' }).click();
  await page.getByRole('gridcell', { name: '1', exact: true }).click();
  await page.getByRole('textbox', { name: 'Quantidade do item 1.10' }).fill('2,5');
  await page.getByRole('button', { name: 'Confirmar pesquisa ampla' }).click();
  await expect.poll(() => saved.length).toBe(1);
  expect(saved[0].itens[0].quantidade).toBe(2.5);
});

test('an invalid active quantity cannot be confirmed and Escape restores its original value', async ({ page }) => {
  const { saved } = await setup(page);
  await page.getByRole('button', { name: 'Criar Workspace' }).click();
  await page.getByRole('gridcell', { name: '1', exact: true }).click();
  const editor = page.getByRole('textbox', { name: 'Quantidade do item 1.10' });
  await editor.fill('0');
  await expect(editor).toHaveValue('0');
  await expect(page.getByRole('alert')).toContainText('quantidade válida');
  await page.getByRole('button', { name: 'Confirmar pesquisa ampla' }).click();
  await expect(page.getByRole('alert')).toContainText('quantidade válida');
  expect(saved).toHaveLength(0);
  await editor.press('Escape');
  await expect(page.getByRole('gridcell', { name: '1', exact: true })).toBeVisible();
});
