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
      if (body.includes('invalida.csv')) return route.fulfill({ status: 422, json: {
        detail: { message: 'A planilha precisa das quatro colunas.', retryable: false },
      } });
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
            unidade: 'UN', quantidade: null, incluir_na_pesquisa: true,
            base_oficial: null, confirmacao_excepcional: false, source_refs: ['table-source'] }],
          termos_busca: ['mesa de aço'], lacunas: ['Tabela, posição 1, item 1.10: quantidade não informada.'],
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
    await expect(page.getByRole('group', { name: 'Área para soltar tabela de itens' })).toBeVisible();
    const formatHelp = page.getByRole('button', { name: 'Ver formato da tabela de itens' });
    await formatHelp.hover();
    await expect(page.getByRole('tooltip')).toBeVisible();
    await page.mouse.move(0, 0);
    await expect(page.getByRole('tooltip')).toBeHidden();
    await formatHelp.click();
    await expect(page.getByText(/Use as colunas Item/)).toBeVisible();
    await expect(page.getByText(/A coluna opcional Pesquisar aceita Sim ou Não/)).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    await formatHelp.click();
    await page.mouse.move(0, 0);
    await expect(page.getByRole('tooltip')).toBeHidden();
    if (width === 1440) {
      const textarea = page.getByRole('textbox', { name: 'Objeto ou necessidade da contratação' });
      const dropZone = page.getByRole('group', { name: 'Área para soltar tabela de itens' });
      const beforeText = await textarea.boundingBox();
      const beforeDrop = await dropZone.boundingBox();
      await textarea.evaluate(element => { element.style.height = `${element.getBoundingClientRect().height + 80}px`; });
      const afterText = await textarea.boundingBox();
      const afterDrop = await dropZone.boundingBox();
      expect(Math.abs((beforeText.y + beforeText.height - beforeDrop.y) - (afterText.y + afterText.height - afterDrop.y))).toBeLessThan(2);
    }
    await page.screenshot({ path: `test-results/issue183/entry-${width}.png`, fullPage: true });
    await page.getByRole('button', { name: 'Criar Workspace' }).click();
    await expect(page.getByText(/Importe a tabela para continuar/)).toBeVisible();
    await page.screenshot({ path: `test-results/issue183/required-${width}.png`, fullPage: true });
    await expect(page.getByRole('textbox', { name: 'Objeto ou necessidade da contratação' })).toHaveValue('Relação extensa');
    const dropTable = async names => {
      const transfer = await page.evaluateHandle(names => {
        const transfer = new DataTransfer();
        for (const name of names) transfer.items.add(new File([
          'Item;Descrição;Unidade;Quantidade\n1.10;Mesa de aço;UN;1',
        ], name, { type: 'text/csv' }));
        return transfer;
      }, names);
      await page.getByRole('group', { name: 'Área para soltar tabela de itens' }).dispatchEvent('drop', { dataTransfer: transfer });
      await transfer.dispose();
    };
    await dropTable(['a.csv', 'b.csv']);
    await expect(page.getByText('Envie uma única tabela de itens por vez.')).toBeVisible();
    expect(uploads).toBe(0);
    await dropTable(['invalida.csv']);
    await expect(page.getByText('A planilha precisa das quatro colunas.')).toBeVisible();
    await expect(page.getByLabel('Falha na validação')).toBeVisible();
    await page.screenshot({ path: `test-results/issue183/failed-${width}.png`, fullPage: true });
    expect(turns).toBe(1);
    if (width === 1440) await dropTable(['itens.csv']);
    else await page.getByLabel('Importar tabela de itens').setInputFiles({
        name: 'itens.csv', mimeType: 'text/csv',
        buffer: Buffer.from('Item;Descrição;Unidade;Quantidade\n1.10;Mesa de aço;UN;1'),
      });
    await expect(page.getByLabel('Tabela validada')).toBeVisible();
    await page.screenshot({ path: `test-results/issue183/imported-${width}.png`, fullPage: true });
    expect(turns).toBe(1);
    await page.getByRole('button', { name: 'Tentar interpretar novamente' }).click();
    await expect(page.getByRole('heading', { name: 'Confirme a pesquisa de preços' })).toBeVisible();
    await expect(page.getByRole('region', { name: 'Arquivos considerados' })).toHaveCount(0);
    await expect(page.getByRole('region', { name: 'Pontos para conferir' })).toContainText('quantidade não informada');
    await expect(page.getByRole('cell', { name: '1.10', exact: true })).toBeVisible();
    await expect(page.getByText('Mesa de aço preto, 95 cm, com garantia de cinco anos.')).toBeVisible();
    const itemRow = page.getByRole('row').filter({ hasText: 'Mesa de aço preto' });
    await itemRow.getByRole('button', { name: 'Retirar da pesquisa' }).click();
    await expect(itemRow.getByText('Fora da pesquisa')).toBeVisible();
    await expect(page.getByRole('button', { name: 'Confirmar pesquisa ampla' })).toBeDisabled();
    await itemRow.getByRole('button', { name: 'Incluir na pesquisa' }).click();
    await expect(itemRow.getByText('Pesquisar no PNCP')).toBeVisible();
    expect(uploads).toBe(2);
    expect(turns).toBe(2);
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    await page.screenshot({ path: `test-results/issue183/review-${width}.png`, fullPage: true });
  });
}
