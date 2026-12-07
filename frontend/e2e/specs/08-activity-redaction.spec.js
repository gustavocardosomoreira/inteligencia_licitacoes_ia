import { test, expect } from '@playwright/test';
import {
  E2E_TOKEN,
  createWorkspace,
  deleteWorkspace,
  openWorkspace,
  setScenario,
} from '../support/fixture';


const FORBIDDEN = [
  'E2E_SECRET_SENTINEL',
  'private-e2e-id-789',
  'provider_payload',
  'raw_arguments',
];


test('E2E-08 — tool activity é visível em tempo real sem vazar payload privado', async ({ page, context, request }) => {
  const runId = `${Date.now()}`;
  const workspace = await createWorkspace(request, `E2E-08 ${runId}`);
  await setScenario(context, 'tool_redaction');

  try {
    await openWorkspace(page, workspace);
    const input = page.getByPlaceholder('Digite sua instrução para o Agente Maestro... (@ ou /)');
    await input.fill(`ferramenta segura ${runId}`);
    await page.getByRole('button', { name: /Enviar/ }).click();

    const pill = page.getByTestId('reasoning-pill');
    await expect(pill).toHaveCount(1);
    await pill.getByRole('button').first().click();
    await expect(pill).toContainText('buscar_evidencia_e2e');
    await expect(page.getByRole('log').getByText('Ferramenta E2E concluída.', { exact: true })).toHaveCount(1);

    const domText = await page.getByRole('log').innerText();
    for (const secret of FORBIDDEN) expect(domText).not.toContain(secret);

    const activityResponse = await request.get(
      `/api/workspace/${workspace.workspace_id}/activity?conversation_id=${workspace.conversation_id}`,
    );
    expect(activityResponse.ok()).toBeTruthy();
    const activityText = JSON.stringify(await activityResponse.json());
    expect(activityText).toContain('buscar_evidencia_e2e');
    for (const secret of FORBIDDEN) expect(activityText).not.toContain(secret);

    const sseResponse = await request.post(`/api/workspace/${workspace.workspace_id}/chat/stream`, {
      headers: {
        'X-E2E-Token': E2E_TOKEN,
        'X-E2E-Scenario': 'tool_redaction',
        Accept: 'text/event-stream',
      },
      data: {
        message: `inspecionar SSE ${runId}`,
        conversation_id: workspace.conversation_id,
        client_message_id: `e2e-redaction-${runId}`,
      },
    });
    expect(sseResponse.ok()).toBeTruthy();
    const sseText = await sseResponse.text();
    expect(sseText).toContain('buscar_evidencia_e2e');
    for (const secret of FORBIDDEN) expect(sseText).not.toContain(secret);
  } finally {
    await deleteWorkspace(request, workspace.workspace_id);
  }
});
