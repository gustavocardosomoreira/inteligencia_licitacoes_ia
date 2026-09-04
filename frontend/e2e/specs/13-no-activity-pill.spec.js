import { test, expect } from '@playwright/test';
import {
  createWorkspace,
  deleteWorkspace,
  openWorkspace,
  setScenario,
} from '../support/fixture';


test('E2E-13 — resposta sem atividade exibível não cria pill antes nem após reload', async ({ page, context, request }) => {
  const runId = `${Date.now()}`;
  const workspace = await createWorkspace(request, `E2E-13 ${runId}`);
  await setScenario(context, 'no_activity');

  try {
    await openWorkspace(page, workspace);
    const input = page.getByPlaceholder('Digite sua instrução para o Agente Maestro... (@ ou /)');
    await input.fill(`resposta curta ${runId}`);
    await page.getByRole('button', { name: /Enviar/ }).click();

    await expect(page.getByRole('log').getByText('Resposta sem atividade E2E.', { exact: true })).toHaveCount(1);
    await expect(page.getByTestId('reasoning-pill')).toHaveCount(0);

    await page.reload();
    await page.getByText(workspace.name, { exact: true }).click();
    await page.getByTestId('resting-chat-pill').click();
    await expect(page.getByRole('log').getByText('Resposta sem atividade E2E.', { exact: true })).toHaveCount(1);
    await expect(page.getByTestId('reasoning-pill')).toHaveCount(0);
  } finally {
    await deleteWorkspace(request, workspace.workspace_id);
  }
});
