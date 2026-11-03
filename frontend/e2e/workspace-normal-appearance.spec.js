import { test, expect } from '@playwright/test';

// Entirely isolated: no request reaches a real Workspace or provider.
async function openFixture(page, { appearance = 'normal', width = 1440, placement = 'below' } = {}) {
  await page.setViewportSize({ width, height: 950 });
  await page.route('**/api/**', route => route.fulfill({ json: [] }));
  await page.goto('/');
  await page.locator('.codex-header').waitFor();
  await page.evaluate(async ({ appearance, placement }) => {
    const url = performance.getEntriesByType('resource').map(entry => entry.name)
      .find(name => new URL(name).pathname.endsWith('/src/store/workspaceStore.js'));
    const { useWorkspaceStore } = await import(url);
    const candidate = {
      id: 42, title: 'Edital de teste', description: 'Aquisição de notebooks',
      orgao_nome: 'Município de Teste', local: 'Imbé/RS',
      numero_controle_pncp: '00394411000109-1-000042/2026', valor_estimado: 1000,
      metadata_json: { itens: [{ descricao: 'Notebook', quantidade: 2, unidadeMedida: 'UN' }] },
    };
    useWorkspaceStore.setState({
      activeTab: 'workspace', currentWorkspace: { id: 'normal-style-fixture', nome: 'Notebook', modo_operacao: 'pesquisa_precos' },
      candidates: [candidate, { ...candidate, id: 43, title: 'Outro edital' }],
      browserRows: [], browserTotals: { editais: 2, atas: 0, filtered: 2 },
      hydrationLifecycle: 'idle', isLoadingWorkspace: false, isLoadingBrowser: false,
      workspaceBrowserAppearance: appearance, workspaceDetailPlacement: placement,
      isPreviewOpen: true, isFetchingDetail: false, isFetchingFiles: false,
      candidateSelectionByWorkspace: {},
      selectedCandidateDetail: {
        candidate, metadata: {}, arquivos: [], atas: [], contratos: [],
        items: [{ numeroItem: 1, descricao: 'Notebook', quantidade: 2, unidadeMedida: 'UN' }],
      },
    });
  }, { appearance, placement });
  await expect(page.getByTestId('candidate-preview-panel')).toBeVisible();
  await page.evaluate(() => document.fonts.ready);
}

for (const width of [1440, 390, 320]) {
  test(`Normal ${width}px: unified surface, table-header tabs and Ctrl-only selection`, async ({ page }) => {
    await openFixture(page, { width });
    const card = page.getByTestId('single-card-container').first();
    const panel = page.getByTestId('candidate-preview-panel');
    await expect(card.getByText('Detalhes abertos')).toHaveCount(0);
    await expect(card).toHaveCSS('background-image', 'none');
    await expect(card).toHaveCSS('background-color', 'rgb(255, 255, 255)');
    await expect(card).toHaveCSS('box-shadow', 'none');
    const geometry = await page.evaluate(() => {
      const c = document.querySelector('.candidate-card');
      const p = document.querySelector('.candidate-preview-panel');
      return p.getBoundingClientRect().top - c.getBoundingClientRect().bottom;
    });
    expect(Math.abs(geometry)).toBeLessThanOrEqual(1);
    const header = panel.locator('th').first();
    const headerColor = await header.evaluate(el => getComputedStyle(el).color);
    const headerBackground = await header.evaluate(el => getComputedStyle(el).backgroundColor);
    await expect(panel.locator('.candidate-preview-detail-nav')).toHaveCSS('background-color', headerBackground);
    for (const label of ['Itens', 'Documentos', 'Atas', 'Contratos']) {
      const tab = panel.getByRole('tab', { name: new RegExp(`^${label}`) });
      await expect(tab).toHaveCSS('font-size', '13px');
      await expect(tab).toHaveCSS('color', headerColor);
      await expect(tab.locator('span')).toBeVisible();
      await expect(tab.locator('span')).toHaveCSS('font-size', '13px');
      expect(await tab.evaluate(el => {
        const range = document.createRange();
        range.selectNodeContents(el.firstChild);
        const label = range.getBoundingClientRect();
        const button = el.getBoundingClientRect();
        return label.left >= button.left - 1 && label.right <= button.right + 1;
      })).toBe(true);
    }
    const background = await page.locator('.workspace-shell').evaluate(el => getComputedStyle(el).backgroundColor);
    await expect(page.locator('.workspace-browser-list')).toHaveCSS('background-color', background);

    // Ctrl selection keeps its existing green treatment even while details are open.
    await card.locator('[data-candidate-title-control]').click({ modifiers: ['Control'] });
    await expect(card).toHaveAttribute('data-multiselected', 'true');
    await expect(card).toHaveCSS('background-color', 'rgb(248, 255, 254)');
    await expect(card).toHaveCSS('border-left-color', 'rgb(94, 234, 212)');
    await expect(card).toHaveCSS('box-shadow', 'rgb(15, 118, 110) 3px 0px 0px 0px inset');
    await expect(page.locator('.workspace-browser-list')).toHaveCSS('background-color', background);
  });
}

for (const width of [1440, 390, 320]) {
test(`CleanPNCP ${width}px shares Normal detail tabs but retains its open-detail indicator`, async ({ page }) => {
  await openFixture(page, { appearance: 'clean', width });
  const card = page.getByTestId('single-card-container').first();
  await expect(card.getByText('Detalhes abertos')).toBeVisible();
  await expect(card).toHaveCSS('box-shadow', 'none');
  await expect(card).toHaveCSS('background-image', 'none');
  expect(await card.locator('.candidate-card-layout').evaluate(el =>
    getComputedStyle(el, '::after').content)).toBe('none');
  await expect(page.locator('.candidate-preview-detail-nav')).toHaveCSS('background-color', 'rgb(248, 250, 252)');
  await expect(page.locator('.candidate-preview-detail-nav')).toHaveCSS('box-shadow', 'none');
  for (const tab of await page.locator('.candidate-preview-tabs button').all()) {
    await expect(tab).toHaveCSS('font-size', '13px');
    await expect(tab.locator('span')).toBeVisible();
    await expect(tab.locator('span')).toHaveCSS('font-size', '13px');
  }
});
}

test('Normal lateral detail remains separate and does not reshape its source card', async ({ page }) => {
  await openFixture(page, { placement: 'side' });
  const card = page.getByTestId('single-card-container').first();
  await expect(card).toHaveCSS('border-bottom-left-radius', '6px');
  await expect(card).toHaveCSS('margin-bottom', '8px');
  await expect(card).toHaveCSS('background-image', 'none');
  const marker = await card.locator('.candidate-card-layout').evaluate(el => {
    const style = getComputedStyle(el, '::after');
    return { content: style.content, width: style.width, color: style.backgroundColor };
  });
  expect(marker).toEqual({ content: '""', width: '2px', color: 'rgb(154, 171, 185)' });
  await expect(card.getByText('Detalhes abertos')).toHaveCount(0);
  await expect(page.getByTestId('candidate-preview-panel')).toHaveAttribute('data-detail-placement', 'side');
});

for (const appearance of ['normal', 'clean']) {
test(`${appearance} lateral context uses the application font, including labels and values`, async ({ page }) => {
  await openFixture(page, { appearance, placement: 'side' });
  const family = await page.getByTestId('single-card-container').first()
    .evaluate(el => getComputedStyle(el).fontFamily);
  for (const selector of [
    '.candidate-preview-side-context', '.candidate-preview-side-title',
    '.candidate-preview-side-meta', '.candidate-preview-side-meta b',
    '.candidate-preview-side-values', '.candidate-preview-side-values b',
  ]) {
    await expect(page.locator(selector).first()).toHaveCSS('font-family', family);
  }
  if (appearance === 'clean') {
    const panel = page.getByTestId('candidate-preview-panel');
    await expect(panel).toHaveCSS('border-top-width', '1px');
    await expect(panel).toHaveCSS('border-bottom-width', '1px');
    await expect(panel).toHaveCSS('border-top-color', 'rgb(216, 224, 230)');
    await expect(panel).toHaveCSS('border-bottom-color', 'rgb(216, 224, 230)');
  }
});
}

for (const appearance of ['normal', 'clean']) {
  test(`${appearance} side-context title returns to its card without opening duplicate inline items`, async ({ page }) => {
    await openFixture(page, { appearance, placement: 'side' });
    await page.route('**/api/workspace/normal-style-fixture/browser?**', route => route.fulfill({ json: {
      rows: [{ kind: 'edital', candidate_id: 42, title: 'Edital de teste',
        numero_controle_pncp: '00394411000109-1-000042/2026', objeto: 'Aquisição de notebooks' }],
      offset: 0, total: 1, total_candidates: 1, total_atas: 0,
      target: { found: true, hidden_by_filter: false },
    } }));
    const panel = page.getByTestId('candidate-preview-panel');
    await panel.getByRole('button', { name: 'Voltar ao card de Edital de teste', exact: true }).click();
    await expect(page.getByTestId('single-card-container')).toHaveCount(1);
    await expect(panel).toHaveAttribute('data-detail-placement', 'side');
    await expect(panel.getByRole('cell', { name: 'Notebook', exact: true })).toBeVisible();
    await expect(page.getByTestId('items-section')).toHaveCount(0);
  });
}

test('Normal does not join an out-of-filter detail to an unrelated last card', async ({ page }) => {
  await openFixture(page);
  await page.evaluate(async () => {
    const url = performance.getEntriesByType('resource').map(entry => entry.name)
      .find(name => new URL(name).pathname.endsWith('/src/store/workspaceStore.js'));
    const { useWorkspaceStore } = await import(url);
    useWorkspaceStore.setState({ candidates: [{ id: 43, title: 'Outro edital' }] });
  });
  const unrelated = page.getByTestId('single-card-container');
  await expect(unrelated).toHaveCSS('border-bottom-left-radius', '6px');
  await expect(unrelated).toHaveCSS('margin-bottom', '8px');
});

test.describe('Firefox fractional-scale separator regression', () => {
  for (const appearance of ['normal', 'clean']) {
  for (const placement of ['below', 'side']) {
    test(`${appearance} ${placement}: tabs/items separator paints one thin line at different card positions`, async ({ playwright, baseURL }) => {
      const browser = await playwright.firefox.launch();
      const page = await browser.newPage({ baseURL, deviceScaleFactor: 1.25 });
      try {
        await openFixture(page, { appearance, placement });
        for (const id of [42, 43]) {
          await page.evaluate(async id => {
            const url = performance.getEntriesByType('resource').map(entry => entry.name)
              .find(name => new URL(name).pathname.endsWith('/src/store/workspaceStore.js'));
            const { useWorkspaceStore: store } = await import(url);
            store.setState(state => ({ selectedCandidateDetail: {
              ...state.selectedCandidateDetail, candidate: state.candidates.find(c => c.id === id),
            } }));
          }, id);
          const nav = page.locator('.candidate-preview-detail-nav');
          await nav.scrollIntoViewIfNeeded();
          // Wait for the existing detail entrance; do not sample a moving/fading surface.
          await page.waitForTimeout(250);
          const rect = await nav.boundingBox();
          // Sample the full screenshot: a cropped shot can snap the fractional origin.
          const shot = await page.screenshot();
          const inkRows = await page.evaluate(async ({ base64, rect }) => {
            const bitmap = await createImageBitmap(await (await fetch(`data:image/png;base64,${base64}`)).blob());
            const canvas = document.createElement('canvas');
            canvas.width = bitmap.width;
            canvas.height = bitmap.height;
            const context = canvas.getContext('2d');
            context.drawImage(bitmap, 0, 0);
            // Away from the active-tab underline and the table header's text.
            const x = Math.floor((rect.x + rect.width * 0.6) * devicePixelRatio);
            const yStart = Math.floor((rect.y + rect.height) * devicePixelRatio) - 3;
            const { data } = context.getImageData(x, yStart, 1, 6);
            let rows = 0, inkPixels = 0;
            for (let y = 0; y < 6; y++) {
              if (data[y * 4] < 244 && data[y * 4 + 1] < 247) rows++;
              // Normalize coverage against the actual surface (#f8fafc) and
              // border (#cbd5e1), rather than counting antialiased pixels as
              // multiple borders. A 1 CSS px line is 1.25 device px at this scale.
              inkPixels += Math.max(0, (248 - data[y * 4]) / (248 - 203));
            }
            bitmap.close();
            return { rows, inkPixels };
          }, { base64: shot.toString('base64'), rect });
          // Preserve the existing Normal pixel-snapping regression. Clean's
          // rounded clip can antialias the same single border across two rows.
          if (appearance === 'normal') expect(inkRows.rows).toBe(1);
          else expect(inkRows.rows).toBeLessThanOrEqual(2);
          expect(inkRows.inkPixels, `Candidate ${id}: separator must be one thin border`).toBeGreaterThan(0.8);
          expect(inkRows.inkPixels).toBeLessThanOrEqual(1.35);
        }
      } finally {
        await browser.close();
      }
    });
  }
  }
});
