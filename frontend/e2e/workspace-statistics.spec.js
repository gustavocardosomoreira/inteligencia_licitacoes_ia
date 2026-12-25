import { expect, test } from '@playwright/test';

const workspaceId = 'statistics-204';
const editalRows = [
  { title: 'Manutenção preventiva de elevadores', valor_homologado: 132400 },
  { title: 'Assistência técnica e fornecimento de peças', valor_homologado: 104760 },
  { title: 'Manutenção integral de elevadores', valor_estimado: 118200 },
  { title: 'Vistoria de elevador de serviço', valor_estimado: 8200 },
  { title: 'Inspeção de equipamento de acessibilidade', valor_homologado: 9600 },
  { title: 'Serviço continuado de manutenção', valor_homologado: 44300 },
  { title: 'Manutenção de elevadores em prédios públicos', valor_estimado: 58660 },
  { title: 'Conservação preventiva de plataformas', valor_homologado: 95750 },
  { title: 'Manutenção de elevadores com peças', valor_estimado: 178500 },
  { title: 'Modernização de elevadores', valor_homologado: 1240000 },
  { title: 'Manutenção corretiva, item sem custo', valor_homologado: 0 },
  { title: 'Ajuste de valor informado no edital', valor_homologado: -450 },
  { title: 'Manutenção de elevadores com orçamento sigiloso', valor_estimado: 250000, sigiloso: true },
  { title: 'Manutenção de plataforma com valor pendente' },
].map((row, index) => ({
  candidate_id: index + 1,
  objeto: row.title,
  orgao_nome: 'Instituto Federal de Educação',
  local: 'Rio de Janeiro / RJ',
  modalidade: 'Pregão eletrônico',
  data_atualizacao: '2026-11-18',
  ...row,
}));
const nextPage = [{ ...editalRows[0], candidate_id: 50, title: 'Manutenção de elevadores no segundo lote' }];

async function workspaceStoreAction(page, action, ...args) {
  return page.evaluate(async ({ action, args }) => {
    const storeUrl = performance.getEntriesByType('resource').map(entry => entry.name)
      .find(name => new URL(name).pathname.endsWith('/src/store/workspaceStore.js'));
    const { useWorkspaceStore } = await import(storeUrl);
    return useWorkspaceStore.getState()[action](...args);
  }, { action, args });
}

async function openStatisticsWorkspace(page, { width, mode, reducedMotion, contextual = false }) {
  await page.setViewportSize({ width, height: 900 });
  await page.emulateMedia({ reducedMotion });
  const browserRequests = [];
  const unexpectedRequests = [];
  const workspace = (id, capability = mode) => ({
    id, nome: 'Manutenção de elevadores', modo_operacao: capability, total_candidates: 15,
  });
  await page.route('**/api/**', route => {
    const request = route.request();
    const url = new URL(request.url());
    if (url.pathname.endsWith('/browser')) {
      const offset = Number(url.searchParams.get('offset'));
      const isAtas = url.searchParams.get('view') === 'atas';
      const target = url.searchParams.get('target_candidate_id');
      const query = url.searchParams.get('q') || '';
      browserRequests.push({ offset, isAtas, target, query });
      const population = contextual && query
        ? editalRows.filter(row => row.objeto.toLowerCase().includes(query.toLowerCase()))
        : editalRows;
      const rows = isAtas ? [] : offset ? nextPage : population;
      return route.fulfill({ json: {
        rows, offset, total: isAtas ? 0 : query ? population.length : 15,
        total_candidates: query ? population.length : 15, total_atas: 0,
        ...(target ? { target: {
          found: editalRows.some(row => String(row.candidate_id) === target),
          hidden_by_filter: !rows.some(row => String(row.candidate_id) === target),
        } } : {}),
      } });
    }
    if (contextual && /\/workspace\/[^/]+\/capability$/.test(url.pathname) && request.method() === 'PATCH') {
      const id = url.pathname.split('/').at(-2);
      return route.fulfill({ json: workspace(id, request.postDataJSON().modo_operacao) });
    }
    if (contextual && /^\/api\/workspace\/[^/]+$/.test(url.pathname) && request.method() === 'GET') {
      return route.fulfill({ json: workspace(url.pathname.split('/').at(-1)) });
    }
    if (contextual && request.method() !== 'GET') unexpectedRequests.push(request.url());
    if (url.pathname.endsWith('/analysis-criteria')) return route.fulfill({ json: { version: 0, text: '' } });
    return route.fulfill({ json: [] });
  });
  await page.goto('/');
  await page.evaluate(async ({ workspaceId, mode, pageSize }) => {
    const storeUrl = performance.getEntriesByType('resource').map(entry => entry.name)
      .find(name => new URL(name).pathname.endsWith('/src/store/workspaceStore.js'));
    const { useWorkspaceStore } = await import(storeUrl);
    useWorkspaceStore.setState({
      activeTab: 'workspace', isLoadingWorkspace: false,
      currentWorkspace: { id: workspaceId, nome: 'Manutenção de elevadores', modo_operacao: mode, total_candidates: 15 },
      browserPageSize: pageSize, browserView: 'editais', workspaceBrowserAppearance: 'clean',
    });
    await useWorkspaceStore.getState().loadBrowserPage(workspaceId, { view: 'editais', offset: 0 });
  }, { workspaceId, mode, pageSize: editalRows.length });
  return { browserRequests, unexpectedRequests };
}

for (const scenario of [
  { width: 1440, mode: 'pesquisa_precos' },
  { width: 390, mode: 'benchmarking' },
]) {
  test(`filters only the visible Editais page in ${scenario.mode} at ${scenario.width}px`, async ({ page }, testInfo) => {
    const { width, mode } = scenario;
    const { browserRequests } = await openStatisticsWorkspace(page, { width, mode, reducedMotion: 'reduce' });

    const openPanel = page.getByRole('button', { name: 'Abrir painel Estatísticas' });
    await openPanel.click();
    const panel = page.getByRole('region', { name: 'Estatísticas da lista visível' });
    const distribution = panel.getByRole('region', { name: 'Distribuição dos valores' });
    const range = distribution.getByRole('button', { name: 'Acima de R$ 10 mil até R$ 100 mil: 3 editais' });
    const chartBars = distribution.locator('.MuiBarChart-element');
    await expect(chartBars).toHaveCount(6);
    await expect(panel.getByText('12 editais com valor')).toBeVisible();
    await page.evaluate(() => document.fonts.ready);
    if (!process.env.SKIP_STATISTICS_SCREENSHOTS) {
      await page.screenshot({ path: testInfo.outputPath('estatisticas.png'), animations: 'disabled' });
    }

    const chartBar = chartBars.nth(3);
    await chartBar.hover();
    await expect(page.getByRole('tooltip')).toContainText('Acima de R$ 10 mil até R$ 100 mil');
    await chartBar.click();
    await expect(range).toHaveAttribute('aria-pressed', 'true');
    const cards = page.locator('.candidate-list > [data-candidate-id]');
    await expect(cards).toHaveCount(3);
    await expect(panel.getByText('3 editais com valor')).toBeVisible();
    await expect(distribution.getByRole('button', { name: 'Acima de R$ 1 milhão: 1 edital' })).toBeVisible();
    expect(browserRequests).toEqual([{ offset: 0, isAtas: false, target: null, query: '' }]);
    await page.mouse.move(1, 1);
    if (!process.env.SKIP_STATISTICS_SCREENSHOTS) {
      await page.screenshot({ path: testInfo.outputPath('estatisticas-filtradas.png'), animations: 'disabled' });
    }

    if (width >= 900) {
      // The list's own clear action must remain reachable with the rail open.
      await page.getByRole('button', { name: 'Limpar faixa de valor', exact: true }).click({ timeout: 5000 });
      await expect(cards).toHaveCount(editalRows.length);
      await expect(range).toHaveAttribute('aria-pressed', 'false');
      await range.click();
      await expect(cards).toHaveCount(3);
    }

    const clear = panel.getByRole('button', { name: 'Limpar faixa', exact: true });
    await clear.click();
    await expect(range).toBeFocused();
    await expect(cards).toHaveCount(editalRows.length);
    await range.focus();
    await range.press('Enter');
    await expect(range).toHaveAttribute('aria-pressed', 'true');
    await expect(cards).toHaveCount(3);
    if (width < 768) {
      await page.setViewportSize({ width: 320, height: 900 });
      await expect(panel).toBeVisible();
      expect(await panel.evaluate(element => element.scrollWidth - element.clientWidth)).toBeLessThanOrEqual(1);
    }
    await panel.getByRole('button', { name: 'Limpar faixa', exact: true }).press('Escape');
    await expect(openPanel).toBeFocused();
    const nextButton = page.getByRole('button', { name: 'Próxima', exact: true });
    await expect(nextButton).toBeEnabled();
    await nextButton.click();
    await expect(cards).toHaveCount(1);
    await expect(page.getByText(nextPage[0].title, { exact: true })).toBeVisible();
    await expect(page.getByRole('button', { name: 'Limpar faixa de valor' })).toHaveCount(0);
    await expect(nextButton).toBeDisabled();

    await page.getByRole('tab', { name: /^Atas/ }).click();
    await openPanel.click();
    await expect(panel.getByText('Sem estatística de valor para Atas.')).toBeVisible();
    await expect(distribution).toHaveCount(0);
  });
}

test('reconciles the selected price range across search, workspace, capability and Maestro reveal', async ({ page }) => {
  const { browserRequests, unexpectedRequests } = await openStatisticsWorkspace(page, {
    width: 1440, mode: 'pesquisa_precos', reducedMotion: 'reduce', contextual: true,
  });
  const openPanel = page.getByRole('button', { name: 'Abrir painel Estatísticas' });
  const panel = page.getByRole('region', { name: 'Estatísticas da lista visível' });
  const range = panel.getByRole('button', { name: 'Acima de R$ 10 mil até R$ 100 mil: 3 editais' });
  const clear = page.getByRole('button', { name: 'Limpar faixa de valor' });
  const cards = page.locator('.candidate-list > [data-candidate-id]');
  const ensurePanel = async () => {
    if (await openPanel.isVisible()) await openPanel.click();
    await expect(panel).toBeVisible();
  };
  const selectRange = async () => {
    await ensurePanel();
    await range.click();
    await expect(range).toHaveAttribute('aria-pressed', 'true');
    await expect(cards).toHaveCount(3);
  };

  await selectRange();
  const search = page.getByRole('searchbox', { name: 'Buscar no Workspace' });
  await search.fill('Modernização');
  await search.press('Enter');
  await expect(clear).toHaveCount(0);
  await expect(cards).toHaveCount(1);
  await expect(panel.getByText('1 edital com valor')).toBeVisible();
  await expect(page.getByText('Modernização de elevadores', { exact: true })).toBeVisible();
  expect(browserRequests).toContainEqual({ offset: 0, isAtas: false, target: null, query: 'Modernização' });
  await search.fill('');
  await search.press('Enter');
  await expect(panel.getByText('12 editais com valor')).toBeVisible();

  await selectRange();
  await workspaceStoreAction(page, 'loadWorkspace', 'statistics-204-other');
  await expect(clear).toHaveCount(0);
  await expect(cards).toHaveCount(editalRows.length);
  await ensurePanel();
  await expect(panel.getByText('12 editais com valor')).toBeVisible();

  await selectRange();
  await workspaceStoreAction(page, 'switchWorkspaceCapability', 'benchmarking');
  await expect(clear).toHaveCount(0);
  await expect(cards).toHaveCount(editalRows.length);
  await ensurePanel();
  await expect(panel.getByText('12 editais com valor')).toBeVisible();

  await selectRange();
  await page.evaluate(() => window.dispatchEvent(new CustomEvent('maestro:destacar_candidato', {
    detail: { candidate_id: 10 },
  })));
  await expect.poll(() => browserRequests.some(request => request.target === '10')).toBe(true);
  await expect(page.locator('.candidate-list > [data-candidate-id="10"]')).toBeVisible();
  await expect(clear).toHaveCount(0);
  await expect(panel.getByText('12 editais com valor')).toBeVisible();
  expect(unexpectedRequests).toEqual([]);
});

test('restores mobile statistics focus after animated Escape and clears from the list', async ({ page }) => {
  await openStatisticsWorkspace(page, {
    width: 390, mode: 'benchmarking', reducedMotion: 'no-preference', contextual: true,
  });
  const openPanel = page.getByRole('button', { name: 'Abrir painel Estatísticas' });
  const panel = page.getByRole('region', { name: 'Estatísticas da lista visível' });
  const range = panel.getByRole('button', { name: 'Acima de R$ 10 mil até R$ 100 mil: 3 editais' });
  await openPanel.click();
  await range.click();
  await expect(range).toHaveAttribute('aria-pressed', 'true');
  await range.press('Escape');
  await expect(openPanel).toBeFocused();
  await expect(panel).toHaveCount(0);
  const cards = page.locator('.candidate-list > [data-candidate-id]');
  await expect(cards).toHaveCount(3);
  await page.getByRole('button', { name: 'Limpar faixa de valor' }).click();
  await expect(cards).toHaveCount(editalRows.length);
  await expect(page.getByRole('button', { name: 'Limpar faixa de valor' })).toHaveCount(0);
});
