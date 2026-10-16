import { test, expect } from '@playwright/test';

const proposal = {
  schema_version: 1,
  modo_operacao: 'pesquisa_precos',
  titulo_workspace: 'Teste de confirmação',
  objeto: 'Composição de referência',
  fontes: [],
  termos_busca: ['composição de referência'],
  itens: [{
    item_key: 'official-100015',
    numero: 1,
    descricao: 'Composição de referência',
    unidade: 'M2',
    quantidade: null,
    source_refs: [],
    incluir_na_pesquisa: false,
    confirmacao_excepcional: false,
    base_oficial: { sistema: 'SINAPI', codigo: '100015', source_ref: 'source-1' },
  }],
  lacunas: [],
  intencao_inicial: null,
};

async function mockPreparationApi(page) {
  await page.route('**/api/**', route => route.fulfill({ status: 200, json: [] }));
  await page.route('**/api/entry-preparations', route => route.fulfill({
    status: 201,
    json: { preparation_id: 'motion-prep', version: 1, token: 'test-token' },
  }));
  await page.route('**/api/entry-preparations/motion-prep/turns', route => route.fulfill({
    status: 200,
    contentType: 'text/event-stream',
    body: [
      `event: proposal\ndata: ${JSON.stringify({ preparation_id: 'motion-prep', version: 2, proposal })}\n\n`,
      `event: terminal\ndata: ${JSON.stringify({ status: 'completed', version: 2 })}\n\n`,
    ].join(''),
  }));
}

test('official-cost confirmation dialog closes with an exit animation and never changes the proposal on cancel', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'no-preference' });
  await page.setViewportSize({ width: 1280, height: 900 });
  await mockPreparationApi(page);
  await page.goto('/');

  await page.getByRole('textbox', { name: 'Objeto ou necessidade da contratação' }).fill('Composição de referência');
  await page.getByRole('radio', { name: 'Pesquisa de Preços' }).click();
  await page.getByRole('button', { name: 'Criar Workspace' }).click();
  await expect(page.getByRole('textbox', { name: 'Descrição do item 1' })).toHaveValue('Composição de referência');

  const row = page.getByRole('row').filter({ hasText: 'SINAPI 100015' });
  await row.getByRole('button', { name: 'Incluir na cesta' }).click();
  const dialog = page.getByRole('alertdialog', { name: 'Incluir item fora da pesquisa?' });
  await expect(dialog).toBeVisible();
  const closingAnimation = dialog.evaluate(node => new Promise(resolve => {
    const timeout = window.setTimeout(() => {
      observer.disconnect();
      resolve('');
    }, 1000);
    const observer = new MutationObserver(() => {
      if (node.dataset.phase !== 'exiting') return;
      observer.disconnect();
      requestAnimationFrame(() => {
        window.clearTimeout(timeout);
        resolve(getComputedStyle(node).animationName);
      });
    });
    observer.observe(node, { attributes: true, attributeFilter: ['data-phase'] });
  }));
  await dialog.getByRole('button', { name: 'Manter fora da cesta' }).click();
  expect(await closingAnimation).toBe('home-confirmation-dialog-out');
  await expect(dialog).toBeHidden();
  await expect(row.getByText('Fora da pesquisa')).toBeVisible();
});

test('Home entry remains within narrow and desktop viewport widths', async ({ page }) => {
  await page.route('**/api/**', route => route.fulfill({ status: 200, json: [] }));
  await page.goto('/');
  const entry = page.getByRole('textbox', { name: 'Objeto ou necessidade da contratação' });
  await expect(entry).toBeVisible();

  for (const width of [320, 390, 540, 760, 1080, 1440]) {
    await page.setViewportSize({ width, height: 900 });
    await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
    const bounds = await entry.boundingBox();
    expect(bounds).not.toBeNull();
    expect(bounds.x + bounds.width).toBeLessThanOrEqual(width + 1);
  }
});
