import { expect, test } from '@playwright/test';

for (const width of [1440, 390]) {
  test(`edits shared analysis criteria and opens the saved change from Maestro at ${width}px`, async ({ page }, testInfo) => {
    await page.setViewportSize({ width, height: 900 });
    const versions = [{ version: 0, text: '', updated_at: null }];
    const projection = {
      workspace_id: 'criteria-workspace',
      referential_revision: 'rev-2',
      objeto: 'Manutenção de elevadores',
      entry_reference: {
        itens: [{ item_key: '1', descricao: 'Manutenção preventiva', unidade: 'Mês', quantidade: 24 }],
        intencao_inicial: 'Como são fornecidas as peças?',
      },
    };
    const save = text => versions.push({ version: versions.length, text, updated_at: new Date().toISOString() });
    await page.route('**/api/**', async route => {
      const request = route.request();
      const pathname = new URL(request.url()).pathname;
      if (pathname.endsWith('/entry-reference')) return route.fulfill({ json: projection });
      if (pathname.endsWith('/referential-revisions')) {
        return route.fulfill({ json: [
          { revision_id: 'rev-1', sequence: 1, confirmed_at: '2026-12-22T13:00:00Z' },
          { revision_id: 'rev-2', sequence: 2, confirmed_at: '2026-12-23T13:00:00Z' },
        ] });
      }
      if (pathname.endsWith('/analysis-criteria')) {
        if (request.method() === 'PUT') {
          const { text, expected_version: expectedVersion } = request.postDataJSON();
          const current = versions.at(-1);
          if (current.version !== expectedVersion) {
            return route.fulfill({ status: 409, json: { detail: { current } } });
          }
          if (current.text !== text) save(text);
        }
        return route.fulfill({ json: versions.at(-1) });
      }
      const historicalVersion = pathname.match(/\/analysis-criteria\/(\d+)$/)?.[1];
      if (historicalVersion !== undefined) return route.fulfill({ json: versions[Number(historicalVersion)] });
      return route.fulfill({ json: [] });
    });

    await page.goto('/');
    await page.evaluate(async () => {
      const storeUrl = performance.getEntriesByType('resource').map(entry => entry.name)
        .find(name => new URL(name).pathname.endsWith('/src/store/workspaceStore.js'));
      const { useWorkspaceStore } = await import(storeUrl);
      useWorkspaceStore.setState({
        activeTab: 'workspace', isLoadingWorkspace: false,
        currentWorkspace: { id: 'criteria-workspace', nome: 'Manutenção de elevadores',
          modo_operacao: 'pesquisa_precos', active_referential_revision: 'rev-2' },
        browserRows: [], browserView: 'editais', browserTotals: { editais: 0, atas: 0, filtered: 0 },
        defaultChatLayout: 'drawer',
      });
    });
    await page.getByRole('button', { name: 'Consultar referencial' }).click();
    const dialog = page.getByRole('dialog').filter({ has: page.getByRole('button', { name: 'Fechar referencial' }) });
    const field = dialog.getByRole('textbox', { name: 'Texto dos critérios' });
    await dialog.getByRole('button', { name: 'Adicionar critérios de análise' }).click();
    await expect(field).toBeFocused();
    await field.fill('Aceitar referências de até cinco paradas.');
    await dialog.getByRole('button', { name: 'Salvar critérios' }).click();
    await expect(field).toHaveCount(0);
    expect(versions).toHaveLength(2);
    await page.keyboard.press('Escape');

    await page.getByTestId('resting-chat-pill').click();
    const maestro = page.getByTestId('active-chat-window');
    const firstChange = maestro.getByRole('button', { name: 'Critérios atualizados' });
    await expect(firstChange).toHaveCount(1);
    await expect(maestro.getByRole('button', { name: 'Referencial atualizado' })).toHaveCount(1);
    await page.screenshot({ path: testInfo.outputPath('maestro-chips.png') });
    await firstChange.click();
    await expect(dialog.getByText(versions[1].text)).toBeVisible();
    await dialog.getByRole('button', { name: 'Editar critérios' }).click();
    await field.fill('Aceitar referências de até seis paradas.');
    await page.screenshot({ path: testInfo.outputPath('criteria-editor.png') });

    save('Outra conversa salvou um critério.');
    await dialog.getByRole('button', { name: 'Salvar critérios' }).click();
    await expect(dialog.getByRole('alert')).toContainText('Os critérios mudaram');
    await expect(field).toHaveValue('Aceitar referências de até seis paradas.');
    await expect(dialog.getByText(versions[2].text)).toBeVisible();
    await dialog.getByRole('button', { name: 'Usar versão vigente como base' }).click();
    await dialog.getByRole('button', { name: 'Salvar critérios' }).click();
    await expect(dialog.getByText('Aceitar referências de até seis paradas.')).toBeVisible();
    await page.keyboard.press('Escape');
    await expect(firstChange.first()).toBeFocused();
    await expect(firstChange).toHaveCount(3);

    await firstChange.last().click();
    await dialog.getByRole('button', { name: 'Editar critérios' }).click();
    await dialog.getByRole('button', { name: 'Limpar texto' }).click();
    await dialog.getByRole('button', { name: 'Salvar critérios' }).click();
    await expect(dialog.getByRole('button', { name: 'Adicionar critérios de análise' })).toBeVisible();
    await expect(dialog.locator('summary').filter({ hasText: 'Critérios de análise' })).toHaveCount(0);
    await page.keyboard.press('Escape');
    await expect(maestro.getByRole('button', { name: 'Critérios limpos' })).toHaveCount(1);
  });
}
