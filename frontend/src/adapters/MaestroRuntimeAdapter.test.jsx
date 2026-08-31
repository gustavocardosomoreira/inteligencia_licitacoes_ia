/**
 * @vitest-environment jsdom
 */
import { renderHook, act } from '@testing-library/react';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { useMaestroRuntimeAdapter, extractUserText } from './MaestroRuntimeAdapter';
import { useWorkspaceStore } from '../store/workspaceStore';

global.fetch = vi.fn();

describe('MaestroRuntimeAdapter UI Regressions', () => {
  beforeEach(() => {
    useWorkspaceStore.setState({
      threads: [{
        id: 'default',
        messages: [],
        activity: [],
        thoughts: [],
        turns: []
      }],
      activeThreadId: 'default'
    });
    global.fetch.mockReset();
  });

  it('1. Interrupted state is durable (saves correct state)', async () => {
    // Mock fetch for chat stream
    global.fetch.mockResolvedValueOnce({
      ok: true,
      body: {
        getReader: () => {
          let readCount = 0;
          return {
            read: async () => {
              if (readCount === 0) {
                readCount++;
                return { done: false, value: new TextEncoder().encode('event: pipeline_step\ndata: {"status": "started"}\n\n') };
              }
              // hang forever to simulate long response
              return new Promise(() => {});
            },
            cancel: vi.fn()
          };
        }
      }
    });

    const { result } = renderHook(() => useMaestroRuntimeAdapter({ workspaceId: 'test-ws' }));
    
    await act(async () => {
      // do not await to let stream hang
      result.current.onNewMessage('oi');
    });

    // Cancel the turn
    global.fetch.mockResolvedValueOnce({ ok: true, json: async () => ({ turns: [{ id: 'turn-123', outcome_status: 'running' }] }) }); // Mock cancel endpoint
    await act(async () => {
      await result.current.cancelTurn();
    });

    const messages = useWorkspaceStore.getState().threads[0].messages;
    expect(messages.length).toBeGreaterThan(0);
    const assistantMessage = messages[messages.length - 1];
    expect(assistantMessage.role).toBe('assistant');
    // Ensure it's passed to complete snapshot properly and status is stopped
    expect(assistantMessage.status.type).toBe('stopped'); // wait, the handoff says the frontend should have its own stopped state
  });

  it('2. The user message is not transiently rendered as an assistant message', async () => {
    // When onNewMessage is called, the assistant placeholder shouldn't contain the user text
    global.fetch.mockResolvedValueOnce({
      ok: true,
      body: {
        getReader: () => ({
          read: async () => new Promise(() => {}), // hang forever
          cancel: vi.fn()
        })
      }
    });

    const { result } = renderHook(() => useMaestroRuntimeAdapter({ workspaceId: 'test-ws' }));
    
    act(() => {
      // Don't await it so we can check the intermediate state
      result.current.onNewMessage('oi_test_user');
    });

    const messages = useWorkspaceStore.getState().threads[0].messages;
    const assistantMessage = messages.find(m => m.role === 'assistant' && m.id.startsWith('assistant-'));
    
    expect(assistantMessage).toBeDefined();
    const assistantText = extractUserText(assistantMessage.content);
    expect(assistantText).not.toContain('oi_test_user');
  });

  it('3. Activity relies on turn_id explicitly', async () => {
    const { result } = renderHook(() => useMaestroRuntimeAdapter({ workspaceId: 'test-ws' }));

    // Mock fetch for activity endpoint
    global.fetch.mockResolvedValueOnce({
      ok: true,
      json: async () => ({
        activity: [
          { id: 'act-1', turn_id: 'turn-1', event_type: 'pipeline_step', status: 'completed' },
          { id: 'act-2', turn_id: 'turn-2', event_type: 'pipeline_step', status: 'completed' }
        ],
        turns: [
          { id: 'turn-1', outcome_status: 'completed' },
          { id: 'turn-2', outcome_status: 'completed' }
        ]
      })
    });

    // TODO: implement checking GroupedReasoning or adapter's assignment of turn_id
  });
});
