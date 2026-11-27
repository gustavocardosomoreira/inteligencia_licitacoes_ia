// @vitest-environment jsdom
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import {
  createSSEEventParser,
  createRemoteThreadListAdapter,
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
  buildCheckpointInputPayload,
  toAssistantUIMessage,
  projectAssistantRuntimeMessages,
} from './MaestroRuntimeAdapter';
import { createElement } from 'react';
import { AssistantRuntimeProvider } from '@assistant-ui/react';
import { render, renderHook, act, waitFor, cleanup } from '@testing-library/react';
import { useWorkspaceStore } from '../store/workspaceStore';

afterEach(cleanup);

const remoteThreadFixtureResponse = (url, options = {}, workspaceId, threadId = 'default', title = 'Conversa Principal') => {
  if (options.method) return null;
  const conversationsUrl = `http://test-api/workspace/${workspaceId}/conversations`;
  const conversation = {
    id: threadId,
    title,
    created_at: null,
    updated_at: null,
    sdk_conversation_id: null,
  };
  if (url === conversationsUrl) return { ok: true, json: async () => [conversation] };
  if (url === `${conversationsUrl}/${encodeURIComponent(threadId)}`) {
    return { ok: true, json: async () => conversation };
  }
  return null;
};

describe('RemoteThreadListAdapter workspace ownership', () => {
  const apiBase = 'http://test-api';
  const initialWorkspaceState = useWorkspaceStore.getState();
  const conversation = (id, title = id) => ({
    id,
    title,
    created_at: null,
    updated_at: null,
    sdk_conversation_id: null,
  });
  const runtimeThread = (id) => ({
    id,
    messages: [],
    activity: [],
    turns: [],
    sdkConversationId: null,
  });
  const selectWorkspace = ({ id, activeThreadId, loaded = id, error = null, threads = [] }) => {
    useWorkspaceStore.setState({
      currentWorkspace: { id },
      activeThreadId,
      conversationsLoadedForWorkspace: loaded,
      threads,
      error,
    });
  };
  const assertWorkspaceB = ({ activeThreadId = 'b-selected', stored = 'b-selected' } = {}) => {
    const state = useWorkspaceStore.getState();
    expect(state.currentWorkspace?.id).toBe('ws-b');
    expect(state.activeThreadId).toBe(activeThreadId);
    expect(state.threads.map((thread) => thread.id)).toEqual(activeThreadId ? ['b-selected'] : []);
    expect(state.conversationsLoadedForWorkspace).toBe('ws-b');
    expect(state.error).toBe('erro-b-preservado');
    expect(window.localStorage.getItem('maestro_active_conversation:ws-b')).toBe(stored);
  };

  beforeEach(() => {
    window.localStorage.clear();
    vi.restoreAllMocks();
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    window.localStorage.clear();
    useWorkspaceStore.setState(initialWorkspaceState, true);
  });

  it('ignores a stale catalog response after the user switches from workspace A to B', async () => {
    let releaseA;
    vi.stubGlobal('fetch', vi.fn(() => new Promise((resolve) => { releaseA = resolve; })));
    selectWorkspace({
      id: 'ws-a',
      activeThreadId: 'a-selected',
      loaded: null,
      threads: [runtimeThread('a-selected')],
    });
    const pending = createRemoteThreadListAdapter({ apiBase, workspaceId: 'ws-a' }).list();
    await waitFor(() => expect(releaseA).toBeTypeOf('function'));

    window.localStorage.setItem('maestro_active_conversation:ws-b', 'b-selected');
    selectWorkspace({
      id: 'ws-b',
      activeThreadId: 'b-selected',
      threads: [runtimeThread('b-selected')],
      error: 'erro-b-preservado',
    });
    releaseA(Response.json([conversation('a-selected'), conversation('a-other')]));
    await pending;

    assertWorkspaceB();
  });

  it('ignores stale fetch and initialize cache writes after switching to workspace B', async () => {
    for (const operation of ['fetch', 'initialize']) {
      let releaseA;
      vi.stubGlobal('fetch', vi.fn(() => new Promise((resolve) => { releaseA = resolve; })));
      selectWorkspace({
        id: 'ws-a',
        activeThreadId: 'a-selected',
        threads: [runtimeThread('a-selected')],
      });
      const adapter = createRemoteThreadListAdapter({ apiBase, workspaceId: 'ws-a' });
      const pending = operation === 'fetch'
        ? adapter.fetch('a-late')
        : adapter.initialize();
      await waitFor(() => expect(releaseA).toBeTypeOf('function'));

      window.localStorage.setItem('maestro_active_conversation:ws-b', 'b-selected');
      selectWorkspace({
        id: 'ws-b',
        activeThreadId: 'b-selected',
        threads: [runtimeThread('b-selected')],
        error: 'erro-b-preservado',
      });
      releaseA(Response.json(conversation(`a-${operation}-late`)));
      await pending;

      assertWorkspaceB();
      vi.unstubAllGlobals();
    }
  });

  it('ignores stale delete replacement side effects after switching to workspace B', async () => {
    let releaseA;
    vi.stubGlobal('fetch', vi.fn(() => new Promise((resolve) => { releaseA = resolve; })));
    selectWorkspace({
      id: 'ws-a',
      activeThreadId: 'a-selected',
      threads: [runtimeThread('a-selected')],
    });
    const pending = createRemoteThreadListAdapter({ apiBase, workspaceId: 'ws-a' }).delete('a-selected');
    await waitFor(() => expect(releaseA).toBeTypeOf('function'));

    selectWorkspace({
      id: 'ws-b',
      activeThreadId: null,
      threads: [],
      error: 'erro-b-preservado',
    });
    releaseA(Response.json({
      deleted_conversation_id: 'a-selected',
      replacement_conversation: conversation('a-replacement'),
    }));
    await pending;

    assertWorkspaceB({ activeThreadId: null, stored: null });
  });

  it('does not replace workspace B global error with a stale rename failure from A', async () => {
    let releaseA;
    vi.stubGlobal('fetch', vi.fn(() => new Promise((resolve) => { releaseA = resolve; })));
    selectWorkspace({
      id: 'ws-a',
      activeThreadId: 'a-selected',
      threads: [runtimeThread('a-selected')],
    });
    const pending = createRemoteThreadListAdapter({ apiBase, workspaceId: 'ws-a' })
      .rename('a-selected', 'Novo título A');
    await waitFor(() => expect(releaseA).toBeTypeOf('function'));

    window.localStorage.setItem('maestro_active_conversation:ws-b', 'b-selected');
    selectWorkspace({
      id: 'ws-b',
      activeThreadId: 'b-selected',
      threads: [runtimeThread('b-selected')],
      error: 'erro-b-preservado',
    });
    releaseA(Response.json({ detail: 'Falha tardia A' }, { status: 500 }));
    await expect(pending).rejects.toThrow('Falha tardia A');

    assertWorkspaceB();
  });

  it('still applies catalog and fetch results while the adapter workspace remains current', async () => {
    vi.stubGlobal('fetch', vi.fn(async (url) => {
      if (String(url).endsWith('/conversations')) {
        return Response.json([conversation('a-first'), conversation('a-second')]);
      }
      if (String(url).endsWith('/conversations/a-second')) {
        return Response.json(conversation('a-second'));
      }
      throw new Error(`Unexpected fetch: ${url}`);
    }));
    selectWorkspace({ id: 'ws-a', activeThreadId: null, loaded: null, threads: [] });
    const adapter = createRemoteThreadListAdapter({ apiBase, workspaceId: 'ws-a' });

    await adapter.list();
    expect(useWorkspaceStore.getState()).toMatchObject({
      activeThreadId: 'a-first',
      conversationsLoadedForWorkspace: 'ws-a',
    });
    await adapter.fetch('a-second');
    expect(useWorkspaceStore.getState().threads.map((thread) => thread.id)).toEqual(['a-first', 'a-second']);
    expect(window.localStorage.getItem('maestro_active_conversation:ws-a')).toBe('a-first');
  });
});

describe('Assistant UI message boundary', () => {
  it('normalizes user messages without publishing assistant-only status', () => {
    const message = toAssistantUIMessage({ id: 'user-1', role: 'user', status: { type: 'complete' }, content: 'Compare os preços.', turn_id: 'turn-1' });
    expect(message.content).toEqual([{ type: 'text', text: 'Compare os preços.' }]);
    expect(message).not.toHaveProperty('status');
    expect(message.metadata.custom.turn_id).toBe('turn-1');
  });

  it('exposes durable reasoning to primitives while preserving source identity and stored format', () => {
    const stored = { id: 'assistant-1', role: 'assistant', status: { type: 'in_progress' },
      content: [{ type: 'reasoning', reasoning: 'Conferindo as fontes.' }, { type: 'text', text: 'Resposta.' }],
      metadata: { custom: { turn_id: 'turn-2' } } };
    const message = toAssistantUIMessage(stored);
    expect(message.content[0]).toEqual({ type: 'reasoning', text: 'Conferindo as fontes.' });
    expect(message.id).toBe(stored.id);
    expect(message.status.type).toBe('in_progress');
    expect(message.metadata.custom.turn_id).toBe('turn-2');
    expect(stored.content[0]).toEqual({ type: 'reasoning', reasoning: 'Conferindo as fontes.' });
  });
});

describe('assistant-ui activity projection', () => {
  const assistant = (turnId, text = 'Resposta final.') => ({
    id: `assistant-${turnId}`,
    role: 'assistant',
    status: { type: 'complete' },
    turn_id: turnId,
    content: [{ type: 'text', text }],
    metadata: { custom: { turn_id: turnId } },
  });

  const activityItem = (id, turnId, eventType, overrides = {}) => ({
    id,
    turn_id: turnId,
    sequence: 0,
    event_type: eventType,
    status: 'updated',
    summary: id,
    metadata: {},
    ...overrides,
  });

  it('preserves reasoning/tool order and consecutive tools with safe empty args', () => {
    const projected = projectAssistantRuntimeMessages(
      [assistant('turn-order')],
      [
        activityItem('reason-1', 'turn-order', 'reasoning', { sequence: 1, summary: 'R1' }),
        activityItem('tool-1', 'turn-order', 'tool', {
          sequence: 2,
          status: 'completed',
          summary: 'T1',
          metadata: { tool_name: 'buscar_pncp' },
        }),
        activityItem('reason-2', 'turn-order', 'reasoning', { sequence: 3, summary: 'R2' }),
        activityItem('tool-2', 'turn-order', 'tool', {
          sequence: 4,
          status: 'completed',
          summary: 'T2',
          metadata: { tool_name: 'ler_documento' },
        }),
        activityItem('tool-3', 'turn-order', 'tool', {
          sequence: 5,
          status: 'completed',
          summary: 'T3',
          metadata: { tool_name: 'comparar' },
        }),
      ],
      [{ id: 'turn-order', outcome_status: 'completed' }],
      true,
    );

    expect(projected[0].content.map((part) => part.type)).toEqual([
      'reasoning', 'tool-call', 'reasoning', 'tool-call', 'tool-call', 'text',
    ]);
    expect(projected[0].content.filter((part) => part.type === 'tool-call')).toEqual([
      expect.objectContaining({ toolName: 'buscar_pncp', args: {}, argsText: '{}', result: 'T1' }),
      expect.objectContaining({ toolName: 'ler_documento', args: {}, argsText: '{}', result: 'T2' }),
      expect.objectContaining({ toolName: 'comparar', args: {}, argsText: '{}', result: 'T3' }),
    ]);
    expect(projected[0].metadata.custom.run_outcome).toBe('completed');
  });

  it('isolates activity by turn_id across assistant turns', () => {
    const projected = projectAssistantRuntimeMessages(
      [assistant('turn-a', 'Final A'), assistant('turn-b', 'Final B')],
      [
        activityItem('activity-a', 'turn-a', 'reasoning', { summary: 'Somente A' }),
        activityItem('activity-b', 'turn-b', 'reasoning', { summary: 'Somente B' }),
      ],
      [],
      true,
    );

    expect(projected[0].content.map((part) => part.text).filter(Boolean)).toEqual(['Somente A', 'Final A']);
    expect(projected[1].content.map((part) => part.text).filter(Boolean)).toEqual(['Somente B', 'Final B']);
  });

  it('projects failed and unknown tools through the generic safe fallback', () => {
    const projected = projectAssistantRuntimeMessages(
      [assistant('turn-failure')],
      [activityItem('tool-failure', 'turn-failure', 'tool', {
        status: 'failed',
        summary: 'Falha pública.',
        metadata: {},
      })],
      [{ id: 'turn-failure', outcome_status: 'failed' }],
      true,
    );

    expect(projected[0].content[0]).toEqual(expect.objectContaining({
      type: 'tool-call',
      toolName: 'ferramenta',
      args: {},
      result: 'Falha pública.',
      isError: true,
    }));
    expect(projected[0].metadata.custom.run_outcome).toBe('failed');
  });

  it('creates an activity-only stopped assistant message when no answer exists', () => {
    const projected = projectAssistantRuntimeMessages(
      [],
      [activityItem('progress-stop', 'turn-stop', 'progress', {
        status: 'stopped',
        summary: 'Turno interrompido.',
      })],
      [{ id: 'turn-stop', outcome_status: 'stopped' }],
      true,
    );

    expect(projected).toHaveLength(1);
    expect(projected[0]).toEqual(expect.objectContaining({
      id: 'activity-only:turn-stop',
      role: 'assistant',
    }));
    expect(projected[0].content[0]).toEqual(expect.objectContaining({
      type: 'reasoning',
      text: 'Turno interrompido.',
    }));
    expect(projected[0].metadata.custom).toMatchObject({
      turn_id: 'turn-stop',
      run_outcome: 'stopped',
    });
  });

  it('uses provider reasoning once and keeps tools visible when reasoning is hidden', () => {
    const source = {
      ...assistant('turn-provider'),
      content: [
        { type: 'reasoning', reasoning: 'Raciocínio do provider.' },
        { type: 'text', text: 'Resposta final.' },
      ],
    };
    const activity = [
      activityItem('reason-provider', 'turn-provider', 'reasoning', { summary: 'Resumo genérico.' }),
      activityItem('tool-provider', 'turn-provider', 'tool', {
        status: 'completed',
        summary: 'Ferramenta concluída.',
        metadata: { tool_name: 'pesquisar' },
      }),
    ];

    const detailed = projectAssistantRuntimeMessages([source], activity, [], true);
    const reasoning = detailed[0].content.filter((part) => part.type === 'reasoning');
    expect(reasoning).toHaveLength(1);
    expect(reasoning[0].text).toBe('Raciocínio do provider.');
    expect(JSON.stringify(detailed)).not.toContain('Resumo genérico.');

    const concise = projectAssistantRuntimeMessages([source], activity, [], false);
    expect(concise[0].content.some((part) => part.type === 'reasoning')).toBe(false);
    expect(concise[0].content).toEqual(expect.arrayContaining([
      expect.objectContaining({ type: 'tool-call', toolName: 'pesquisar', result: 'Ferramenta concluída.' }),
      expect.objectContaining({ type: 'text', text: 'Resposta final.' }),
    ]));
  });

  it('keeps identified root reasoning with its own activity across a verified child', () => {
    const source = {
      ...assistant('root-turn'),
      content: [{ type: 'reasoning', id: 'root-b', reasoning: 'Texto B da raiz' }],
    };
    const projected = projectAssistantRuntimeMessages([source], [
      activityItem('root-a', 'root-turn', 'reasoning', { summary: 'Resumo A salvo' }),
      activityItem('child-a', 'child-turn', 'reasoning', {
        parent_turn_id: 'root-turn', trajectory_id: 'public-child',
        trajectory_kind: 'child', trajectory_attribution: 'verified', summary: 'Resumo child salvo',
      }),
      activityItem('root-b', 'root-turn', 'reasoning', { summary: 'Resumo B salvo' }),
    ]);
    expect(projected[0].content.map((part) => [part.id, part.text])).toEqual([
      ['activity:root-a', 'Resumo A salvo'],
      ['activity:child-a', 'Resumo child salvo'],
      ['activity:root-b', 'Texto B da raiz'],
    ]);
    expect(projected[0].content[1].parentId).toBe('maestro-trajectory:public-child');
  });

  it('keeps orphan activity visible without inventing a parent trajectory', () => {
    const { activity } = hydrateWorkspaceTurnActivity([{
      id: 77,
      turn_id: 'orphan-turn',
      event_type: 'tool',
      status: 'completed',
      summary: 'Ferramenta registrada sem pai confiável.',
      metadata: { tool_name: 'buscar_pncp' },
      trajectory_kind: 'child',
      trajectory_attribution: 'unverified',
    }]);

    const projected = projectAssistantRuntimeMessages([], activity, [
      { id: 'orphan-turn', trajectory_kind: 'child', outcome_status: 'completed' },
    ]);

    expect(projected).toHaveLength(1);
    expect(projected[0].id).toBe('activity-only:orphan-turn');
    expect(projected[0].content[0]).toMatchObject({
      type: 'tool-call',
      toolName: 'buscar_pncp',
      result: 'buscar_pncp concluída.',
    });
    expect(projected[0].content[0]).not.toHaveProperty('parentId');
  });

  it('positions orphan activity by its durable turn chronology', () => {
    const messages = [
      { id: 'user-turn-1', role: 'user', turn_id: 'turn-1', content: 'Primeira pergunta.' },
      assistant('turn-1'),
      { id: 'user-turn-3', role: 'user', turn_id: 'turn-3', content: 'Terceira pergunta.' },
      assistant('turn-3'),
    ];
    const { activity } = hydrateWorkspaceTurnActivity([{
      id: 78,
      turn_id: 'orphan-turn',
      event_type: 'tool',
      status: 'completed',
      summary: 'Atividade sem mensagem de resposta.',
      metadata: { tool_name: 'buscar_pncp' },
      trajectory_kind: 'child',
      trajectory_attribution: 'unverified',
      created_at: '2026-11-25T10:01:10Z',
    }]);

    const projected = projectAssistantRuntimeMessages(messages, activity, [
      { id: 'turn-1', started_at: '2026-11-25T10:00:00Z', outcome_status: 'completed' },
      { id: 'orphan-turn', started_at: '2026-11-25T10:01:00Z', outcome_status: 'completed', trajectory_kind: 'child' },
      { id: 'turn-3', started_at: '2026-11-25T10:02:00Z', outcome_status: 'completed' },
    ]);

    expect(projected.map((message) => message.id)).toEqual([
      'user-turn-1',
      'assistant-turn-1',
      'activity-only:orphan-turn',
      'user-turn-3',
      'assistant-turn-3',
    ]);
    expect(projected[2].content[0]).not.toHaveProperty('parentId');
  });
});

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
    expect(hydrated.activity[1]).toMatchObject({
      id: '2', summary: 'O agente atualizou o raciocínio.',
      created_at: '2026-08-30T10:00:01Z',
    });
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
      { role: 'user', content: 'Qual foi a primeira mensagem?', reasoning: null, turn_id: null },
      { role: 'assistant', content: 'Você perguntou sobre a primeira mensagem.', reasoning: null, turn_id: null },
    ]);
  });

  it('associates both persisted messages with the durable streamed turn', () => {
    const userMessage = {
      id: 'user-turn', role: 'user', content: [{ type: 'text', text: 'Primeira pergunta' }],
      metadata: { custom: {} },
    };
    const persisted = completeWorkspaceChatSnapshot(
      [{ id: 'assistant-turn', role: 'assistant', content: [{ type: 'text', text: '' }] }],
      userMessage,
      'assistant-turn',
      'Primeira resposta',
      '',
      'turn-durable-1',
    );

    expect(persisted.map(serializeWorkspaceChatMessage)).toEqual([
      { role: 'user', content: 'Primeira pergunta', reasoning: null, turn_id: 'turn-durable-1' },
      { role: 'assistant', content: 'Primeira resposta', reasoning: null, turn_id: 'turn-durable-1' },
    ]);
  });

  it('hydrates safe parent/child trajectory attribution without private fields', () => {
    const hydrated = hydrateWorkspaceTurnActivity([
      {
        id: 'activity-child',
        turn_id: 'turn-child',
        subagent_id: 'child-public-1',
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
    expect(hydrated.activity[0]).toMatchObject({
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
    expect(projectLiveTurnActivity('execution_readiness', {
      turn_id: 'turn-root',
      ready_for_next_run: true,
    })).toBeNull();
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
    expect(hydrated.activity[0].subagent_id).toBeUndefined();
  });

  it('hydrates child lifecycle outcomes for the related window', () => {
    expect(hydrateWorkspaceTurns([
      {
        id: 'turn-child',
        workspace_id: 'workspace',
        conversation_id: 'conversation',
        subagent_id: 'child-public-1',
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
      turn_id: null,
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
    ]).messages.map((message) => message.content)).toEqual([
      [{ type: 'reasoning', reasoning: 'Raciocínio salvo.' }, { type: 'text', text: 'Nova.' }],
      [{ type: 'text', text: 'Antiga.' }],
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

  it('hydrates readiness only from the server-owned turn confirmation', () => {
    expect(hydrateWorkspaceTurns([{
      id: 'turn-ready',
      outcome_status: 'stopped',
      execution_ready_at: '2026-11-25T20:00:00Z',
      ready_for_next_run: true,
      provider_payload: 'must not reach the UI',
    }])).toEqual([{
      id: 'turn-ready',
      workspace_id: undefined,
      conversation_id: undefined,
      outcome_status: 'stopped',
      started_at: null,
      completed_at: null,
      execution_ready_at: '2026-11-25T20:00:00Z',
      ready_for_next_run: true,
    }]);
  });

  it('Test 4 (Stopped durável): hydrates a stopped turn with its activity correctly', () => {
    const turns = hydrateWorkspaceTurns([
      {
        id: 'turn-stopped',
        outcome_status: 'stopped',
        started_at: '2026-08-30T10:00:00Z',
      }
    ]);
    const { activity } = hydrateWorkspaceTurnActivity([
      {
        id: 'act-1',
        turn_id: 'turn-stopped',
        event_type: 'reasoning',
        status: 'progress',
        summary: 'Agent thinking before interruption',
      }
    ]);

    expect(turns[0].outcome_status).toBe('stopped');
    expect(activity[0].turn_id).toBe('turn-stopped');
  });

  it('Test 5 (Integração): hydrates conversation history without mixing separate turns', () => {
    const messages = hydrateWorkspaceChatHistory([
      { id: 'msg-1', role: 'user', content: 'hello', turn_id: 'turn-a' },
      { id: 'msg-2', role: 'assistant', content: 'hi', turn_id: 'turn-b' },
    ]);
    
    // Ensure we are preserving turn_ids so they map independently in the UI
    expect(messages.messages[0].metadata.custom.turn_id).toBe('turn-a');
    expect(messages.messages[1].metadata.custom.turn_id).toBe('turn-b');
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

describe('buildCheckpointInputPayload', () => {
  it('sends a modal choice as a selected AGY option instead of freeform text', () => {
    expect(buildCheckpointInputPayload('checkpoint-1', {
      selectedOptionIds: ['candidate-101'],
    })).toEqual({
      checkpoint_id: 'checkpoint-1',
      selected_option_ids: ['candidate-101'],
    });
  });

  it('keeps typed checkpoint responses as freeform text', () => {
    expect(buildCheckpointInputPayload('checkpoint-2', {
      freeformResponse: 'Priorize a região Sul',
    })).toEqual({
      checkpoint_id: 'checkpoint-2',
      freeform_response: 'Priorize a região Sul',
    });
  });
});

describe('Maestro chat SSE parsing', () => {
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

  it('drops a legacy persisted copy of the synthetic welcome during hydration', () => {
    const hydrated = hydrateWorkspaceChatHistory([
      {
        role: 'assistant',
        content: 'Olá! Sou o **Agente Maestro**. Posso executar tarefas de pesquisa de mercado, varredura de editais PNCP e análise profunda de orçamentos (Art. 23). Como posso ajudar?',
        reasoning: null,
        turn_id: null,
      },
      { role: 'user', content: 'oi', reasoning: null, turn_id: 'turn-legacy' },
      { role: 'assistant', content: 'Olá de volta.', reasoning: null, turn_id: 'turn-legacy' },
    ]);

    expect(hydrated.messages.map((message) => ({
      role: message.role,
      content: extractUserText(message.content),
    }))).toEqual([
      { role: 'user', content: 'oi' },
      { role: 'assistant', content: 'Olá de volta.' },
    ]);
  });
});

describe('MaestroRuntimeAdapter - provider-visible reasoning stream', () => {
  afterEach(() => {
    vi.restoreAllMocks();
    useWorkspaceStore.setState({
      currentWorkspace: null,
      conversationsLoadedForWorkspace: null,
      showThinking: false,
      activeThreadId: 'default',
      threads: [{
        id: 'default',
        title: 'Conversa Principal',
        messages: [],
        thoughts: [],
        activity: [],
        turns: [],
        sdkConversationId: null,
      }],
    });
  });

  const runReasoningStream = async (showThinking, events = null) => {
    useWorkspaceStore.setState({
      currentWorkspace: { id: 'ws-reasoning' },
      conversationsLoadedForWorkspace: 'ws-reasoning',
      showThinking,
      threads: [{
        id: 'default',
        title: 'Conversa Principal',
        createdAt: Date.now(),
        messages: [{
          id: 'seed-user',
          role: 'user',
          status: { type: 'complete' },
          content: [{ type: 'text', text: 'Contexto anterior' }],
          metadata: { custom: {} },
        }],
        thoughts: [],
        activity: [],
        turns: [],
        sdkConversationId: null,
      }],
      activeThreadId: 'default',
    });

    const streamChunk = new TextEncoder().encode(events || (
      'event: thought\r\ndata: {"turn_id":"turn-reasoning","text":"Comparei os critérios.","delta":true}\r\n\r\n'
      + 'event: message\r\ndata: {"turn_id":"turn-reasoning","text":"SIM","complete":true}\r\n\r\n'
      + 'event: pipeline_step\r\ndata: {"turn_id":"turn-reasoning","step":"agent_run","status":"completed"}\r\n\r\n'
    ));

    global.fetch = vi.fn(async (url, options = {}) => {
      if (url === 'http://test-api/workspace/ws-reasoning/activity' && !options.method) {
        return { ok: true, json: async () => ({ activity: [], turns: [] }) };
      }
      if (url === 'http://test-api/workspace/ws-reasoning/chat/stream' && options.method === 'POST') {
        return {
          ok: true,
          status: 200,
          body: {
            getReader: () => ({
              read: vi.fn()
                .mockResolvedValueOnce({ done: false, value: streamChunk })
                .mockResolvedValueOnce({ done: true, value: undefined }),
            }),
          },
        };
      }
      if (url === 'http://test-api/workspace/ws-reasoning/chat' && options.method === 'PUT') {
        return { ok: true };
      }
      throw new Error(`Unexpected fetch: ${options.method || 'GET'} ${url}`);
    });

    const { result, unmount } = renderHook(() => useMaestroRuntimeAdapter({
      workspaceId: 'ws-reasoning',
      apiBase: 'http://test-api',
    }));
    // Finish navigation hydration before starting the live protocol fixture.
    await act(async () => {});
    await act(async () => {
      await result.current.onNewMessage('Avalie');
    });

    const streamWrite = global.fetch.mock.calls.find(([url, options = {}]) => (
      url === 'http://test-api/workspace/ws-reasoning/chat/stream' && options.method === 'POST'
    ));
    const persistenceWrite = global.fetch.mock.calls.find(([url, options = {}]) => (
      url === 'http://test-api/workspace/ws-reasoning/chat' && options.method === 'PUT'
    ));
    const assistantMessage = useWorkspaceStore.getState().threads[0].messages.at(-1);
    const threadActivity = useWorkspaceStore.getState().threads[0].activity;
    const runtimeMessage = toAssistantUIMessage(projectAssistantRuntimeMessages(
      result.current.messages, result.current.activity, result.current.turns, showThinking,
    ).at(-1));
    unmount();

    return {
      streamBody: JSON.parse(streamWrite[1].body),
      persistenceBody: JSON.parse(persistenceWrite[1].body),
      assistantMessage,
      threadActivity,
      runtimeMessage,
    };
  };

  it('requests and displays provider-visible reasoning in detailed mode', async () => {
    const result = await runReasoningStream(true);

    expect(result.streamBody.show_reasoning).toBe(true);
    expect(result.assistantMessage.content).toEqual([
      { type: 'reasoning', reasoning: 'Comparei os critérios.' },
      { type: 'text', text: 'SIM' },
    ]);
    expect(result.persistenceBody.messages.at(-1)).toMatchObject({
      role: 'user',
      content: 'Avalie',
      reasoning: null,
      turn_id: 'turn-reasoning',
    });
  });

  it('streams A, repeated provider tool calls and B by stable activity identity', async () => {
    const events = [
      ['thought', { activity_id: 101, text: 'Texto ', delta: true }],
      ['thought', { activity_id: 101, text: 'A', delta: true }],
      ['tool_call', { activity_id: 102, tool_name: 'listar_candidatos' }],
      ['tool_result', { activity_id: 102, tool_name: 'listar_candidatos', status: 'completed' }],
      ['tool_call', { activity_id: 103, tool_name: 'listar_candidatos' }],
      ['tool_result', { activity_id: 103, tool_name: 'listar_candidatos', status: 'completed' }],
      ['thought', { activity_id: 104, text: 'Texto B', delta: false }],
      ['message', { text: 'Resposta final', complete: true }],
      ['pipeline_step', { step: 'agent_run', status: 'completed' }],
    ].map(([event, data]) => `event: ${event}\r\ndata: ${JSON.stringify({
      turn_id: 'turn-reasoning', ...data,
    })}\r\n\r\n`).join('');
    const result = await runReasoningStream(true, events);
    expect(result.runtimeMessage.content.map((part) => (
      part.type === 'tool-call' ? [part.type, part.toolName] : [part.type, part.text]
    ))).toEqual([
      ['reasoning', 'Texto A'],
      ['tool-call', 'listar_candidatos'],
      ['tool-call', 'listar_candidatos'],
      ['reasoning', 'Texto B'],
      ['text', 'Resposta final'],
    ]);
    expect(result.runtimeMessage.content[1]).toMatchObject({ providerExecuted: true, args: {} });
    expect(result.runtimeMessage.content[2]).toMatchObject({ providerExecuted: true, args: {} });
    expect(result.runtimeMessage.content[0].id).not.toBe(result.runtimeMessage.content[3].id);
    expect(result.threadActivity
      .filter((item) => ['reasoning', 'tool'].includes(item.event_type))
      .map((item) => [item.event_type, item.id])).toEqual([
      ['reasoning', '101'],
      ['tool', '102'],
      ['tool', '103'],
      ['reasoning', '104'],
    ]);
    expect(result.persistenceBody.messages.some((message) => message.role === 'assistant')).toBe(false);
  });

  it('keeps provider-visible reasoning out of concise mode while preserving the generic turn', async () => {
    const result = await runReasoningStream(false);

    expect(result.streamBody.show_reasoning).toBe(false);
    expect(result.assistantMessage.content).toEqual([{ type: 'text', text: 'SIM' }]);
    expect(result.persistenceBody.messages.at(-1)).toMatchObject({
      role: 'user',
      content: 'Avalie',
      reasoning: null,
      turn_id: 'turn-reasoning',
    });
  });

  it('sends deduplicated canonical candidate ids selected by the composer', async () => {
    useWorkspaceStore.setState({
      currentWorkspace: { id: 'ws-ata-reference' },
      conversationsLoadedForWorkspace: 'ws-ata-reference',
      activeThreadId: 'default',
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
    });
    const streamChunk = new TextEncoder().encode(
      'event: message\r\ndata: {"turn_id":"turn-ata-ref","text":"OK","complete":true}\r\n\r\n'
      + 'event: pipeline_step\r\ndata: {"turn_id":"turn-ata-ref","step":"agent_run","status":"completed"}\r\n\r\n'
    );
    let streamBody = null;
    global.fetch = vi.fn(async (url, options = {}) => {
      if (url === 'http://test-api/workspace/ws-ata-reference/chat/stream' && options.method === 'POST') {
        streamBody = JSON.parse(options.body);
        return {
          ok: true,
          status: 200,
          body: {
            getReader: () => ({
              read: vi.fn()
                .mockResolvedValueOnce({ done: false, value: streamChunk })
                .mockResolvedValueOnce({ done: true, value: undefined }),
            }),
          },
        };
      }
      if (url === 'http://test-api/workspace/ws-ata-reference/chat' && options.method === 'PUT') {
        return { ok: true };
      }
      throw new Error(`Unexpected fetch: ${options.method || 'GET'} ${url}`);
    });

    const { result } = renderHook(() => useMaestroRuntimeAdapter({
      workspaceId: 'ws-ata-reference',
      apiBase: 'http://test-api',
    }));
    await act(async () => {
      await result.current.onNewMessage({
        text: '@candidate-61 [Ata ARP 61/2026] compare os documentos',
        candidateIds: [61, 61],
      });
    });

    expect(streamBody).toMatchObject({
      message: '@candidate-61 [Ata ARP 61/2026] compare os documentos',
      candidate_ids: [61],
    });
  });
});

describe('Maestro activity history pagination', () => {
  const workspaceId = 'ws-activity-history';
  const conversationId = 'conversation-activity-history';

  const firstPage = {
    activity: [{
      id: 1,
      turn_id: 'turn-1',
      sequence: 1,
      step_id: 'tool:one',
      event_type: 'tool',
      status: 'started',
      summary: 'Primeira atividade.',
      metadata: { tool_name: 'buscar_pncp' },
      created_at: '2026-11-25T10:00:00Z',
    }],
    turns: [{
      id: 'turn-1',
      conversation_id: conversationId,
      started_at: '2026-11-25T10:00:00Z',
      outcome_status: 'running',
    }],
    has_more: true,
    next_cursor: 'opaque-cursor-one',
  };

  const secondPage = {
    activity: [
      {
        ...firstPage.activity[0],
        status: 'completed',
        summary: 'Primeira atividade concluída.',
      },
      {
        id: 2,
        turn_id: 'turn-2',
        sequence: 1,
        step_id: 'tool:two',
        event_type: 'tool',
        status: 'completed',
        summary: 'Segunda atividade.',
        metadata: { tool_name: 'ler_documento' },
        created_at: '2026-11-25T10:01:00Z',
      },
    ],
    turns: [
      {
        id: 'turn-1',
        conversation_id: conversationId,
        started_at: '2026-11-25T10:00:00Z',
        completed_at: '2026-11-25T10:00:30Z',
        outcome_status: 'completed',
      },
      {
        id: 'turn-2',
        conversation_id: conversationId,
        started_at: '2026-11-25T10:01:00Z',
        completed_at: '2026-11-25T10:01:30Z',
        outcome_status: 'completed',
      },
    ],
    has_more: false,
    next_cursor: null,
  };

  beforeEach(() => {
    useWorkspaceStore.setState({
      currentWorkspace: { id: workspaceId },
      conversationsLoadedForWorkspace: workspaceId,
      activeThreadId: conversationId,
      threads: [{
        id: conversationId,
        title: 'Histórico longo',
        messages: [],
        activity: [],
        turns: [],
        sdkConversationId: null,
      }],
    });
  });

  afterEach(() => {
    vi.restoreAllMocks();
    useWorkspaceStore.setState({
      currentWorkspace: null,
      conversationsLoadedForWorkspace: null,
      activeThreadId: 'default',
      threads: [{
        id: 'default',
        title: 'Conversa Principal',
        messages: [],
        activity: [],
        turns: [],
        sdkConversationId: null,
      }],
    });
  });

  it.each(['json', 'fetch', 'error'])('ignores activity returned for a previous workspace after switching default conversations (%s)', async (stage) => {
    let releaseOldPage;
    let rejectOldPage;
    const oldPage = new Promise((resolve, reject) => { releaseOldPage = resolve; rejectOldPage = reject; });
    const selectWorkspace = (id) => useWorkspaceStore.setState({
      currentWorkspace: { id },
      conversationsLoadedForWorkspace: id,
      activeThreadId: 'default',
      threads: [{ id: 'default', messages: [], activity: [], turns: [], checkpointData: null }],
    });
    global.fetch = vi.fn(async (url) => {
      if (String(url).includes('/workspace/ws-old/activity')) {
        return stage === 'json' ? { ok: true, json: () => oldPage } : oldPage;
      }
      if (String(url).includes('/workspace/ws-current/activity')) {
        return { ok: true, json: async () => ({
          activity: [{ id: 'current-activity', turn_id: 'current-turn', event_type: 'tool',
            status: 'completed', summary: 'Current workspace', metadata: {} }],
          turns: [{ id: 'current-turn', outcome_status: 'completed' }],
          has_more: false, next_cursor: null,
        }) };
      }
      return { ok: true, json: async () => ({ messages: [] }) };
    });
    selectWorkspace('ws-old');
    const { result, rerender } = renderHook(
      ({ workspaceId }) => useMaestroRuntimeAdapter({ workspaceId, apiBase: 'http://test-api' }),
      { initialProps: { workspaceId: 'ws-old' } },
    );
    await waitFor(() => expect(result.current.activityHistoryStatus).toBe('loading'));
    act(() => selectWorkspace('ws-current'));
    rerender({ workspaceId: 'ws-current' });
    await waitFor(() => expect(result.current.activityHistoryStatus).toBe('ready'));

    await act(async () => {
      const page = {
        activity: [{ id: 'old-checkpoint', turn_id: 'old-turn', event_type: 'checkpoint',
          status: 'awaiting_input', summary: 'Old workspace', metadata: { checkpoint_id: 'old-checkpoint' } }],
        turns: [{ id: 'old-turn', outcome_status: 'awaiting_input' }],
        has_more: false, next_cursor: null,
      };
      if (stage === 'error') rejectOldPage(new Error('Old workspace request failed'));
      else releaseOldPage(stage === 'fetch' ? { ok: true, json: async () => page } : page);
      await oldPage.catch(() => {});
    });

    expect(result.current.activity.map((item) => item.id)).toEqual(['current-activity']);
    expect(result.current.turns.map((turn) => turn.id)).toEqual(['current-turn']);
    expect(useWorkspaceStore.getState().threads[0]).toMatchObject({
      activityHistoryWorkspaceId: 'ws-current', activityHistoryStatus: 'ready',
      activityHistoryHasMore: false, checkpointData: null, analysisStatus: 'concluido',
    });
  });

  it('continues explicitly with the opaque cursor and merges pages idempotently with live activity', async () => {
    let releaseSecondPage;
    let activityReads = 0;
    global.fetch = vi.fn(async (url) => {
      if (String(url).includes('/activity')) {
        activityReads += 1;
        if (activityReads === 1) {
          return { ok: true, json: async () => firstPage };
        }
        expect(String(url)).toContain(`cursor=${firstPage.next_cursor}`);
        return new Promise((resolve) => { releaseSecondPage = resolve; });
      }
      if (String(url).endsWith(`/conversations/${conversationId}/chat`)) {
        return { ok: true, json: async () => ({ messages: [] }) };
      }
      throw new Error(`Unexpected fetch: ${url}`);
    });

    const { result, unmount } = renderHook(() => useMaestroRuntimeAdapter({
      workspaceId,
      apiBase: 'http://test-api',
    }));

    await waitFor(() => expect(result.current.activityHistoryStatus).toBe('ready'));
    expect(result.current.activityHistoryHasMore).toBe(true);
    expect(result.current.activity.map((item) => item.id)).toEqual(['1']);
    expect(activityReads).toBe(1);

    let continuation;
    act(() => { continuation = result.current.loadMoreActivity(); });
    await waitFor(() => expect(releaseSecondPage).toBeTypeOf('function'));

    const liveActivity = projectLiveTurnActivity('pipeline_step', {
      activity_id: 'live-activity',
      turn_id: 'turn-live',
      step: 'agent_run',
      status: 'completed',
      created_at: '2026-11-25T10:02:00Z',
    });
    act(() => {
      const thread = useWorkspaceStore.getState().threads.find((item) => item.id === conversationId);
      useWorkspaceStore.getState().updateThreadState(conversationId, {
        activity: [...thread.activity, liveActivity],
        turns: [...thread.turns, {
          id: 'turn-live',
          conversation_id: conversationId,
          started_at: '2026-11-25T10:02:00Z',
          completed_at: '2026-11-25T10:02:10Z',
          outcome_status: 'completed',
        }],
      });
    });

    await act(async () => {
      releaseSecondPage({ ok: true, json: async () => secondPage });
      await continuation;
    });

    const thread = useWorkspaceStore.getState().threads.find((item) => item.id === conversationId);
    expect(thread.activity.map((item) => item.id)).toEqual(['1', '2', 'live-activity']);
    expect(thread.activity.filter((item) => item.id === '1')).toHaveLength(1);
    expect(thread.activity.find((item) => item.id === '1').status).toBe('completed');
    expect(thread.turns.map((turn) => turn.id)).toEqual(['turn-1', 'turn-2', 'turn-live']);
    expect(thread.turns.find((turn) => turn.id === 'turn-1').outcome_status).toBe('completed');
    expect(result.current.activityHistoryHasMore).toBe(false);
    expect(result.current.activityHistoryStatus).toBe('ready');
    expect(activityReads).toBe(2);
    unmount();
  });

  it('coalesces concurrent explicit continuations into one activity history request', async () => {
    let activityReads = 0;
    let releaseSecondPage;
    global.fetch = vi.fn(async (url) => {
      if (String(url).includes('/activity')) {
        activityReads += 1;
        if (activityReads === 1) return { ok: true, json: async () => firstPage };
        return new Promise((resolve) => { releaseSecondPage = resolve; });
      }
      if (String(url).endsWith('/chat')) {
        return { ok: true, json: async () => ({ messages: [] }) };
      }
      throw new Error(`Unexpected fetch: ${url}`);
    });

    const { result, unmount } = renderHook(() => useMaestroRuntimeAdapter({
      workspaceId,
      apiBase: 'http://test-api',
    }));

    await waitFor(() => expect(result.current.activityHistoryStatus).toBe('ready'));
    let firstContinuation;
    let secondContinuation;
    act(() => {
      firstContinuation = result.current.loadMoreActivity();
      secondContinuation = result.current.loadMoreActivity();
    });
    await waitFor(() => expect(releaseSecondPage).toBeTypeOf('function'));

    expect(activityReads).toBe(2);
    expect(global.fetch.mock.calls.filter(([url]) => String(url).includes('/activity'))).toHaveLength(2);

    await act(async () => {
      releaseSecondPage({ ok: true, json: async () => secondPage });
      await Promise.all([firstContinuation, secondContinuation]);
    });

    expect(result.current.activity.map((item) => item.id)).toEqual(['1', '2']);
    expect(result.current.activityHistoryHasMore).toBe(false);
    expect(result.current.activityHistoryStatus).toBe('ready');
    unmount();
  });

  it('preserves loaded history and retries the same cursor after a page failure', async () => {
    let activityReads = 0;
    global.fetch = vi.fn(async (url) => {
      if (String(url).includes('/activity')) {
        activityReads += 1;
        if (activityReads === 1) return { ok: true, json: async () => firstPage };
        if (activityReads === 2) return { ok: false, status: 503 };
        return { ok: true, json: async () => secondPage };
      }
      if (String(url).endsWith(`/conversations/${conversationId}/chat`)) {
        return { ok: true, json: async () => ({ messages: [] }) };
      }
      throw new Error(`Unexpected fetch: ${url}`);
    });

    const { result, unmount } = renderHook(() => useMaestroRuntimeAdapter({
      workspaceId,
      apiBase: 'http://test-api',
    }));

    await waitFor(() => expect(result.current.activityHistoryStatus).toBe('ready'));
    expect(result.current.activityHistoryHasMore).toBe(true);
    expect(activityReads).toBe(1);

    await act(async () => { await result.current.loadMoreActivity(); });
    expect(result.current.activityHistoryStatus).toBe('error');

    expect(result.current.activity.map((item) => item.id)).toEqual(['1']);
    expect(result.current.activityHistoryHasMore).toBe(true);
    expect(result.current.activityHistoryStatus).toBe('error');
    expect(result.current.activityHistoryError).toBeTruthy();

    await act(async () => { await result.current.loadMoreActivity(); });

    const thread = useWorkspaceStore.getState().threads.find((item) => item.id === conversationId);
    expect(thread.activity.map((item) => item.id)).toEqual(['1', '2']);
    expect(result.current.activityHistoryHasMore).toBe(false);
    expect(result.current.activityHistoryStatus).toBe('ready');
    expect(activityReads).toBe(3);
    const cursorCalls = global.fetch.mock.calls
      .filter(([url]) => String(url).includes('/activity'))
      .slice(1)
      .map(([url]) => String(url));
    expect(cursorCalls.every((url) => url.includes(`cursor=${firstPage.next_cursor}`))).toBe(true);
    unmount();
  });

  it('restarts from the first page after a rejected cursor without duplicating history', async () => {
    let activityReads = 0;
    global.fetch = vi.fn(async (url) => {
      if (String(url).includes('/activity')) {
        activityReads += 1;
        if (activityReads === 1 || activityReads === 3) {
          return { ok: true, json: async () => firstPage };
        }
        if (activityReads === 2) return { ok: false, status: 400 };
        return { ok: true, json: async () => secondPage };
      }
      if (String(url).endsWith(`/conversations/${conversationId}/chat`)) {
        return { ok: true, json: async () => ({ messages: [] }) };
      }
      throw new Error(`Unexpected fetch: ${url}`);
    });

    const { result, unmount } = renderHook(() => useMaestroRuntimeAdapter({
      workspaceId,
      apiBase: 'http://test-api',
    }));

    await waitFor(() => expect(result.current.activityHistoryStatus).toBe('ready'));
    await act(async () => { await result.current.loadMoreActivity(); });
    expect(result.current.activityHistoryStatus).toBe('error');
    expect(result.current.activity.map((item) => item.id)).toEqual(['1']);
    expect(useWorkspaceStore.getState().threads[0].activityHistoryRestartRequired).toBe(true);

    await act(async () => { await result.current.loadMoreActivity(); });
    expect(result.current.activityHistoryStatus).toBe('ready');
    expect(result.current.activityHistoryHasMore).toBe(true);

    await act(async () => { await result.current.loadMoreActivity(); });

    const thread = useWorkspaceStore.getState().threads.find((item) => item.id === conversationId);
    expect(thread.activity.map((item) => item.id)).toEqual(['1', '2']);
    expect(thread.activity.filter((item) => item.id === '1')).toHaveLength(1);
    expect(result.current.activityHistoryStatus).toBe('ready');
    expect(activityReads).toBe(4);
    const activityUrls = global.fetch.mock.calls
      .filter(([url]) => String(url).includes('/activity'))
      .map(([url]) => String(url));
    expect(activityUrls[1]).toContain(`cursor=${firstPage.next_cursor}`);
    expect(activityUrls[2]).not.toContain('cursor=');
    expect(activityUrls[3]).toContain(`cursor=${firstPage.next_cursor}`);
    unmount();
  });

  it('does not mark a legacy response complete when it omits pagination metadata', async () => {
    global.fetch = vi.fn(async (url) => {
      if (String(url).includes('/activity')) {
        return { ok: true, json: async () => ({ activity: [], turns: [] }) };
      }
      if (String(url).endsWith(`/conversations/${conversationId}/chat`)) {
        return { ok: true, json: async () => ({ messages: [] }) };
      }
      throw new Error(`Unexpected fetch: ${url}`);
    });

    const { result, unmount } = renderHook(() => useMaestroRuntimeAdapter({
      workspaceId,
      apiBase: 'http://test-api',
    }));

    await waitFor(() => expect(result.current.activityHistoryStatus).toBe('unsupported'));
    expect(result.current.activityHistoryHasMore).toBeNull();
    expect(result.current.activityHistoryError).toContain('histórico pode estar incompleto');
    unmount();
  });

  it.each([
    ['missing', {}],
    ['null', { has_more: null }],
  ])('does not restore a historical HITL checkpoint when legacy pagination metadata is %s', async (_label, pagination) => {
    global.fetch = vi.fn(async (url) => {
      if (String(url).includes('/activity')) {
        return {
          ok: true,
          json: async () => ({
            activity: [{
              id: 10,
              turn_id: 'turn-old',
              sequence: 1,
              event_type: 'checkpoint',
              status: 'awaiting_input',
              summary: 'Pergunta antiga.',
              metadata: { checkpoint_id: 'old-checkpoint' },
              created_at: '2026-11-25T10:00:00Z',
            }],
            turns: [{
              id: 'turn-old',
              conversation_id: conversationId,
              started_at: '2026-11-25T10:00:00Z',
              outcome_status: 'waiting_for_input',
            }],
            ...pagination,
          }),
        };
      }
      if (String(url).endsWith('/chat')) {
        return { ok: true, json: async () => ({ messages: [] }) };
      }
      throw new Error(`Unexpected fetch: ${url}`);
    });

    const { result, unmount } = renderHook(() => useMaestroRuntimeAdapter({
      workspaceId,
      apiBase: 'http://test-api',
    }));

    await waitFor(() => expect(result.current.activityHistoryStatus).toBe('unsupported'));
    expect(result.current.activeCheckpoint).toBeNull();
    expect(useWorkspaceStore.getState().threads[0].checkpointData).toBeUndefined();
    expect(useWorkspaceStore.getState().threads[0].analysisStatus).not.toBe('checkpoint');
    unmount();
  });

  it.each([
    ['missing', {}],
    ['null', { has_more: null }],
  ])('preserves an existing live HITL checkpoint when legacy pagination metadata is %s', async (_label, pagination) => {
    const liveCheckpoint = {
      checkpoint_id: 'live-checkpoint',
      turn_id: 'live-turn',
      pergunta: 'Pergunta atual ao vivo.',
      opcoes: ['Continuar'],
    };
    useWorkspaceStore.getState().updateThreadState(conversationId, {
      checkpointData: liveCheckpoint,
      analysisStatus: 'checkpoint',
    });
    global.fetch = vi.fn(async (url) => {
      if (String(url).includes('/activity')) {
        return {
          ok: true,
          json: async () => ({
            activity: [{
              id: 10,
              turn_id: 'turn-old',
              sequence: 1,
              event_type: 'checkpoint',
              status: 'awaiting_input',
              summary: 'Pergunta antiga.',
              metadata: { checkpoint_id: 'old-checkpoint' },
              created_at: '2026-11-25T10:00:00Z',
            }],
            turns: [{
              id: 'turn-old',
              conversation_id: conversationId,
              started_at: '2026-11-25T10:00:00Z',
              outcome_status: 'waiting_for_input',
            }],
            ...pagination,
          }),
        };
      }
      if (String(url).endsWith('/chat')) {
        return { ok: true, json: async () => ({ messages: [] }) };
      }
      throw new Error(`Unexpected fetch: ${url}`);
    });

    const { result, unmount } = renderHook(() => useMaestroRuntimeAdapter({
      workspaceId,
      apiBase: 'http://test-api',
    }));

    await waitFor(() => expect(result.current.activityHistoryStatus).toBe('unsupported'));
    expect(result.current.activeCheckpoint).toEqual(liveCheckpoint);
    expect(useWorkspaceStore.getState().threads[0].analysisStatus).toBe('checkpoint');
    unmount();
  });

  it('restores the latest historical HITL checkpoint only after the final activity page', async () => {
    const firstPageWithOldCheckpoint = {
      activity: [{
        id: 10,
        turn_id: 'turn-old',
        sequence: 1,
        event_type: 'checkpoint',
        status: 'awaiting_input',
        summary: 'Pergunta antiga.',
        metadata: { checkpoint_id: 'old-checkpoint' },
        created_at: '2026-11-25T10:00:00Z',
      }],
      turns: [{
        id: 'turn-old',
        conversation_id: conversationId,
        started_at: '2026-11-25T10:00:00Z',
        outcome_status: 'waiting_for_input',
      }],
      has_more: true,
      next_cursor: 'checkpoint-cursor',
    };
    const finalPageWithLatestCheckpoint = {
      activity: [{
        id: 11,
        turn_id: 'turn-new',
        sequence: 1,
        event_type: 'checkpoint',
        status: 'awaiting_input',
        summary: 'Pergunta atual.',
        metadata: { checkpoint_id: 'new-checkpoint' },
        created_at: '2026-11-25T10:01:00Z',
      }],
      turns: [{
        id: 'turn-new',
        conversation_id: conversationId,
        started_at: '2026-11-25T10:01:00Z',
        outcome_status: 'waiting_for_input',
      }],
      has_more: false,
      next_cursor: null,
    };
    let activityReads = 0;
    global.fetch = vi.fn(async (url) => {
      if (String(url).includes('/activity')) {
        activityReads += 1;
        return {
          ok: true,
          json: async () => activityReads === 1
            ? firstPageWithOldCheckpoint
            : finalPageWithLatestCheckpoint,
        };
      }
      if (String(url).endsWith(`/conversations/${conversationId}/chat`)) {
        return { ok: true, json: async () => ({ messages: [] }) };
      }
      throw new Error(`Unexpected fetch: ${url}`);
    });

    const { result, unmount } = renderHook(() => useMaestroRuntimeAdapter({
      workspaceId,
      apiBase: 'http://test-api',
    }));

    await waitFor(() => expect(result.current.activityHistoryStatus).toBe('ready'));
    expect(result.current.activityHistoryHasMore).toBe(true);
    expect(result.current.activeCheckpoint).toBeNull();

    await act(async () => { await result.current.loadMoreActivity(); });

    expect(result.current.activeCheckpoint?.checkpoint_id).toBe('new-checkpoint');
    expect(useWorkspaceStore.getState().threads[0].analysisStatus).toBe('checkpoint');
    expect(activityReads).toBe(2);
    unmount();
  });
});

describe('MaestroRuntimeAdapter - cancellation race', () => {
  beforeEach(() => {
    useWorkspaceStore.setState({
      activeThreadId: 'conversation-cancel',
      threads: [{
        id: 'conversation-cancel',
        messages: [],
        thoughts: [],
        activity: [{
          id: 'activity-running',
          turn_id: 'turn-cancel',
          sequence: 0,
          event_type: 'reasoning',
          status: 'progress',
          summary: 'Pensando.',
          metadata: {},
          created_at: '2026-09-05T10:00:00Z',
        }],
        turns: [{
          id: 'turn-cancel',
          conversation_id: 'conversation-cancel',
          outcome_status: 'running',
          started_at: '2026-09-05T10:00:00Z',
          completed_at: null,
        }],
        checkpointData: null,
        analysisStatus: 'analisando',
      }],
    });
  });

  afterEach(() => {
    vi.restoreAllMocks();
    useWorkspaceStore.setState({
      activeThreadId: 'default',
      threads: [{
        id: 'default',
        title: 'Conversa Principal',
        messages: [],
        thoughts: [],
        activity: [],
        turns: [],
        sdkConversationId: null,
      }],
    });
  });

  it('reconciles an already-stopped turn when cancellation races with stream abort', async () => {
    let activityReads = 0;
    global.fetch = vi.fn(async (url, options = {}) => {
      if (url === 'http://test-api/workspace/ws-cancel/conversations/conversation-cancel/chat' && !options.method) {
        return { ok: true, json: async () => ({ messages: [] }) };
      }
      if (url === 'http://test-api/workspace/ws-cancel/activity?conversation_id=conversation-cancel' && !options.method) {
        activityReads += 1;
        const stopped = activityReads > 1;
        return {
          ok: true,
          json: async () => ({
            activity: [{
              id: stopped ? 'activity-stopped' : 'activity-running',
              turn_id: 'turn-cancel',
              sequence: stopped ? 1 : 0,
              event_type: stopped ? 'progress' : 'reasoning',
              status: stopped ? 'stopped' : 'progress',
              summary: stopped ? 'Turno interrompido.' : 'Pensando.',
              metadata: stopped ? { step: 'turn', status: 'stopped' } : {},
              created_at: stopped ? '2026-09-05T10:00:02Z' : '2026-09-05T10:00:00Z',
            }],
            turns: [{
              id: 'turn-cancel',
              conversation_id: 'conversation-cancel',
              outcome_status: stopped ? 'stopped' : 'running',
              started_at: '2026-09-05T10:00:00Z',
              completed_at: stopped ? '2026-09-05T10:00:02Z' : null,
              execution_ready_at: stopped ? '2026-09-05T10:00:02Z' : null,
              ready_for_next_run: stopped,
            }],
          }),
        };
      }
      if (url === 'http://test-api/workspace/ws-cancel/turns/turn-cancel/cancel' && options.method === 'POST') {
        return { ok: false, status: 409, json: async () => ({ detail: 'O turno já foi finalizado.' }) };
      }
      throw new Error(`Unexpected fetch: ${options.method || 'GET'} ${url}`);
    });

    const { result } = renderHook(() => useMaestroRuntimeAdapter({
      workspaceId: 'ws-cancel',
      apiBase: 'http://test-api',
    }));

    await waitFor(() => expect(activityReads).toBe(1));

    let cancelled;
    await act(async () => {
      cancelled = await result.current.cancelTurn();
    });

    const thread = useWorkspaceStore.getState().threads.find((item) => item.id === 'conversation-cancel');
    expect(cancelled).toBe(true);
    expect(activityReads).toBe(2);
    expect(thread.turns.find((turn) => turn.id === 'turn-cancel')?.outcome_status).toBe('stopped');
    expect(thread.analysisStatus).toBe('parado');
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
    global.fetch.mockImplementation(async (url) => {
      if (String(url).endsWith('/conversations')) {
        return {
          ok: true,
          json: async () => ([{ id: 'default', title: 'Conversa Principal' }]),
        };
      }
      if (String(url).includes('/activity')) {
        return {
          ok: true,
          json: async () => ({ activity: [], turns: [], has_more: false, next_cursor: null }),
        };
      }
      return {
        ok: true,
        json: async () => ({
          sdk_conversation_id: 'conv-ws-999',
          messages: [{ role: 'assistant', content: 'Histórico anterior' }]
        })
      };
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

  it('clears checkpoint state on both the active thread and legacy root after acceptance', async () => {
    useWorkspaceStore.setState({
      activeThreadId: 'conversation-2',
      checkpointData: { checkpoint_id: 'checkpoint-1' },
      analysisStatus: 'checkpoint',
      threads: [{
        id: 'conversation-2',
        messages: [],
        thoughts: [],
        turns: [{ id: 'turn-input', outcome_status: 'waiting_for_input' }],
        checkpointData: { checkpoint_id: 'checkpoint-1' },
        analysisStatus: 'checkpoint',
      }],
    });
    global.fetch.mockImplementation(async (url) => {
      if (String(url).endsWith('/turns/turn-input/input')) {
        return { ok: true, json: async () => ({ status: 'accepted', turn_id: 'turn-input' }) };
      }
      return { ok: true, json: async () => ({ messages: [] }) };
    });

    const { result } = renderHook(() => useMaestroRuntimeAdapter({
      workspaceId: 'ws-999',
      apiBase: 'http://test-api',
    }));
    await act(async () => {
      await result.current.resumeCheckpoint('checkpoint-1', {
        selectedOptionIds: ['fast'],
      });
    });

    const state = useWorkspaceStore.getState();
    expect(state.checkpointData).toBeNull();
    expect(state.analysisStatus).toBe('analisando');
    expect(state.threads[0].checkpointData).toBeNull();
    expect(state.threads[0].analysisStatus).toBe('analisando');
  });

  it('resumes a live checkpoint when the turn projection is temporarily missing', async () => {
    useWorkspaceStore.setState({
      activeThreadId: 'conversation-racing-checkpoint',
      checkpointData: null,
      analysisStatus: 'idle',
      threads: [{
        id: 'conversation-racing-checkpoint',
        messages: [],
        thoughts: [],
        activity: [],
        turns: [],
        checkpointData: {
          checkpoint_id: 'checkpoint-racing',
          turn_id: 'turn-racing',
        },
        analysisStatus: 'checkpoint',
      }],
    });
    global.fetch.mockImplementation(async (url) => {
      if (String(url).endsWith('/turns/turn-racing/input')) {
        return { ok: true, json: async () => ({ status: 'accepted', turn_id: 'turn-racing' }) };
      }
      return { ok: true, json: async () => ({ messages: [], activity: [], turns: [] }) };
    });

    const { result } = renderHook(() => useMaestroRuntimeAdapter({
      workspaceId: 'ws-racing',
      apiBase: 'http://test-api',
    }));
    await act(async () => {
      await result.current.resumeCheckpoint('checkpoint-racing', {
        selectedOptionIds: ['fast'],
      });
    });

    expect(global.fetch).toHaveBeenCalledWith(
      'http://test-api/workspace/ws-racing/turns/turn-racing/input',
      expect.objectContaining({ method: 'POST' }),
    );
    expect(useWorkspaceStore.getState().threads[0].checkpointData).toBeNull();
  });

  it('resumes from the checkpoint context rendered by the modal', async () => {
    useWorkspaceStore.setState({
      currentWorkspace: null,
      activeThreadId: 'conversation-stale-projection',
      threads: [{
        id: 'conversation-stale-projection',
        messages: [],
        thoughts: [],
        activity: [],
        turns: [],
        checkpointData: { checkpoint_id: 'checkpoint-rendered' },
        analysisStatus: 'checkpoint',
      }],
    });
    global.fetch.mockImplementation(async (url) => {
      if (String(url).endsWith('/turns/turn-rendered/input')) {
        return {
          ok: true,
          json: async () => ({ status: 'accepted', turn_id: 'turn-rendered' }),
        };
      }
      return { ok: true, json: async () => ({ messages: [], activity: [], turns: [] }) };
    });

    const { result } = renderHook(() => useMaestroRuntimeAdapter({
      workspaceId: null,
      apiBase: 'http://test-api',
    }));
    let accepted;
    await act(async () => {
      accepted = await result.current.resumeCheckpoint(
        'checkpoint-rendered',
        { selectedOptionIds: ['fast'] },
        { workspaceId: 'ws-rendered', turnId: 'turn-rendered' },
      );
    });

    expect(accepted).toMatchObject({ status: 'accepted', turn_id: 'turn-rendered' });
    expect(global.fetch).toHaveBeenCalledWith(
      'http://test-api/workspace/ws-rendered/turns/turn-rendered/input',
      expect.objectContaining({ method: 'POST' }),
    );
  });

  it('keeps an accepted checkpoint closed when the original stream delivers the answer', async () => {
    useWorkspaceStore.setState({
      currentWorkspace: { id: 'ws-hitl' },
      conversationsLoadedForWorkspace: 'ws-hitl',
      activeThreadId: 'conversation-hitl',
      checkpointData: null,
      analysisStatus: 'idle',
      threads: [{
        id: 'conversation-hitl', messages: [], thoughts: [], activity: [], turns: [],
        checkpointData: null, analysisStatus: 'idle',
      }],
    });
    let controller;
    const body = new ReadableStream({ start(value) { controller = value; } });
    global.fetch.mockImplementation(async (url, options = {}) => {
      const remoteThread = remoteThreadFixtureResponse(
        url, options, 'ws-hitl', 'conversation-hitl', 'HITL',
      );
      if (remoteThread) return remoteThread;
      if (String(url).endsWith('/conversations')) {
        return {
          ok: true,
          json: async () => ([{ id: 'conversation-hitl', title: 'HITL' }]),
        };
      }
      if (String(url).endsWith('/chat/stream')) return { ok: true, body };
      if (String(url).endsWith('/turns/turn-hitl/input')) {
        return { ok: true, json: async () => ({ status: 'accepted', turn_id: 'turn-hitl' }) };
      }
      return { ok: true, json: async () => ({ messages: [], activity: [], turns: [] }) };
    });
    const { result, unmount } = renderHook(() => useMaestroRuntimeAdapter({
      workspaceId: 'ws-hitl', apiBase: 'http://test-api',
    }));
    const emit = async (eventType, data) => {
      await act(async () => {
        controller.enqueue(new TextEncoder().encode(
          `event: ${eventType}\ndata: ${JSON.stringify({ turn_id: 'turn-hitl', ...data })}\n\n`,
        ));
      });
    };
    let streamRun;
    try {
      await act(async () => { streamRun = result.current.onNewMessage('Qual prioridade?'); });
      await emit('checkpoint', {
        checkpoint_id: 'input-hitl', pergunta: 'Qual prioridade?',
        opcoes: [{ id: '1', label: 'Rapidez' }, { id: '2', label: 'Precisão' }],
        step_id: 'checkpoint',
      });
      expect(result.current.activeCheckpoint?.checkpoint_id).toBe('input-hitl');
      await act(async () => {
        await result.current.resumeCheckpoint('input-hitl', { selectedOptionIds: ['1'] });
      });
      await emit('message', { text: 'DECISÃO REGISTRADA', delta: false, step_id: 'answer' });

      expect(useWorkspaceStore.getState().threads[0].analysisStatus).toBe('analisando');
      expect(result.current.activeCheckpoint).toBeNull();
      expect(result.current.messages.at(-1).content).toEqual([{ type: 'text', text: 'DECISÃO REGISTRADA' }]);
      await emit('pipeline_step', { step: 'agent_run', status: 'completed', step_id: 'agent_run' });
      expect(useWorkspaceStore.getState().threads[0].analysisStatus).toBe('concluido');
    } finally {
      await act(async () => { controller.close(); await streamRun; });
      unmount();
      useWorkspaceStore.setState({ currentWorkspace: null, conversationsLoadedForWorkspace: null });
    }
  });

  it.each(['completed', 'stopped', 'running', 'waiting_for_input'])(
    'restores only a live pending question when reloading a %s turn', async (outcome) => {
      useWorkspaceStore.setState({
        activeThreadId: 'conversation-reload', checkpointData: null, analysisStatus: 'idle',
        threads: [{
          id: 'conversation-reload', messages: [], thoughts: [], activity: [], turns: [],
          checkpointData: null, analysisStatus: 'idle',
        }],
      });
      global.fetch.mockImplementation(async (url) => {
        if (String(url).endsWith('/conversations')) {
          return {
            ok: true,
            json: async () => ([{ id: 'conversation-reload', title: 'Reload' }]),
          };
        }
        return {
          ok: true,
          json: async () => String(url).includes('/activity') ? {
            turns: [{ id: 'turn-reload', outcome_status: outcome }],
            activity: [{
              id: 'activity-question', turn_id: 'turn-reload', event_type: 'checkpoint',
              status: 'awaiting_input', summary: 'Qual prioridade?',
              metadata: { checkpoint_id: 'input-reload', options: [{ id: '1', label: 'Rapidez' }] },
            }],
            has_more: false,
            next_cursor: null,
          } : { messages: [{ role: 'assistant', content: 'DECISÃO REGISTRADA', turn_id: 'turn-reload' }] },
        };
      });
      const { result, unmount } = renderHook(() => useMaestroRuntimeAdapter({
        workspaceId: 'ws-reload', apiBase: 'http://test-api',
      }));
      try {
        await waitFor(() => expect(result.current.activity).toHaveLength(1));
        expect(result.current.activeTurn.outcome_status).toBe(outcome);
        if (outcome === 'waiting_for_input') {
          expect(result.current.activeCheckpoint?.checkpoint_id).toBe('input-reload');
          expect(useWorkspaceStore.getState().threads[0].analysisStatus).toBe('checkpoint');
        } else {
          expect(result.current.activeCheckpoint).toBeNull();
          expect(useWorkspaceStore.getState().threads[0].analysisStatus).not.toBe('checkpoint');
        }
      } finally {
        unmount();
      }
    },
  );
});

describe('Maestro chat SSE duplicate mitigation (Wave 2 Regressions)', () => {
  it('prevents duplication from snapshots and preserves explicit deltas', async () => {
    // 1. SSE/histórico: um stream simulado com um eco/snapshot e respostas repetidas deve terminar com exatamente [user("oi"), assistant("resposta")]
    let events = [];
    let parser = createSSEEventParser(({ eventType, eventData }) => {
      try {
        let data = JSON.parse(eventData);
        if (eventType === 'message') {
          // Mock the behavior of onNewMessage inside the component
          if (data.delta === false) {
             // If explicit snapshot, replace
             events = [data.text || data.content];
          } else {
             // Treat as delta by default or if delta is true
             const text = data.text || data.content || '';
             if (events.length > 0) {
               events[events.length - 1] += text;
             } else {
               events.push(text);
             }
          }
        }
      } catch (e) {}
    });

    // Simulate echo/snapshot followed by repeats
    parser.push('event: message\r\ndata: {"text":"oi resposta","delta":false}\r\n\r\n');
    parser.push('event: message\r\ndata: {"text":"oi resposta","delta":false}\r\n\r\n');
    // Genuine delta
    parser.push('event: message\r\ndata: {"text":" e mais algo","delta":true}\r\n\r\n');

    expect(events.length).toBe(1);
    expect(events[0]).toBe('oi resposta e mais algo');
  });
});

describe('MaestroRuntimeAdapter - response ownership', () => {
  beforeEach(() => {
    useWorkspaceStore.setState({
      currentWorkspace: { id: 'ws-owner' },
      conversationsLoadedForWorkspace: 'ws-owner',
      activeThreadId: 'conversation-owner',
      threads: [{
        id: 'conversation-owner',
        messages: [{ id: 'legacy', role: 'assistant', status: { type: 'complete' }, metadata: { custom: {} }, content: [{ type: 'text', text: 'Resposta anterior' }] }],
        activity: [], thoughts: [], turns: [], sdkConversationId: 'a'.repeat(32),
      }],
    });
  });

  afterEach(() => {
    vi.restoreAllMocks();
    useWorkspaceStore.setState({ currentWorkspace: null, conversationsLoadedForWorkspace: null });
  });

  it.each(['network', 'eof', 'abort'])('keeps a disconnected answer partial and durably queues the next NORMAL behind the running turn (%s)', async (disconnect) => {
    const read = vi.fn()
      .mockResolvedValueOnce({
        done: false,
        value: new TextEncoder().encode(
          'event: message\ndata: {"turn_id":"turn-owner","text":"Resultado parcial","complete":true}\n\n',
        ),
      });
    if (disconnect === 'eof') read.mockResolvedValueOnce({ done: true });
    else read.mockRejectedValueOnce(disconnect === 'abort'
      ? new DOMException('aborted', 'AbortError')
      : new TypeError('network disconnected'));
    global.fetch = vi.fn(async (url, options = {}) => {
      if (url.includes('/activity')) return { ok: true, json: async () => ({ activity: [], turns: [] }) };
      if (url.endsWith('/chat/stream')) return { ok: true, body: { getReader: () => ({ read }) } };
      if (url.endsWith('/conversations/conversation-owner/queue') && !options.method) {
        return {
          ok: true,
          json: async () => ({
            paused: false,
            blocking_turn: {
              id: 'turn-owner',
              workspace_id: 'ws-owner',
              conversation_id: 'conversation-owner',
              outcome_status: 'running',
              ready_for_next_run: false,
            },
            items: [],
          }),
        };
      }
      if (url.endsWith('/conversations/conversation-owner/queue') && options.method === 'POST') {
        const body = JSON.parse(options.body);
        return {
          ok: true,
          json: async () => ({
            id: `admission-${body.client_message_id}`,
            turn_id: 'turn-owner',
            client_message_id: body.client_message_id,
            status: 'pending',
            delivery_mode: 'queued',
            envelope: { message: body.message, candidate_ids: body.candidate_ids || [] },
          }),
        };
      }
      if (options.method === 'PUT') return { ok: true };
      throw new Error(`Unexpected request ${url}`);
    });
    const { result } = renderHook(() => useMaestroRuntimeAdapter({ workspaceId: 'ws-owner', apiBase: 'http://test-api' }));
    await act(async () => {});
    await act(async () => { await result.current.onNewMessage('Pesquise'); });

    expect(result.current.messages.at(-1)).toMatchObject({
      content: [{ type: 'text', text: 'Resultado parcial' }],
      status: { type: 'in_progress' },
    });
    expect(result.current.activeTurn).toMatchObject({ id: 'turn-owner', outcome_status: 'running', completed_at: null });
    if (disconnect === 'network') expect(result.current.sendError).toContain('network disconnected');
    else if (disconnect === 'eof') expect(result.current.sendError).toContain('antes da confirmação');
    else expect(result.current.sendError).toBeNull();
    const writes = global.fetch.mock.calls.filter(([, options = {}]) => options.method === 'PUT');
    expect(writes).toHaveLength(1);
    expect(JSON.parse(writes[0][1].body)).toMatchObject({
      sdk_conversation_id: 'a'.repeat(32),
      messages: [
        { role: 'assistant', content: 'Resposta anterior', turn_id: null },
        { role: 'user', content: 'Pesquise', turn_id: 'turn-owner' },
      ],
    });

    await act(async () => { await result.current.onNewMessage('Priorize o segundo alvo'); });
    expect(global.fetch.mock.calls.filter(([url]) => url.endsWith('/chat/stream'))).toHaveLength(1);
    expect(global.fetch.mock.calls.some(([url, options = {}]) => (
      url.endsWith('/conversations/conversation-owner/queue') && options.method === 'POST'
    ))).toBe(true);
    expect(global.fetch.mock.calls.some(([url]) => String(url).includes('/steering'))).toBe(false);
  });

  it('does not invent an answer when the request fails before the first SSE event', async () => {
    global.fetch = vi.fn(async (url, options = {}) => {
      if (url.includes('/activity')) return { ok: true, json: async () => ({ activity: [], turns: [] }) };
      if (url.endsWith('/chat/stream')) throw new TypeError('Failed to fetch');
      if (options.method === 'PUT') return { ok: true };
      throw new Error(`Unexpected request ${url}`);
    });
    const { result } = renderHook(() => useMaestroRuntimeAdapter({ workspaceId: 'ws-owner', apiBase: 'http://test-api' }));
    await act(async () => {});
    await act(async () => { await result.current.onNewMessage('Pesquise'); });

    expect(result.current.messages.map((message) => message.role)).toEqual(['assistant', 'user']);
    expect(result.current.sendError).toBe('Failed to fetch');
    const write = global.fetch.mock.calls.find(([, options = {}]) => options.method === 'PUT');
    expect(JSON.parse(write[1].body).messages.map((message) => message.content)).toEqual(['Resposta anterior', 'Pesquise']);
  });

  it('keeps reconciliation pending until the disconnected root turn has a durable answer', async () => {
    let streamStarted = false;
    let backendFinished = false;
    let historyReads = 0;
    const read = vi.fn().mockRejectedValue(new TypeError('network disconnected'));
    global.fetch = vi.fn(async (url, options = {}) => {
      if (url.includes('/activity')) {
        return { ok: true, json: async () => ({
          activity: [],
          turns: streamStarted ? [{
            id: 'turn-owner', trajectory_kind: 'main',
            outcome_status: backendFinished ? 'completed' : 'running',
          }] : [],
        }) };
      }
      if (url.endsWith('/chat/stream')) {
        streamStarted = true;
        return { ok: true, body: { getReader: () => ({ read }) } };
      }
      if (url.endsWith('/conversations/conversation-owner/chat') && !options.method) {
        historyReads += 1;
        return { ok: true, json: async () => ({
          sdk_conversation_id: 'a'.repeat(32),
          messages: [
            { id: 80, role: 'assistant', content: 'Resposta anterior', turn_id: 'turn-old' },
            { id: 81, role: 'user', content: 'Pesquise', turn_id: 'turn-owner' },
            ...(backendFinished
              ? [{ id: 82, role: 'assistant', content: 'Resposta durável nova', turn_id: 'turn-owner' }]
              : []),
          ],
        }) };
      }
      if (options.method === 'PUT') return { ok: true };
      throw new Error(`Unexpected request ${url}`);
    });

    const { result } = renderHook(() => useMaestroRuntimeAdapter({ workspaceId: 'ws-owner', apiBase: 'http://test-api' }));
    await act(async () => {});
    await act(async () => { await result.current.onNewMessage('Pesquise'); });
    expect(result.current.messages.map((message) => message.role)).toEqual(['assistant', 'user']);

    act(() => useWorkspaceStore.setState((state) => ({ threads: [...state.threads, {
      id: 'other-no-frame', messages: [], activity: [], thoughts: [], turns: [],
    }] })));
    const navigateBack = async () => {
      await act(async () => useWorkspaceStore.setState({ activeThreadId: 'other-no-frame' }));
      await act(async () => useWorkspaceStore.setState({ activeThreadId: 'conversation-owner' }));
    };

    await navigateBack();
    await waitFor(() => expect(historyReads).toBe(1));
    expect(useWorkspaceStore.getState().threads.find((thread) => thread.id === 'conversation-owner')?.chatNeedsReconciliation).toBe(true);

    backendFinished = true;
    await navigateBack();
    await waitFor(() => expect(historyReads).toBe(2));
    expect(result.current.messages.at(-1)).toMatchObject({
      role: 'assistant',
      content: [{ type: 'text', text: 'Resposta durável nova' }],
      turn_id: 'turn-owner',
    });
    expect(useWorkspaceStore.getState().threads.find((thread) => thread.id === 'conversation-owner')?.chatNeedsReconciliation).toBe(false);
  });

  it.each([
    [true, 'stopped', 'main', true, 'complete', 'parado'],
    [false, 'running', 'main', false, 'in_progress', 'analisando'],
    [true, 'stopped', 'child', false, 'in_progress', 'analisando'],
  ])('uses server readiness before completing partial output (ready=%s)', async (
    ready, outcome, trajectoryKind, expectedCancelled, messageStatus, analysisStatus,
  ) => {
    let rejectPendingRead;
    let activityReads = 0;
    let streamReads = 0;
    global.fetch = vi.fn(async (url, options = {}) => {
      if (url.includes('/activity')) {
        activityReads += 1;
        return {
          ok: true,
          json: async () => ({
            activity: [],
            turns: activityReads > 1 ? [{
              id: 'turn-owner',
              trajectory_kind: trajectoryKind,
              ...(trajectoryKind === 'child' ? { parent_turn_id: 'turn-parent' } : {}),
              outcome_status: outcome,
              completed_at: ready ? '2026-11-25T20:00:00Z' : null,
              execution_ready_at: ready ? '2026-11-25T20:00:00Z' : null,
              ready_for_next_run: ready,
            }] : [],
          }),
        };
      }
      if (url.endsWith('/chat/stream')) {
        return { ok: true, body: { getReader: () => ({
          read: vi.fn(() => {
            streamReads += 1;
            if (streamReads === 1) {
              return Promise.resolve({
                done: false,
                value: new TextEncoder().encode(
                  'event: message\ndata: {"turn_id":"turn-owner","text":"Resultado parcial"}\n\n',
                ),
              });
            }
            return new Promise((_resolve, reject) => {
              rejectPendingRead = reject;
              options.signal.addEventListener('abort', () => reject(new DOMException('aborted', 'AbortError')), { once: true });
            });
          }),
        }) } };
      }
      if (url.endsWith('/turns/turn-owner/cancel') && options.method === 'POST') {
        return { ok: true, status: 202, json: async () => ({ status: 'cancel_requested', ready_for_next_run: false }) };
      }
      if (options.method === 'PUT') return { ok: true };
      throw new Error(`Unexpected request ${url}`);
    });

    const { result } = renderHook(() => useMaestroRuntimeAdapter({ workspaceId: 'ws-owner', apiBase: 'http://test-api' }));
    await act(async () => {});
    let send;
    act(() => { send = result.current.onNewMessage('Pesquise'); });
    await waitFor(() => expect(result.current.messages.at(-1)?.content).toEqual([{ type: 'text', text: 'Resultado parcial' }]));

    let cancelled;
    await act(async () => { cancelled = await result.current.cancelTurn(); });
    await act(async () => { await send; });

    expect(cancelled).toBe(expectedCancelled);
    expect(rejectPendingRead).toBeTypeOf('function');
    expect(result.current.messages.at(-1)).toMatchObject({
      role: 'assistant',
      content: [{ type: 'text', text: 'Resultado parcial' }],
      status: { type: messageStatus },
    });
    const thread = useWorkspaceStore.getState().threads.find((item) => item.id === 'conversation-owner');
    expect(thread?.analysisStatus).toBe(analysisStatus);
    expect(thread?.chatNeedsReconciliation).toBe(true);
  });

  it.each([
    ['stopped', 'stream-first'], ['stopped', 'confirmation-first'],
    ['cancelled', 'stream-first'], ['cancelled', 'confirmation-first'],
    ['running', 'stream-first'], ['running', 'confirmation-first'],
    ['failed', 'stream-first'], ['failed', 'confirmation-first'],
  ])('reconciles streamed cancellation 409 as %s with %s', async (outcome, order) => {
    let rejectRead;
    let releaseCancel;
    let activityReads = 0;
    const cancelGate = new Promise((resolve) => { releaseCancel = resolve; });
    global.fetch = vi.fn(async (url, options = {}) => {
      if (url.includes('/activity')) {
        activityReads += 1;
        return { ok: true, json: async () => ({ activity: [], turns: activityReads === 1 ? [] : [
          {
            id: 'turn-owner',
            trajectory_kind: 'main',
            outcome_status: outcome,
            ready_for_next_run: ['stopped', 'cancelled'].includes(outcome),
            execution_ready_at: ['stopped', 'cancelled'].includes(outcome) ? '2026-11-25T20:00:00Z' : null,
          },
        ] }) };
      }
      if (url.endsWith('/chat/stream')) return { ok: true, body: { getReader: () => ({
        read: vi.fn().mockResolvedValueOnce({
          done: false, value: new TextEncoder().encode('event: message\ndata: {"turn_id":"turn-owner","text":"Resultado parcial"}\n\n'),
        }).mockImplementation(() => new Promise((_resolve, reject) => {
          rejectRead = () => reject(new DOMException('aborted', 'AbortError'));
          if (order === 'stream-first') options.signal.addEventListener('abort', rejectRead, { once: true });
        })),
      }) } };
      if (url.endsWith('/cancel')) return cancelGate;
      if (options.method === 'PUT') return { ok: true };
      throw new Error(`Unexpected request ${url}`);
    });
    const { result } = renderHook(() => useMaestroRuntimeAdapter({ workspaceId: 'ws-owner', apiBase: 'http://test-api' }));
    await act(async () => {});
    let send;
    act(() => { send = result.current.onNewMessage('Pesquise'); });
    await waitFor(() => expect(result.current.messages.at(-1).content).toEqual([{ type: 'text', text: 'Resultado parcial' }]));
    let cancel;
    act(() => { cancel = result.current.cancelTurn(); });
    let cancelled;
    await act(async () => {
      if (order === 'stream-first') await send;
      releaseCancel({ ok: false, status: 409 });
      cancelled = await cancel;
      if (order === 'confirmation-first') rejectRead();
      await send;
    });
    const confirmed = ['stopped', 'cancelled'].includes(outcome);
    expect(cancelled).toBe(confirmed);
    expect(result.current.messages.at(-1)).toMatchObject({
      content: [{ type: 'text', text: 'Resultado parcial' }], status: { type: confirmed ? 'complete' : 'in_progress' },
    });
    expect(result.current.activeTurn.outcome_status).toBe(outcome);
    expect(useWorkspaceStore.getState().threads[0].analysisStatus).toBe(confirmed ? 'parado' : 'analisando');
    const writes = global.fetch.mock.calls.filter(([, options = {}]) => options.method === 'PUT');
    expect(writes).toHaveLength(1);
    expect(JSON.parse(writes[0][1].body).messages.some((message) => message.role === 'assistant' && message.turn_id === 'turn-owner')).toBe(false);
  });

  it.each([
    ['completed', { trajectory_kind: 'child' }],
    ['stopped', { parent_turn_id: 'turn-owner' }],
    ['cancelled', { trajectory_kind: 'child', parent_turn_id: 'turn-owner' }],
    ['error', { trajectory_kind: 'child', parent_turn_id: 'turn-owner' }],
  ])('does not finish the root answer when a child reports %s before EOF', async (status, attribution) => {
    const childEvent = status === 'error' ? 'error' : 'pipeline_step';
    const childData = { turn_id: 'turn-owner', trajectory_id: 'child-owner', step: 'agent_run', status, ...attribution };
    const read = vi.fn().mockResolvedValueOnce({
      done: false,
      value: new TextEncoder().encode(
        'event: message\ndata: {"turn_id":"turn-owner","text":"Resultado parcial"}\n\n'
        + `event: ${childEvent}\ndata: ${JSON.stringify(childData)}\n\n`,
      ),
    }).mockResolvedValueOnce({ done: true });
    global.fetch = vi.fn(async (url) => {
      if (url.includes('/activity')) return { ok: true, json: async () => ({ activity: [], turns: [] }) };
      if (url.endsWith('/chat/stream')) return { ok: true, body: { getReader: () => ({ read }) } };
      return { ok: true };
    });
    const { result } = renderHook(() => useMaestroRuntimeAdapter({ workspaceId: 'ws-owner', apiBase: 'http://test-api' }));
    await act(async () => {});
    await act(async () => { await result.current.onNewMessage('Pesquise'); });

    expect(result.current.messages.at(-1)).toMatchObject({
      content: [{ type: 'text', text: 'Resultado parcial' }], status: { type: 'in_progress' }, turn_id: 'turn-owner',
    });
    expect(result.current.activeTurn).toMatchObject({ id: 'turn-owner', outcome_status: 'running', completed_at: null });
    expect(result.current.activity.some((item) => item.trajectory_id === 'child-owner')).toBe(true);
    expect(result.current.activeCheckpoint).toBeNull();
    expect(result.current.sendError).toContain('antes da confirmação');
  });

  it.each([false, true])('keeps checkpoint waiting separate from terminal evidence after EOF (resumed=%s)', async (resumed) => {
    let controller;
    const body = new ReadableStream({ start(value) { controller = value; } });
    global.fetch = vi.fn(async (url) => {
      if (url.includes('/activity')) return { ok: true, json: async () => ({ activity: [], turns: [] }) };
      if (url.endsWith('/chat/stream')) return { ok: true, body };
      if (url.endsWith('/input')) return { ok: true, json: async () => ({ status: 'accepted', turn_id: 'turn-owner' }) };
      return { ok: true };
    });
    const { result } = renderHook(() => useMaestroRuntimeAdapter({ workspaceId: 'ws-owner', apiBase: 'http://test-api' }));
    await act(async () => {});
    let send;
    const emit = async (event, data) => act(async () => {
      controller.enqueue(new TextEncoder().encode(`event: ${event}\ndata: ${JSON.stringify({ turn_id: 'turn-owner', ...data })}\n\n`));
    });
    let streamClosed = false;
    try {
      act(() => { send = result.current.onNewMessage('Pesquise'); });
      await emit('checkpoint', { checkpoint_id: 'input-owner', pergunta: 'Continuar?', opcoes: ['Sim'] });
      expect(result.current.activeCheckpoint?.checkpoint_id).toBe('input-owner');
      expect(result.current.isRunning).toBe(false);
      if (resumed) {
        await act(async () => { await result.current.resumeCheckpoint('input-owner', { selectedOptionIds: ['Sim'] }); });
        expect(result.current.activeCheckpoint).toBeNull();
        expect(result.current.isRunning).toBe(true);
        await emit('message', { text: 'Resultado após retomada', delta: false });
      }
      await act(async () => { streamClosed = true; controller.close(); await send; });

      if (resumed) {
        expect(result.current.messages.at(-1)).toMatchObject({
          content: [{ type: 'text', text: 'Resultado após retomada' }], status: { type: 'in_progress' },
        });
        expect(result.current.activeTurn).toMatchObject({ id: 'turn-owner', outcome_status: 'running', completed_at: null });
        expect(result.current.sendError).toContain('antes da confirmação');
      } else {
        expect(result.current.activeCheckpoint?.checkpoint_id).toBe('input-owner');
        expect(result.current.activeTurn.outcome_status).toBe('awaiting_input');
        expect(result.current.sendError).toBeNull();
      }
      expect(global.fetch.mock.calls.filter(([url]) => url.endsWith('/chat/stream'))).toHaveLength(1);
    } finally {
      if (!streamClosed) controller.close();
      await act(async () => { await send; });
    }
  });

  it.each(['completed', 'stopped', 'failed'])('recovers the durable %s answer after disconnect and navigation without resending', async (outcome) => {
    let backendFinished = false;
    let historyReads = 0;
    const read = vi.fn().mockResolvedValueOnce({
      done: false,
      value: new TextEncoder().encode('event: message\ndata: {"turn_id":"turn-owner","text":"Resultado parcial"}\n\n'),
    }).mockRejectedValueOnce(new TypeError('network disconnected'));
    global.fetch = vi.fn(async (url, options = {}) => {
      if (url.includes('/activity')) return { ok: true, json: async () => ({ activity: [], turns: [
        { id: 'turn-owner', trajectory_kind: 'main', outcome_status: backendFinished ? outcome : 'running' },
        { id: 'turn-child', trajectory_kind: 'child', parent_turn_id: 'turn-owner', outcome_status: 'completed' },
      ] }) };
      if (url.endsWith('/chat/stream')) return { ok: true, body: { getReader: () => ({ read }) } };
      if (options.method === 'PUT') return { ok: true };
      if (url.endsWith('/conversations/conversation-owner/chat')) {
        historyReads += 1;
        return { ok: true, json: async () => ({ sdk_conversation_id: 'a'.repeat(32), messages: backendFinished ? [
          { id: 91, role: 'user', content: 'Pesquise', turn_id: 'turn-owner' },
          { id: 92, role: 'assistant', content: 'Resposta durável completa', turn_id: 'turn-owner' },
        ] : [{ id: 91, role: 'user', content: 'Pesquise', turn_id: 'turn-owner' }] }) };
      }
      throw new Error(`Unexpected request ${url}`);
    });
    const { result } = renderHook(() => useMaestroRuntimeAdapter({ workspaceId: 'ws-owner', apiBase: 'http://test-api' }));
    await act(async () => {});
    // The initial activity fetch precedes the new turn in this fixture.
    act(() => useWorkspaceStore.getState().updateThreadState('conversation-owner', { turns: [] }));
    await act(async () => { await result.current.onNewMessage('Pesquise'); });
    act(() => useWorkspaceStore.setState((state) => ({ threads: [...state.threads, {
      id: 'other', messages: [{ id: 'other-user', role: 'user', status: { type: 'complete' }, metadata: { custom: {} }, content: [{ type: 'text', text: 'Outra conversa' }] }],
      activity: [], thoughts: [], turns: [],
    }] })));
    const navigateBack = async () => {
      await act(async () => useWorkspaceStore.setState({ activeThreadId: 'other' }));
      await act(async () => useWorkspaceStore.setState({ activeThreadId: 'conversation-owner' }));
    };
    await navigateBack();
    expect(result.current.messages.at(-1).content).toEqual([{ type: 'text', text: 'Resultado parcial' }]);
    backendFinished = true;
    await navigateBack();

    expect(result.current.messages.at(-1)).toMatchObject({
      content: [{ type: 'text', text: 'Resposta durável completa' }], status: { type: 'complete' }, turn_id: 'turn-owner',
    });
    expect(result.current.messages.map((message) => extractUserText(message.content))).toEqual(['Resposta anterior', 'Pesquise', 'Resposta durável completa']);
    expect(result.current.activeTurn).toMatchObject({ id: 'turn-owner', outcome_status: outcome });
    expect(historyReads).toBe(2);
    expect(global.fetch.mock.calls.filter(([url]) => url.endsWith('/chat/stream'))).toHaveLength(1);
    expect(global.fetch.mock.calls.filter(([, options = {}]) => options.method === 'POST')).toHaveLength(1);
  });

  it.each(['history-first', 'activity-first'])('recovers an answer after reload during a running turn (%s)', async (order) => {
    let releaseHistory;
    let releaseActivity;
    const firstHistory = new Promise((resolve) => { releaseHistory = resolve; });
    const firstActivity = new Promise((resolve) => { releaseActivity = resolve; });
    const initialMessages = [
      { id: 81, role: 'user', content: 'Pergunta anterior', turn_id: 'turn-old' },
      { id: 82, role: 'assistant', content: 'Resposta anterior', turn_id: 'turn-old' },
      { id: 91, role: 'user', content: 'Pesquise', turn_id: 'turn-owner' },
    ];
    let historyReads = 0;
    let activityReads = 0;
    global.fetch = vi.fn(async (url) => {
      if (url.endsWith('/conversations/other/chat')) return { ok: true, json: async () => ({ messages: [] }) };
      if (url.includes('/activity')) {
        activityReads += 1;
        return { ok: true, json: async () => activityReads === 1 ? firstActivity : ({ activity: [], turns: [
          { id: 'turn-owner', trajectory_kind: 'main', outcome_status: 'completed' },
        ] }) };
      }
      if (url.endsWith('/conversations/conversation-owner/chat')) {
        historyReads += 1;
        return { ok: true, json: async () => historyReads === 1 ? firstHistory : ({ messages: [
          ...initialMessages,
          { id: 92, role: 'assistant', content: 'Resposta recuperada após reload', turn_id: 'turn-owner' },
        ] }) };
      }
      throw new Error(`Unexpected request ${url}`);
    });
    useWorkspaceStore.getState().updateThreadState('conversation-owner', { messages: [] });
    const { result } = renderHook(() => useMaestroRuntimeAdapter({ workspaceId: 'ws-owner', apiBase: 'http://test-api' }));
    const history = { messages: initialMessages };
    const activity = { activity: [], turns: [{ id: 'turn-owner', trajectory_kind: 'main', outcome_status: 'running' }] };
    if (order === 'history-first') {
      await act(async () => releaseHistory(history));
      await act(async () => releaseActivity(activity));
    } else {
      await act(async () => releaseActivity(activity));
      await act(async () => releaseHistory(history));
    }
    expect(result.current.messages.map((message) => extractUserText(message.content))).toEqual(['Pergunta anterior', 'Resposta anterior', 'Pesquise']);
    expect(result.current.activeTurn.outcome_status).toBe('running');
    act(() => useWorkspaceStore.setState((state) => ({ threads: [...state.threads, {
      id: 'other', messages: [], activity: [], thoughts: [], turns: [],
    }] })));
    // No send occurs: navigation alone must discover the server's answer.
    await act(async () => useWorkspaceStore.setState({ activeThreadId: 'other' }));
    await act(async () => useWorkspaceStore.setState({ activeThreadId: 'conversation-owner' }));
    expect(result.current.messages.at(-1)).toMatchObject({
      content: [{ type: 'text', text: 'Resposta recuperada após reload' }], turn_id: 'turn-owner', status: { type: 'complete' },
    });
    expect(historyReads).toBe(2);
    expect(global.fetch.mock.calls.every(([, options = {}]) => !options.method)).toBe(true);
  });

  it('preserves a real backend error and partial output in the UI without authoring the durable answer', async () => {
    const read = vi.fn().mockResolvedValueOnce({
      done: false,
      value: new TextEncoder().encode(
        'event: message\ndata: {"turn_id":"turn-owner","text":"Resultado parcial","delta":true}\n\n'
        + 'event: error\ndata: {"turn_id":"turn-owner","mensagem":"Documento indisponível."}\n\n',
      ),
    }).mockResolvedValueOnce({ done: true });
    global.fetch = vi.fn(async (url) => {
      if (url.includes('/activity')) return { ok: true, json: async () => ({ activity: [], turns: [] }) };
      if (url.endsWith('/chat/stream')) return { ok: true, body: { getReader: () => ({ read }) } };
      return { ok: true };
    });
    const { result } = renderHook(() => useMaestroRuntimeAdapter({ workspaceId: 'ws-owner', apiBase: 'http://test-api' }));
    await act(async () => {});
    await act(async () => { await result.current.onNewMessage('Pesquise'); });

    expect(result.current.messages.at(-1)).toMatchObject({
      content: [{ type: 'text', text: 'Resultado parcial\n\nErro: Documento indisponível.' }],
      status: { type: 'complete' },
    });
    expect(result.current.activeTurn.outcome_status).toBe('failed');
    expect(result.current.sendError).toBeNull();
    const write = global.fetch.mock.calls.find(([, options = {}]) => options.method === 'PUT');
    expect(JSON.parse(write[1].body).messages.map((message) => message.content)).toEqual(['Resposta anterior', 'Pesquise']);
  });
});

describe('MaestroRuntimeAdapter - terminal persistence ordering (E2E-02)', () => {
  beforeEach(() => {
    useWorkspaceStore.setState({
      currentWorkspace: { id: 'ws-persist' },
      conversationsLoadedForWorkspace: 'ws-persist',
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
      const remoteThread = remoteThreadFixtureResponse(url, options, 'ws-persist');
      if (remoteThread) return remoteThread;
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
      currentWorkspace: { id: 'ws-conflict' },
      conversationsLoadedForWorkspace: 'ws-conflict',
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
      const remoteThread = remoteThreadFixtureResponse(url, options, 'ws-conflict');
      if (remoteThread) return remoteThread;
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
    expect(thread.analysisStatus).not.toBe('erro');
    expect(thread.analysisMessage).toBeFalsy();
    expect(result.current.sendError).toMatch(/intera(?:ç|c)ão.*andamento|409/i);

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
      const remoteThread = remoteThreadFixtureResponse(url, options, 'ws-conflict');
      if (remoteThread) return remoteThread;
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
      const remoteThread = remoteThreadFixtureResponse(url, options, 'ws-conflict');
      if (remoteThread) return remoteThread;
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

  it('never persists the synthetic welcome message with a completed chat turn', async () => {
    let persistedBody;
    const encoder = new TextEncoder();
    const streamChunks = [
      encoder.encode('event: message\r\ndata: {"text":"Olá de volta.","complete":true}\r\n\r\n'),
      encoder.encode('event: pipeline_step\r\ndata: {"turn_id":"turn-welcome","step":"agent_run","status":"completed"}\r\n\r\n'),
    ];

    global.fetch = vi.fn(async (url, options = {}) => {
      if (url === 'http://test-api/workspace/ws-welcome/chat' && !options.method) {
        return { ok: true, json: async () => ({ messages: [] }) };
      }
      if (url === 'http://test-api/workspace/ws-welcome/activity' && !options.method) {
        return { ok: true, json: async () => ({ activity: [], turns: [] }) };
      }
      if (url === 'http://test-api/workspace/ws-welcome/chat/stream' && options.method === 'POST') {
        let index = 0;
        return {
          ok: true,
          status: 200,
          body: {
            getReader: () => ({
              read: vi.fn(async () => (
                index < streamChunks.length
                  ? { done: false, value: streamChunks[index++] }
                  : { done: true, value: undefined }
              )),
            }),
          },
        };
      }
      if (url === 'http://test-api/workspace/ws-welcome/chat' && options.method === 'PUT') {
        persistedBody = JSON.parse(options.body);
        return { ok: true };
      }
      throw new Error(`Unexpected fetch: ${options.method || 'GET'} ${url}`);
    });

    useWorkspaceStore.setState({
      currentWorkspace: { id: 'ws-welcome' },
      conversationsLoadedForWorkspace: 'ws-welcome',
      threads: [{
        id: 'default', title: 'Nova conversa', createdAt: Date.now(), messages: [], thoughts: [], activity: [], turns: [], sdkConversationId: null,
      }],
      activeThreadId: 'default',
    });

    const { result } = renderHook(() => useMaestroRuntimeAdapter({
      workspaceId: 'ws-welcome',
      apiBase: 'http://test-api',
    }));

    await act(async () => {
      await result.current.onNewMessage('oi');
    });

    expect(persistedBody.messages).toEqual([
      {
        role: 'user',
        content: 'oi',
        reasoning: null,
        turn_id: 'turn-welcome',
        client_message_id: expect.stringMatching(/^user-/),
      },
    ]);
  });

  it('keeps an active stream isolated while another workspace starts its own turn', async () => {
    let releaseWorkspaceA;
    let releaseWorkspaceB;
    const workspaceARead = new Promise((resolve) => { releaseWorkspaceA = resolve; });
    const workspaceBRead = new Promise((resolve) => { releaseWorkspaceB = resolve; });
    let workspaceASignal;
    let workspaceBSignal;

    global.fetch = vi.fn(async (url, options = {}) => {
      if (url.endsWith('/activity')) {
        return { ok: true, json: async () => ({ activity: [], turns: [] }) };
      }
      if (url === 'http://test-api/workspace/ws-a/chat/stream' && options.method === 'POST') {
        workspaceASignal = options.signal;
        return {
          ok: true,
          status: 200,
          body: { getReader: () => ({ read: vi.fn(() => workspaceARead) }) },
        };
      }
      if (url === 'http://test-api/workspace/ws-b/chat/stream' && options.method === 'POST') {
        workspaceBSignal = options.signal;
        return {
          ok: true,
          status: 200,
          body: { getReader: () => ({ read: vi.fn(() => workspaceBRead) }) },
        };
      }
      if (url.endsWith('/chat') && options.method === 'PUT') return { ok: true };
      throw new Error(`Unexpected fetch: ${options.method || 'GET'} ${url}`);
    });

    useWorkspaceStore.setState({
      currentWorkspace: { id: 'ws-a' },
      conversationsLoadedForWorkspace: 'ws-a',
      threads: [{
        id: 'default', title: 'A', createdAt: Date.now(), messages: [], thoughts: [], activity: [], turns: [], sdkConversationId: null,
      }],
      activeThreadId: 'default',
    });

    const { result, rerender } = renderHook(
      ({ workspaceId }) => useMaestroRuntimeAdapter({ workspaceId, apiBase: 'http://test-api' }),
      { initialProps: { workspaceId: 'ws-a' } },
    );

    let sendA;
    act(() => { sendA = result.current.onNewMessage('turno A'); });
    await waitFor(() => expect(workspaceASignal).toBeTruthy());

    useWorkspaceStore.setState({
      currentWorkspace: { id: 'ws-b' },
      conversationsLoadedForWorkspace: 'ws-b',
      threads: [{
        id: 'default', title: 'B', createdAt: Date.now(), messages: [], thoughts: [], activity: [], turns: [], sdkConversationId: null,
      }],
      activeThreadId: 'default',
    });
    rerender({ workspaceId: 'ws-b' });

    expect(workspaceASignal.aborted).toBe(false);

    let sendB;
    act(() => { sendB = result.current.onNewMessage('turno B'); });
    await waitFor(() => expect(workspaceBSignal).toBeTruthy());
    expect(workspaceBSignal.aborted).toBe(false);

    act(() => {
      releaseWorkspaceB({ done: true, value: undefined });
      releaseWorkspaceA({ done: true, value: undefined });
    });
    await act(async () => { await Promise.all([sendA, sendB]); });
  });
});

describe('MaestroRuntimeAdapter - native NORMAL queue (T09/X3)', () => {
  const conversationId = 'conversation-queue-149';
  const runningTurn = {
    id: 'turn-active-149',
    workspace_id: 'ws-steering',
    conversation_id: conversationId,
    outcome_status: 'running',
    ready_for_next_run: false,
  };

  const terminalTurn = {
    ...runningTurn,
    outcome_status: 'stopped',
    ready_for_next_run: true,
    execution_ready_at: '2026-11-26T20:00:00Z',
  };

  const queuePath = `http://test-api/workspace/ws-steering/conversations/${conversationId}/queue`;

  const remoteThreadFixtureResponse = (url, options = {}) => {
    if (options.method) return null;
    const conversationsUrl = 'http://test-api/workspace/ws-steering/conversations';
    const conversation = {
      id: 'default',
      title: 'Conversa Principal',
      created_at: null,
      updated_at: null,
      sdk_conversation_id: null,
    };
    if (url === conversationsUrl) return { ok: true, json: async () => [conversation] };
    if (url === `${conversationsUrl}/default`) return { ok: true, json: async () => conversation };
    return null;
  };

  const queuedAdmission = (id, message, candidateIds = [], status = 'pending') => ({
    id: `admission-${id}`,
    turn_id: runningTurn.id,
    client_message_id: id,
    sequence: id.endsWith('b') ? 1 : 2,
    status,
    delivery_mode: 'queued',
    envelope: { message, candidate_ids: candidateIds },
  });

  const readyStream = (turnId, text = 'ok') => {
    const chunk = new TextEncoder().encode(
      `event: message\r\ndata: ${JSON.stringify({ turn_id: turnId, text, complete: true })}\r\n\r\n`
      + `event: pipeline_step\r\ndata: ${JSON.stringify({ turn_id: turnId, step: 'agent_run', status: 'completed' })}\r\n\r\n`
      + `event: execution_readiness\r\ndata: ${JSON.stringify({ turn_id: turnId, outcome_status: 'completed', consumer_finalized: true, consumer_cleanup_succeeded: true, ready_for_next_run: true, lease_lost: false, reason: null })}\r\n\r\n`
    );
    return {
      ok: true,
      status: 200,
      body: {
        getReader: () => ({
          read: vi.fn()
            .mockResolvedValueOnce({ done: false, value: chunk })
            .mockResolvedValueOnce({ done: true, value: undefined }),
        }),
      },
    };
  };

  const renderT09Runtime = (props) => {
    let current = null;
    const Harness = () => {
      current = useMaestroRuntimeAdapter(props);
      return createElement(AssistantRuntimeProvider, { runtime: current.runtime });
    };
    const view = render(createElement(Harness));
    const result = {};
    Object.defineProperty(result, 'current', { get: () => current });
    return {
      result,
      rerender: () => view.rerender(createElement(Harness)),
    };
  };

  beforeEach(() => {
    useWorkspaceStore.setState({
      currentWorkspace: { id: 'ws-steering' },
      conversationsLoadedForWorkspace: 'ws-steering',
      showThinking: false,
      activeThreadId: 'default',
      threads: [{
        id: 'default',
        title: 'Conversa Principal',
        createdAt: Date.now(),
        messages: [{
          id: 'root-user',
          role: 'user',
          status: { type: 'complete' },
          content: [{ type: 'text', text: 'Pesquise os preços.' }],
          metadata: { custom: { turn_id: runningTurn.id } },
        }],
        thoughts: [],
        activity: [],
        turns: [runningTurn],
        sdkConversationId: null,
      }],
    });
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('admits active NORMAL durably with the full envelope and queues it without /steering or a second root', async () => {
    global.fetch = vi.fn(async (url, options = {}) => {
      const remoteThread = remoteThreadFixtureResponse(url, options);
      if (remoteThread) return remoteThread;
      if (url === 'http://test-api/workspace/ws-steering/activity' && !options.method) {
        return { ok: true, json: async () => ({ activity: [], turns: [runningTurn] }) };
      }
      if (url === queuePath && !options.method) {
        return { ok: true, json: async () => ({ paused: false, blocking_turn: runningTurn, items: [] }) };
      }
      if (url === queuePath && options.method === 'POST') {
        const body = JSON.parse(options.body);
        return { ok: true, status: 200, json: async () => queuedAdmission(body.client_message_id, body.message, body.candidate_ids) };
      }
      throw new Error(`Unexpected fetch: ${options.method || 'GET'} ${url}`);
    });

    const { result } = renderT09Runtime({
      workspaceId: 'ws-steering',
      apiBase: 'http://test-api',
    });

    await act(async () => {
      await result.current.onNewMessage({
        content: [{ type: 'text', text: 'Priorize prazo de entrega.' }],
        candidateIds: [3, 7],
      });
    });

    const admissionWrite = global.fetch.mock.calls.find(([url, options = {}]) => (
      url === queuePath && options.method === 'POST'
    ));
    expect(admissionWrite).toBeTruthy();
    const body = JSON.parse(admissionWrite[1].body);
    expect(body).toMatchObject({
      message: 'Priorize prazo de entrega.',
      candidate_ids: [3, 7],
      client_message_id: expect.stringMatching(/^user-/),
    });
    expect(body.idempotency_key).toBe(body.client_message_id);
    expect(global.fetch.mock.calls.some(([url]) => String(url).includes('/steering'))).toBe(false);
    expect(global.fetch.mock.calls.some(([url]) => String(url).endsWith('/chat/stream'))).toBe(false);
    await waitFor(() => expect(result.current.runtime.thread.composer.getState().queue).toEqual([
      expect.objectContaining({ prompt: 'Priorize prazo de entrega.' }),
    ]));
  });

  it('CANCEL tolerates readiness arriving after its immediate GET, and the next NORMAL drains B before C', async () => {
    const rootBodies = [];
    let queuePostCount = 0;
    let serverReady = false;
    global.fetch = vi.fn(async (url, options = {}) => {
      const remoteThread = remoteThreadFixtureResponse(url, options);
      if (remoteThread) return remoteThread;
      if (url === 'http://test-api/workspace/ws-steering/activity' && !options.method) {
        return {
          ok: true,
          json: async () => ({ activity: [], turns: [serverReady ? terminalTurn : runningTurn] }),
        };
      }
      if (url === queuePath && !options.method) {
        return {
          ok: true,
          json: async () => ({
            paused: !serverReady,
            blocking_turn: serverReady ? terminalTurn : runningTurn,
            items: [],
          }),
        };
      }
      if (url === queuePath && options.method === 'POST') {
        queuePostCount += 1;
        const body = JSON.parse(options.body);
        return { ok: true, status: 200, json: async () => queuedAdmission(body.client_message_id, body.message, body.candidate_ids) };
      }
      if (url === `http://test-api/workspace/ws-steering/turns/${runningTurn.id}/cancel` && options.method === 'POST') {
        return { ok: true, status: 202, json: async () => ({ status: 'cancel_requested' }) };
      }
      if (url === 'http://test-api/workspace/ws-steering/chat/stream' && options.method === 'POST') {
        const body = JSON.parse(options.body);
        rootBodies.push(body);
        return readyStream(`turn-${rootBodies.length}`, body.message);
      }
      if (url === 'http://test-api/workspace/ws-steering/chat' && options.method === 'PUT') {
        return { ok: true, status: 200 };
      }
      throw new Error(`Unexpected fetch: ${options.method || 'GET'} ${url}`);
    });

    const { result } = renderT09Runtime({
      workspaceId: 'ws-steering',
      apiBase: 'http://test-api',
    });

    await act(async () => { await result.current.onNewMessage('B'); });
    expect(queuePostCount).toBe(1);
    expect(rootBodies).toEqual([]);

    act(() => { result.current.runtime.thread.cancelRun(); });
    await waitFor(() => expect(global.fetch.mock.calls.some(([url, options = {}]) => (
      url === `http://test-api/workspace/ws-steering/turns/${runningTurn.id}/cancel` && options.method === 'POST'
    ))).toBe(true));
    await waitFor(() => expect(result.current.runtime.thread.composer.getState().queue).toEqual([
      expect.objectContaining({ prompt: 'B' }),
    ]));
    expect(rootBodies).toEqual([]);

    serverReady = true;
    await act(async () => { await result.current.onNewMessage('C'); });
    await waitFor(() => expect(rootBodies.map((body) => body.message)).toEqual(['B', 'C']));
    expect(queuePostCount).toBe(2);
    expect(global.fetch.mock.calls.some(([url]) => String(url).includes('/steering'))).toBe(false);
  });

  it('preserves B/C/D FIFO and client_message_id plus refs into eventual root dispatch', async () => {
    const rootBodies = [];
    global.fetch = vi.fn(async (url, options = {}) => {
      const remoteThread = remoteThreadFixtureResponse(url, options);
      if (remoteThread) return remoteThread;
      if (url === 'http://test-api/workspace/ws-steering/activity' && !options.method) {
        return { ok: true, json: async () => ({ activity: [], turns: [runningTurn] }) };
      }
      if (url === queuePath && !options.method) {
        return { ok: true, json: async () => ({ paused: false, blocking_turn: runningTurn, items: [] }) };
      }
      if (url === queuePath && options.method === 'POST') {
        const body = JSON.parse(options.body);
        return { ok: true, json: async () => queuedAdmission(body.client_message_id, body.message, body.candidate_ids) };
      }
      if (url === 'http://test-api/workspace/ws-steering/chat/stream' && options.method === 'POST') {
        const body = JSON.parse(options.body);
        rootBodies.push(body);
        return readyStream(`turn-fifo-${rootBodies.length}`, body.message);
      }
      if (url.endsWith('/chat') && options.method === 'PUT') return { ok: true };
      throw new Error(`Unexpected fetch: ${options.method || 'GET'} ${url}`);
    });

    const { result } = renderT09Runtime({ workspaceId: 'ws-steering', apiBase: 'http://test-api' });
    await act(async () => {
      await Promise.all([
        result.current.onNewMessage({ content: [{ type: 'text', text: 'B' }], candidateIds: [2] }),
        result.current.onNewMessage({ content: [{ type: 'text', text: 'C' }], candidateIds: [5] }),
        result.current.onNewMessage({ content: [{ type: 'text', text: 'D' }], candidateIds: [8, 13] }),
      ]);
    });
    expect(result.current.runtime.thread.composer.getState().queue.map((item) => item.prompt)).toEqual(['B', 'C', 'D']);

    act(() => {
      // Model A's server readiness without cancelling it; this is the sole falling edge.
      useWorkspaceStore.getState().updateThreadState('default', { turns: [{ ...runningTurn, outcome_status: 'completed', ready_for_next_run: true }] });
    });
    await act(async () => { await result.current.reconcileQueueReadiness?.('default'); });
    await waitFor(() => expect(rootBodies.map((body) => body.message)).toEqual(['B', 'C', 'D']));
    expect(rootBodies[0].candidate_ids).toEqual([2]);
    expect(rootBodies[1].candidate_ids).toEqual([5]);
    expect(rootBodies[2].candidate_ids).toEqual([8, 13]);
    expect(new Set(rootBodies.map((body) => body.client_message_id)).size).toBe(3);
  });

  it('rehydrates a paused durable B exactly once and only a later NORMAL C releases B before C', async () => {
    const pausedB = queuedAdmission('client-b', 'B reload', [8, 13], 'paused');
    const rootBodies = [];
    let recoveryReads = 0;
    global.fetch = vi.fn(async (url, options = {}) => {
      const remoteThread = remoteThreadFixtureResponse(url, options);
      if (remoteThread) return remoteThread;
      if (url === 'http://test-api/workspace/ws-steering/activity' && !options.method) {
        return { ok: true, json: async () => ({ activity: [], turns: [terminalTurn] }) };
      }
      if (url === queuePath && !options.method) {
        recoveryReads += 1;
        return {
          ok: true,
          json: async () => ({ paused: true, blocking_turn: terminalTurn, items: [pausedB] }),
        };
      }
      if (url === queuePath && options.method === 'POST') {
        const body = JSON.parse(options.body);
        return { ok: true, json: async () => queuedAdmission(body.client_message_id, body.message, body.candidate_ids) };
      }
      if (url === 'http://test-api/workspace/ws-steering/chat/stream' && options.method === 'POST') {
        const body = JSON.parse(options.body);
        rootBodies.push(body);
        return readyStream(`turn-reload-${rootBodies.length}`, body.message);
      }
      if (url.endsWith('/chat') && options.method === 'PUT') return { ok: true };
      throw new Error(`Unexpected fetch: ${options.method || 'GET'} ${url}`);
    });

    useWorkspaceStore.getState().updateThreadState('default', { turns: [terminalTurn] });
    const { result, rerender } = renderT09Runtime({ workspaceId: 'ws-steering', apiBase: 'http://test-api' });
    await waitFor(() => expect(result.current.runtime.thread.composer.getState().queue.map((item) => item.prompt)).toEqual(['B reload']));
    rerender();
    await new Promise((resolve) => setTimeout(resolve, 0));
    expect(result.current.runtime.thread.composer.getState().queue.map((item) => item.prompt)).toEqual(['B reload']);
    expect(rootBodies).toEqual([]);

    await act(async () => { await result.current.onNewMessage('C'); });
    await waitFor(() => expect(rootBodies.map((body) => body.message)).toEqual(['B reload', 'C']));
    expect(rootBodies[0]).toMatchObject({ client_message_id: 'client-b', candidate_ids: [8, 13] });
    expect(recoveryReads).toBeGreaterThan(0);
  });

  it('preserves backend FIFO when durable items come from different roots with overlapping sequences', async () => {
    const earlier = {
      ...queuedAdmission('client-c', 'C'),
      turn_id: 'root-A',
      sequence: 2,
      requested_at: '2026-11-26T10:00:00Z',
    };
    const later = {
      ...queuedAdmission('client-d', 'D'),
      turn_id: runningTurn.id,
      sequence: 1,
      requested_at: '2026-11-26T10:01:00Z',
    };
    global.fetch = vi.fn(async (url, options = {}) => {
      const remoteThread = remoteThreadFixtureResponse(url, options);
      if (remoteThread) return remoteThread;
      if (url === 'http://test-api/workspace/ws-steering/activity' && !options.method) {
        return { ok: true, json: async () => ({ activity: [], turns: [runningTurn] }) };
      }
      if (url === queuePath && !options.method) {
        return {
          ok: true,
          json: async () => ({ paused: false, blocking_turn: runningTurn, items: [earlier, later] }),
        };
      }
      throw new Error(`Unexpected fetch: ${options.method || 'GET'} ${url}`);
    });

    const { result } = renderT09Runtime({ workspaceId: 'ws-steering', apiBase: 'http://test-api' });
    await waitFor(() => expect(result.current.runtime.thread.composer.getState().queue).toHaveLength(2));
    expect(result.current.runtime.thread.composer.getState().queue.map((item) => item.prompt))
      .toEqual(['C', 'D']);
  });

  it('HITL answers /input without reactivating or draining a paused NORMAL queue', async () => {
    const checkpointTurn = { ...runningTurn, outcome_status: 'waiting_for_input' };
    const pausedB = queuedAdmission('client-b-hitl', 'B pausada', [], 'paused');
    global.fetch = vi.fn(async (url, options = {}) => {
      const remoteThread = remoteThreadFixtureResponse(url, options);
      if (remoteThread) return remoteThread;
      if (url === 'http://test-api/workspace/ws-steering/activity' && !options.method) {
        return { ok: true, json: async () => ({ activity: [], turns: [checkpointTurn] }) };
      }
      if (url === queuePath && !options.method) {
        return { ok: true, json: async () => ({ paused: true, blocking_turn: checkpointTurn, items: [pausedB] }) };
      }
      if (url === `http://test-api/workspace/ws-steering/turns/${runningTurn.id}/input` && options.method === 'POST') {
        return { ok: true, status: 200, json: async () => ({ status: 'accepted', turn_id: runningTurn.id }) };
      }
      throw new Error(`Unexpected fetch: ${options.method || 'GET'} ${url}`);
    });
    useWorkspaceStore.getState().updateThreadState('default', {
      turns: [checkpointTurn],
      checkpointData: { checkpoint_id: 'input-live', turn_id: runningTurn.id },
    });

    const { result } = renderT09Runtime({ workspaceId: 'ws-steering', apiBase: 'http://test-api' });
    await waitFor(() => expect(result.current.runtime.thread.composer.getState().queue.map((item) => item.prompt)).toEqual(['B pausada']));
    await act(async () => { await result.current.resumeCheckpoint('input-live', 'continuar'); });

    expect(global.fetch.mock.calls.some(([url, options = {}]) => url === queuePath && options.method === 'POST')).toBe(false);
    expect(global.fetch.mock.calls.some(([url]) => String(url).endsWith('/chat/stream'))).toBe(false);
    expect(result.current.runtime.thread.composer.getState().queue.map((item) => item.prompt)).toEqual(['B pausada']);
  });
});
