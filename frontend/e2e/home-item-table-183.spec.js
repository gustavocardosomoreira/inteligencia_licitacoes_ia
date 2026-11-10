import { test, expect } from '@playwright/test';

for (const width of [320, 1440]) {
  test(`complex entry requests a table and resumes in the existing review at ${width}px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 });
    await page.route('**/api/**', route => route.fulfill({ json: [] }));
    await page.route('**/api/entry-preparations', route => route.fulfill({
      status: 201, json: { preparation_id: 'issue-183', token: 'fixture-only', version: 1 },
    }));
    let uploads = 0;
    let turns = 0;
    await page.route('**/api/entry-preparations/issue-183/files', route => {
      uploads += 1;
      const body = route.request().postData();
      expect(body).toContain('name="role"');
      expect(body).toContain('items');
      return route.fulfill({ status: 201, json: { version: 3, sources: [{
        source_id: 'table-source', role: 'items', name: 'itens.csv', state: 'ready',
      }] } });
    });
    await page.route('**/api/entry-preparations/issue-183/turns', route => {
      turns += 1;
      const payload = turns === 1 ? { version: 2 } : {
        version: 4, proposal: {
          schema_version: 1, modo_operacao: 'pesquisa_precos', titulo_workspace: 'Mobiliário',
          objeto: 'Aquisição de mobiliário', fontes: ['table-source'],
          itens: [{ item_key: 'table-source-1', numero: '1.10',
            descricao: 'Mesa de aço preto, 95 cm, com garantia de cinco anos.',
            unidade: 'UN', quantidade: 1, incluir_na_pesquisa: true,
            base_oficial: null, confirmacao_excepcional: false, source_refs: ['table-source'] }],
          termos_busca: ['mesa de aço'], lacunas: ['Item 1.10: conferir quantidade.'],
          intencao_inicial: null,
        },
      };
      return route.fulfill({ contentType: 'text/event-stream', body:
        `event: ${turns === 1 ? 'table_required' : 'proposal'}\ndata: ${JSON.stringify(payload)}\n\n`
        + `event: terminal\ndata: ${JSON.stringify({ status: 'completed', version: payload.version })}\n\n`,
      });
    });
    await page.goto('/');
    await page.getByRole('textbox', { name: 'Objeto ou necessidade da contratação' }).fill('Relação extensa');
    await page.getByRole('radio', { name: 'Pesquisa de Preços' }).check();
    await expect(page.getByText('Obrigatória para mais de 15 itens.')).toBeVisible();
    await page.getByRole('button', { name: 'Ver formato' }).click();
    await expect(page.getByText(/Use as colunas Item/)).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    await page.getByRole('button', { name: 'Ver formato' }).click();
    await page.screenshot({ path: `test-results/issue183/entry-${width}.png`, fullPage: true });
    await page.getByRole('button', { name: 'Criar Workspace' }).click();
    await expect(page.getByText(/Importe a tabela para continuar/)).toBeVisible();
    await page.screenshot({ path: `test-results/issue183/required-${width}.png`, fullPage: true });
    await expect(page.getByRole('textbox', { name: 'Objeto ou necessidade da contratação' })).toHaveValue('Relação extensa');
    await page.getByLabel('Importar tabela de itens').setInputFiles({
      name: 'itens.csv', mimeType: 'text/csv',
      buffer: Buffer.from('Item;Descrição;Unidade;Quantidade\n1.10;Mesa de aço;UN;1'),
    });
    await page.getByRole('button', { name: 'Tentar interpretar novamente' }).click();
    await expect(page.getByRole('heading', { name: 'Confirme a pesquisa de preços' })).toBeVisible();
    await expect(page.getByRole('region', { name: 'Pontos para conferir' })).toContainText('conferir quantidade');
    await expect(page.getByRole('cell', { name: '1.10', exact: true })).toBeVisible();
    await expect(page.getByText('Mesa de aço preto, 95 cm, com garantia de cinco anos.')).toBeVisible();
    expect(uploads).toBe(1);
    expect(turns).toBe(2);
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    await page.screenshot({ path: `test-results/issue183/review-${width}.png`, fullPage: true });
  });
}
