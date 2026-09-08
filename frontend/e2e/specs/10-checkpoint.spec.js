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


test('E2E-10 — checkpoint continua no mesmo turno e persiste após reload', async ({ page, context, request }) => {
  const runId = `${Date.now()}`;
  const workspace = await createWorkspace(request, `E2E-10 ${runId}`);
  await setScenario(context, 'checkpoint_three_options');
  const conflicts = [];
  page.on('response', (response) => {
    if (response.status() === 409) conflicts.push(response.url());
  });

  try {
    await openWorkspace(page, workspace);
    const input = page.getByPlaceholder('Digite sua instrução para o Agente Maestro... (@ ou /)');
    await input.fill(`checkpoint ${runId}`);
    await page.getByRole('button', { name: /Enviar/ }).click();

    const modal = page.getByTestId('agy-question-modal-overlay');
    await expect(modal).toBeVisible();
    await expect(modal).toContainText('Qual caminho E2E devemos seguir?');
    const options = modal.getByRole('radio');
    await expect(options).toHaveCount(3);
    await options.nth(1).check();
    await modal.getByRole('button', { name: 'Confirmar Decisão' }).click();

    await expect(page.getByRole('log').getByText('Continuação E2E após opção 2.', { exact: true })).toHaveCount(1);
    expect(conflicts).toEqual([]);

    const payload = await activityFor(request, workspace);
    expect(payload.turns).toHaveLength(1);
    const turnId = payload.turns[0].id;
    expect(payload.turns[0].outcome_status).toBe('completed');
    expect(new Set(payload.activity.map((item) => item.turn_id))).toEqual(new Set([turnId]));
    expect(payload.activity.some((item) => item.event_type === 'checkpoint')).toBeTruthy();
    expect(payload.activity.some((item) => item.metadata?.step === 'checkpoint_option_2')).toBeTruthy();

    await page.reload();
    await page.getByText(workspace.name, { exact: true }).click();
    await page.getByTestId('resting-chat-pill').click();
    const assistant = page.locator('[data-testid="chat-message"][data-message-role="assistant"]').last();
    await expect(assistant).toHaveAttribute('data-turn-id', turnId);
    const pill = page.getByTestId('reasoning-pill');
    await pill.getByRole('button').first().click();
    await expect(pill).toContainText('Qual caminho E2E devemos seguir?');
    await expect(pill).toContainText('checkpoint_option_2');
  } finally {
    await deleteWorkspace(request, workspace.workspace_id);
  }
});
