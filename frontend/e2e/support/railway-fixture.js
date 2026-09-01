import { expect } from '@playwright/test';

export const workspaceId = process.env.E2E_WORKSPACE_ID;
export const liveAgentTimeout = Number(process.env.E2E_AGENT_TIMEOUT_MS || 240_000);

export function requireWorkspaceId() {
  if (!workspaceId) {
    throw new Error(
      'Defina E2E_WORKSPACE_ID com um workspace Railway recente e descartável antes de executar a suíte.',
    );
  }
  return workspaceId;
}

export async function createConversation(request, titlePrefix) {
  const id = requireWorkspaceId();
  const title = `${titlePrefix} ${Date.now().toString(36)}`.slice(0, 120);
  const response = await request.post(`/api/workspace/${id}/conversations`, {
    data: { title },
  });
  expect(response.ok(), await response.text()).toBeTruthy();
  return response.json();
}

export async function deleteConversation(request, conversationId) {
  if (!workspaceId || !conversationId || process.env.E2E_KEEP_CONVERSATIONS === '1') return;
  const response = await request.delete(
    `/api/workspace/${workspaceId}/conversations/${conversationId}`,
  );
  expect([200, 404]).toContain(response.status());
}

export async function openWorkspace(page) {
  const id = requireWorkspaceId();
  const workspaceResponse = await page.request.get(`/api/workspace/${id}`);
  expect(workspaceResponse.ok(), await workspaceResponse.text()).toBeTruthy();
  const workspace = await workspaceResponse.json();

  await page.goto('/');
  await expect(page.getByRole('button', { name: /Inicio/i })).toBeVisible();

  const cardTitle = page.getByRole('heading', {
    name: workspace.descricao_necessidade,
    exact: true,
  });
  await expect(cardTitle, 'O workspace E2E precisa estar entre os 20 mais recentes.').toBeVisible();
  await cardTitle.click();
  await expect(page.getByTestId('workspace-shell')).toBeVisible();
  await expect(page.getByTestId('active-chat-window')).toBeVisible();
  return workspace;
}

export async function selectConversation(page, conversation) {
  const switcher = page.getByRole('combobox', { name: 'Selecionar ou criar conversa' });
  await switcher.click();
  const option = page.getByRole('option').filter({ hasText: conversation.title });
  await expect(option).toBeVisible();
  await option.getByRole('button', { name: conversation.title, exact: true }).click();
  await expect(switcher).toContainText(conversation.title);
}

export async function openConversation(page, conversation) {
  await openWorkspace(page);
  await selectConversation(page, conversation);
}

export function userMessages(page) {
  return page.locator('[data-testid="chat-message"][data-message-role="user"]');
}

export function assistantMessages(page) {
  return page.locator('[data-testid="chat-message"][data-message-role="assistant"]');
}

export function reasoningPills(page) {
  return page.getByTestId('reasoning-pill');
}

export async function sendMessage(page, text) {
  const composer = page.getByTestId('chat-composer-input');
  await expect(composer).toBeEnabled();
  await composer.fill(text);
  await page.getByTestId('chat-send').click();
}

export async function waitForAssistantCompletion(page, previousAssistantCount = 0) {
  const messages = assistantMessages(page);
  await expect(messages).toHaveCount(previousAssistantCount + 1, { timeout: liveAgentTimeout });
  const latest = messages.nth(previousAssistantCount);
  await expect(latest).not.toHaveAttribute('data-message-status', 'in_progress', {
    timeout: liveAgentTimeout,
  });
  await expect(latest).not.toHaveText(/^\s*$/, { timeout: liveAgentTimeout });
  return latest;
}

export async function sendAndWait(page, text) {
  const count = await assistantMessages(page).count();
  await sendMessage(page, text);
  return waitForAssistantCompletion(page, count);
}

export async function hardReload(page) {
  await page.reload({ waitUntil: 'domcontentloaded' });
  await expect(page.getByRole('button', { name: /Inicio/i })).toBeVisible();
}

export async function expandedActivityByPill(page) {
  const pills = reasoningPills(page);
  const groups = [];
  for (let index = 0; index < await pills.count(); index += 1) {
    const pill = pills.nth(index);
    await pill.getByRole('button').first().click();
    groups.push(await pill.getByTestId('activity-step').allTextContents());
  }
  return groups;
}

export function expectNoLargeRepeatedBlock(text) {
  const normalized = text.replace(/\s+/g, ' ').trim();
  const paragraphs = text
    .split(/\n\s*\n/)
    .map((part) => part.replace(/\s+/g, ' ').trim())
    .filter((part) => part.length >= 40);
  expect(new Set(paragraphs).size, 'A resposta contém parágrafos grandes duplicados.').toBe(
    paragraphs.length,
  );
  for (let length = 80; length <= Math.floor(normalized.length / 2); length += 1) {
    expect(
      normalized.slice(0, length) === normalized.slice(length, length * 2),
      'A resposta começa com o mesmo bloco repetido.',
    ).toBeFalsy();
  }
}
