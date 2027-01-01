import { test, expect } from '@playwright/test';

for (const appearance of ['normal', 'clean']) {
  for (const width of [1440, 320]) {
    test(`confirmed Benchmarking question from Home in ${appearance} at ${width}px`, async ({ page }, testInfo) => {
      await page.setViewportSize({ width, height: 900 });
      await page.route('**/api/**', route => route.fulfill({ json:
        route.request().url().includes('/entry-reference') ? {
          workspace_id: 'benchmark-panel', referential_revision: 'rev-1',
          objeto: 'Compra de notebooks para a equipe', sinonimos_tecnicos: ['notebook corporativo'],
          sources: [{ source_id: 'tr-1', name: 'TR_notebooks.pdf', type: 'pdf' }],
          entry_reference: {
            itens: [{ item_key: 'nb-1', numero: 1, descricao: 'Notebook corporativo 16 GB', unidade: 'UN', quantidade: 8 }],
            intencao_inicial: 'Quais condições de garantia são exigidas pelos órgãos?',
          },
        } : [],
      }));
      await page.goto('/');
      await page.evaluate(async (appearance) => {
        const moduleUrl = performance.getEntriesByType('resource').map(entry => entry.name)
          .find(name => new URL(name).pathname.endsWith('/src/store/workspaceStore.js'));
        const { useWorkspaceStore } = await import(moduleUrl);
        useWorkspaceStore.setState({
          activeTab: 'workspace', isLoadingWorkspace: false,
          currentWorkspace: { id: 'benchmark-panel', modo_operacao: 'benchmarking', active_referential_revision: 'rev-1' },
          browserRows: [], browserView: 'editais', browserTotals: { editais: 0, atas: 0, filtered: 0 },
          workspaceBrowserAppearance: appearance,
        });
      }, appearance);
      await page.getByRole('button', { name: 'Consultar referencial' }).click();
      const panel = page.getByRole('region', { name: 'Base do Benchmarking', exact: true });
      const dialog = page.getByRole('dialog').filter({ has: page.getByRole('button', { name: 'Fechar referencial', exact: true }) });
      await expect(dialog.getByRole('heading', { name: 'Compra de notebooks para a equipe', exact: true })).toBeVisible();
      await expect(panel.getByText('Compra de notebooks para a equipe', { exact: true })).toHaveCount(0);
      await expect(panel.getByText('Quais condições de garantia são exigidas pelos órgãos?', { exact: true })).toBeVisible();
      const terms = panel.getByRole('heading', { name: 'Termos de apoio' }).locator('..');
      await expect(terms.locator('..')).not.toHaveAttribute('open', '');
      await terms.click();
      await expect(panel.getByText('notebook corporativo', { exact: true })).toBeVisible();
      await terms.click();
      await expect(panel.getByRole('link', { name: 'TR_notebooks.pdf' })).toBeVisible();
      await expect(panel.getByRole('grid', { name: 'Itens do referencial' })).toBeVisible();
      await expect(page.getByRole('dialog').filter({ has: page.getByRole('button', { name: 'Fechar referencial', exact: true }) })).toBeVisible();
      expect(await panel.evaluate(node => node.scrollWidth - node.clientWidth)).toBeLessThanOrEqual(1);
      await page.screenshot({ path: testInfo.outputPath('benchmark-question.png') });
      await page.getByRole('button', { name: 'Fechar referencial', exact: true }).click();
      await page.getByRole('button', { name: 'Mais ações do Workspace' }).click();
      await page.getByRole('menuitem', { name: 'Abrir leitor de Benchmarking' }).click();
      await expect(page.getByRole('button', { name: 'Abrir painel Estatísticas' })).toBeVisible();
      await expect(page.getByTestId('benchmark-reader').getByText('Quais condições de garantia são exigidas pelos órgãos?', { exact: true })).toBeVisible();
    });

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
      await page.getByRole('button', { name: 'Consultar referencial' }).click();
      const panel = page.getByRole('region', { name: 'Itens da pesquisa', exact: true });
      if (width <= 767) {
        const referential = page.getByRole('dialog').filter({ has: page.getByRole('button', { name: 'Fechar referencial', exact: true }) });
        const bounds = await referential.boundingBox();
        expect(bounds.x).toBe(0);
        expect(bounds.y).toBe(0);
        expect(bounds.width).toBe(width);
        expect(bounds.height).toBe(900);
      }
      const item = panel.getByRole('row').filter({ hasText: 'Notebook corporativo 16 GB' });
      await expect(item).toBeVisible();
      await expect(panel.getByText('Mesa auxiliar')).toHaveCount(0);
      await panel.getByRole('button', { name: 'Mostrar itens desativados' }).click();
      await expect(panel.getByText('Desativado', { exact: true })).toBeVisible();
      await expect(panel.getByLabel('Quantidade não informada')).toBeVisible();
      const firstCell = item.getByRole('gridcell').first();
      await firstCell.focus();
      await expect(firstCell).toBeFocused();
      const grid = panel.getByRole('grid', { name: 'Itens do referencial' });
      if (width <= 560) {
        await expect(item.getByText('Unid.: UN', { exact: true })).toBeVisible();
        await expect(item.getByText('Qtd.: 8', { exact: true })).toBeVisible();
      } else {
        const lastHeader = grid.getByRole('columnheader', { name: 'Qtd.' });
        await expect(lastHeader).toBeVisible();
        const gridBounds = await grid.boundingBox();
        const lastBounds = await lastHeader.boundingBox();
        expect(lastBounds.x + lastBounds.width).toBeLessThanOrEqual(gridBounds.x + gridBounds.width + 1);
      }
      await expect(panel.getByText('SSD 512 GB e garantia de 36 meses')).toBeVisible();
      expect(await panel.evaluate(node => node.scrollWidth - node.clientWidth)).toBeLessThanOrEqual(1);
      await page.screenshot({ path: testInfo.outputPath('research-items.png') });

      await page.getByRole('button', { name: 'Fechar referencial', exact: true }).click();
      await page.getByTestId('resting-chat-pill').click();
      await expect(page.getByTestId('active-chat-window')).toHaveAttribute('data-layout', width < 768 ? 'mobile' : 'drawer');
      await expect(page.getByRole('button', { name: /Fixar no Painel Lateral|Desafixar para Janela Central/ })).toHaveCount(0);
      const maestroTrigger = page.getByTestId('active-chat-window').getByRole('button', { name: 'Consultar referencial' });
      await maestroTrigger.click();
      await expect(page.getByRole('dialog').filter({ has: page.getByRole('button', { name: 'Fechar referencial', exact: true }) })).toBeVisible();
      await page.keyboard.press('Escape');
      await expect(page.getByRole('dialog').filter({ has: page.getByRole('button', { name: 'Fechar referencial', exact: true }) })).toHaveCount(0);
      await expect(maestroTrigger).toBeFocused();
    });
  }
}
