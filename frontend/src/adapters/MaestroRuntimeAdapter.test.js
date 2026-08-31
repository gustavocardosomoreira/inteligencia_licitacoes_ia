// @vitest-environment jsdom
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import {
  createSSEEventParser,
  createFetchSSEEventSource,
  useMaestroRuntimeAdapter,
  isDeepAnalysisIntent,
  extractUserText,
  extractChatEventText,
  extractChatEventReasoning,
  resolveCompletedChatText,
  serializeWorkspaceChatMessage,
  hydrateWorkspaceChatMessage,
  hydrateWorkspaceChatHistory,
  hydrateWorkspaceTurnActivity,
  hydrateWaitingCheckpoint,
  completeWorkspaceChatSnapshot,
  resolveDurableConversationId,
} from './MaestroRuntimeAdapter';
import { renderHook, act, waitFor } from '@testing-library/react';

describe('extractUserText - content serialization (regression: [object Object] bug)', () => {
  it('should extract text from a bare array of content parts', () => {
    const content = [{ type: 'text', text: 'Quantos editais?' }];
    expect(extractUserText(content)).toBe('Quantos editais?');
  });

  it('should extract text from multiple bare array parts', () => {
    const content = [
      { type: 'text', text: 'Olá!' },
      { type: 'text', text: 'Resumo aqui.' }
    ];
    expect(extractUserText(content)).toBe('Olá!\nResumo aqui.');
  });

  it('should extract text from a wrapped AppendMessage object', () => {
    const content = { content: [{ type: 'text', text: 'Teste' }] };
    expect(extractUserText(content)).toBe('Teste');
  });

  it('should handle plain strings', () => {
    expect(extractUserText('mensagem simples')).toBe('mensagem simples');
  });

  it('should handle null/undefined', () => {
    expect(extractUserText(null)).toBe('');
    expect(extractUserText(undefined)).toBe('');
  });
});

describe('workspace chat persistence', () => {
  it('preserves the exact assistant turn association through snapshot and hydration', () => {
    const snapshot = completeWorkspaceChatSnapshot([
      {
        id: 'assistant-93',
        role: 'assistant',
        content: [],
        metadata: { custom: { turn_id: 'turn-93' } },
      },
    ], null, 'assistant-93', 'Resposta');

    expect(serializeWorkspaceChatMessage(snapshot[0])).toMatchObject({ turn_id: 'turn-93' });
    expect(hydrateWorkspaceChatMessage({ id: 93, role: 'assistant', content: 'Resposta', turn_id: 'turn-93' }, 0)
      .metadata.custom.turn_id).toBe('turn-93');
  });

  it('hydrates only safe per-turn activity and never exposes tool payloads', () => {
    const hydrated = hydrateWorkspaceTurnActivity([
      {
        id: 1,
        turn_id: 'turn-1',
        sequence: 0,
        event_type: 'tool',
        status: 'started',
        summary: 'Executando buscar_pncp.',
        metadata: { tool_name: 'buscar_pncp', arguments: { api_key: 'secret' } },
        created_at: '2026-08-30T10:00:00Z',
      },
      {
        id: 2,
        turn_id: 'turn-1',
        sequence: 1,
        event_type: 'reasoning',
        status: 'progress',
        summary: 'O agente atualizou o raciocínio.',
        metadata: {},
        created_at: '2026-08-30T10:00:01Z',
      },
    ]);

    expect(hydrated.activity).toHaveLength(2);
    expect(hydrated.activity[0]).not.toHaveProperty('metadata.arguments');
    expect(hydrated.thoughts).toEqual([
      {
        id: 'activity-2',
        text: 'O agente atualizou o raciocínio.',
        timestamp: '2026-08-30T10:00:01Z',
        subagent_id: undefined,
      },
    ]);
    expect(JSON.stringify(hydrated)).not.toContain('secret');
  });

  it('hydrates a persisted waiting checkpoint for the selected conversation', () => {
    expect(hydrateWaitingCheckpoint([
      {
        id: 'turn-waiting',
        outcome_status: 'waiting_for_input',
        checkpoint_id: 'checkpoint-99',
        checkpoint_question: 'Como deseja prosseguir?',
        checkpoint_options: [{ id: 'expandir', label: 'Expandir busca' }],
      },
    ])).toEqual({
      turn_id: 'turn-waiting',
      checkpoint_id: 'checkpoint-99',
      pergunta: 'Como deseja prosseguir?',
      mensagem: 'Como deseja prosseguir?',
      opcoes: [{ id: 'expandir', label: 'Expandir busca' }],
    });
  });

  it('does not invent a resumable ID for a legacy nullable checkpoint', () => {
    expect(hydrateWaitingCheckpoint([
      { id: 'turn-legacy', outcome_status: 'waiting_for_input', checkpoint_question: 'Registro antigo' },
    ])).toBeNull();
  });

  it('completes a stale stream snapshot before persisting after a backend restart', () => {
    const userMessage = {
      id: 'user-1', role: 'user', content: [{ type: 'text', text: 'Qual foi a primeira mensagem?' }],
    };
    const staleSnapshot = [
      { id: 'assistant-1', role: 'assistant', status: { type: 'in_progress' }, content: [{ type: 'text', text: '' }] },
    ];

    const persisted = completeWorkspaceChatSnapshot(
      staleSnapshot,
      userMessage,
      'assistant-1',
      'Você perguntou sobre a primeira mensagem.',
    );

    expect(persisted.map(serializeWorkspaceChatMessage)).toEqual([
      { role: 'user', content: 'Qual foi a primeira mensagem?', reasoning: null },
      { role: 'assistant', content: 'Você perguntou sobre a primeira mensagem.', reasoning: null },
    ]);
  });

  it('serializes assistant reasoning separately from visible text', () => {
    expect(serializeWorkspaceChatMessage({
      role: 'assistant',
      content: [
        { type: 'reasoning', reasoning: 'Comparei os critérios.' },
        { type: 'text', text: 'Encontrei três opções.' },
      ],
    })).toEqual({
      role: 'assistant',
      content: 'Encontrei três opções.',
      reasoning: 'Comparei os critérios.',
    });
  });

  it('hydrates persisted reasoning while remaining compatible with legacy messages', () => {
    expect(hydrateWorkspaceChatMessage({
      id: 7,
      role: 'assistant',
      content: 'Encontrei três opções.',
      reasoning: 'Comparei os critérios.',
    }, 0)).toMatchObject({
      id: '7',
      content: [
        { type: 'reasoning', reasoning: 'Comparei os critérios.' },
        { type: 'text', text: 'Encontrei três opções.' },
      ],
    });

    expect(hydrateWorkspaceChatMessage({
      id: 8,
      role: 'assistant',
      content: 'Registro antigo.',
    }, 1).content).toEqual([{ type: 'text', text: 'Registro antigo.' }]);

    expect(hydrateWorkspaceChatHistory([
      { id: 7, role: 'assistant', content: 'Nova.', reasoning: 'Raciocínio salvo.' },
      { id: 8, role: 'assistant', content: 'Antiga.' },
    ]).thoughts).toEqual([
      { id: 'persisted-reasoning-7', text: 'Raciocínio salvo.' },
    ]);
  });

  it('never treats the literal default placeholder as a durable conversation id', () => {
    expect(resolveDurableConversationId([
      { id: 'default', title: 'Conversa Principal' },
    ], 'default')).toBeNull();

    expect(resolveDurableConversationId([
      { id: 'conversation-1', title: 'Conversa Principal' },
      { id: 'conversation-2', title: 'Extra' },
    ], 'default')).toBe('conversation-1');

    expect(resolveDurableConversationId([
      { id: 'conversation-1', title: 'Conversa Principal' },
      { id: 'conversation-2', title: 'Extra' },
    ], 'conversation-2')).toBe('conversation-2');
  });
});

describe('isDeepAnalysisIntent - prompt intent detection', () => {
  it('should detect deep document scanning keywords', () => {
    expect(isDeepAnalysisIntent('Executar varredura de editais')).toBe(true);
    expect(isDeepAnalysisIntent('iniciar pesquisa completa')).toBe(true);
    expect(isDeepAnalysisIntent('analisar documentos em PDF')).toBe(true);
  });

  it('should return false for general conversational questions', () => {
    expect(isDeepAnalysisIntent('Quantos candidatos temos?')).toBe(false);
    expect(isDeepAnalysisIntent('Qual a média de preços?')).toBe(false);
  });
});

describe('Maestro chat SSE parsing', () => {
  it('adapts a POST SSE response without requiring a second EventSource', async () => {
    const events = [];
    const errors = [];
    const reader = {
      reads: [
        { value: new TextEncoder().encode('event: message\ndata: {"text":"retomado"}\n\n'), done: false },
        { value: undefined, done: true },
      ],
      read: vi.fn(async function read() { return this.reads.shift(); }),
      cancel: vi.fn(async () => {}),
    };
    const source = createFetchSSEEventSource(Promise.resolve({
      ok: true,
      status: 200,
      body: { getReader: () => reader },
    }));
    source.addEventListener('message', (event) => events.push(event.data));
    source.addEventListener('error', () => errors.push(true));

    await source.start();

    expect(events).toEqual(['{"text":"retomado"}']);
    expect(errors).toHaveLength(1);
    expect(reader.read).toHaveBeenCalledTimes(2);
  });

  it('reads the backend AGY text payload used by message events', () => {
    expect(extractChatEventText({ text: 'Resposta do Maestro' })).toBe('Resposta do Maestro');
    expect(extractChatEventText({ content: 'Resposta legada' })).toBe('Resposta legada');
  });

  it('reads reasoning from both backend and legacy payload fields', () => {
    expect(extractChatEventReasoning({ text: 'Pensamento' })).toBe('Pensamento');
    expect(extractChatEventReasoning({ content: 'Pensamento legado' })).toBe('Pensamento legado');
  });

  it('emits an event framed with the CRLF line endings used by EventSourceResponse', () => {
    const events = [];
    const parser = createSSEEventParser((event) => events.push(event));

    parser.push('event: message\r\ndata: {"content":"Resposta do Maestro","delta":true}\r\n\r\n');

    expect(events).toEqual([
      {
        eventType: 'message',
        eventData: '{"content":"Resposta do Maestro","delta":true}',
      },
    ]);
  });

  it('keeps an event intact when its fields arrive in separate stream chunks', () => {
    const events = [];
    const parser = createSSEEventParser((event) => events.push(event));

    parser.push('event: message\r\ndata: {"content":"Resposta');
    parser.push('","delta":true}\r\n\r\n');

    expect(events).toHaveLength(1);
    expect(events[0].eventData).toContain('Resposta');
  });
});

describe('resolveCompletedChatText', () => {
  it('uses the final SSE content when no incremental delta reached the client', () => {
    expect(resolveCompletedChatText('', 'Resposta final do provedor')).toBe('Resposta final do provedor');
  });

  it('keeps the incrementally rendered response when it is available', () => {
    expect(resolveCompletedChatText('Resposta incremental', 'Resposta completa')).toBe('Resposta incremental');
  });
});

describe('MaestroRuntimeAdapter - Message Status Property (Regression TDD)', () => {
  it('should ensure all messages have a valid status property with type', () => {
    const { result } = renderHook(() => useMaestroRuntimeAdapter({ workspaceId: 'ws-123' }));

    const { messages } = result.current;
    expect(messages.length).toBeGreaterThan(0);

    for (const msg of messages) {
      expect(msg.status).toBeDefined();
      expect(msg.status).toHaveProperty('type');
    }
  });
});

describe('MaestroRuntimeAdapter - Persistent Thread & Resume Checkpoint', () => {
  beforeEach(() => {
    global.fetch = vi.fn();
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('should hydrate sdk_conversation_id from workspace chat GET endpoint', async () => {
    global.fetch.mockResolvedValueOnce({
      ok: true,
      json: async () => ({
        sdk_conversation_id: 'conv-ws-999',
        messages: [{ role: 'assistant', content: 'Histórico anterior' }]
      })
    });

    const { result } = renderHook(() => useMaestroRuntimeAdapter({ workspaceId: 'ws-999', apiBase: 'http://test-api' }));

    await waitFor(() => {
      expect(global.fetch).toHaveBeenCalledWith('http://test-api/workspace/ws-999/chat');
      expect(result.current.sdkConversationId).toBe('conv-ws-999');
    });
  });

  it('restores a persisted waiting checkpoint after activity hydration', async () => {
    global.fetch.mockImplementation((url) => {
      if (url.includes('/activity?')) {
        return Promise.resolve({
          ok: true,
          json: async () => ({
            activity: [],
            turns: [{
              id: 'turn-persisted',
              outcome_status: 'waiting_for_input',
              checkpoint_id: 'checkpoint-persisted',
              checkpoint_question: 'Continuar a análise?',
              checkpoint_options: ['Continuar'],
            }],
          }),
        });
      }
      return Promise.resolve({ ok: true, json: async () => ({ messages: [] }) });
    });

    const { result } = renderHook(() => useMaestroRuntimeAdapter({ workspaceId: 'ws-checkpoint', apiBase: 'http://test-api' }));

    await waitFor(() => {
      expect(result.current.activeCheckpoint).toMatchObject({
        checkpoint_id: 'checkpoint-persisted',
        pergunta: 'Continuar a análise?',
      });
    });
  });

  it('should expose resumeCheckpoint function to handle HITL resumption', async () => {
    global.fetch.mockResolvedValueOnce({
      ok: true,
      json: async () => ({ messages: [] })
    });

    const { result } = renderHook(() => useMaestroRuntimeAdapter({ workspaceId: 'ws-999', apiBase: 'http://test-api' }));

    expect(typeof result.current.resumeCheckpoint).toBe('function');
  });
});
