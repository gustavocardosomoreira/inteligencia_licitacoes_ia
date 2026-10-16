import { test, expect } from '@playwright/test';

const providers = [
  {
    id: 1,
    name: 'OpenAI principal',
    model: 'openai/gpt-4o',
    enabled: true,
    tier: 'maestro',
    priority: 1,
    max_retries: 3,
    base_backoff_seconds: 1,
    timeout: 30,
  },
  {
    id: 2,
    name: 'OpenRouter fallback',
    model: 'openrouter/anthropic/claude-sonnet-4',
    enabled: true,
    tier: 'any',
    priority: 2,
    max_retries: 2,
    base_backoff_seconds: 1.5,
    timeout: 45,
  },
  {
    id: 3,
    name: 'Worker desativado',
    model: 'groq/llama-3.3-70b-versatile',
    enabled: false,
    tier: 'worker',
    priority: 3,
    max_retries: 3,
    base_backoff_seconds: 1,
    timeout: 30,
  },
];

const statusPayload = {
  providers: [
    {
      id: 1,
      name: 'OpenAI principal',
      model: 'openai/gpt-4o',
      enabled: true,
      circuit_state: 'closed',
      circuit_failure_count: 0,
      rate_limited: false,
      usage: {
        today: { total_tokens: 12480, prompt_tokens: 8320, completion_tokens: 4160, estimated_cost: 0.1872, call_count: 18 },
        week: { total_tokens: 50100, prompt_tokens: 33400, completion_tokens: 16700, estimated_cost: 0.7515, call_count: 72 },
        month: { total_tokens: 180400, prompt_tokens: 120300, completion_tokens: 60100, estimated_cost: 2.706, call_count: 254 },
      },
      last_call: { status: 'success', latency: 0.72, timestamp: '2026-09-10T14:20:00' },
      dashboard_url: 'https://platform.openai.com/usage',
    },
    {
      id: 2,
      name: 'OpenRouter fallback',
      model: 'openrouter/anthropic/claude-sonnet-4',
      enabled: true,
      circuit_state: 'open',
      circuit_failure_count: 3,
      circuit_cooldown_remaining: 45,
      rate_limited: false,
      usage: {
        today: { total_tokens: 2190, prompt_tokens: 1450, completion_tokens: 740, estimated_cost: 0.0328, call_count: 3 },
        week: { total_tokens: 9410, prompt_tokens: 6200, completion_tokens: 3210, estimated_cost: 0.141, call_count: 14 },
        month: { total_tokens: 35820, prompt_tokens: 24110, completion_tokens: 11710, estimated_cost: 0.537, call_count: 48 },
      },
      last_call: { status: 'error', latency: 1.83, timestamp: '2026-09-10T14:10:00', error: 'upstream timeout' },
      dashboard_url: 'https://openrouter.ai/credits',
    },
    {
      id: 3,
      name: 'Worker desativado',
      model: 'groq/llama-3.3-70b-versatile',
      enabled: false,
      circuit_state: 'closed',
      circuit_failure_count: 0,
      rate_limited: false,
      usage: {
        today: { total_tokens: 0, prompt_tokens: 0, completion_tokens: 0, estimated_cost: 0, call_count: 0 },
        week: { total_tokens: 0, prompt_tokens: 0, completion_tokens: 0, estimated_cost: 0, call_count: 0 },
        month: { total_tokens: 0, prompt_tokens: 0, completion_tokens: 0, estimated_cost: 0, call_count: 0 },
      },
      last_call: null,
      dashboard_url: 'https://console.groq.com/keys',
    },
  ],
};

async function mockApi(page, { configDelay = 0, configError = false } = {}) {
  await page.route('**/api/**', (route) => route.fulfill({ status: 200, json: [] }));
  await page.route('**/api/config/llm', async (route, request) => {
    if (request.method() !== 'GET') return route.fallback();
    if (configDelay) await new Promise((resolve) => setTimeout(resolve, configDelay));
    if (configError) return route.fulfill({ status: 500, json: { detail: 'Configuração indisponível para teste' } });
    return route.fulfill({ status: 200, json: providers });
  });
  await page.route('**/api/llm/status', (route) => route.fulfill({ status: 200, json: statusPayload }));
  await page.route('**/api/llm/test', (route) => route.fulfill({
    status: 200,
    json: { response: 'pong — rota operacional', model_used: 'openai/gpt-4o' },
  }));
}

async function openConfig(page) {
  await page.goto('/');
  await page.getByRole('button', { name: 'Configurações' }).click();
}

async function assertNoHorizontalOverflow(page) {
  const layout = await page.locator('.config-page').evaluate((element) => {
    const rect = element.getBoundingClientRect();
    return {
      scrollWidth: element.scrollWidth,
      clientWidth: element.clientWidth,
      scrollLeft: element.scrollLeft,
      left: rect.left,
      right: rect.right,
      viewportWidth: window.innerWidth,
      windowScrollX: window.scrollX,
      documentScrollLeft: document.documentElement.scrollLeft,
      bodyScrollLeft: document.body.scrollLeft,
    };
  });
  expect(layout.scrollLeft, JSON.stringify(layout)).toBe(0);
  expect(layout.scrollWidth - layout.clientWidth, JSON.stringify(layout)).toBeLessThanOrEqual(1);
  expect(layout.left, JSON.stringify(layout)).toBeGreaterThanOrEqual(-1);
  expect(layout.right, JSON.stringify(layout)).toBeLessThanOrEqual(layout.viewportWidth + 1);
  expect(layout.windowScrollX, JSON.stringify(layout)).toBe(0);
  expect(layout.documentScrollLeft, JSON.stringify(layout)).toBe(0);
  expect(layout.bodyScrollLeft, JSON.stringify(layout)).toBe(0);
}

test('desktop settings root stays simple and RouterLLM drills into operational detail', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 980 });
  await mockApi(page);
  await openConfig(page);

  await expect(page.getByRole('heading', { name: 'Configurações' })).toBeVisible();
  await expect(page.locator('.config-setting-row').filter({ hasText: 'Exibir raciocínio' })).toBeVisible();
  await expect(page.locator('legend.config-choice-legend').filter({ hasText: 'Abertura do chat' })).toBeVisible();
  await expect(page.getByTitle('OpenAI principal')).toBeVisible();
  await expect(page.getByTitle('OpenRouter fallback')).toBeVisible();
  await expect(page.getByTitle('Worker desativado')).toBeVisible();
  await expect(page.getByText('Circuito aberto', { exact: true })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Testar Router' })).toHaveCount(0);
  await assertNoHorizontalOverflow(page);
  await page.screenshot({ path: 'test-results/config-root-desktop.png', fullPage: true });

  await page.getByRole('button', { name: 'Abrir configurações completas do RouterLLM' }).click();
  await expect(page.getByRole('heading', { name: 'RouterLLM' })).toBeVisible();
  await page.getByRole('button', { name: 'Testar Router' }).click();
  await expect(page.getByText('Router OK')).toBeVisible();
  await expect(page.getByText('pong — rota operacional')).toBeVisible();
  await page.getByRole('button', { name: 'Mais configurações para OpenRouter fallback' }).click();
  await expect(page.getByText('upstream timeout')).toBeVisible();
  await expect(page.getByRole('button', { name: 'Excluir provider' })).toBeVisible();
  await assertNoHorizontalOverflow(page);
  await page.screenshot({ path: 'test-results/config-router-desktop.png', fullPage: true });
});

test('loading state preserves the settings skeleton and then resolves providers', async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  await mockApi(page, { configDelay: 1200 });
  await openConfig(page);

  await expect(page.locator('.config-skeleton--mini').first()).toBeVisible();
  await page.screenshot({ path: 'test-results/config-loading.png', fullPage: true });
  await expect(page.getByTitle('OpenAI principal')).toBeVisible();
});

test('configuration load error keeps agent preferences usable and offers retry', async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  await mockApi(page, { configError: true });
  await openConfig(page);

  await expect(page.getByText('Não foi possível carregar o RouterLLM.')).toBeVisible();
  await expect(page.getByText('Exibir raciocínio')).toBeVisible();
  await expect(page.getByRole('button', { name: 'Tentar novamente' })).toBeVisible();
  await assertNoHorizontalOverflow(page);
  await page.screenshot({ path: 'test-results/config-error.png', fullPage: true });
});

test('mobile root and Router settings stack cleanly without horizontal overflow', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await mockApi(page);
  await openConfig(page);

  await expect(page.getByRole('heading', { name: 'Configurações' })).toBeVisible();
  await expect(page.locator('.config-setting-row').filter({ hasText: 'Exibir raciocínio' })).toBeVisible();
  await expect(page.locator('legend.config-choice-legend').filter({ hasText: 'Abertura do chat' })).toBeVisible();
  await expect(page.getByTitle('OpenAI principal')).toBeVisible();
  await assertNoHorizontalOverflow(page);

  const rowLayouts = await page.locator('.config-setting-row').evaluateAll((rows) => rows.map((row) => ({
    height: row.getBoundingClientRect().height,
    gridColumns: getComputedStyle(row).gridTemplateColumns,
  })));
  expect(rowLayouts.every((row) => row.gridColumns.trim().split(/\s+/).length === 1), JSON.stringify(rowLayouts)).toBe(true);
  await page.screenshot({ path: 'test-results/config-root-mobile.png', fullPage: true });

  await page.getByRole('button', { name: 'Abrir configurações completas do RouterLLM' }).click();
  await expect(page.getByRole('heading', { name: 'RouterLLM' })).toBeVisible();
  await expect(page.getByTitle('OpenAI principal')).toBeVisible();
  await assertNoHorizontalOverflow(page);
  await page.screenshot({ path: 'test-results/config-router-mobile.png', fullPage: true });
});

test('small mobile and reduced motion keep the compact layout stable', async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 720 });
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await mockApi(page);
  await openConfig(page);

  await expect(page.getByTitle('OpenRouter fallback')).toBeVisible();
  await assertNoHorizontalOverflow(page);
  const switchTransition = await page.getByRole('button', { name: 'Ativar exibição de raciocínio' }).evaluate(
    (element) => getComputedStyle(element).transitionDuration,
  );
  expect(Number.parseFloat(switchTransition)).toBeLessThanOrEqual(0.00001);

  const navigationTransition = await page.getByRole('button', { name: 'Início', exact: true }).evaluate(
    (element) => getComputedStyle(element).transitionDuration,
  );
  expect(Number.parseFloat(navigationTransition)).toBeLessThanOrEqual(0.00001);
});
