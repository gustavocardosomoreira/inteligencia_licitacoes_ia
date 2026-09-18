import { expect } from '@playwright/test';
import { execFile } from 'node:child_process';
import { promisify } from 'node:util';

const execFileAsync = promisify(execFile);

export const workspaceId = process.env.E2E_WORKSPACE_ID;
export const liveAgentTimeout = Number(process.env.E2E_AGENT_TIMEOUT_MS || 240_000);
const workspaceMarker = process.env.E2E_WORKSPACE_MARKER || '[E2E]';
const expectedSha = process.env.E2E_EXPECTED_SHA?.trim();
const backendHealthUrl = process.env.E2E_BACKEND_HEALTH_URL?.trim();
const backendHealthViaRailway = process.env.E2E_BACKEND_HEALTH_VIA_RAILWAY === '1';
const railwayEnvironmentId = process.env.E2E_RAILWAY_ENVIRONMENT_ID?.trim();
const railwayDevEnvironmentId = 'f2d6e1e7-fc8a-46a8-b0a2-4ab6b316a369';
const railwayProjectId = '7c3d5110-4b24-46f5-b80f-dcefd175b915';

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

function messageText(message) {
  if (typeof message?.content === 'string') return message.content.trim();
  if (!Array.isArray(message?.content)) return '';
  return message.content
    .map((part) => (typeof part === 'string' ? part : part?.type === 'text' ? part.text : ''))
    .join('')
    .trim();
}

export async function getConversationHistory(request, conversationId) {
  const response = await request.get(
    `/api/workspace/${workspaceId}/conversations/${conversationId}/chat`,
  );
  expect(response.ok(), await response.text()).toBeTruthy();
  return response.json();
}

export async function getTurnProjection(request, conversationId, turnId) {
  const query = new URLSearchParams({ conversation_id: conversationId });
  if (turnId) query.set('turn_id', turnId);
  const response = await request.get(`/api/workspace/${workspaceId}/activity?${query}`);
  expect(response.ok(), await response.text()).toBeTruthy();
  return response.json();
}

export async function waitForActiveTurn(request, conversationId) {
  let activeTurn = null;
  await expect.poll(async () => {
    const projection = await getTurnProjection(request, conversationId);
    activeTurn = [...(projection.turns || [])]
      .reverse()
      .find((turn) => ['running', 'awaiting_input', 'waiting_for_input'].includes(turn.outcome_status));
    return activeTurn?.id || null;
  }, { timeout: liveAgentTimeout }).not.toBeNull();
  return activeTurn;
}

export async function waitForTurnOutcome(request, conversationId, turnId, outcomeStatus) {
  let turn = null;
  await expect.poll(async () => {
    const projection = await getTurnProjection(request, conversationId, turnId);
    turn = (projection.turns || []).find((item) => item.id === turnId) || null;
    return turn?.outcome_status || null;
  }, { timeout: liveAgentTimeout }).toBe(outcomeStatus);
  return turn;
}

export async function assertRailwayLiveness(request) {
  if ((!backendHealthUrl && !backendHealthViaRailway) || !expectedSha) {
    throw new Error(
      'Liveness exige E2E_EXPECTED_SHA e uma fonte de health: '
      + 'E2E_BACKEND_HEALTH_URL ou E2E_BACKEND_HEALTH_VIA_RAILWAY=1.',
    );
  }

  let health;
  if (backendHealthUrl) {
    const healthResponse = await request.get(backendHealthUrl);
    expect(healthResponse.status()).toBe(200);
    expect(healthResponse.headers()['content-type'] || '').toMatch(/application\/json/i);
    health = await healthResponse.json();
  } else {
    expect(railwayEnvironmentId, 'Health via Railway SSH só é permitido no DEV conhecido.').toBe(
      railwayDevEnvironmentId,
    );
    const healthProbe = [
      'import os,urllib.request',
      "url='http://127.0.0.1:'+os.environ['PORT']+'/health'",
      'print(urllib.request.urlopen(url, timeout=15).read().decode())',
    ].join(';');
    const railwayArgs = [
      'ssh',
      '--project', railwayProjectId,
      '--service', 'backend',
      '--environment', 'dev',
      'python', '-c', healthProbe,
    ];
    const execution = process.platform === 'win32'
      ? await execFileAsync(
        'powershell.exe',
        [
          '-NoProfile',
          '-NonInteractive',
          '-Command',
          `railway ${railwayArgs.map((part) => `'${String(part).replaceAll("'", "''")}'`).join(' ')}`,
        ],
        { timeout: 30_000, windowsHide: true },
      )
      : await execFileAsync('railway', railwayArgs, { timeout: 30_000 });
    const { stdout } = execution;
    const jsonLine = stdout.split(/\r?\n/).map((line) => line.trim()).find((line) => line.startsWith('{'));
    expect(jsonLine, 'Railway SSH não retornou o JSON de /health.').toBeTruthy();
    health = JSON.parse(jsonLine);
  }
  expect(health).toMatchObject({ status: 'ok', database: 'ready', agy_storage: 'ready' });
  if (health.sha !== expectedSha) {
    throw new Error(`E2E_SHA_CHANGED: esperado ${expectedSha}, recebido ${health.sha || '<ausente>'}`);
  }

  const configResponse = await request.get('/api/config/llm');
  expect(configResponse.ok()).toBeTruthy();
  expect([502, 503]).not.toContain(configResponse.status());
  expect(configResponse.headers()['content-type'] || '').toMatch(/application\/json/i);
  await configResponse.json();
  return health;
}

export async function assertRailwayPreflight(page, request) {
  const required = {
    E2E_BASE_URL: process.env.E2E_BASE_URL?.trim(),
    E2E_BACKEND_HEALTH_SOURCE: backendHealthUrl || (backendHealthViaRailway ? 'railway-ssh' : ''),
    E2E_WORKSPACE_ID: workspaceId,
    E2E_WORKSPACE_MARKER: process.env.E2E_WORKSPACE_MARKER?.trim(),
    E2E_EXPECTED_SHA: expectedSha,
    E2E_RAILWAY_ENVIRONMENT_ID: railwayEnvironmentId,
  };
  const missing = Object.entries(required).filter(([, value]) => !value).map(([key]) => key);
  expect(missing, `Variáveis obrigatórias ausentes: ${missing.join(', ')}`).toEqual([]);
  expect(railwayEnvironmentId, 'A suíte live só pode apontar para Railway DEV.').toBe(
    railwayDevEnvironmentId,
  );

  await assertRailwayLiveness(request);
  const workspace = await assertTestWorkspace(request);
  expect(workspace.id).toBe(workspaceId);

  const conversationsResponse = await request.get(`/api/workspace/${workspaceId}/conversations`);
  expect(conversationsResponse.ok(), await conversationsResponse.text()).toBeTruthy();
  const conversations = await conversationsResponse.json();
  let probeConversation = conversations[0] || null;

  const ephemeral = await createConversation(request, 'E2E preflight');
  try {
    probeConversation ||= ephemeral;
    await getConversationHistory(request, probeConversation.id);
    await getTurnProjection(request, probeConversation.id);
  } finally {
    const deleteResponse = await request.delete(
      `/api/workspace/${workspaceId}/conversations/${ephemeral.id}`,
    );
    expect(deleteResponse.status(), await deleteResponse.text()).toBe(200);
    const afterDelete = await request.get(`/api/workspace/${workspaceId}/conversations`);
    expect(afterDelete.ok(), await afterDelete.text()).toBeTruthy();
    expect((await afterDelete.json()).some((item) => item.id === ephemeral.id)).toBeFalsy();
  }

  await openWorkspace(page);
  await expect(page.getByTestId('chat-composer-input')).toBeEnabled();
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
  await expect(page.getByRole('button', { name: /^In[ií]cio$/i })).toBeVisible();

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
  return messageText(message).length > 0;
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

export async function waitForRenderedAssistantCompletion(page, previousAssistantCount = 0) {
  const messages = assistantMessages(page);
  await expect(messages).toHaveCount(previousAssistantCount + 1, { timeout: liveAgentTimeout });
  const latest = messages.nth(previousAssistantCount);
  await expect(latest).toHaveAttribute('data-message-status', 'complete', {
    timeout: liveAgentTimeout,
  });
  await expect(latest).not.toHaveText(/^\s*$/, { timeout: liveAgentTimeout });
  return latest;
}

export async function waitForAssistantCompletion(page, conversationId, previousAssistantCount = 0) {
  const latest = await waitForRenderedAssistantCompletion(page, previousAssistantCount);
  const turnId = await latest.getAttribute('data-turn-id');
  expect(turnId, 'A resposta terminal precisa expor o turn_id público.').toBeTruthy();
  await waitForTurnOutcome(page.request, conversationId, turnId, 'completed');
  await expect.poll(async () => {
    const history = await getConversationHistory(page.request, conversationId);
    const persisted = (history.messages || []).find(
      (message) => message.role === 'assistant'
        && message.turn_id === turnId
        && messageText(message).length > 0,
    );
    return Boolean(persisted);
  }, { timeout: liveAgentTimeout }).toBeTruthy();
  return latest;
}

export async function waitForStoppedTurn(page, conversationId, turnId) {
  await waitForTurnOutcome(page.request, conversationId, turnId, 'stopped');
  await expect(page.getByTestId('chat-stop')).toBeHidden({ timeout: liveAgentTimeout });
}

export async function sendAndWait(page, conversationId, text) {
  const count = await assistantMessages(page).count();
  await sendMessage(page, text);
  return waitForAssistantCompletion(page, conversationId, count);
}

export async function hardReload(page) {
  await page.reload({ waitUntil: 'domcontentloaded' });
  await expect(page.getByRole('button', { name: /^In[ií]cio$/i })).toBeVisible();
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
