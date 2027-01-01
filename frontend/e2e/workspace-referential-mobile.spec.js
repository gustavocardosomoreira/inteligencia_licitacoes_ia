import { expect, test } from '@playwright/test';

// Only the HTTP boundary is simulated. The Workspace, modal, MUI grid and CSS
// are the actual application. Geometry assertions describe the approved Stitch
// composition; screenshots remain evidence for human visual acceptance.
test('mobile referential visual evidence', async ({ page }, testInfo) => {
  await page.setViewportSize({ width: 390, height: 900 });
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
  const grid = dialog.getByRole('grid');

  await expect(header.getByRole('heading', { name: current })).toBeVisible();
  await expect(grid).toHaveCount(1);
  await page.screenshot({ path: testInfo.outputPath('01-consulta-mobile.png'), animations: 'disabled' });
  const criteria = dialog.getByRole('heading', { name: 'Critérios de análise' });
  await criteria.click();
  await expect(dialog.getByText('Priorizar escopos comparáveis.')).toBeVisible();
  await criteria.scrollIntoViewIfNeeded();
  await page.screenshot({ path: testInfo.outputPath('02-criterios-mobile.png'), animations: 'disabled' });
  await header.getByRole('button', { name: current }).click();
  const title = header.getByRole('textbox', { name: 'Objeto / necessidade' });
  await expect(title).toBeVisible();
  await title.fill('Manutenção de elevadores de até cinco paradas');
  await grid.getByRole('textbox', { name: 'Quantidade do item 1' }).fill('12,5');
  const toolbar = dialog.locator('.workspace-reference-section-toolbar');
  await toolbar.scrollIntoViewIfNeeded();
  await page.screenshot({ path: testInfo.outputPath('03-edicao-mobile.png'), animations: 'disabled' });
  await toolbar.getByRole('button', { name: 'Salvar' }).click();
  await expect(toolbar.getByRole('button', { name: 'Confirmar' })).toBeVisible();
  await page.screenshot({ path: testInfo.outputPath('04-diff-mobile.png'), animations: 'disabled' });
  expect(writes).toHaveLength(0);
  await toolbar.getByRole('button', { name: 'Voltar à edição' }).click();
  await toolbar.getByRole('button', { name: 'Cancelar' }).click();
  await header.getByRole('button', { name: 'Consultar revisões' }).click();
  const historyMenu = page.getByRole('dialog', { name: 'Histórico de revisões' });
  await historyMenu.getByRole('button', { name: 'Revisão 1' }).click();
  await expect(header.getByRole('heading', { name: previous })).toBeVisible();
  await expect(dialog.getByRole('heading', { name: 'Arquivos', exact: true })).toBeVisible();
  await page.screenshot({ path: testInfo.outputPath('05-historico-mobile.png'), animations: 'disabled' });
});

for (const [width, mode] of [[320, 'pesquisa_precos'], [1440, 'benchmarking']]) {
  test(`participation controls retain hidden changes for review at ${width}px`, async ({ page }, testInfo) => {
    await page.setViewportSize({ width, height: 900 });
    const capture = name => page.screenshot({ path: testInfo.outputPath(`${name}-${width}.png`), animations: 'disabled' });
    const id = 'mobile-participation';
    const items = [
      { item_key: 'a', numero: '1', descricao: 'Notebook', unidade: 'UN', quantidade: 1, incluir_na_pesquisa: true },
      { item_key: 'b', numero: '2', descricao: 'Mesa', unidade: 'UN', quantidade: 2, incluir_na_pesquisa: false,
        base_oficial: { sistema: 'SINAPI', codigo: '123' }, confirmacao_excepcional: false },
    ];
    const entry = { itens: items };
    const writes = [];
    await page.route('**/api/**', route => {
      const path = new URL(route.request().url()).pathname;
      if (path.endsWith('/referential-revisions/confirm')) {
        writes.push(route.request().postDataJSON());
        return route.fulfill({ json: { revision_id: 'rev-2', changed: true } });
      }
      if (path.endsWith('/referential-edit')) return route.fulfill({ json: { base_revision: 'rev-1', descricao_necessidade: 'Compra de equipamentos', criterios: { entry_reference: entry }, projection_conflict: false } });
      if (path.endsWith('/entry-reference')) return route.fulfill({ json: { workspace_id: id, referential_revision: 'rev-1', descricao_necessidade: 'Compra de equipamentos', objeto: 'Objeto resumido', entry_reference: entry, sources: [] } });
      if (path.endsWith('/analysis-criteria')) return route.fulfill({ json: { version: 1, text: 'Priorizar escopos comparáveis.', referential_revision: 'rev-1' } });
      return route.fulfill({ json: [] });
    });
    await page.goto('/');
    await page.evaluate(async ({ id, mode }) => {
      const storeUrl = performance.getEntriesByType('resource').map(resource => resource.name).find(name => new URL(name).pathname.endsWith('/src/store/workspaceStore.js'));
      const { useWorkspaceStore } = await import(storeUrl);
      useWorkspaceStore.setState({ activeTab: 'workspace', isLoadingWorkspace: false,
        currentWorkspace: { id, display_title: 'Equipamentos', descricao_necessidade: 'Compra de equipamentos', modo_operacao: mode, active_referential_revision: 'rev-1' },
        browserRows: [], browserView: 'editais', browserTotals: { editais: 0, atas: 0, filtered: 0 } });
    }, { id, mode });
    await page.getByRole('button', { name: 'Consultar referencial' }).click();
    const dialog = page.getByRole('dialog').filter({ has: page.getByRole('button', { name: 'Fechar referencial' }) });
    await expect(dialog.getByRole('heading', { name: 'Compra de equipamentos' })).toBeVisible();
    await expect(dialog.getByText('Mesa', { exact: true })).toHaveCount(0);
    await capture('consulta-ocultos');
    await dialog.getByRole('button', { name: 'Mostrar itens desativados' }).click();
    await expect(dialog.getByText('Desativado', { exact: true })).toBeVisible();
    await capture('consulta-revelados');
    if (mode === 'benchmarking') {
      await dialog.getByRole('heading', { name: 'Critérios de análise' }).click();
      await expect(dialog.getByText('Priorizar escopos comparáveis.', { exact: true })).toBeVisible();
      await capture('criterios-benchmarking');
      await dialog.getByRole('heading', { name: 'Critérios de análise' }).click();
    }
    await dialog.getByRole('button', { name: 'Editar referencial' }).click();
    await expect(dialog.getByRole('button', { name: 'Salvar' })).toBeVisible();
    await dialog.getByRole('button', { name: 'Mostrar itens desativados' }).click();
    await dialog.getByRole('textbox', { name: 'Descrição do item 2' }).fill('Mesa ajustável');
    await capture('editar-item-desativado');
    await dialog.getByRole('button', { name: 'Ações do item 1' }).click();
    await expect(page.getByRole('menuitem', { name: 'Desativar' })).toBeVisible();
    await capture('menu-desativar');
    await page.keyboard.press('Escape');
    await dialog.getByRole('button', { name: 'Ações do item 2' }).click();
    await expect(page.getByRole('menuitem', { name: 'Ativar' })).toBeVisible();
    await capture('menu-ativar-oficial');
    await page.getByRole('menuitem', { name: 'Ativar' }).click();
    await dialog.getByRole('button', { name: 'Salvar' }).click();
    await expect(dialog.getByText('Ativo', { exact: true })).toBeVisible();
    await expect(dialog.getByText('Autorização excepcional:', { exact: false })).toBeVisible();
    await capture('diff-participacao');
    expect(writes).toHaveLength(0);
  });
}
