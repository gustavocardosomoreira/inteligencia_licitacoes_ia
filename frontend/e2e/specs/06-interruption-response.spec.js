import { test, expect } from '@playwright/test';
import {
  createWorkspace,
  deleteWorkspace,
  openWorkspace,
  setScenario,
} from '../support/fixture';


async function latestTurnStatus(request, workspace) {
  const response = await request.get(
    `/api/workspace/${workspace.workspace_id}/activity?conversation_id=${workspace.conversation_id}`,
  );
  expect(response.ok()).toBeTruthy();
  const payload = await response.json();
  return payload.turns.at(-1)?.outcome_status;
}

async function assistantBodyText(locator) {
  return locator.evaluate((node) => {
    const clone = node.cloneNode(true);
    clone.querySelectorAll('[data-testid="reasoning-pill"]').forEach((item) => item.remove());
    return clone.innerText;
  });
}

async function activityCount(request, workspace) {
  const response = await request.get(
    `/api/workspace/${workspace.workspace_id}/activity?conversation_id=${workspace.conversation_id}`,
  );
  expect(response.ok()).toBeTruthy();
  const payload = await response.json();
  return payload.activity.length;
}


test('E2E-06 — interrupção durante resposta impede novos deltas e conclui como stopped', async ({ page, context, request }) => {
  const runId = `${Date.now()}`;
  const workspace = await createWorkspace(request, `E2E-06 ${runId}`);
  await setScenario(context, 'streamed_response');

  try {
    await openWorkspace(page, workspace);
    const input = page.getByPlaceholder('Digite sua instrução para o Agente Maestro... (@ ou /)');
    await input.fill(`resposta lenta ${runId}`);
    await page.getByRole('button', { name: /Enviar/ }).click();

    const assistant = page.locator('[data-testid="chat-message"][data-message-role="assistant"]').last();
    await expect(assistant).toContainText('Delta 1. Delta 2.');

    await page.getByRole('button', { name: 'Interromper' }).click();
    await expect.poll(() => latestTurnStatus(request, workspace)).toBe('stopped');
    const textAtStop = await assistantBodyText(assistant);
    const activityAtStop = await activityCount(request, workspace);

    // The deterministic Railway-safe scenario emits every 1.5 s; 4.7 s is
    // longer than three emission intervals and proves the cancelled stream
    // is quiescent rather than merely delayed in transit.
    await page.waitForTimeout(4700);
    expect(await assistantBodyText(assistant)).toBe(textAtStop);
    expect(await activityCount(request, workspace)).toBe(activityAtStop);
    await expect(assistant).not.toContainText('Delta 3.');
  } finally {
    await deleteWorkspace(request, workspace.workspace_id);
  }
});
