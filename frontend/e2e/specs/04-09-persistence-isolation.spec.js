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


async function switchConversation(page, title) {
  await page.getByRole('combobox', { name: 'Selecionar ou criar conversa' }).click();
  const listbox = page.getByRole('listbox', { name: 'Lista de conversas do workspace' });
  await listbox.getByText(title, { exact: true }).click();
  await expect(page.getByRole('combobox', { name: 'Selecionar ou criar conversa' })).toContainText(title);
}


test('E2E-04/09 — reload preserva três pills e conversas permanecem isoladas', async ({ page, context, request }) => {
  const runId = `${Date.now()}`;
  const workspace = await createWorkspace(request, `E2E-04-09 ${runId}`);
  await setScenario(context, 'turn_activity');

  const conversationBResponse = await request.post(`/api/workspace/${workspace.workspace_id}/conversations`, {
    data: { title: 'Conversa B' },
  });
  expect(conversationBResponse.status()).toBe(201);

  try {
    await openWorkspace(page, workspace);
    await send(page, `Marcador A ${runId}`, 'Resposta A.');
    await send(page, `Marcador B ${runId}`, 'Resposta B.');
    await send(page, `Marcador C ${runId}`, 'Resposta C.');

    let assistantMessages = page.locator(
      '[data-testid="chat-message"][data-message-role="assistant"]:not([data-message-kind="welcome"])',
    );
    await expect(assistantMessages).toHaveCount(3);
    const beforeTurnIds = await assistantMessages.evaluateAll((nodes) => nodes.map((node) => node.dataset.turnId));
    expect(new Set(beforeTurnIds).size).toBe(3);
    await expect(page.getByTestId('reasoning-pill')).toHaveCount(3);

    await page.reload();
    await page.getByText(workspace.name, { exact: true }).click();
    await page.getByTestId('resting-chat-pill').click();

    assistantMessages = page.locator(
      '[data-testid="chat-message"][data-message-role="assistant"]:not([data-message-kind="welcome"])',
    );
    await expect(assistantMessages).toHaveCount(3);
    await expect(page.getByTestId('reasoning-pill')).toHaveCount(3);
    const afterTurnIds = await assistantMessages.evaluateAll((nodes) => nodes.map((node) => node.dataset.turnId));
    expect(afterTurnIds).toEqual(beforeTurnIds);

    for (const [index, marker] of ['A', 'B', 'C'].entries()) {
      const pill = page.getByTestId('reasoning-pill').nth(index);
      await pill.getByRole('button').first().click();
      await expect(pill).toContainText(`${marker}1`);
      await expect(pill).toContainText(`${marker}2`);
      for (const other of ['A', 'B', 'C'].filter((item) => item !== marker)) {
        await expect(pill).not.toContainText(`${other}1`);
      }
    }

    await switchConversation(page, 'Conversa B');
    await expect(page.getByRole('log').getByText(`Marcador A ${runId}`, { exact: true })).toHaveCount(0);
    await send(page, `Conteúdo exclusivo B ${runId}`, 'Resposta B.');

    await switchConversation(page, 'Conversa Principal');
    await expect(page.getByRole('log').getByText(`Conteúdo exclusivo B ${runId}`, { exact: true })).toHaveCount(0);
    await expect(page.getByRole('log').getByText(`Marcador A ${runId}`, { exact: true })).toHaveCount(1);
    await expect(page.getByTestId('reasoning-pill')).toHaveCount(3);
  } finally {
    await deleteWorkspace(request, workspace.workspace_id);
  }
});
