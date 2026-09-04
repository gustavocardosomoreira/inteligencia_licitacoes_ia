import { test, expect } from '@playwright/test';
import {
  createWorkspace,
  deleteWorkspace,
  openWorkspace,
  setScenario,
} from '../support/fixture';


async function activityFor(request, workspace) {
  const response = await request.get(
    `/api/workspace/${workspace.workspace_id}/activity?conversation_id=${workspace.conversation_id}`,
  );
  expect(response.ok()).toBeTruthy();
  return response.json();
}


test('E2E-05 — interrupção durante raciocínio termina o turno como stopped', async ({ page, context, request }) => {
  const runId = `${Date.now()}`;
  const workspace = await createWorkspace(request, `E2E-05 ${runId}`);
  await setScenario(context, 'reasoning_wait');

  try {
    await openWorkspace(page, workspace);
    const input = page.getByPlaceholder('Digite sua instrução para o Agente Maestro... (@ ou /)');
    await input.fill(`pensamento longo ${runId}`);
    await page.getByRole('button', { name: /Enviar/ }).click();

    const pill = page.getByTestId('reasoning-pill');
    await expect(pill).toHaveCount(1);
    await expect(pill).toContainText('Pensando');

    await page.getByRole('button', { name: 'Interromper' }).click();

    await expect.poll(async () => {
      const payload = await activityFor(request, workspace);
      return payload.turns.at(-1)?.outcome_status;
    }).toBe('stopped');

    await expect(pill).toContainText('Stopped');
    await expect(page.getByRole('button', { name: 'Interromper' })).toHaveCount(0);
  } finally {
    await deleteWorkspace(request, workspace.workspace_id);
  }
});
