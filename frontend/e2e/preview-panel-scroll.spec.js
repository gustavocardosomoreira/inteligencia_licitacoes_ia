import { test, expect } from '@playwright/test';

// Run against the local Vite server with E2E_BASE_URL set: no backend is needed.
test.setTimeout(30_000);

async function openPreview(page, { width = 1440, placement = 'below', appearance = 'normal', count = 3 } = {}) {
  await page.setViewportSize({ width, height: 900 });
  await page.route('**/api/**', route => route.fulfill({ json: [] }));
  await page.goto('/');
  await page.locator('.codex-header').waitFor();
  await page.evaluate(async ({ placement, appearance, count }) => {
    const url = performance.getEntriesByType('resource').map(entry => entry.name)
      .find(name => new URL(name).pathname.endsWith('/src/store/workspaceStore.js'));
    const { useWorkspaceStore } = await import(url);
    const candidate = {
      id: 42, title: 'Edital de teste', description: 'Aquisição de equipamentos',
      numero_controle_pncp: '00394411000109-1-000042/2026',
      orgao_nome: 'Município de Teste', municipio: 'Maricá', uf: 'RJ',
      link_sistema_origem: 'https://example.org/edital',
    };
    useWorkspaceStore.setState({
      activeTab: 'workspace', currentWorkspace: { id: 'preview-offline', nome: 'Preview offline', modo_operacao: 'pesquisa_precos' },
      candidates: Array.from({ length: 15 }, (_, index) => ({ ...candidate, id: 42 + index })),
      browserRows: [], browserTotals: { editais: 15, atas: 0, filtered: 15 },
      workspaceDetailPlacement: placement, workspaceBrowserAppearance: appearance,
      isPreviewOpen: true, isFetchingDetail: false, isFetchingFiles: false,
      selectedCandidateDetail: {
        candidate, metadata: {}, arquivos: [], atas: [], contratos: [],
        items: Array.from({ length: count }, (_, index) => ({
          numeroItem: index + 1, descricao: `Equipamento ${index + 1}`, quantidade: 10,
          unidadeMedida: 'UN', valorUnitarioEstimado: 100, valorTotal: 1000,
        })),
      },
    });
  }, { placement, appearance, count });
  await expect(page.getByTestId('candidate-preview-panel')).toBeVisible();
  await page.locator('.candidate-preview-detail-nav').scrollIntoViewIfNeeded();
}

for (const appearance of ['normal', 'clean']) {
  for (const [width, placement] of [[320, 'below'], [390, 'below'], [768, 'below'], [1440, 'below'], [1440, 'side']]) {
    test(`${appearance} ${width}px ${placement}: four labels fit and navigation has no overflow`, async ({ page }) => {
      await openPreview(page, { width, placement, appearance });
      const geometry = await page.locator('.candidate-preview-detail-nav').evaluate(nav => {
        const tabs = nav.querySelector('[role="tablist"]');
        return {
          navHeight: nav.getBoundingClientRect().height,
          tabsHeight: tabs.getBoundingClientRect().height,
          overflowX: tabs.scrollWidth - tabs.clientWidth,
          overflowY: tabs.scrollHeight - tabs.clientHeight,
          clipped: [...tabs.querySelectorAll('button')].filter(button => {
            const range = document.createRange();
            range.selectNodeContents(button.firstChild);
            const label = range.getBoundingClientRect();
            const rect = button.getBoundingClientRect();
            return label.left < rect.left || label.right > rect.right || label.bottom > rect.bottom;
          }).map(button => button.textContent.trim()),
        };
      });
      expect(geometry, JSON.stringify(geometry)).toMatchObject({ overflowX: 0, overflowY: 0, clipped: [] });
      expect(geometry.tabsHeight).toBe(width <= 560 ? 44 : 36);
      expect(geometry.navHeight).toBe(width <= 560 ? 88 : 36);
      const preview = page.getByTestId('candidate-preview-panel');
      for (const label of ['Itens', 'Documentos', 'Atas', 'Contratos']) {
        const tab = preview.getByRole('tab', { name: new RegExp(`^${label}`) });
        await tab.click();
        await expect(preview.getByRole('tabpanel')).toHaveAttribute('aria-labelledby', await tab.getAttribute('id'));
        expect(await tab.evaluate(button => {
          const range = document.createRange();
          range.selectNodeContents(button.firstChild);
          const label = range.getBoundingClientRect();
          const rect = button.getBoundingClientRect();
          return label.left >= rect.left && label.right <= rect.right;
        })).toBe(true);
      }
      expect(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth)).toBe(false);
    });
  }
}

for (const target of ['.candidate-preview-items-table', '.candidate-preview-detail-nav']) {
  test(`wheel over ${target} scrolls the outer candidate list`, async ({ page }) => {
    await openPreview(page);
    const list = page.locator('.workspace-browser-list');
    const before = await list.evaluate(el => el.scrollTop);
    await page.locator(target).hover();
    await page.mouse.wheel(0, 180);
    await expect.poll(() => list.evaluate(el => el.scrollTop), { timeout: 3000 }).toBeGreaterThan(before + 20);
  });
}

test('side detail scrolls internally then chains at its boundary', async ({ page }) => {
  await openPreview(page, { placement: 'side', count: 80 });
  const content = page.getByTestId('candidate-detail-scroll');
  const list = page.locator('.workspace-browser-list');
  await page.locator('.candidate-preview-items-table').hover({ position: { x: 120, y: 80 } });
  await page.mouse.wheel(0, 180);
  await expect.poll(() => content.evaluate(el => el.scrollTop), { timeout: 3000 }).toBeGreaterThan(20);
  await content.evaluate(el => { el.scrollTop = el.scrollHeight; });
  const before = await list.evaluate(el => el.scrollTop);
  // locator.hover() scrolls sticky elements into view, resetting the inner scroll.
  const nav = await page.locator('.candidate-preview-detail-nav').boundingBox();
  await page.mouse.move(nav.x + 50, nav.y + 15);
  await page.mouse.wheel(0, 180);
  await expect.poll(() => list.evaluate(el => el.scrollTop), { timeout: 3000 }).toBeGreaterThan(before + 20);
  const afterDown = await list.evaluate(el => el.scrollTop);
  await content.evaluate(el => { el.scrollTop = 0; });
  const topNav = await page.locator('.candidate-preview-detail-nav').boundingBox();
  await page.mouse.move(topNav.x + 50, topNav.y + 15);
  await page.mouse.wheel(0, -100);
  await expect.poll(() => list.evaluate(el => el.scrollTop), { timeout: 3000 }).toBeLessThan(afterDown - 20);
});

test('short fixed side detail passes wheel input directly to the list', async ({ page }) => {
  await openPreview(page, { placement: 'side' });
  const list = page.locator('.workspace-browser-list');
  const before = await list.evaluate(el => el.scrollTop);
  await page.locator('.candidate-preview-items-table').hover();
  await page.mouse.wheel(0, 180);
  await expect.poll(() => list.evaluate(el => el.scrollTop), { timeout: 3000 }).toBeGreaterThan(before + 20);
});

test.describe('touch scrolling', () => {
  test.use({ hasTouch: true, isMobile: true });
  test('tablet touch controls and tabs have fixed 44px rows', async ({ page }) => {
    await openPreview(page, { width: 768 });
    await expect(page.locator('.candidate-preview-detail-nav')).toHaveCSS('height', '88px');
    await expect(page.locator('.candidate-preview-tabs')).toHaveCSS('height', '44px');
    for (const tab of await page.locator('.candidate-preview-tabs button').all()) {
      expect((await tab.boundingBox()).height).toBe(44);
    }
  });
  test('vertical drag chains to the list and horizontal drag still pans the table', async ({ page, context }) => {
    await openPreview(page, { width: 320 });
    const list = page.locator('.workspace-browser-list');
    const table = page.locator('.candidate-preview-table-wrap');
    const session = await context.newCDPSession(page);
    async function drag(dx, dy) {
      const box = await table.boundingBox();
      const x = box.x + Math.min(box.width - 20, 200);
      const y = box.y + 70;
      await session.send('Input.dispatchTouchEvent', { type: 'touchStart', touchPoints: [{ x, y }] });
      for (let step = 1; step <= 8; step++) {
        await session.send('Input.dispatchTouchEvent', { type: 'touchMove', touchPoints: [{ x: x + dx * step / 8, y: y + dy * step / 8 }] });
        await page.waitForTimeout(20);
      }
      await session.send('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] });
    }
    const before = await list.evaluate(el => el.scrollTop);
    await drag(0, -120);
    await expect.poll(() => list.evaluate(el => el.scrollTop), { timeout: 3000 }).toBeGreaterThan(before + 20);
    await page.locator('.candidate-preview-detail-nav').scrollIntoViewIfNeeded();
    await drag(-120, 0);
    await expect.poll(() => table.evaluate(el => el.scrollLeft), { timeout: 3000 }).toBeGreaterThan(20);
    expect(await table.evaluate(el => el.scrollWidth > el.clientWidth)).toBe(true);
  });
});
