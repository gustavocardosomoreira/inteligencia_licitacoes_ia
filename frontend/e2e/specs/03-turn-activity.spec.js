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


test('E2E-03b — novo turno em execução não reutiliza o pill concluído do turno anterior', async ({ page, context, request }) => {
  const runId = `${Date.now()}`;
  const workspace = await createWorkspace(request, `E2E-03b ${runId}`);
  const input = page.getByPlaceholder('Digite sua instrução para o Agente Maestro... (@ ou /)');
  const assistants = page.locator(
    '[data-testid="chat-message"][data-message-role="assistant"]:not([data-message-kind="welcome"])',
  );
  const pills = page.getByTestId('reasoning-pill');

  try {
    await setScenario(context, 'tool_redaction');
    await openWorkspace(page, workspace);
    await input.fill(`primeira ferramenta ${runId}`);
    await page.getByRole('button', { name: /Enviar/ }).click();
    await expect(page.getByRole('log').getByText('Ferramenta E2E concluída.', { exact: true })).toHaveCount(1);
    await expect(pills).toHaveCount(1);
    await expect(pills.first()).toContainText('Trabalhou por');

    const firstTurnId = await assistants.first().getAttribute('data-turn-id');
    expect(firstTurnId).toBeTruthy();
    await expect(pills.first()).toHaveAttribute('data-turn-id', firstTurnId);

    await page.reload();
    await page.getByText(workspace.name, { exact: true }).click();
    await page.getByTestId('resting-chat-pill').click();
    await expect(pills).toHaveCount(1);
    await expect(pills.first()).toHaveAttribute('data-turn-id', firstTurnId);

    await setScenario(context, 'delayed_tool_activity');
    await input.fill(`segunda ferramenta ${runId}`);
    await page.getByRole('button', { name: /Enviar/ }).click();

    // Before the new turn emits its first displayable activity, the previous
    // turn must stay terminal instead of inheriting the runtime-wide spinner.
    await page.waitForTimeout(250);
    await expect(pills).toHaveCount(1);
    await expect(pills.first()).toHaveAttribute('data-turn-id', firstTurnId);
    await expect(pills.first()).toContainText('Trabalhou por');
    await expect(pills.first()).not.toContainText('Pensando');

    await expect(pills).toHaveCount(2);
    await expect(assistants).toHaveCount(2);
    const secondTurnId = await pills.nth(1).getAttribute('data-turn-id');
    expect(secondTurnId).toBeTruthy();
    expect(secondTurnId).not.toBe(firstTurnId);
    await expect(pills.first()).toHaveAttribute('data-turn-id', firstTurnId);
    await expect(pills.first()).toContainText('Trabalhou por');
    await expect(pills.first()).not.toContainText('Pensando');
    await expect(pills.nth(1)).toHaveAttribute('data-turn-id', secondTurnId);
    await expect(page.getByRole('log').getByText('SIM', { exact: true })).toHaveCount(1);
    await expect(pills.nth(1)).toContainText('Trabalhou por');
  } finally {
    await deleteWorkspace(request, workspace.workspace_id);
  }
});
