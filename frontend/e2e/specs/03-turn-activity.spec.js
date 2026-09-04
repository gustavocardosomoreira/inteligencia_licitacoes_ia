import { test, expect } from '@playwright/test';
import {
  createWorkspace,
  deleteWorkspace,
  openWorkspace,
  setScenario,
} from '../support/fixture';


async function send(page, text, expectedResponse) {
  const input = page.getByPlaceholder('Digite sua instrução para o Agente Maestro... (@ ou /)');
  await input.fill(text);
  await page.getByRole('button', { name: /Enviar/ }).click();
  await expect(page.getByRole('log').getByText(expectedResponse, { exact: true })).toHaveCount(1);
}


test('E2E-03 — duas mensagens mantêm dois pills com atividade isolada por turno', async ({ page, context, request }) => {
  const runId = `${Date.now()}`;
  const workspace = await createWorkspace(request, `E2E-03 ${runId}`);
  await setScenario(context, 'turn_activity');

  try {
    await openWorkspace(page, workspace);
    await send(page, `Turno A ${runId}`, 'Resposta A.');
    await send(page, `Turno B ${runId}`, 'Resposta B.');

    const pills = page.getByRole('region', { name: 'Raciocínio do agente' });
    await expect(pills).toHaveCount(2);

    await pills.nth(0).getByRole('button').first().click();
    await expect(pills.nth(0)).toContainText('A1');
    await expect(pills.nth(0)).toContainText('A2');
    await expect(pills.nth(0)).not.toContainText('B1');

    await pills.nth(1).getByRole('button').first().click();
    await expect(pills.nth(1)).toContainText('B1');
    await expect(pills.nth(1)).toContainText('B2');
    await expect(pills.nth(1)).not.toContainText('A1');
  } finally {
    await deleteWorkspace(request, workspace.workspace_id);
  }
});
