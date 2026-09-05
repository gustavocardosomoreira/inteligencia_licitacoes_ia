import { test, expect } from '@playwright/test';
import {
  createWorkspace,
  deleteWorkspace,
  openWorkspace,
} from '../support/fixture';


function classifyRelevantResponse(url, workspace) {
  const parsed = new URL(url);
  const workspaceBase = `/api/workspace/${workspace.workspace_id}`;

  if (parsed.pathname === '/api/workspaces' || parsed.pathname === workspaceBase) {
    return 'workspace';
  }
  if (parsed.pathname === `${workspaceBase}/conversations`) {
    return 'conversations';
  }
  if (parsed.pathname === `${workspaceBase}/activity`) {
    return 'activity';
  }
  if (parsed.pathname === `${workspaceBase}/chat`
    || (parsed.pathname.startsWith(`${workspaceBase}/conversations/`) && parsed.pathname.endsWith('/chat'))) {
    return 'chat';
  }
  return null;
}


function responseTargetsConversation(url, workspace) {
  const parsed = new URL(url);
  return parsed.searchParams.get('conversation_id') === workspace.conversation_id
    || parsed.pathname.includes(`/conversations/${workspace.conversation_id}/chat`);
}


function normalizeVisibleText(text) {
  return text.replace(/\s+/g, '');
}


test('E2E-01 — workspace e conversa sobrevivem a hard refresh sem erros', async ({ page, context, request }) => {
  const runId = `${Date.now()}`;
  const workspace = await createWorkspace(request, `E2E-01 ${runId}`);
  const consoleErrors = [];
  const pageErrors = [];
  const relevantResponses = [];

  page.on('console', (message) => {
    if (message.type() === 'error') consoleErrors.push(message.text());
  });
  page.on('pageerror', (error) => pageErrors.push(error.message));
  page.on('response', (response) => {
    const kind = classifyRelevantResponse(response.url(), workspace);
    if (!kind) return;
    relevantResponses.push({
      kind,
      status: response.status(),
      url: response.url(),
    });
  });

  try {
    await openWorkspace(page, workspace);
    const conversationSwitcher = page.getByRole('combobox', { name: 'Selecionar ou criar conversa' });
    await expect(conversationSwitcher).toBeVisible();
    const initialConversation = normalizeVisibleText(await conversationSwitcher.innerText());
    await expect(page.getByRole('alert')).toHaveCount(0);

    const cdp = await context.newCDPSession(page);
    await cdp.send('Network.enable');
    await cdp.send('Network.setCacheDisabled', { cacheDisabled: true });
    await page.reload({ waitUntil: 'domcontentloaded' });

    await expect(page.getByText(workspace.name, { exact: true })).toBeVisible();
    await page.getByText(workspace.name, { exact: true }).click();
    await expect(page.getByRole('heading', { name: workspace.name, exact: true })).toBeVisible();
    await page.getByTestId('resting-chat-pill').click();
    await expect(page.getByTestId('active-chat-window')).toBeVisible();

    const reloadedConversationSwitcher = page.getByRole('combobox', { name: 'Selecionar ou criar conversa' });
    await expect(reloadedConversationSwitcher).toBeVisible();
    expect(normalizeVisibleText(await reloadedConversationSwitcher.innerText())).toBe(initialConversation);
    await expect(page.getByPlaceholder('Digite sua instrução para o Agente Maestro... (@ ou /)')).toBeEnabled();
    await expect(page.getByRole('alert')).toHaveCount(0);

    expect(consoleErrors).toEqual([]);
    expect(pageErrors).toEqual([]);

    const failedResponses = relevantResponses.filter(({ status }) => status < 200 || status >= 300);
    expect(failedResponses, JSON.stringify(relevantResponses)).toEqual([]);

    const conversationResponses = relevantResponses.filter(({ kind }) => kind === 'chat' || kind === 'activity');
    expect(
      conversationResponses.filter(({ url }) => !responseTargetsConversation(url, workspace)),
      JSON.stringify(conversationResponses),
    ).toEqual([]);
  } finally {
    await deleteWorkspace(request, workspace.workspace_id);
  }
});

test('E2E-01b — hard refresh restaura a conversa selecionada, não a primeira conversa', async ({ page, request }) => {
  const runId = `${Date.now()}`;
  const workspace = await createWorkspace(request, `E2E-01b ${runId}`);
  const secondConversationResponse = await request.post(
    `/api/workspace/${workspace.workspace_id}/conversations`,
    { data: { title: 'Nova Conversa' } },
  );
  expect(secondConversationResponse.status()).toBe(201);
  const secondConversation = await secondConversationResponse.json();

  try {
    await openWorkspace(page, workspace);
    const switcher = page.getByRole('combobox', { name: 'Selecionar ou criar conversa' });
    await switcher.click();
    const listbox = page.getByRole('listbox', { name: 'Lista de conversas do workspace' });
    await listbox.getByText(secondConversation.title, { exact: true }).click();
    await expect(switcher).toContainText(secondConversation.title);

    await page.reload({ waitUntil: 'domcontentloaded' });
    await page.getByText(workspace.name, { exact: true }).click();
    await page.getByTestId('resting-chat-pill').click();

    await expect(page.getByRole('combobox', { name: 'Selecionar ou criar conversa' }))
      .toContainText(secondConversation.title);
  } finally {
    await deleteWorkspace(request, workspace.workspace_id);
  }
});
