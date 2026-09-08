import { test, expect } from '@playwright/test';
import {
  createWorkspace,
  deleteWorkspace,
  openWorkspace,
  setScenario,
} from '../support/fixture';


test('E2E-12 — child explícito é verified e trajetória inferida permanece unverified', async ({ page, context, request }) => {
  const runId = `${Date.now()}`;
  const workspace = await createWorkspace(request, `E2E-12 ${runId}`);
  await setScenario(context, 'deep_analysis');

  try {
    await openWorkspace(page, workspace);
    const input = page.getByPlaceholder('Digite sua instrução para o Agente Maestro... (@ ou /)');
    await input.fill(`atribuição ${runId}`);
    await page.getByRole('button', { name: /Enviar/ }).click();
    await expect(page.getByRole('log').getByText('Resultado profundo E2E concluído.', { exact: true })).toHaveCount(1);

    const response = await request.get(
      `/api/workspace/${workspace.workspace_id}/activity?conversation_id=${workspace.conversation_id}`,
    );
    expect(response.ok()).toBeTruthy();
    const payload = await response.json();
    const parent = payload.turns.find((turn) => turn.parent_turn_id == null);
    const child = payload.turns.find((turn) => turn.parent_turn_id === parent?.id);
    expect(child).toBeTruthy();

    const verifiedChild = payload.activity.filter((item) => item.turn_id === child.id);
    expect(verifiedChild.length).toBeGreaterThan(0);
    expect(verifiedChild.every((item) => item.trajectory_attribution === 'verified')).toBeTruthy();

    const unverified = payload.activity.find(
      (item) => item.event_type === 'reasoning' && item.trajectory_attribution === 'unverified',
    );
    expect(unverified).toBeTruthy();
    expect(unverified.turn_id).toBe(parent.id);
    expect(unverified.metadata?.tool_name).toBeUndefined();
    expect(JSON.stringify(payload)).not.toContain('invent_tool_name');
    expect(JSON.stringify(payload)).not.toContain('sdk-unverified-e2e');

    const childPill = page.locator(
      '[data-testid="reasoning-pill"][data-trajectory-kind="child"][data-attribution="verified"]',
    );
    await expect(childPill).toHaveCount(1);
    await expect(page.getByRole('log')).not.toContainText('invent_tool_name');
  } finally {
    await deleteWorkspace(request, workspace.workspace_id);
  }
});
