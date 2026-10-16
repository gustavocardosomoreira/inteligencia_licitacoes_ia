import { test, expect } from '@playwright/test';

test('embedded candidate detail animates its exit before clearing the selection', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'no-preference' });
  await page.route('**/api/**', route => route.fulfill({
    status: 200,
    contentType: 'application/json',
    body: '[]',
  }));
  await page.goto('/');
  await page.evaluate(async () => {
    const { useWorkspaceStore } = await import('/src/store/workspaceStore.js');
    useWorkspaceStore.setState({
      activeTab: 'workspace',
      currentWorkspace: {
        id: 'motion-workspace',
        nome: 'Workspace de teste',
        modo_operacao: 'pesquisa_precos',
        view_preference: 'cleanPNCP',
      },
      isPreviewOpen: true,
      isFetchingDetail: false,
      isFetchingFiles: false,
      selectedCandidateDetail: {
        candidate: { id: 42, title: 'Concorrência de teste', description: 'Objeto de teste' },
        metadata: { itens: [] },
        items: [],
        arquivos: [],
        atas: [],
        contratos: [],
      },
      candidates: [],
      browserRows: [],
    });
  });

  const panel = page.getByTestId('candidate-preview-panel');
  await expect(panel).toBeVisible();
  await expect(panel).toHaveAttribute('data-phase', 'open');
  await expect.poll(() => panel.evaluate(element => getComputedStyle(element).animationName))
    .toContain('detailReveal');
  await page.getByRole('button', { name: 'Fechar' }).click();
  await expect(panel).toHaveAttribute('data-phase', 'exiting');
  await expect.poll(() => panel.evaluate(element => getComputedStyle(element).animationName))
    .toBe('candidate-preview-embedded-out');
  await expect(panel).toBeHidden();
});

test('Workspace actions menu animates out on Escape and returns focus to its trigger', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'no-preference' });
  await page.route('**/api/**', route => route.fulfill({
    status: 200,
    contentType: 'application/json',
    body: '[]',
  }));
  await page.goto('/');
  await page.evaluate(async () => {
    const { useWorkspaceStore } = await import('/src/store/workspaceStore.js');
    useWorkspaceStore.setState({
      activeTab: 'workspace',
      currentWorkspace: {
        id: 'motion-workspace',
        nome: 'Workspace de teste',
        modo_operacao: 'pesquisa_precos',
      },
      candidates: [],
      browserRows: [],
    });
  });

  const trigger = page.getByRole('button', { name: 'Mais ações do Workspace' });
  await trigger.click();
  const menu = page.locator('.workspace-actions-menu');
  await expect(menu).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(menu).toHaveAttribute('data-phase', 'exiting');
  await expect.poll(() => menu.evaluate(element => getComputedStyle(element).animationName))
    .toBe('workspace-menu-out');
  await expect(menu).toBeHidden();
  await expect(trigger).toBeFocused();
});

test('Workspace rail retains its content while animating closed', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'no-preference' });
  await page.route('**/api/**', route => route.fulfill({
    status: 200,
    contentType: 'application/json',
    body: '[]',
  }));
  await page.goto('/');
  await page.evaluate(async () => {
    const { useWorkspaceStore } = await import('/src/store/workspaceStore.js');
    useWorkspaceStore.setState({
      activeTab: 'workspace',
      currentWorkspace: {
        id: 'motion-workspace',
        nome: 'Workspace de teste',
        modo_operacao: 'pesquisa_precos',
      },
      candidates: [],
      browserRows: [],
    });
  });

  const trigger = page.getByRole('button', { name: 'Abrir painel Itens e consultas' });
  await trigger.click();
  const panel = page.locator('.workspace-rail-left .workspace-rail-panel');
  await expect(panel).toBeVisible();
  await panel.getByRole('button', { name: 'Fechar painel Itens e consultas' }).click();
  await expect(panel).toHaveAttribute('data-phase', 'exiting');
  await expect.poll(() => panel.evaluate(element => getComputedStyle(element).animationName))
    .toBe('workspace-rail-panel-out');
  await expect(panel).toBeHidden();
});
