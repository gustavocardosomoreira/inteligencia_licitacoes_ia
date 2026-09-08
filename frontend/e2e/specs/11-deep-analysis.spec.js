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


test('E2E-11 — análise profunda é finita, mantém conversa e persiste pai/filho', async ({ page, context, request }) => {
  const runId = `${Date.now()}`;
  const workspace = await createWorkspace(request, `E2E-11 ${runId}`);
  await setScenario(context, 'deep_analysis');

  try {
    await openWorkspace(page, workspace);
    const conversation = page.getByRole('combobox', { name: 'Selecionar ou criar conversa' });
    await expect(conversation).toContainText('Conversa Principal');

    const input = page.getByPlaceholder('Digite sua instrução para o Agente Maestro... (@ ou /)');
    await input.fill(`análise profunda ${runId}`);
    await page.getByRole('button', { name: /Enviar/ }).click();
    await expect(page.getByRole('log').getByText('Resultado profundo E2E concluído.', { exact: true })).toHaveCount(1);
    await expect(conversation).toContainText('Conversa Principal');

    const payload = await activityFor(request, workspace);
    const parent = payload.turns.find((turn) => turn.parent_turn_id == null);
    const child = payload.turns.find((turn) => turn.parent_turn_id === parent?.id);
    expect(parent?.outcome_status).toBe('completed');
    expect(child?.outcome_status).toBe('completed');
    expect(child?.trajectory_kind).toBe('child');
    const childReads = payload.activity.filter(
      (item) => item.turn_id === child.id && item.metadata?.tool_name === 'ler_documento' && item.status === 'completed',
    );
    expect(childReads).toHaveLength(2);

    await page.reload();
    await page.getByText(workspace.name, { exact: true }).click();
    await page.getByTestId('resting-chat-pill').click();
    await expect(page.getByRole('log').getByText('Resultado profundo E2E concluído.', { exact: true })).toHaveCount(1);
    await expect(page.getByTestId('reasoning-pill')).toHaveCount(2);
  } finally {
    await deleteWorkspace(request, workspace.workspace_id);
  }
});
