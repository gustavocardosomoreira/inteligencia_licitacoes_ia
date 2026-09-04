import { test, expect } from '@playwright/test';
import {
  createWorkspace,
  deleteWorkspace,
  openWorkspace,
  setScenario,
} from '../support/fixture';


test('E2E-02 — mensagem simples não ecoa nem duplica e persiste após reload', async ({ page, context, request }) => {
  const runId = `${Date.now()}`;
  const workspace = await createWorkspace(request, `E2E-02 ${runId}`);
  await setScenario(context, 'simple');

  try {
    await openWorkspace(page, workspace);
    const input = page.getByPlaceholder('Digite sua instrução para o Agente Maestro... (@ ou /)');
    await input.fill(`oi-e2e-${runId}`);
    await page.getByRole('button', { name: /Enviar/ }).click();

    const log = page.getByRole('log');
    await expect(log.getByText(`oi-e2e-${runId}`, { exact: true })).toHaveCount(1);
    await expect(log.getByText('Resposta E2E única.', { exact: true })).toHaveCount(1);
    await expect(page.getByRole('button', { name: 'Interromper' })).toHaveCount(0);

    const history = await request.get(
      `/api/workspace/${workspace.workspace_id}/chat?conversation_id=${workspace.conversation_id}`,
    );
    expect(history.ok()).toBeTruthy();
    const payload = await history.json();
    expect(payload.messages.map((item) => item.role)).toEqual(['user', 'assistant']);
    expect(payload.messages[0].content).toBe(`oi-e2e-${runId}`);
    expect(payload.messages[1].content).toBe('Resposta E2E única.');

    await page.reload();
    await expect(page.getByText(workspace.name, { exact: true })).toBeVisible();
    await page.getByText(workspace.name, { exact: true }).click();
    await page.getByTestId('resting-chat-pill').click();
    await expect(page.getByRole('log').getByText(`oi-e2e-${runId}`, { exact: true })).toHaveCount(1);
    await expect(page.getByRole('log').getByText('Resposta E2E única.', { exact: true })).toHaveCount(1);
  } finally {
    await deleteWorkspace(request, workspace.workspace_id);
  }
});
