import { expect, test } from '@playwright/test';

// Only the HTTP boundary is simulated. The Workspace, modal, MUI grid and CSS
// are the actual application. Geometry assertions describe the approved Stitch
// composition; screenshots remain evidence for human visual acceptance.
test('desktop referential keeps a compact shared composition in consultation, edit, diff and history', async ({ page }, testInfo) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  const id = 'desktop-referential-polish';
  const current = 'Manutenção de elevadores de até três paradas';
  const previous = 'Manutenção de elevadores de até duas paradas';
  const rows = [
    { item_key: 'a', numero: '1', descricao: 'Manutenção preventiva de elevadores', unidade: 'MÊS', quantidade: 12, incluir_na_pesquisa: true, source_refs: [] },
    { item_key: 'b', numero: '2', descricao: 'Inspeção técnica anual', unidade: 'UN', quantidade: 2, incluir_na_pesquisa: true, source_refs: [] },
  ];
  const source = { source_id: 'tr', name: 'Termo de referência.pdf', sha256: 'tr-hash', selected: true };
  const extra = { source_id: 'etp', name: 'Estudo técnico.pdf', sha256: 'etp-hash', selected: false };
  const entry = { itens: rows, intencao_inicial: 'Quais requisitos são comparáveis?', fonte_ids: ['tr', 'etp'], source_hashes: { tr: 'tr-hash', etp: 'etp-hash' }, selected_source_ids: ['tr'] };
  const oldEntry = { ...entry, itens: [{ ...rows[0], quantidade: 10 }] };
  const history = [
    { revision_id: 'rev-1', sequence: 1, confirmed_at: '2026-12-20T13:00:00Z', descricao_necessidade: previous, criterios: { objeto: previous, entry_reference: oldEntry } },
    { revision_id: 'rev-2', sequence: 2, confirmed_at: '2026-12-21T13:00:00Z', descricao_necessidade: current, criterios: { objeto: current, entry_reference: entry } },
  ];
  const writes = [];
  await page.route('**/api/**', route => {
    const request = route.request();
    const url = new URL(request.url());
    const path = url.pathname;
    if (path.endsWith('/referential-revisions/confirm')) { writes.push(request.postDataJSON()); return route.fulfill({ status: 409, json: {} }); }
    if (path.endsWith('/entry-reference')) {
      const historical = url.searchParams.get('referential_revision') === 'rev-1';
      return route.fulfill({ json: { workspace_id: id, referential_revision: historical ? 'rev-1' : 'rev-2', objeto: historical ? previous : current, entry_reference: historical ? oldEntry : entry, sources: [source] } });
    }
    if (path.endsWith('/referential-revisions')) return route.fulfill({ json: history });
    if (path.endsWith('/referential-edit/sources')) return route.fulfill({ json: { referential_revision: 'rev-2', sources: [source, extra] } });
    if (path.endsWith('/referential-edit')) return route.fulfill({ json: { base_revision: 'rev-2', descricao_necessidade: current, criterios: { objeto: current, entry_reference: entry }, projection_conflict: false } });
    if (path.endsWith('/analysis-criteria')) return route.fulfill({ json: { version: 1, text: 'Priorizar escopos comparáveis.', referential_revision: 'rev-2' } });
    if (path.endsWith('/investigations')) return route.fulfill({ json: [{ id: 'later', primary_capability: 'pesquisa_precos', question: 'Qual o prazo de atendimento?' }] });
    return route.fulfill({ json: [] });
  });
  await page.goto('/');
  await page.evaluate(async ({ id, current }) => {
    const storeUrl = performance.getEntriesByType('resource').map(resource => resource.name).find(name => new URL(name).pathname.endsWith('/src/store/workspaceStore.js'));
    const { useWorkspaceStore } = await import(storeUrl);
    useWorkspaceStore.setState({ activeTab: 'workspace', isLoadingWorkspace: false,
      currentWorkspace: { id, display_title: 'Elevadores', descricao_necessidade: current, modo_operacao: 'pesquisa_precos', active_referential_revision: 'rev-2' },
      browserRows: [], browserView: 'editais', browserTotals: { editais: 0, atas: 0, filtered: 0 }, workspaceBrowserAppearance: 'clean' });
  }, { id, current });
  await expect(page.getByRole('heading', { name: 'Elevadores', exact: true })).toBeVisible();
  await page.getByRole('button', { name: 'Consultar referencial' }).click();
  const dialog = page.getByRole('dialog').filter({ has: page.getByRole('button', { name: 'Fechar referencial' }) });
  const header = dialog.locator('.workspace-referential-title');
  const files = dialog.locator('.workspace-research-files');
  const grid = dialog.getByRole('grid');
  await expect(header.getByRole('heading', { name: current })).toBeVisible();
  await expect(dialog.getByText(current, { exact: true })).toHaveCount(1);
  await expect(files.getByRole('link', { name: source.name })).toBeVisible();
  await expect(grid).toHaveCount(1);
  const gap = (await files.boundingBox()).y - ((await header.boundingBox()).y + (await header.boundingBox()).height);
  expect(gap).toBeGreaterThanOrEqual(12);
  expect(gap).toBeLessThanOrEqual(32);
  expect(Math.round((await dialog.boundingBox()).width)).toBe(760);
  await expect(dialog.locator('.workspace-reference-grid.MuiDataGrid-root')).toHaveCSS('background-color', 'rgb(241, 245, 249)');
  await page.evaluate(() => document.fonts.ready);
  const cdp = await page.context().newCDPSession(page);
  await cdp.send('DOM.enable');
  await cdp.send('CSS.enable');
  const { root } = await cdp.send('DOM.getDocument');
  for (const selector of ['.workspace-reference-heading-text .workspace-reference-title-edit', '.workspace-reference-grid [data-field="descricao"][role="gridcell"] .workspace-reference-grid-description']) {
    const { nodeId } = await cdp.send('DOM.querySelector', { nodeId: root.nodeId, selector });
    const { fonts } = await cdp.send('CSS.getPlatformFontsForNode', { nodeId });
    expect(fonts.some(font => font.isCustomFont && font.familyName.includes('Raleway') && font.glyphCount > 0), `${selector}: ${JSON.stringify(fonts)}`).toBe(true);
  }
  await cdp.detach();
  await expect(grid.getByRole('gridcell', { name: rows[0].descricao })).toHaveCSS('font-size', '12.5px');
  const rowHeight = (await grid.getByRole('row').filter({ hasText: rows[0].descricao }).boundingBox()).height;
  expect(rowHeight).toBeGreaterThanOrEqual(36);
  expect(rowHeight).toBeLessThanOrEqual(48);
  await expect(dialog.getByText('Qual o prazo de atendimento?')).toBeVisible();
  await page.screenshot({ path: testInfo.outputPath('01-consulta-desktop.png'), animations: 'disabled' });
  const criteria = dialog.getByRole('heading', { name: 'Critérios de análise' });
  await criteria.click();
  await expect(dialog.getByText('Priorizar escopos comparáveis.', { exact: true })).toBeVisible();
  await page.screenshot({ path: testInfo.outputPath('08-criterios-desktop.png'), animations: 'disabled' });
  await criteria.click();

  await header.getByRole('button', { name: current }).click();
  const title = header.getByRole('textbox', { name: 'Objeto / necessidade' });
  await expect(title).toHaveValue(current);
  await expect(title).toBeFocused();
  await page.screenshot({ path: testInfo.outputPath('06-edicao-titulo-desktop.png'), animations: 'disabled' });
  await expect(files.getByRole('button', { name: `Retirar ${source.name} do referencial` })).toBeVisible();
  await expect(dialog.locator('.workspace-reference-grid.MuiDataGrid-root')).toHaveCSS('background-color', 'rgb(255, 255, 255)');
  await expect(dialog.getByText(/Base de edição:|As alterações ficam apenas nesta sessão/)).toHaveCount(0);
  await expect(dialog.getByRole('heading', { name: 'Critérios de análise' })).toBeVisible();
  await expect(dialog.getByText('Qual o prazo de atendimento?')).toBeVisible();
  await title.fill('Manutenção de elevadores de até cinco paradas');
  await grid.getByRole('textbox', { name: 'Quantidade do item 1' }).fill('12,5');
  await files.getByRole('button', { name: 'Adicionar fontes referenciais' }).click();
  await files.getByRole('checkbox', { name: extra.name }).check();
  await files.getByRole('button', { name: 'Adicionar fontes referenciais' }).click();
  await page.screenshot({ path: testInfo.outputPath('02-edicao-desktop.png'), animations: 'disabled' });
  const toolbar = dialog.locator('.workspace-reference-section-toolbar');
  await toolbar.getByRole('button', { name: 'Salvar' }).click();
  await expect(toolbar.getByRole('button', { name: 'Confirmar' })).toBeVisible();
  await expect(header.locator('del')).toHaveText('três');
  await expect(header.locator('ins')).toHaveText('cinco');
  await expect(header.locator('del')).toHaveCSS('background-color', 'rgb(255, 215, 213)');
  await expect(header.locator('ins')).toHaveCSS('background-color', 'rgb(204, 242, 212)');
  await expect(grid.locator('[data-field="quantidade"] del')).toHaveText('12');
  await expect(grid.locator('[data-field="quantidade"] ins')).toHaveText('12,5');
  await expect(files.locator('ins')).toHaveText(extra.name);
  expect(writes).toHaveLength(0);
  await page.screenshot({ path: testInfo.outputPath('03-diff-desktop.png'), animations: 'disabled' });
  await toolbar.getByRole('button', { name: 'Voltar à edição' }).click();
  await toolbar.getByRole('button', { name: 'Adicionar item' }).click();
  await grid.getByRole('textbox', { name: 'Descrição do item 3' }).fill('Atendimento de emergência');
  await grid.getByRole('textbox', { name: 'Unidade do item 3' }).fill('UN');
  await grid.getByRole('textbox', { name: 'Quantidade do item 3' }).fill('4');
  await grid.getByRole('button', { name: 'Ações do item 2' }).click();
  await page.getByRole('menuitem', { name: 'Remover item 2' }).click();
  await toolbar.getByRole('button', { name: 'Salvar' }).click();
  await expect(grid.getByText('Item incluído')).toBeVisible();
  await expect(grid.getByText('Item removido')).toBeVisible();
  await expect(grid.locator('[data-field="descricao"] ins')).toContainText('Atendimento de emergência');
  await expect(grid.locator('[data-field="descricao"] del')).toContainText('Inspeção técnica anual');
  expect(writes).toHaveLength(0);
  await page.screenshot({ path: testInfo.outputPath('07-inclusao-remocao-desktop.png'), animations: 'disabled' });
  await toolbar.getByRole('button', { name: 'Voltar à edição' }).click();
  await toolbar.getByRole('button', { name: 'Cancelar' }).click();
  await expect(header.getByRole('heading', { name: current })).toBeVisible();
  await header.getByRole('button', { name: 'Consultar revisões' }).click();
  const menu = page.getByRole('dialog', { name: 'Histórico de revisões' });
  await expect(menu.getByRole('button', { name: 'Revisão 1' })).toBeVisible();
  await page.screenshot({ path: testInfo.outputPath('04-historico-menu-desktop.png'), animations: 'disabled' });
  await menu.getByRole('button', { name: 'Revisão 1' }).click();
  await expect(header.getByRole('heading', { name: previous })).toBeVisible();
  await expect(header.getByRole('button', { name: 'Editar referencial' })).toHaveCount(0);
  await expect(criteria).toHaveCount(0);
  await expect(grid.getByRole('gridcell', { name: '10', exact: true })).toBeVisible();
  await expect(files.getByRole('link', { name: source.name })).toHaveAttribute('href', `/api/workspace/${id}/entry-sources/tr?referential_revision=rev-1`);
  await page.screenshot({ path: testInfo.outputPath('05-revisao-anterior-desktop.png'), animations: 'disabled' });
  await header.getByRole('button', { name: 'Voltar à revisão vigente' }).click();
  await expect(header.getByRole('heading', { name: current })).toBeVisible();
  expect(writes).toHaveLength(0);
  await dialog.getByRole('button', { name: 'Fechar referencial' }).focus();
  await page.keyboard.press('Escape');
  await expect(dialog).not.toBeVisible();
  await expect(page.getByRole('button', { name: 'Consultar referencial' })).toBeFocused();
  await page.getByTestId('resting-chat-pill').click();
  const maestro = page.getByTestId('active-chat-window');
  await maestro.getByRole('button', { name: 'Referencial atualizado' }).click();
  await expect(header.getByRole('heading', { name: current })).toBeVisible();
  await expect(header.getByRole('button', { name: 'Editar referencial' })).toBeVisible();
  await expect(header.getByRole('button', { name: 'Voltar à revisão vigente' })).toHaveCount(0);
  await page.screenshot({ path: testInfo.outputPath('09-revisao-vigente-pelo-maestro.png'), animations: 'disabled' });
});
