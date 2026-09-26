import { test, expect } from '@playwright/test';
import { createWorkspace, deleteWorkspace } from './support/fixture.js';

const candidate = {
  id: 137001,
  title: 'Pregão eletrônico 137/2026 — equipamentos de apoio operacional',
  description: 'Aquisição de equipamentos de apoio operacional com descrição suficientemente longa para validar reflow em telas estreitas sem perder acesso ao conteúdo.',
  orgao_nome: 'Prefeitura Municipal de Teste Responsivo',
  municipio: 'Maricá',
  uf: 'RJ',
  numero_controle_pncp: '00000000000100-1-000137/2026',
  modalidade_nome: 'Pregão - Eletrônico',
  valor_estimado: 125000,
  data_publicacao: '2026-09-10',
  metadata_json: JSON.stringify({
    itens: [{
      numeroItem: 1,
      descricao: 'Equipamento operacional com especificação técnica extensa',
      quantidade: 10,
      unidadeMedida: 'UN',
      valorUnitarioEstimado: 12500,
    }],
  }),
  user_disposition: 'neutral',
};

const llmStatusPayload = {
  providers: [
    {
      id: 1,
      name: 'OpenAI principal',
      model: 'openai/gpt-5.6-sol',
      enabled: true,
      priority: 1,
      circuit_state: 'closed',
      rate_limited: false,
      last_call: { latency: 0.72 },
      usage: { today: { total_tokens: 12480 } },
    },
    {
      id: 2,
      name: 'OpenRouter fallback',
      model: 'openrouter/anthropic/claude-sonnet-4',
      enabled: true,
      priority: 2,
      circuit_state: 'open',
      circuit_cooldown_remaining: 45,
      rate_limited: false,
      last_call: { latency: 1.83 },
      usage: { today: { total_tokens: 2190 } },
    },
    {
      id: 3,
      name: 'Worker desativado',
      model: 'groq/llama-3.3-70b-versatile',
      enabled: false,
      priority: 3,
      circuit_state: 'closed',
      rate_limited: false,
      last_call: null,
      usage: { today: { total_tokens: 0 } },
    },
  ],
};

async function mockLlmStatus(page) {
  await page.route('**/api/llm/status', (route) => route.fulfill({
    status: 200,
    contentType: 'application/json',
    body: JSON.stringify(llmStatusPayload),
  }));
  await page.route('**/api/config/llm/*/toggle', (route) => route.fulfill({
    status: 200,
    contentType: 'application/json',
    body: '{}',
  }));
}

async function openWorkspaceWithCandidate(page, workspace) {
  await page.route(`**/api/workspace/${workspace.workspace_id}/candidates**`, async (route) => {
    await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify([candidate]) });
  });
  await page.route(`**/api/workspace/${workspace.workspace_id}/candidate-decisions**`, async (route) => {
    await route.fulfill({ status: 200, contentType: 'application/json', body: '[]' });
  });
  await page.route(`**/api/workspace/${workspace.workspace_id}/candidate/${candidate.id}**`, async (route) => {
    const includeFiles = new URL(route.request().url()).searchParams.get('fetch_files') === 'true';
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        candidate,
        metadata: JSON.parse(candidate.metadata_json),
        arquivos: includeFiles ? [{ id: 1, titulo: 'termo-de-referencia-com-nome-extenso.pdf' }] : [],
      }),
    });
  });

  await page.goto('/');
  await page.getByText(workspace.name, { exact: true }).click();
  await expect(page.getByTestId('workspace-shell')).toBeVisible();

  await expect(page.getByTestId('single-card-container')).toBeVisible();
}

async function openCandidatePreview(page) {
  await page.getByRole('button', { name: 'Detalhes & Arquivos' }).click();
  await expect(page.getByRole('dialog', { name: 'Detalhes do Edital' })).toBeVisible();
}

async function expectNoPageOverflow(page) {
  const overflow = await page.evaluate(() => ({
    viewport: window.innerWidth,
    html: document.documentElement.scrollWidth,
    body: document.body.scrollWidth,
  }));
  expect(overflow.html).toBeLessThanOrEqual(overflow.viewport);
  expect(overflow.body).toBeLessThanOrEqual(overflow.viewport);
}

test('issue #137 — narrow phone keeps Workspace, candidate, preview and Maestro usable', async ({ page, request }) => {
  const workspace = await createWorkspace(request, `Mobile 137 phone ${Date.now()}`);
  try {
    await page.setViewportSize({ width: 320, height: 568 });
    await mockLlmStatus(page);
    await openWorkspaceWithCandidate(page, workspace);
    await expectNoPageOverflow(page);

    const statusBar = page.getByTestId('llm-status-bar');
    await expect(statusBar).toBeVisible();
    await expect(statusBar.locator('.llm-status-dot-trigger')).toHaveCount(1);
    const providerTrigger = page.getByTestId('llm-status-trigger');
    const triggerBox = await providerTrigger.boundingBox();
    expect(triggerBox.width).toBeGreaterThanOrEqual(44);
    expect(triggerBox.height).toBeGreaterThanOrEqual(44);
    await providerTrigger.click();
    const providerPopover = page.getByTestId('llm-status-popover');
    await expect(providerPopover).toBeVisible();
    await expect(providerPopover).toContainText('gpt-5.6-sol');
    const providerToggle = providerPopover.getByRole('button', { name: 'Desativar OpenAI principal' });
    await expect(providerToggle).toBeVisible();
    await providerToggle.click();
    await expect(providerPopover.getByRole('button', { name: 'Ativar OpenAI principal' })).toBeVisible();
    await expectNoPageOverflow(page);

    await page.mouse.click(316, 550);
    await expect(providerPopover).toBeHidden();
    await providerTrigger.click();
    await expect(providerPopover).toBeVisible();
    await page.keyboard.press('Escape');
    await expect(providerPopover).toBeHidden();

    const layout = page.locator('.candidate-card-layout');
    expect((await layout.evaluate((node) => getComputedStyle(node).gridTemplateColumns)).split(' ')).toHaveLength(1);

    await page.getByRole('button', { name: 'Ver itens' }).click();
    const itemScroller = page.locator('.candidate-items-scroll');
    await expect(itemScroller).toBeVisible();
    expect(await itemScroller.evaluate((node) => node.scrollWidth >= node.clientWidth)).toBeTruthy();
    await expectNoPageOverflow(page);

    await openCandidatePreview(page);
    const previewBox = await page.getByRole('dialog', { name: 'Detalhes do Edital' }).boundingBox();
    expect(previewBox.width).toBeLessThanOrEqual(320);
    await expectNoPageOverflow(page);
    await page.keyboard.press('Escape');
    await expect(page.getByRole('dialog', { name: 'Detalhes do Edital' })).toBeHidden();

    await page.getByTestId('resting-chat-pill').click();
    const chat = page.getByTestId('active-chat-window');
    await expect(chat).toBeVisible();
    expect((await chat.boundingBox()).width).toBeLessThanOrEqual(320);

    await page.getByTestId('chat-composer-input').focus();
    await page.setViewportSize({ width: 320, height: 420 });
    await expect(page.getByTestId('chat-composer-input')).toBeVisible();
    expect((await chat.boundingBox()).height).toBeLessThanOrEqual(420);
    await expectNoPageOverflow(page);
  } finally {
    await deleteWorkspace(request, workspace.workspace_id);
  }
});

test('issue #137 — intermediate viewport preserves responsive composition and desktop-capable Maestro', async ({ page, request }) => {
  const workspace = await createWorkspace(request, `Mobile 137 tablet ${Date.now()}`);
  try {
    await page.setViewportSize({ width: 820, height: 900 });
    await mockLlmStatus(page);
    await openWorkspaceWithCandidate(page, workspace);
    await expectNoPageOverflow(page);

    const providerTrigger = page.getByTestId('llm-status-trigger');
    const providerPopover = page.getByTestId('llm-status-popover');
    const triggerBox = await providerTrigger.boundingBox();
    expect(triggerBox.width).toBeGreaterThanOrEqual(44);
    expect(triggerBox.height).toBeGreaterThanOrEqual(44);

    await providerTrigger.focus();
    await expect(providerPopover).toBeVisible();
    await page.keyboard.press('Tab');
    await expect(providerPopover.getByRole('button', { name: 'Desativar OpenAI principal' })).toBeFocused();
    await page.keyboard.press('Escape');
    await expect(providerPopover).toBeHidden();
    await expect(providerTrigger).toBeFocused();

    await providerTrigger.hover();
    await expect(providerPopover).toContainText('gpt-5.6-sol');
    await page.mouse.move(800, 880);
    await expect(providerPopover).toBeHidden();
    await providerTrigger.click();
    await page.mouse.move(800, 880);
    await expect(providerPopover).toContainText('OpenAI principal');
    await page.keyboard.press('Escape');
    await expect(providerPopover).toBeHidden();

    const layout = page.locator('.candidate-card-layout');
    expect((await layout.evaluate((node) => getComputedStyle(node).gridTemplateColumns)).split(' ')).toHaveLength(1);

    await page.getByTestId('resting-chat-pill').click();
    const chat = page.getByTestId('active-chat-window');
    await expect(chat).toBeVisible();
    expect((await chat.boundingBox()).width).toBeLessThan(820);

    await page.getByTitle('Minimizar para Botão Ícone').click();
    await page.getByRole('button', { name: 'Configurações' }).click();
    await expect(page.locator('.config-page')).toBeVisible();
    await expectNoPageOverflow(page);
  } finally {
    await deleteWorkspace(request, workspace.workspace_id);
  }
});
