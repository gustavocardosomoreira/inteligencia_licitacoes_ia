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


test('E2E-14 — envio concorrente recebe 409 seguro sem corromper o primeiro turno', async ({ page, context, request }) => {
  const runId = `${Date.now()}`;
  const workspace = await createWorkspace(request, `E2E-14 ${runId}`);
  await setScenario(context, 'long_conflict');
  const secondPage = await context.newPage();

  try {
    // Open both clients before the first turn starts so client B has a genuine
    // idle UI and can race through the public chat boundary.
    await openWorkspace(page, workspace);
    await openWorkspace(secondPage, workspace);
    const baselineSecondAssistants = await secondPage
      .locator('[data-testid="chat-message"][data-message-role="assistant"]')
      .evaluateAll((nodes) => nodes.map((node) => ({
        messageId: node.dataset.messageId || null,
        turnId: node.dataset.turnId || null,
        text: node.innerText,
      })));

    const firstInput = page.getByPlaceholder('Digite sua instrução para o Agente Maestro... (@ ou /)');
    await firstInput.fill(`primeiro turno ${runId}`);
    await page.getByRole('button', { name: /Enviar/ }).click();
    await expect(page.getByTestId('reasoning-pill')).toContainText('Pensando');
    await expect(page.getByRole('button', { name: 'Interromper' })).toBeVisible();

    const firstAssistant = page.locator('[data-testid="chat-message"][data-message-role="assistant"]').last();
    await expect(firstAssistant).toHaveAttribute('data-turn-id', /.+/);
    const firstTurnId = await firstAssistant.getAttribute('data-turn-id');

    const secondInput = secondPage.getByPlaceholder('Digite sua instrução para o Agente Maestro... (@ ou /)');
    await secondInput.fill(`segundo concorrente ${runId}`);
    await secondPage.getByRole('button', { name: /Enviar/ }).click();

    const safeError = secondPage.getByRole('alert');
    await expect(safeError).toContainText('Já existe uma interação em andamento nesta conversa. Aguarde a conclusão e tente novamente.');
    await expect(secondPage.getByRole('log').getByText(`segundo concorrente ${runId}`, { exact: true })).toHaveCount(0);
    const secondAssistants = await secondPage.locator('[data-testid="chat-message"][data-message-role="assistant"]')
      .evaluateAll((nodes) => nodes.map((node) => ({
        messageId: node.dataset.messageId || null,
        turnId: node.dataset.turnId || null,
        text: node.innerText,
      })));
    const unexpectedSecondAssistants = secondAssistants.filter((item) => (
      item.turnId !== firstTurnId
      && !baselineSecondAssistants.some((baseline) => (
        baseline.messageId === item.messageId
        && baseline.turnId === item.turnId
        && baseline.text === item.text
      ))
    ));
    expect(unexpectedSecondAssistants, JSON.stringify(secondAssistants)).toEqual([]);
    expect(secondAssistants.some((item) => item.text.includes(`segundo concorrente ${runId}`))).toBe(false);

    // The rejected request must not steal ownership of client A's stream.
    await expect(page.getByRole('log').getByText(`primeiro turno ${runId}`, { exact: true })).toHaveCount(1);
    await expect(page.getByRole('button', { name: 'Interromper' })).toBeVisible();
    await expect(firstAssistant).toHaveAttribute('data-turn-id', firstTurnId);

    await page.getByRole('button', { name: 'Interromper' }).click();
    await expect.poll(() => latestTurnStatus(request, workspace)).toBe('stopped');

    await setScenario(context, 'simple');
    await firstInput.fill(`terceiro após conflito ${runId}`);
    await page.getByRole('button', { name: /Enviar/ }).click();
    await expect(page.getByRole('log').getByText('Resposta E2E única.', { exact: true })).toHaveCount(1);
  } finally {
    await secondPage.close().catch(() => {});
    await deleteWorkspace(request, workspace.workspace_id);
  }
});
