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

function installFetchMock({ configStatus = 200 } = {}) {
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
      return jsonResponse({ response: 'pong', model_used: 'openai/gpt-4o' });
    }
    if (url.endsWith('/config/llm/order') && method === 'PUT') return jsonResponse({ ok: true });
    if (/\/config\/llm\/\d+\/toggle$/.test(url) && method === 'PATCH') return jsonResponse({ ok: true });
    if (/\/config\/llm\/\d+$/.test(url) && (method === 'PUT' || method === 'DELETE')) return jsonResponse({ ok: true });

    throw new Error(`Unexpected fetch: ${method} ${url}`);
  });
}

describe('ConfigPage visual refresh', () => {
  beforeEach(() => {
    useWorkspaceStore.setState({
      showThinking: false,
      defaultChatLayout: 'floating',
    });
  });

  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it('keeps the settings root simple while exposing the top providers and health', async () => {
    installFetchMock();
    render(<ConfigPage />);

    expect(await screen.findByRole('heading', { name: 'Configurações' })).toBeDefined();
    expect(screen.getByRole('heading', { name: 'Agente' })).toBeDefined();
    expect(screen.getByText('Exibir raciocínio')).toBeDefined();
    expect(screen.getByText('Abertura do chat')).toBeDefined();
    expect(screen.getByText('RouterLLM')).toBeDefined();
    expect(screen.getByText('OpenAI principal')).toBeDefined();
    expect(screen.getByText('OpenRouter fallback')).toBeDefined();
    expect(screen.getByText('Worker desativado')).toBeDefined();
    expect(screen.getByText('Circuito aberto')).toBeDefined();
    expect(screen.queryByRole('button', { name: 'Testar Router' })).toBeNull();
  });

  it('updates agent preferences without opening the Router', async () => {
    installFetchMock();
    render(<ConfigPage />);
    await screen.findByText('RouterLLM');

    fireEvent.click(screen.getByRole('button', { name: 'Ativar exibição de raciocínio' }));
    expect(useWorkspaceStore.getState().showThinking).toBe(true);

    fireEvent.click(screen.getByRole('button', { name: 'Alterar' }));
    expect(useWorkspaceStore.getState().defaultChatLayout).toBe('drawer');
    expect(screen.getByText('Painel lateral')).toBeDefined();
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
    expect(screen.getByText('Exibir raciocínio')).toBeDefined();
    expect(screen.getByRole('button', { name: 'Tentar novamente' })).toBeDefined();
  });
});
