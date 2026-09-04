// @vitest-environment jsdom
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import {
  createSSEEventParser,
  createFetchSSEEventSource,
  useMaestroRuntimeAdapter,
  isDeepAnalysisIntent,
  resolveDurableConversationId,
  findLiveTurnId,
  extractUserText,
  extractChatEventText,
  extractChatEventReasoning,
  resolveCompletedChatText,
  serializeWorkspaceChatMessage,
  hydrateWorkspaceChatMessage,
  hydrateWorkspaceChatHistory,
  hydrateWorkspaceTurnActivity,
  hydrateWorkspaceTurns,
  projectLiveTurnActivity,
  completeWorkspaceChatSnapshot,
} from './MaestroRuntimeAdapter';
import { renderHook, act, waitFor } from '@testing-library/react';
import { useWorkspaceStore } from '../store/workspaceStore';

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

  it('hydrates safe parent/child trajectory attribution without private fields', () => {
    const hydrated = hydrateWorkspaceTurnActivity([
      {
        id: 'activity-child',
        turn_id: 'turn-child',
        trajectory_id: 'child-public-1',
        parent_turn_id: 'turn-parent',
        trajectory_kind: 'child',
        trajectory_attribution: 'verified',
        trajectory_label: 'Deep document analysis',
        event_type: 'reasoning',
        status: 'progress',
        summary: 'O agente atualizou o raciocínio.',
        metadata: { provider_payload: { secret: 'omit' } },
      },
      {
        id: 'activity-invalid',
        turn_id: 'turn-child',
        trajectory_id: 'private/id',
        parent_turn_id: 'turn-parent',
        trajectory_kind: 'child',
        trajectory_attribution: 'unverified',
        event_type: 'reasoning',
        status: 'progress',
        metadata: {},
      },
    ]);

    expect(hydrated.activity[0]).toMatchObject({
      trajectory_id: 'child-public-1',
      parent_turn_id: 'turn-parent',
      trajectory_kind: 'child',
      trajectory_label: 'Deep document analysis',
    });
    expect(hydrated.activity[1]).not.toHaveProperty('trajectory_id');
    expect(hydrated.activity[1].trajectory_attribution).toBe('unverified');
    expect(hydrated.thoughts[0]).toMatchObject({
      subagent_id: 'child-public-1',
      trajectory_id: 'child-public-1',
      parent_turn_id: 'turn-parent',
    });
    expect(JSON.stringify(hydrated)).not.toContain('secret');

    expect(projectLiveTurnActivity('thought', {
      trajectory_id: 'child-public-1',
      trajectory_kind: 'child',
      trajectory_attribution: 'verified',
      summary: 'O agente atualizou o raciocínio.',
    })).toMatchObject({
      trajectory_id: 'child-public-1',
      trajectory_attribution: 'verified',
    });
  });

  it('keeps an SDK trajectory unverified unless the backend sends explicit attribution', () => {
    const hydrated = hydrateWorkspaceTurnActivity([{
      id: 'activity-unverified',
      turn_id: 'turn-parent',
      trajectory_id: 'sdk-unknown',
      trajectory_kind: 'child',
      event_type: 'reasoning',
      status: 'progress',
      summary: 'O agente atualizou o raciocínio.',
      metadata: {},
    }]);

    expect(hydrated.activity[0]).not.toHaveProperty('trajectory_attribution', 'verified');
    expect(hydrated.thoughts[0].subagent_id).toBeUndefined();
  });

  it('hydrates child lifecycle outcomes for the related window', () => {
    expect(hydrateWorkspaceTurns([
      {
        id: 'turn-child',
        workspace_id: 'workspace',
        conversation_id: 'conversation',
        trajectory_id: 'child-public-1',
        parent_turn_id: 'turn-parent',
        trajectory_kind: 'child',
        outcome_status: 'stopped',
      },
      {
        id: 'unsafe',
        outcome_status: 'provider-secret',
        trajectory_kind: 'provider-private',
      },
    ])).toEqual([
      {
        id: 'turn-child',
        workspace_id: 'workspace',
        conversation_id: 'conversation',
        trajectory_id: 'child-public-1',
        parent_turn_id: 'turn-parent',
        trajectory_kind: 'child',
        outcome_status: 'stopped',
        started_at: null,
        completed_at: null,
      },
      {
        id: 'unsafe',
        workspace_id: undefined,
        conversation_id: undefined,
        outcome_status: 'failed',
        started_at: null,
        completed_at: null,
      },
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

  it('hydrates only the durable turn lifecycle fields', () => {
    expect(hydrateWorkspaceTurns([
      {
        id: 'turn-1',
        outcome_status: 'cancelled',
        started_at: '2026-08-30T10:00:00Z',
        completed_at: '2026-08-30T10:00:02Z',
        provider_payload: 'must not reach the UI',
      },
      { id: 'turn-2', outcome_status: 'unknown' },
    ])).toEqual([
      {
        id: 'turn-1',
        workspace_id: undefined,
        conversation_id: undefined,
        started_at: '2026-08-30T10:00:00Z',
        completed_at: '2026-08-30T10:00:02Z',
        outcome_status: 'cancelled',
      },
      {
        id: 'turn-2',
        workspace_id: undefined,
        conversation_id: undefined,
        started_at: null,
        completed_at: null,
        outcome_status: 'failed',
      },
    ]);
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

describe('resolveDurableConversationId', () => {
  it('only forwards a persisted named conversation, never the default sentinel', () => {
    const threads = [
      { id: 'default' },
      { id: 'conversation-2' },
    ];

    expect(resolveDurableConversationId(threads, 'default')).toBeNull();
    expect(resolveDurableConversationId(threads, 'conversation-2')).toBe('conversation-2');
    expect(resolveDurableConversationId(threads, 'unknown')).toBeNull();
  });
});

describe('findLiveTurnId', () => {
  it('uses the active persisted turn for a generic checkpoint answer', () => {
    const threads = [{
      id: 'conversation-2',
      turns: [
        { id: 'finished', outcome_status: 'completed' },
        { id: 'needs-input', outcome_status: 'waiting_for_input' },
      ],
    }];

    expect(findLiveTurnId(threads, 'conversation-2')).toBe('needs-input');
    expect(findLiveTurnId(threads, 'missing')).toBeNull();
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

  it('should expose resumeCheckpoint function to handle HITL resumption', async () => {
    global.fetch.mockResolvedValueOnce({
      ok: true,
      json: async () => ({ messages: [] })
    });

    const { result } = renderHook(() => useMaestroRuntimeAdapter({ workspaceId: 'ws-999', apiBase: 'http://test-api' }));

    expect(typeof result.current.resumeCheckpoint).toBe('function');
  });
});

describe('MaestroRuntimeAdapter - terminal persistence ordering (E2E-02)', () => {
  beforeEach(() => {
    useWorkspaceStore.setState({
      threads: [{
        id: 'default',
        title: 'Conversa Principal',
        createdAt: Date.now(),
        messages: [],
        thoughts: [],
        activity: [],
        turns: [],
        sdkConversationId: null,
      }],
      activeThreadId: 'default',
    });
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('keeps the runtime running until the terminal chat snapshot is persisted', async () => {
    let releasePersist;
    const persistGate = new Promise((resolve) => {
      releasePersist = resolve;
    });
    const terminalChunk = new TextEncoder().encode(
      'event: message\r\ndata: {"text":"Resposta persistida.","complete":true}\r\n\r\n'
      + 'event: pipeline_step\r\ndata: {"turn_id":"turn-persist","step":"agent_run","status":"completed"}\r\n\r\n'
    );

    global.fetch = vi.fn(async (url, options = {}) => {
      if (url === 'http://test-api/workspace/ws-persist/chat' && !options.method) {
        return { ok: true, json: async () => ({ messages: [] }) };
      }
      if (url === 'http://test-api/workspace/ws-persist/activity' && !options.method) {
        return { ok: true, json: async () => ({ activity: [], turns: [] }) };
      }
      if (url === 'http://test-api/workspace/ws-persist/chat/stream' && options.method === 'POST') {
        return {
          ok: true,
          status: 200,
          body: {
            getReader: () => ({
              read: vi.fn()
                .mockResolvedValueOnce({ done: false, value: terminalChunk })
                .mockResolvedValueOnce({ done: true, value: undefined }),
            }),
          },
        };
      }
      if (url === 'http://test-api/workspace/ws-persist/chat' && options.method === 'PUT') {
        await persistGate;
        return { ok: true };
      }
      throw new Error(`Unexpected fetch: ${options.method || 'GET'} ${url}`);
    });

    const { result } = renderHook(() => useMaestroRuntimeAdapter({
      workspaceId: 'ws-persist',
      apiBase: 'http://test-api',
    }));

    let sendPromise;
    act(() => {
      sendPromise = result.current.onNewMessage('Persistir antes de concluir');
    });

    await waitFor(() => {
      const writes = global.fetch.mock.calls.filter(([url, options = {}]) => (
        url === 'http://test-api/workspace/ws-persist/chat' && options.method === 'PUT'
      ));
      expect(writes).toHaveLength(1);
    });

    expect(result.current.isRunning).toBe(true);
    let sendSettled = false;
    sendPromise.finally(() => {
      sendSettled = true;
    });
    await Promise.resolve();
    expect(sendSettled).toBe(false);

    releasePersist();
    await act(async () => {
      await sendPromise;
    });
    expect(result.current.isRunning).toBe(false);
  });
});

describe('MaestroRuntimeAdapter - concurrent turn rejection (E2E-14)', () => {
  const existingMessages = [
    {
      id: 'user-first',
      role: 'user',
      status: { type: 'complete' },
      content: [{ type: 'text', text: 'Primeiro turno' }],
      metadata: { custom: {} },
    },
    {
      id: 'assistant-first',
      role: 'assistant',
      status: { type: 'in_progress' },
      content: [{ type: 'text', text: 'Ainda processando' }],
      metadata: { custom: {} },
    },
  ];

  beforeEach(() => {
    useWorkspaceStore.setState({
      threads: [{
        id: 'default',
        title: 'Conversa Principal',
        createdAt: Date.now(),
        messages: existingMessages,
        thoughts: [],
        activity: [],
        turns: [],
        sdkConversationId: null,
      }],
      activeThreadId: 'default',
    });

    global.fetch = vi.fn(async (url, options = {}) => {
      if (url === 'http://test-api/workspace/ws-conflict/activity') {
        return {
          ok: true,
          json: async () => ({ activity: [], turns: [] }),
        };
      }
      if (url === 'http://test-api/workspace/ws-conflict/chat/stream' && options.method === 'POST') {
        return { ok: false, status: 409 };
      }
      if (url === 'http://test-api/workspace/ws-conflict/chat' && options.method === 'PUT') {
        return { ok: true };
      }
      throw new Error(`Unexpected fetch: ${options.method || 'GET'} ${url}`);
    });
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('rejects a concurrent send without creating or persisting a fake assistant message', async () => {
    const { result } = renderHook(() => useMaestroRuntimeAdapter({
      workspaceId: 'ws-conflict',
      apiBase: 'http://test-api',
    }));

    await act(async () => {
      await result.current.onNewMessage('Segundo turno concorrente');
    });

    const thread = useWorkspaceStore.getState().threads.find((item) => item.id === 'default');
    expect(thread.messages).toEqual(existingMessages);
    expect(thread.analysisStatus).toBe('erro');
    expect(thread.analysisMessage).toMatch(/intera(?:ç|c)ão.*andamento|409/i);

    const persistedWrites = global.fetch.mock.calls.filter(([url, options = {}]) => (
      url === 'http://test-api/workspace/ws-conflict/chat' && options.method === 'PUT'
    ));
    expect(persistedWrites).toHaveLength(0);
    expect(result.current.isRunning).toBe(false);
  });

  it('preserves ownership of the first local stream when an overlapping send is rejected', async () => {
    let streamAttempts = 0;
    let releaseFirstRead;
    let firstSignal;
    const firstRead = new Promise((resolve) => {
      releaseFirstRead = resolve;
    });
    let now = 1000;
    vi.spyOn(Date, 'now').mockImplementation(() => now++);

    global.fetch = vi.fn(async (url, options = {}) => {
      if (url === 'http://test-api/workspace/ws-conflict/activity') {
        return {
          ok: true,
          json: async () => ({ activity: [], turns: [] }),
        };
      }
      if (url === 'http://test-api/workspace/ws-conflict/chat/stream' && options.method === 'POST') {
        streamAttempts += 1;
        if (streamAttempts === 1) {
          firstSignal = options.signal;
          return {
            ok: true,
            status: 200,
            body: {
              getReader: () => ({
                read: vi.fn(() => firstRead),
              }),
            },
          };
        }
        return { ok: false, status: 409 };
      }
      if (url === 'http://test-api/workspace/ws-conflict/chat' && options.method === 'PUT') {
        return { ok: true };
      }
      throw new Error(`Unexpected fetch: ${options.method || 'GET'} ${url}`);
    });

    const { result } = renderHook(() => useMaestroRuntimeAdapter({
      workspaceId: 'ws-conflict',
      apiBase: 'http://test-api',
    }));

    let firstSend;
    act(() => {
      firstSend = result.current.onNewMessage('Primeiro turno local');
    });
    await waitFor(() => expect(streamAttempts).toBe(1));

    await act(async () => {
      await result.current.onNewMessage('Segundo turno concorrente');
    });

    const thread = useWorkspaceStore.getState().threads.find((item) => item.id === 'default');
    expect(result.current.isRunning).toBe(true);
    expect(firstSignal.aborted).toBe(false);
    expect(thread.messages.some((message) => (
      message.role === 'user'
      && message.content?.some?.((part) => part.text === 'Primeiro turno local')
    ))).toBe(true);
    expect(thread.messages.some((message) => (
      message.content?.some?.((part) => part.text === 'Segundo turno concorrente')
    ))).toBe(false);

    act(() => {
      result.current.stopStream();
    });
    expect(firstSignal.aborted).toBe(true);

    await act(async () => {
      releaseFirstRead({ done: true, value: undefined });
      await firstSend;
    });
  });

  it('accepts a new message normally after the conflicting turn has finished', async () => {
    let streamAttempts = 0;
    global.fetch = vi.fn(async (url, options = {}) => {
      if (url === 'http://test-api/workspace/ws-conflict/activity') {
        return {
          ok: true,
          json: async () => ({ activity: [], turns: [] }),
        };
      }
      if (url === 'http://test-api/workspace/ws-conflict/chat/stream' && options.method === 'POST') {
        streamAttempts += 1;
        if (streamAttempts === 1) return { ok: false, status: 409 };

        const chunks = [
          new TextEncoder().encode(
            'event: message\r\ndata: {"text":"Agora foi","complete":true}\r\n\r\n'
            + 'event: pipeline_step\r\ndata: {"turn_id":"turn-2","step":"agent_run","status":"completed"}\r\n\r\n'
          ),
        ];
        return {
          ok: true,
          status: 200,
          body: {
            getReader: () => ({
              read: vi.fn()
                .mockResolvedValueOnce({ done: false, value: chunks[0] })
                .mockResolvedValueOnce({ done: true, value: undefined }),
            }),
          },
        };
      }
      if (url === 'http://test-api/workspace/ws-conflict/chat' && options.method === 'PUT') {
        return { ok: true };
      }
      throw new Error(`Unexpected fetch: ${options.method || 'GET'} ${url}`);
    });

    const { result } = renderHook(() => useMaestroRuntimeAdapter({
      workspaceId: 'ws-conflict',
      apiBase: 'http://test-api',
    }));

    await act(async () => {
      await result.current.onNewMessage('Segundo turno concorrente');
    });

    useWorkspaceStore.getState().updateThreadState('default', {
      messages: existingMessages.map((message) => (
        message.id === 'assistant-first'
          ? { ...message, status: { type: 'complete' } }
          : message
      )),
    });

    await act(async () => {
      await result.current.onNewMessage('Novo turno depois da conclusão');
    });

    const thread = useWorkspaceStore.getState().threads.find((item) => item.id === 'default');
    expect(streamAttempts).toBe(2);
    expect(thread.messages.some((message) => (
      message.role === 'assistant'
      && message.content?.some?.((part) => part.text === 'Agora foi')
    ))).toBe(true);
    expect(thread.messages.some((message) => (
      message.role === 'assistant'
      && JSON.stringify(message.content).includes('HTTP 409')
    ))).toBe(false);
    expect(thread.analysisStatus).toBe('concluido');
  });
});
