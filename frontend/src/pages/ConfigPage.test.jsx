// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { ConfigPage } from './ConfigPage';
import { useWorkspaceStore } from '../store/workspaceStore';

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
      circuit_state: 'closed',
      circuit_failure_count: 0,
      rate_limited: false,
      usage: {
        today: { total_tokens: 1200, prompt_tokens: 800, completion_tokens: 400, estimated_cost: 0.018, call_count: 3 },
        week: { total_tokens: 5000, prompt_tokens: 3200, completion_tokens: 1800, estimated_cost: 0.08, call_count: 14 },
        month: { total_tokens: 9000, prompt_tokens: 6000, completion_tokens: 3000, estimated_cost: 0.15, call_count: 30 },
      },
      last_call: { status: 'success', latency: 0.72, timestamp: '2026-09-10T14:20:00' },
      dashboard_url: 'https://platform.openai.com/usage',
    },
    {
      id: 2,
      circuit_state: 'open',
      circuit_failure_count: 3,
      circuit_cooldown_remaining: 45,
      rate_limited: false,
      usage: {
        today: { total_tokens: 300, prompt_tokens: 200, completion_tokens: 100, estimated_cost: 0.004, call_count: 1 },
        week: { total_tokens: 1200, prompt_tokens: 800, completion_tokens: 400, estimated_cost: 0.02, call_count: 4 },
        month: { total_tokens: 2500, prompt_tokens: 1600, completion_tokens: 900, estimated_cost: 0.04, call_count: 8 },
      },
      last_call: { status: 'error', latency: 1.83, timestamp: '2026-09-10T14:10:00', error: 'upstream timeout' },
      dashboard_url: 'https://openrouter.ai/credits',
    },
    {
      id: 3,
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

function jsonResponse(data, status = 200) {
  return new Response(JSON.stringify(data), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

function makeProbeRound(round, { ok = true, failureStage = null } = {}) {
  return {
    round,
    ok,
    inconclusive: false,
    checks: {
      connectivity: 'passed',
      first_tool_call: 'passed',
      valid_arguments: ok ? 'passed' : 'failed',
      continuation_after_tool_result: ok ? 'passed' : 'not_reached',
      second_tool_call: ok ? 'passed' : 'not_reached',
      terminal_response: ok ? 'passed' : 'not_reached',
    },
    llm_calls: ok ? 3 : 1,
    duration_ms: 420 + round,
    tokens: { total_tokens: ok ? 90 : 30 },
    failure_stage: failureStage,
    error: ok ? null : 'A ferramenta B não recebeu codigo=7319.',
  };
}

function makeProbePayload(rounds) {
  const roundResults = Array.from({ length: rounds }, (_, index) => (
    rounds === 5 && index === 4
      ? makeProbeRound(index + 1, { ok: false, failureStage: 'invalid_arguments' })
      : makeProbeRound(index + 1)
  ));
  const successes = roundResults.filter((round) => round.ok).length;
  const checks = {
    connectivity: { passed: rounds, attempted: rounds, total: rounds },
    first_tool_call: { passed: rounds, attempted: rounds, total: rounds },
    valid_arguments: { passed: successes, attempted: rounds, total: rounds },
    continuation_after_tool_result: { passed: successes, attempted: successes, total: rounds },
    second_tool_call: { passed: successes, attempted: successes, total: rounds },
    terminal_response: { passed: successes, attempted: successes, total: rounds },
  };
  return {
    provider: { id: 2, name: 'OpenRouter fallback', model: providers[1].model },
    classification: successes === rounds ? 'compatible' : 'unstable',
    successes,
    failures: rounds - successes,
    inconclusive_rounds: 0,
    total_rounds: rounds,
    score: `${successes}/${rounds}`,
    request_interval_ms: 3000,
    checks,
    llm_calls: roundResults.reduce((total, round) => total + round.llm_calls, 0),
    duration_ms: roundResults.reduce((total, round) => total + round.duration_ms, 0),
    tokens: { total_tokens: roundResults.reduce((total, round) => total + round.tokens.total_tokens, 0) },
    rounds: roundResults,
  };
}

function installFetchMock({
  configStatus = 200,
  probePayloadFactory = makeProbePayload,
  routerTestHandler = () => jsonResponse({ response: 'pong', model_used: 'openai/gpt-4o' }),
} = {}) {
  return vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init = {}) => {
    const url = String(input);
    const method = init.method || 'GET';

    if (url.endsWith('/config/llm') && method === 'GET') {
      return configStatus === 200
        ? jsonResponse(providers)
        : jsonResponse({ detail: 'config indisponível' }, configStatus);
    }
    if (url.endsWith('/llm/status') && method === 'GET') return jsonResponse(statusPayload);
    if (url.endsWith('/llm/test') && method === 'POST') {
      return routerTestHandler();
    }
    if (/\/config\/llm\/\d+\/agy-probe$/.test(url) && method === 'POST') {
      const { rounds } = JSON.parse(init.body);
      return jsonResponse(probePayloadFactory(rounds));
    }
    if (url.endsWith('/config/llm/order') && method === 'PUT') return jsonResponse({ ok: true });
    if (/\/config\/llm\/\d+\/toggle$/.test(url) && method === 'PATCH') return jsonResponse({ ok: true });
    if (/\/config\/llm\/\d+$/.test(url) && (method === 'PUT' || method === 'DELETE')) return jsonResponse({ ok: true });

    throw new Error(`Unexpected fetch: ${method} ${url}`);
  });
}

describe('ConfigPage visual refresh', () => {
  it('shows provider configuration while telemetry is still pending', async () => {
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      if (String(input).endsWith('/config/llm')) return jsonResponse(providers);
      return new Promise(() => {});
    });
    render(<ConfigPage />);
    expect(await screen.findByText('OpenAI principal')).toBeDefined();
    expect(screen.queryByText(/Não foi possível carregar o RouterLLM/)).toBeNull();
  });

  beforeEach(() => {
    useWorkspaceStore.setState({
      defaultChatLayout: 'floating',
      workspaceBrowserAppearance: 'clean',
      workspaceDetailPlacement: 'below',
    });
  });

  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it('keeps the settings root simple while exposing the top providers and health', async () => {
    installFetchMock();
    render(<ConfigPage />);

    expect(await screen.findByRole('heading', { name: 'Configurações' })).toBeDefined();
    expect(screen.getByRole('heading', { name: 'Agente' })).toBeDefined();
    expect(screen.queryByText('Exibir raciocínio')).toBeNull();
    expect(screen.getByRole('group', { name: 'Abertura do chat' })).toBeDefined();
    expect(screen.getByText('RouterLLM')).toBeDefined();
    expect(await screen.findByText('OpenAI principal')).toBeDefined();
    expect(screen.getByText('OpenRouter fallback')).toBeDefined();
    expect(screen.getByText('Worker desativado')).toBeDefined();
    expect(screen.getByText('Circuito aberto')).toBeDefined();
    expect(screen.queryByRole('button', { name: 'Testar Router' })).toBeNull();
  });

  it('updates agent preferences without opening the Router', async () => {
    installFetchMock();
    render(<ConfigPage />);
    await screen.findByText('RouterLLM');

    fireEvent.click(screen.getByRole('radio', { name: 'Painel lateral' }));
    expect(useWorkspaceStore.getState().defaultChatLayout).toBe('drawer');
    expect(screen.getByRole('radio', { name: 'Painel lateral' }).checked).toBe(true);
  });

  it('exposes Workspace presentation preferences separately from operational/provider settings', async () => {
    installFetchMock();
    render(<ConfigPage />);
    await screen.findByText('RouterLLM');

    expect(screen.getByRole('heading', { name: 'Aparência' })).toBeDefined();
    const clean = screen.getByRole('radio', { name: 'CleanPNCP' });
    const normal = screen.getByRole('radio', { name: 'Normal' });
    const below = screen.getByRole('radio', { name: 'Abaixo' });
    const side = screen.getByRole('radio', { name: 'Lateral quando houver espaço' });
    expect(clean.checked).toBe(true);
    expect(below.checked).toBe(true);

    fireEvent.click(normal);
    fireEvent.click(side);

    expect(useWorkspaceStore.getState().workspaceBrowserAppearance).toBe('normal');
    expect(useWorkspaceStore.getState().workspaceDetailPlacement).toBe('side');
  });

  it('drills into RouterLLM, tests the router, and exposes provider diagnostics on demand', async () => {
    installFetchMock();
    render(<ConfigPage />);
    await screen.findByText('OpenRouter fallback');

    fireEvent.click(screen.getByRole('button', { name: 'Abrir configurações completas do RouterLLM' }));
    expect(screen.getByRole('heading', { name: 'RouterLLM' })).toBeDefined();

    fireEvent.click(screen.getByRole('button', { name: 'Testar Router' }));
    expect(await screen.findByText('Router OK')).toBeDefined();
    expect(screen.getByText('pong')).toBeDefined();

    fireEvent.click(screen.getByRole('button', { name: 'Mais configurações para OpenRouter fallback' }));
    expect(screen.getByText('upstream timeout')).toBeDefined();
    expect(screen.getByRole('button', { name: 'Excluir provider' })).toBeDefined();
  });

  it('asks for confirmation before removing a provider and cancels on Escape', async () => {
    const fetchMock = installFetchMock();
    render(<ConfigPage />);
    await screen.findByText('OpenRouter fallback');
    fireEvent.click(screen.getByRole('button', { name: 'Abrir configurações completas do RouterLLM' }));
    fireEvent.click(screen.getByRole('button', { name: 'Mais configurações para OpenRouter fallback' }));
    fireEvent.click(screen.getByRole('button', { name: 'Excluir provider' }));
    const dialog = screen.getByRole('dialog', { name: 'Remover provedor?' });
    expect(dialog.textContent).toContain('OpenRouter fallback');
    expect(fetchMock.mock.calls.some(([, options]) => options?.method === 'DELETE')).toBe(false);
    fireEvent.keyDown(dialog, { key: 'Escape' });
    await waitFor(() => expect(screen.queryByRole('dialog', { name: 'Remover provedor?' })).toBeNull());
    fireEvent.click(screen.getByRole('button', { name: 'Excluir provider' }));
    fireEvent.click(screen.getByRole('button', { name: 'Remover' }));
    await waitFor(() => expect(fetchMock.mock.calls.some(([url, options]) => String(url).endsWith('/config/llm/2') && options?.method === 'DELETE')).toBe(true));
  });

  it('shows a real busy state while testing the Router and animates the disclosure accessibly', async () => {
    let resolveRouterTest;
    installFetchMock({
      routerTestHandler: () => new Promise((resolve) => { resolveRouterTest = resolve; }),
    });
    render(<ConfigPage />);
    await screen.findByText('OpenRouter fallback');

    fireEvent.click(screen.getByRole('button', { name: 'Abrir configurações completas do RouterLLM' }));
    const testButton = screen.getByRole('button', { name: 'Testar Router' });
    fireEvent.click(testButton);

    const busyButton = screen.getByRole('button', { name: /Testando/ });
    expect(busyButton.getAttribute('aria-busy')).toBe('true');
    expect(busyButton.querySelector('.config-icon-spin')).not.toBeNull();

    resolveRouterTest(jsonResponse({ response: 'pong', model_used: 'openai/gpt-4o' }));
    expect(await screen.findByText('Router OK')).toBeDefined();

    const disclosure = screen.getByRole('button', { name: /Diagnóstico e telemetria/ });
    fireEvent.click(disclosure);
    const diagnostics = document.getElementById('config-diagnostics-content');
    expect(disclosure.getAttribute('aria-expanded')).toBe('true');
    expect(diagnostics.getAttribute('aria-hidden')).toBe('false');
    expect(diagnostics.hasAttribute('inert')).toBe(false);

    fireEvent.click(disclosure);
    expect(disclosure.getAttribute('aria-expanded')).toBe('false');
    expect(diagnostics.getAttribute('aria-hidden')).toBe('true');
    expect(diagnostics.hasAttribute('inert')).toBe(true);
  });

  it('keeps the provider dialog mounted but inaccessible through its exit animation, then restores focus', async () => {
    installFetchMock();
    render(<ConfigPage />);
    await screen.findByText('OpenRouter fallback');

    fireEvent.click(screen.getByRole('button', { name: 'Abrir configurações completas do RouterLLM' }));
    const opener = screen.getByRole('button', { name: 'Adicionar' });
    opener.focus();
    fireEvent.click(opener);

    const dialog = screen.getByRole('dialog', { name: 'Novo provider LLM' });
    const nameInput = screen.getByLabelText('Nome do provider');
    await waitFor(() => expect(document.activeElement).toBe(nameInput));
    fireEvent.change(nameInput, { target: { value: 'Rascunho preservado' } });

    fireEvent.keyDown(dialog, { key: 'Escape' });

    const formSurface = dialog.querySelector('.config-dialog');
    expect(formSurface.classList.contains('is-closing')).toBe(true);
    expect(formSurface.hasAttribute('inert')).toBe(true);
    expect(nameInput.value).toBe('Rascunho preservado');
    expect(document.activeElement).not.toBe(opener);

    fireEvent.animationEnd(formSurface);

    expect(screen.queryByText('Novo provider LLM')).toBeNull();
    expect(document.activeElement).toBe(opener);
  });

  it('finishes provider dialog closing immediately when reduced motion is requested', async () => {
    vi.stubGlobal('matchMedia', vi.fn().mockImplementation((query) => ({
      matches: query === '(prefers-reduced-motion: reduce)',
      media: query,
      onchange: null,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
      addListener: vi.fn(),
      removeListener: vi.fn(),
      dispatchEvent: vi.fn(),
    })));
    installFetchMock();
    render(<ConfigPage />);
    await screen.findByText('OpenRouter fallback');

    fireEvent.click(screen.getByRole('button', { name: 'Abrir configurações completas do RouterLLM' }));
    const opener = screen.getByRole('button', { name: 'Adicionar' });
    opener.focus();
    fireEvent.click(opener);
    const dialog = screen.getByRole('dialog', { name: 'Novo provider LLM' });

    fireEvent.keyDown(dialog, { key: 'Escape' });

    expect(screen.queryByRole('dialog', { name: 'Novo provider LLM' })).toBeNull();
    expect(screen.queryByText('Novo provider LLM')).toBeNull();
    expect(document.activeElement).toBe(opener);
  });

  it('runs the AGY probe for one or five rounds on the selected provider', async () => {
    const fetchMock = installFetchMock();
    render(<ConfigPage />);
    await screen.findByText('OpenRouter fallback');

    fireEvent.click(screen.getByRole('button', { name: 'Abrir configurações completas do RouterLLM' }));
    fireEvent.click(screen.getByRole('button', { name: 'Mais configurações para OpenRouter fallback' }));

    fireEvent.click(screen.getByRole('button', { name: 'Testar compatibilidade AGY' }));
    expect(await screen.findByText('Compatível')).toBeDefined();
    expect(screen.getAllByText('1/1').length).toBeGreaterThan(0);

    let probeCalls = fetchMock.mock.calls.filter(([url, init]) =>
      String(url).endsWith('/config/llm/2/agy-probe') && init?.method === 'POST');
    expect(JSON.parse(probeCalls[0][1].body)).toEqual({ rounds: 1 });

    fireEvent.click(screen.getByRole('button', { name: 'Bateria 5x' }));
    expect(await screen.findByText('Instável')).toBeDefined();
    expect(screen.getAllByText('4/5').length).toBeGreaterThan(0);
    expect(screen.getByText('Argumentos inválidos')).toBeDefined();

    probeCalls = fetchMock.mock.calls.filter(([url, init]) =>
      String(url).endsWith('/config/llm/2/agy-probe') && init?.method === 'POST');
    expect(JSON.parse(probeCalls[1][1].body)).toEqual({ rounds: 5 });
  });

  it('shows rate-limited battery rounds as inconclusive instead of compatibility failures', async () => {
    const probePayloadFactory = (rounds) => {
      const payload = makeProbePayload(rounds);
      if (rounds !== 5) return payload;

      const inconclusiveRound = {
        round: 5,
        ok: false,
        inconclusive: true,
        checks: {
          connectivity: 'not_reached',
          first_tool_call: 'not_reached',
          valid_arguments: 'not_reached',
          continuation_after_tool_result: 'not_reached',
          second_tool_call: 'not_reached',
          terminal_response: 'not_reached',
        },
        llm_calls: 0,
        duration_ms: 25,
        tokens: null,
        failure_stage: 'rate_limit',
        error: 'Rate limit ativo; retoma em 20s.',
      };
      payload.rounds = [
        makeProbeRound(1),
        makeProbeRound(2),
        makeProbeRound(3),
        makeProbeRound(4),
        inconclusiveRound,
      ];
      payload.classification = 'inconclusive';
      payload.successes = 4;
      payload.failures = 0;
      payload.inconclusive_rounds = 1;
      payload.score = '4/5';
      payload.request_interval_ms = 3200;
      payload.llm_calls = 12;
      return payload;
    };

    installFetchMock({ probePayloadFactory });
    render(<ConfigPage />);
    await screen.findByText('OpenRouter fallback');

    fireEvent.click(screen.getByRole('button', { name: 'Abrir configurações completas do RouterLLM' }));
    fireEvent.click(screen.getByRole('button', { name: 'Mais configurações para OpenRouter fallback' }));
    fireEvent.click(screen.getByRole('button', { name: 'Bateria 5x' }));

    expect(await screen.findByText('Inconclusivo')).toBeDefined();
    expect(screen.getByText('1 inconclusiva')).toBeDefined();
    expect(screen.getAllByText('Rate limit').length).toBeGreaterThan(1);
    expect(screen.getByText('intervalo ≥ 3.2 s')).toBeDefined();
  });

  it('keeps the existing provider ordering endpoint contract', async () => {
    const fetchMock = installFetchMock();
    render(<ConfigPage />);
    await screen.findByText('OpenRouter fallback');
    fireEvent.click(screen.getByRole('button', { name: 'Abrir configurações completas do RouterLLM' }));

    fireEvent.click(screen.getByRole('button', { name: 'Aumentar prioridade de OpenRouter fallback' }));

    await waitFor(() => {
      const reorderCall = fetchMock.mock.calls.find(([url, init]) =>
        String(url).endsWith('/config/llm/order') && init?.method === 'PUT');
      expect(reorderCall).toBeDefined();
      expect(JSON.parse(reorderCall[1].body)).toEqual({ ids: [2, 1, 3] });
    });
  });

  it('keeps agent settings usable when Router configuration fails to load', async () => {
    installFetchMock({ configStatus: 500 });
    render(<ConfigPage />);

    expect(await screen.findByText('Não foi possível carregar o RouterLLM.')).toBeDefined();
    expect(screen.queryByText('Exibir raciocínio')).toBeNull();
    expect(screen.getByRole('group', { name: 'Abertura do chat' })).toBeDefined();
    expect(screen.getByRole('button', { name: 'Tentar novamente' })).toBeDefined();
  });
});
