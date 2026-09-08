import { expect } from '@playwright/test';

export const workspaceId = process.env.E2E_WORKSPACE_ID;
export const liveAgentTimeout = Number(process.env.E2E_AGENT_TIMEOUT_MS || 240_000);
const workspaceMarker = process.env.E2E_WORKSPACE_MARKER || '[E2E]';

export function requireWorkspaceId() {
  if (process.env.E2E_ALLOW_WORKSPACE_MUTATION !== '1') {
    throw new Error(
      'Defina E2E_ALLOW_WORKSPACE_MUTATION=1 para autorizar mutações no workspace descartável.',
    );
  }
  if (!workspaceId) {
    throw new Error(
      'Defina E2E_WORKSPACE_ID com um workspace Railway recente e descartável antes de executar a suíte.',
    );
  }
  return workspaceId;
}

export async function assertTestWorkspace(request) {
  const id = requireWorkspaceId();
  const response = await request.get(`/api/workspace/${id}`);
  expect(response.ok(), await response.text()).toBeTruthy();
  const workspace = await response.json();
  expect(
    workspace.descricao_necessidade,
    `O workspace precisa conter o marcador E2E ${JSON.stringify(workspaceMarker)}.`,
  ).toContain(workspaceMarker);
  return workspace;
}

export async function createConversation(request, titlePrefix) {
  const workspace = await assertTestWorkspace(request);
  const id = workspace.id;
  const title = `${titlePrefix} ${Date.now().toString(36)}`.slice(0, 120);
  const response = await request.post(`/api/workspace/${id}/conversations`, {
    data: { title },
  });
  expect(response.ok(), await response.text()).toBeTruthy();
  return response.json();
}

export async function deleteConversation(request, conversationId) {
  if (!workspaceId || !conversationId || process.env.E2E_KEEP_CONVERSATIONS === '1') return;
  const activityResponse = await request.get(
    `/api/workspace/${workspaceId}/activity?conversation_id=${encodeURIComponent(conversationId)}`,
  );
  if (activityResponse.ok()) {
    const projection = await activityResponse.json();
    const activeTurns = (projection.turns || []).filter((turn) =>
      ['running', 'awaiting_input', 'waiting_for_input'].includes(turn.outcome_status),
    );
    for (const turn of activeTurns) {
      await request.post(`/api/workspace/${workspaceId}/turns/${turn.id}/cancel`);
    }
  }
  let response;
  for (let attempt = 0; attempt < 3; attempt += 1) {
    response = await request.delete(
      `/api/workspace/${workspaceId}/conversations/${conversationId}`,
    );
    if ([200, 404].includes(response.status())) break;
    await new Promise((resolve) => setTimeout(resolve, 500 * (attempt + 1)));
  }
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
  const restingPill = page.getByTestId('resting-chat-pill');
  if (await restingPill.isVisible()) {
    await restingPill.click();
  }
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
  // A previously visited conversation may be served from the app store and
  // legitimately perform no GET. Compare the selected UI against the public
  // durable resource instead of requiring a particular caching strategy.
  const historyResponse = await page.request.get(
    `/api/workspace/${workspaceId}/conversations/${conversation.id}/chat`,
  );
  expect(historyResponse.ok(), await historyResponse.text()).toBeTruthy();
  const history = await historyResponse.json();
  await expect(userMessages(page)).toHaveCount(
    history.messages.filter((message) => message.role === 'user').length,
  );
  await expect(assistantMessages(page)).toHaveCount(
    history.messages.filter(isRenderableAssistantHistoryMessage).length,
  );
}

function isRenderableAssistantHistoryMessage(message) {
  if (message?.role !== 'assistant') return false;
  if (typeof message.content === 'string') return message.content.trim().length > 0;
  if (!Array.isArray(message.content)) return false;
  return message.content.some((part) => {
    if (typeof part === 'string') return part.trim().length > 0;
    return part?.type === 'text' && String(part.text || '').trim().length > 0;
  });
}

export async function openConversation(page, conversation) {
  await openWorkspace(page);
  await selectConversation(page, conversation);
}

export function userMessages(page) {
  return page.locator('[data-testid="chat-message"][data-message-role="user"]');
}

export function assistantMessages(page) {
  return page.locator(
    '[data-testid="chat-message"][data-message-role="assistant"]:not([data-message-kind="welcome"])',
  );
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
  await expect(latest).not.toHaveText(/^\s*$/, { timeout: liveAgentTimeout });
  await expect(page.getByTestId('chat-composer-input')).toBeEnabled({ timeout: liveAgentTimeout });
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

export async function reloadConversation(page, conversation) {
  await hardReload(page);
  await openWorkspace(page);
  await selectConversation(page, conversation);
}

export async function expandedActivityByPill(page) {
  const pills = reasoningPills(page);
  const groups = [];
  for (let index = 0; index < await pills.count(); index += 1) {
    const pill = pills.nth(index);
    await pill.getByRole('button').first().click();
    groups.push(await pill.locator('[data-testid="activity-step"] .thought-bubble__content').allTextContents());
  }
  return groups;
}

export function expectNoLargeRepeatedBlock(text) {
  const normalized = text.replace(/\s+/g, ' ').trim();
  const paragraphs = text
    .split(/\n\s*\n/)
    .map((part) => part.replace(/\s+/g, ' ').trim())
    .filter((part) => part.length >= 10);
  expect(new Set(paragraphs).size, 'A resposta contém parágrafos grandes duplicados.').toBe(
    paragraphs.length,
  );
  const words = normalized.toLocaleLowerCase('pt-BR').split(' ').filter(Boolean);
  for (let start = 0; start < words.length; start += 1) {
    for (let size = 3; size <= 80 && start + (size * 2) <= words.length; size += 1) {
      const first = words.slice(start, start + size).join(' ');
      const second = words.slice(start + size, start + (size * 2)).join(' ');
      expect(first === second, `A resposta repete consecutivamente o bloco: ${first}`).toBeFalsy();
    }
  }
}
