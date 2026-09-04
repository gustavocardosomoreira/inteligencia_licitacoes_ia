import { test, expect } from '@playwright/test';
import {
  createWorkspace,
  deleteWorkspace,
  openWorkspace,
  setScenario,
} from '../support/fixture';


async function latestTurn(request, workspace) {
  const response = await request.get(
    `/api/workspace/${workspace.workspace_id}/activity?conversation_id=${workspace.conversation_id}`,
  );
  expect(response.ok()).toBeTruthy();
  const payload = await response.json();
  return payload.turns.at(-1);
}


test('E2E-07 — reload preserva interrupção, pill e turn_id', async ({ page, context, request }) => {
  const runId = `${Date.now()}`;
  const workspace = await createWorkspace(request, `E2E-07 ${runId}`);
  await setScenario(context, 'reasoning_wait');

  try {
    await openWorkspace(page, workspace);
    const input = page.getByPlaceholder('Digite sua instrução para o Agente Maestro... (@ ou /)');
    await input.fill(`interromper e persistir ${runId}`);
    await page.getByRole('button', { name: /Enviar/ }).click();
    await expect(page.getByTestId('reasoning-pill')).toHaveCount(1);

    const assistant = page.locator('[data-testid="chat-message"][data-message-role="assistant"]').last();
    await expect(assistant).toHaveAttribute('data-turn-id', /.+/);
    const turnId = await assistant.getAttribute('data-turn-id');

    await page.getByRole('button', { name: 'Interromper' }).click();
    await expect.poll(async () => (await latestTurn(request, workspace))?.outcome_status).toBe('stopped');

    await page.reload();
    await page.getByText(workspace.name, { exact: true }).click();
    await page.getByTestId('resting-chat-pill').click();

    const hydratedAssistant = page.locator('[data-testid="chat-message"][data-message-role="assistant"]').last();
    await expect(hydratedAssistant).toHaveAttribute('data-turn-id', turnId);
    const pill = page.getByTestId('reasoning-pill');
    await expect(pill).toHaveCount(1);
    await expect(pill).toHaveAttribute('data-turn-id', turnId);
    await expect(pill).toContainText('Stopped');
  } finally {
    await deleteWorkspace(request, workspace.workspace_id);
  }
});
