import { test, expect } from '@playwright/test';

for (const width of [1440, 320]) {
  test(`documentary object and referential presentation at ${width}px`, async ({ page }, testInfo) => {
    await page.setViewportSize({ width, height: 900 });
    const object = 'Aquisição de mobiliário para as unidades administrativas';
    const source = { source_id: 'tr', name: 'Termo de referência.pdf', sha256: 'tr-hash', selected: true };
    const entry = {
      itens: [{ item_key: '1', numero: '1', descricao: 'Mesa de aço', unidade: null, quantidade: null, incluir_na_pesquisa: true }],
      fonte_ids: ['tr'], source_hashes: { tr: 'tr-hash' }, selected_source_ids: ['tr'],
    };
    const history = [
      { revision_id: 'rev-1', sequence: 1, descricao_necessidade: 'Aquisição de mesas', criterios: { objeto: 'Aquisição de mesas', entry_reference: entry } },
      { revision_id: 'rev-2', sequence: 2, descricao_necessidade: object, criterios: { objeto: object, entry_reference: entry } },
    ];
    await page.route('**/api/**', route => {
      const url = new URL(route.request().url());
      const path = url.pathname;
      if (path.endsWith('/entry-reference')) return route.fulfill({ json: {
        workspace_id: 'issue-205', referential_revision: url.searchParams.get('referential_revision') || 'rev-2',
        objeto: object, descricao_necessidade: object, entry_reference: entry, sources: [source],
        sinonimos_tecnicos: ['mobiliário de aço'],
      } });
      if (path.endsWith('/referential-revisions')) return route.fulfill({ json: history });
      if (path.endsWith('/analysis-criteria')) return route.fulfill({ json: {
        version: 1, text: 'Priorizar requisitos comparáveis.', referential_revision: 'rev-2',
      } });
      if (path.endsWith('/referential-edit/sources')) return route.fulfill({ json: { referential_revision: 'rev-2', sources: [source] } });
      if (path.endsWith('/referential-edit')) return route.fulfill({ json: {
        base_revision: 'rev-2', descricao_necessidade: object,
        criterios: { objeto: object, entry_reference: entry, sinonimos_tecnicos: ['mobiliário de aço'] }, projection_conflict: false,
      } });
      return route.fulfill({ json: [] });
    });
    await page.goto('/');
    const homeObject = page.getByRole('textbox', { name: 'Objeto ou necessidade da contratação' });
    await homeObject.fill(object);
    expect(parseFloat(await homeObject.evaluate(el => getComputedStyle(el).fontSize))).toBeCloseTo(13.3333, 1);
    await page.screenshot({ path: testInfo.outputPath(`home-${width}.png`), animations: 'disabled' });
    await page.evaluate(async object => {
      const moduleUrl = performance.getEntriesByType('resource').map(entry => entry.name)
        .find(name => new URL(name).pathname.endsWith('/src/store/workspaceStore.js'));
      const { useWorkspaceStore } = await import(moduleUrl);
      useWorkspaceStore.setState({
        activeTab: 'workspace', isLoadingWorkspace: false,
        currentWorkspace: { id: 'issue-205', display_title: 'Mobiliário', descricao_necessidade: object,
          modo_operacao: 'benchmarking', active_referential_revision: 'rev-2' },
        browserRows: [], browserView: 'editais', browserTotals: { editais: 0, atas: 0, filtered: 0 },
        workspaceBrowserAppearance: 'clean',
      });
    }, object);
    await page.getByRole('button', { name: 'Consultar referencial' }).click();
    const dialog = page.getByRole('dialog').filter({ has: page.getByRole('button', { name: 'Fechar referencial' }) });
    const heading = dialog.getByRole('heading', { name: object });
    await expect(heading).toBeVisible();
    expect(parseFloat(await heading.evaluate(el => getComputedStyle(el).fontSize)))
      .toBeCloseTo(width <= 767 ? 12.3333 : 15.3333, 1);
    await expect(dialog.getByRole('heading', { name: 'Arquivos', exact: true })).toBeVisible();
    await expect(dialog.getByRole('link', { name: source.name })).toBeVisible();
    const terms = dialog.getByRole('heading', { name: 'Termos de apoio' }).locator('..');
    await expect(terms.locator('..')).not.toHaveAttribute('open', '');
    await page.screenshot({ path: testInfo.outputPath(`consulta-${width}.png`), animations: 'disabled' });
    await terms.focus();
    await page.keyboard.press('Enter');
    await expect(dialog.getByText('mobiliário de aço')).toBeVisible();
    await page.screenshot({ path: testInfo.outputPath(`termos-${width}.png`), animations: 'disabled' });
    await dialog.getByRole('button', { name: 'Editar referencial' }).click();
    await expect(dialog.getByRole('heading', { name: 'Arquivos', exact: true })).toBeVisible();
    await page.screenshot({ path: testInfo.outputPath(`edicao-${width}.png`), animations: 'disabled' });
  });
}
