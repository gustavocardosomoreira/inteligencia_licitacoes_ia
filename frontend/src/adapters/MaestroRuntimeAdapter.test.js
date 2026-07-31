// @vitest-environment jsdom
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { useMaestroRuntimeAdapter, isDeepAnalysisIntent, extractUserText } from './MaestroRuntimeAdapter';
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

describe('MaestroRuntimeAdapter - Assistant Message Metadata (TDD)', () => {
  it('should ensure initial assistant message has a valid metadata object with unstable_state', () => {
    const { result } = renderHook(() => useMaestroRuntimeAdapter({ workspaceId: 'ws-123' }));

    const { messages } = result.current;
    const welcomeMsg = messages.find((m) => m.role === 'assistant');

    expect(welcomeMsg).toBeDefined();
    expect(welcomeMsg.metadata).toBeDefined();
    expect(welcomeMsg.metadata).toHaveProperty('unstable_state');
  });

  it('should ensure convertMessage converts raw assistant messages lacking metadata safely', () => {
    const { result } = renderHook(() => useMaestroRuntimeAdapter({ workspaceId: 'ws-123' }));

    const rawMsg = {
      id: 'test-msg',
      role: 'assistant',
      content: [{ type: 'text', text: 'Resumo da análise' }]
    };

    const { convertMessage } = result.current;
    expect(convertMessage).toBeDefined();
    
    const converted = convertMessage(rawMsg, 0);
    expect(converted.metadata).toBeDefined();
    expect(converted.metadata).toHaveProperty('unstable_state');
  });

  it('should ensure convertMessage strips steps and assistant-only metadata from user messages', () => {
    const { result } = renderHook(() => useMaestroRuntimeAdapter({ workspaceId: 'ws-123' }));
    const { convertMessage } = result.current;

    const rawUserMsg = {
      id: 'user-msg',
      role: 'user',
      content: [{ type: 'text', text: 'Quantos editais?' }],
      metadata: { steps: [], unstable_state: null, custom: { test: true } }
    };

    const converted = convertMessage(rawUserMsg, 0);
    expect(converted.metadata).toBeDefined();
    expect(converted.metadata).not.toHaveProperty('steps');
    expect(converted.metadata).not.toHaveProperty('unstable_state');
    expect(converted.metadata.custom).toEqual({ test: true });
  });
});

describe('MaestroRuntimeAdapter - Persistent Thread (sdk_conversation_id TDD)', () => {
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

  it('should include sdk_conversation_id in payload when saving chat history (PUT)', async () => {
    global.fetch.mockResolvedValueOnce({
      ok: true,
      json: async () => ({
        sdk_conversation_id: 'conv-ws-999',
        messages: []
      })
    });

    const { result } = renderHook(() => useMaestroRuntimeAdapter({ workspaceId: 'ws-999', apiBase: 'http://test-api' }));

    await waitFor(() => {
      expect(result.current.sdkConversationId).toBe('conv-ws-999');
    });

    global.fetch.mockResolvedValueOnce({ ok: true, json: async () => ({}) });

    await act(async () => {
      await result.current.saveChatHistory([{ role: 'user', content: 'Pergunta 1' }]);
    });

    expect(global.fetch).toHaveBeenLastCalledWith('http://test-api/workspace/ws-999/chat', {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        messages: [{ role: 'user', content: 'Pergunta 1' }],
        sdk_conversation_id: 'conv-ws-999'
      })
    });
  });
});
