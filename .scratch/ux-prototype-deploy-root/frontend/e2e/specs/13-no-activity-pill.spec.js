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

test('E2E-13b — histórico misto preserva pills somente nos turnos com atividade', async ({ page, context, request }) => {
  const runId = `${Date.now()}`;
  const workspace = await createWorkspace(request, `E2E-13b ${runId}`);
  const input = page.getByPlaceholder('Digite sua instrução para o Agente Maestro... (@ ou /)');
  const assistants = page.locator(
    '[data-testid="chat-message"][data-message-role="assistant"]:not([data-message-kind="welcome"])',
  );

  const reloadWorkspaceChat = async (expectedAssistantCount) => {
    await page.reload();
    await page.getByText(workspace.name, { exact: true }).click();
    await page.getByTestId('resting-chat-pill').click();
    await expect(assistants).toHaveCount(expectedAssistantCount);
  };

  const send = async (scenario, text, expectedResponse) => {
    await setScenario(context, scenario);
    const previousCount = await assistants.count();
    const sendButton = page.getByRole('button', { name: /Enviar/ });
    await expect(input).toBeEnabled();
    await input.fill(text);
    await expect(sendButton).toBeEnabled();
    const streamResponsePromise = page.waitForResponse((response) =>
      response.request().method() === 'POST'
      && new URL(response.url()).pathname.endsWith('/chat/stream'),
    );
    await sendButton.click();
    const streamResponse = await streamResponsePromise;
    expect(streamResponse.status()).toBe(200);
    await expect(assistants).toHaveCount(previousCount + 1);
    await expect(assistants.nth(previousCount)).toHaveText(expectedResponse);
    await expect(input).toBeEnabled();
  };

  try {
    await openWorkspace(page, workspace);
    await expect(assistants).toHaveCount(0);
    await send('tool_redaction', `atividade A ${runId}`, 'Ferramenta E2E concluída.');
    await reloadWorkspaceChat(1);
    await send('no_activity', `sem atividade ${runId}`, 'Resposta sem atividade E2E.');
    await reloadWorkspaceChat(2);
    await send('tool_redaction', `atividade C ${runId}`, 'Ferramenta E2E concluída.');

    await expect(assistants).toHaveCount(3);
    const assistantTurnIds = await assistants.evaluateAll((nodes) => nodes.map((node) => node.dataset.turnId));
    const pills = page.getByTestId('reasoning-pill');
    await expect(pills).toHaveCount(2);
    const pillTurnIds = await pills.evaluateAll((nodes) => nodes.map((node) => node.dataset.turnId));
    expect(pillTurnIds).toEqual([assistantTurnIds[0], assistantTurnIds[2]]);
    expect(pillTurnIds).not.toContain(assistantTurnIds[1]);

    await reloadWorkspaceChat(3);

    const reloadedAssistants = page.locator(
      '[data-testid="chat-message"][data-message-role="assistant"]:not([data-message-kind="welcome"])',
    );
    await expect(reloadedAssistants).toHaveCount(3);
    const reloadedAssistantTurnIds = await reloadedAssistants.evaluateAll((nodes) => nodes.map((node) => node.dataset.turnId));
    const reloadedPills = page.getByTestId('reasoning-pill');
    await expect(reloadedPills).toHaveCount(2);
    const reloadedPillTurnIds = await reloadedPills.evaluateAll((nodes) => nodes.map((node) => node.dataset.turnId));
    expect(reloadedAssistantTurnIds).toEqual(assistantTurnIds);
    expect(reloadedPillTurnIds).toEqual(pillTurnIds);
  } finally {
    await deleteWorkspace(request, workspace.workspace_id);
  }
});
