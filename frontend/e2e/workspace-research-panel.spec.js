import { test, expect } from '@playwright/test';

for (const appearance of ['normal', 'clean']) {
  for (const width of [1440, 320]) {
    test(`confirmed research items and Settings chat layout in ${appearance} at ${width}px`, async ({ page }, testInfo) => {
      await page.setViewportSize({ width, height: 900 });
      if (width === 320) await page.emulateMedia({ reducedMotion: 'reduce' });
      await page.route('**/api/**', route => {
        const body = route.request().url().includes('/entry-reference') ? {
          workspace_id: 'research-panel', referential_revision: 'rev-1',
          sinonimos_tecnicos: ['notebook corporativo', 'computador portátil'],
          entry_reference: { itens: [
            { item_key: '1', descricao: 'Notebook corporativo 16 GB para uso administrativo', unidade: 'UN', quantidade: 8, especificacao: 'SSD 512 GB e garantia de 36 meses', incluir_na_pesquisa: true },
            { item_key: '2', descricao: 'Mesa auxiliar', unidade: 'UN', quantidade: null, incluir_na_pesquisa: false },
          ] },
        } : [];
        return route.fulfill({ status: 200, json: body });
      });
      await page.goto('/');
      await page.evaluate(async (appearance) => {
        const moduleUrl = performance.getEntriesByType('resource').map(entry => entry.name)
          .find(name => new URL(name).pathname.endsWith('/src/store/workspaceStore.js'));
        const { useWorkspaceStore } = await import(moduleUrl);
        useWorkspaceStore.setState({
          activeTab: 'workspace', isLoadingWorkspace: false,
          currentWorkspace: { id: 'research-panel', descricao_necessidade: 'Equipamentos', modo_operacao: 'pesquisa_precos', active_referential_revision: 'rev-1' },
          browserRows: [], browserView: 'editais', browserTotals: { editais: 0, atas: 0, filtered: 0 },
          workspaceBrowserAppearance: appearance, defaultChatLayout: 'drawer',
        });
      }, appearance);

      await page.getByRole('button', { name: 'Mais ações do Workspace' }).click();
      await expect(page.getByRole('menuitemradio')).toHaveCount(0);
      await page.keyboard.press('Escape');
      await page.getByRole('button', { name: 'Abrir painel Itens e consultas' }).click();
      const panel = page.getByRole('region', { name: 'Itens da pesquisa', exact: true });
      const item = panel.locator('summary').filter({ hasText: 'Notebook corporativo' });
      await expect(item).toBeVisible();
      await expect(panel.getByText('Fora da pesquisa')).toBeVisible();
      await expect(panel.getByText(/Quantidade não informada/)).toBeVisible();
      const rect = await item.boundingBox();
      expect(rect.height).toBeGreaterThanOrEqual(44);
      await item.focus();
      await page.keyboard.press('Enter');
      await expect(panel.getByText('SSD 512 GB e garantia de 36 meses')).toBeVisible();
      expect(await panel.evaluate(node => node.scrollWidth - node.clientWidth)).toBeLessThanOrEqual(1);
      await page.screenshot({ path: testInfo.outputPath('research-items.png') });

      await page.locator('.workspace-rail-header').getByRole('button', { name: 'Fechar painel Itens e consultas', exact: true }).click();
      await page.getByTestId('resting-chat-pill').click();
      await expect(page.getByTestId('active-chat-window')).toHaveAttribute('data-layout', width < 768 ? 'mobile' : 'drawer');
      await expect(page.getByRole('button', { name: /Fixar no Painel Lateral|Desafixar para Janela Central/ })).toHaveCount(0);
    });
  }
}
