import { expect } from '@playwright/test';

export const E2E_TOKEN = process.env.E2E_TEST_TOKEN || 'local-e2e-token';

export async function createWorkspace(request, name) {
  const response = await request.post('/api/e2e/workspaces', {
    headers: { 'X-E2E-Token': E2E_TOKEN },
    data: { name },
  });
  expect(response.status()).toBe(201);
  return response.json();
}

export async function deleteWorkspace(request, workspaceId) {
  const response = await request.delete(`/api/e2e/workspaces/${workspaceId}`, {
    headers: { 'X-E2E-Token': E2E_TOKEN },
  });
  expect([204, 404]).toContain(response.status());
}

export async function openWorkspace(page, workspace) {
  await page.goto('/');
  await expect(page.getByText(workspace.name, { exact: true })).toBeVisible();
  await page.getByText(workspace.name, { exact: true }).click();
  await expect(page.getByRole('heading', { name: workspace.name, exact: true })).toBeVisible();
  await page.getByTestId('resting-chat-pill').click();
  await expect(page.getByTestId('active-chat-window')).toBeVisible();
}

export async function setScenario(context, scenario) {
  await context.setExtraHTTPHeaders({
    'X-E2E-Token': E2E_TOKEN,
    'X-E2E-Scenario': scenario,
  });
}
