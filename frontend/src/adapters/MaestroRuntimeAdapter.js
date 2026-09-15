import { useState, useEffect, useRef, useCallback } from 'react';
import { useExternalStoreRuntime } from '@assistant-ui/react';
import { useWorkspaceStore } from '../store/workspaceStore';
import { API_BASE } from '../config/api';

const WELCOME_TEXT = 'Olá! Sou o **Agente Maestro**. Posso executar tarefas de pesquisa de mercado, varredura de editais PNCP e análise profunda de orçamentos (Art. 23). Como posso ajudar?';

const WELCOME_MESSAGE = {
  id: 'welcome',
  role: 'assistant',
  status: { type: 'complete' },
  content: [
    {
      type: 'text',
      text: WELCOME_TEXT
    }
  ],
  metadata: {
    unstable_state: null,
    unstable_annotations: [],
    unstable_data: [],
    custom: {},
    steps: []
  }
};

function isSyntheticWelcomeMessage(message) {
  if (!message || message.role !== 'assistant') return false;
  if (message.id === 'welcome') return true;
  const turnId = message.turn_id || message.metadata?.custom?.turn_id || null;
  return !turnId && !extractReasoningText(message.content) && extractUserText(message.content) === WELCOME_TEXT;
}

/**
 * Helper to normalize string content or AppendMessage content into plain text string.
 */
export function extractUserText(userContent) {
  if (typeof userContent === 'string') return userContent.trim();
  if (!userContent) return '';

  if (Array.isArray(userContent)) {
    return userContent
      .filter((part) => part.type === 'text')
      .map((part) => part.text)
      .join('\n')
      .trim();
  }

  if (Array.isArray(userContent?.content)) {
    return userContent.content
      .filter((part) => part.type === 'text')
      .map((part) => part.text)
      .join('\n')
      .trim();
  }

  if (userContent.text) return String(userContent.text).trim();
  return String(userContent).trim();
}

export function buildCheckpointInputPayload(checkpointId, response) {
  const payload = { checkpoint_id: checkpointId };
  if (response && typeof response === 'object') {
    if (Array.isArray(response.selectedOptionIds) && response.selectedOptionIds.length > 0) {
      payload.selected_option_ids = response.selectedOptionIds;
    }
    if (typeof response.freeformResponse === 'string') {
      payload.freeform_response = response.freeformResponse;
    }
    return payload;
  }
  payload.answer = typeof response === 'string' ? response : JSON.stringify(response);
  return payload;
}

export function extractReasoningText(content) {
  if (!Array.isArray(content)) return null;

  const reasoning = content
    .filter((part) => part?.type === 'reasoning' && typeof part.reasoning === 'string')
    .map((part) => part.reasoning)
    .join('\n')
    .trim();

  return reasoning || null;
}

export function serializeWorkspaceChatMessage(message) {
  const turnId = message.turn_id || message.metadata?.custom?.turn_id || null;
  const clientMessageId = message.metadata?.custom?.client_message_id || null;
  const deliveryState = message.metadata?.custom?.delivery_state || null;
  return {
    role: message.role,
    content: extractUserText(message.content),
    reasoning: message.role === 'assistant' ? extractReasoningText(message.content) : null,
    turn_id: turnId,
    ...(clientMessageId ? { client_message_id: clientMessageId } : {}),
    ...(deliveryState ? { delivery_state: deliveryState } : {}),
  };
}

export function createClientMessageId() {
  const randomId = globalThis.crypto?.randomUUID?.();
  return randomId ? `user-${randomId}` : `user-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
}

/**
 * Build the durable chat snapshot after a streamed turn.
 *
 * React/Zustand updates are asynchronous, so the store can still expose the
 * placeholder assistant message (or omit the just-added user message) when
 * the ReadableStream resolves.  Complete the snapshot from the stream's
 * authoritative accumulated text before sending it to the backend.
 */
export function completeWorkspaceChatSnapshot(messages, userMessage, assistantMessageId, text, reasoning = '', turnId = null) {
  const snapshot = Array.isArray(messages) ? [...messages] : [];
  const assistantIndex = snapshot.findIndex((message) => message.id === assistantMessageId);
  const currentAssistant = assistantIndex >= 0 ? snapshot[assistantIndex] : null;
  const resolvedTurnId = turnId || currentAssistant?.turn_id || currentAssistant?.metadata?.custom?.turn_id || null;
  const withTurn = (message) => !message || !resolvedTurnId
    ? message
    : {
        ...message,
        turn_id: resolvedTurnId,
        metadata: {
          ...(message.metadata || {}),
          custom: { ...(message.metadata?.custom || {}), turn_id: resolvedTurnId },
        },
      };
  if (userMessage && !snapshot.some((message) => message.id === userMessage.id)) {
    // Preserve the conversational order even when React has committed only
    // the assistant placeholder by the time the stream ends.
    snapshot.splice(assistantIndex >= 0 ? assistantIndex : snapshot.length, 0, withTurn(userMessage));
  } else if (userMessage && resolvedTurnId) {
    const userIndex = snapshot.findIndex((message) => message.id === userMessage.id);
    if (userIndex >= 0) snapshot[userIndex] = withTurn(snapshot[userIndex]);
  }

  const assistantContent = [];
  if (reasoning) assistantContent.push({ type: 'reasoning', reasoning });
  assistantContent.push({ type: 'text', text: text || '' });

  const completedAssistant = {
    id: assistantMessageId,
    role: 'assistant',
    status: { type: 'complete' },
    content: assistantContent,
    ...(resolvedTurnId ? { turn_id: resolvedTurnId } : {}),
    metadata: {
      unstable_state: null,
      unstable_annotations: [],
      unstable_data: [],
      custom: {
        ...(currentAssistant?.metadata?.custom || {}),
        ...(resolvedTurnId ? { turn_id: resolvedTurnId } : {}),
      },
      steps: [],
    },
  };
  const currentAssistantIndex = snapshot.findIndex((message) => message.id === assistantMessageId);
  if (currentAssistantIndex >= 0) snapshot[currentAssistantIndex] = { ...snapshot[currentAssistantIndex], ...completedAssistant };
  else snapshot.push(completedAssistant);
  return snapshot;
}

export function hydrateWorkspaceChatMessage(item, index) {
  const textParts = typeof item.content === 'string'
    ? [{ type: 'text', text: item.content }]
    : (Array.isArray(item.content)
        ? item.content
        : [{ type: 'text', text: String(item.content || '') }]);
  const reasoning = typeof item.reasoning === 'string' ? item.reasoning.trim() : '';
  const content = item.role === 'assistant' && reasoning
    ? [{ type: 'reasoning', reasoning }, ...textParts]
    : textParts;

  const turnId = safeActivityIdentifier(item.turn_id, 200);
  const clientMessageId = safeActivityIdentifier(item.client_message_id, 160);
  const deliveryState = safeActivityIdentifier(item.delivery_state, 40);
  const custom = {
    ...(turnId ? { turn_id: turnId } : {}),
    ...(clientMessageId ? { client_message_id: clientMessageId } : {}),
    ...(deliveryState ? { delivery_state: deliveryState } : {}),
  };
  return {
    id: clientMessageId || String(item.id || `msg-${index}-${Date.now()}`),
    role: item.role,
    status: { type: 'complete' },
    content,
    ...(turnId ? { turn_id: turnId } : {}),
    metadata: item.role === 'user'
      ? { custom }
      : {
          unstable_state: null,
          unstable_annotations: [],
          unstable_data: [],
          custom,
          steps: [],
        },
  };
}

export function hydrateWorkspaceChatHistory(items) {
  const durableItems = items.filter((item) => !isSyntheticWelcomeMessage(item));
  const messages = durableItems.map(hydrateWorkspaceChatMessage);
  const thoughts = durableItems.flatMap((item, index) => {
    const reasoning = typeof item.reasoning === 'string' ? item.reasoning.trim() : '';
    if (item.role !== 'assistant' || !reasoning) return [];

    return [{
      id: `persisted-reasoning-${item.id || index}`,
      text: reasoning,
    }];
  });

  return { messages, thoughts };
}

const SAFE_ACTIVITY_TYPES = new Set([
  'turn',
  'reasoning',
  'tool',
  'progress',
  'checkpoint',
  'artifact',
  'message',
  'error',
  'steering',
]);

const SAFE_TURN_STATUSES = new Set([
  'queued',
  'running',
  'completed',
  'failed',
  'stopped',
  'cancelled',
  'awaiting_input',
  'waiting_for_input',
]);

function safeActivityIdentifier(value, maxLength = 120) {
  if (typeof value !== 'string' || value.length === 0 || value.length > maxLength) return undefined;
  return /^[a-zA-Z0-9_.:-]+$/.test(value) ? value : undefined;
}

function safeActivityMetadata(metadata) {
  if (!metadata || typeof metadata !== 'object' || Array.isArray(metadata)) return {};
  const safe = {};
  const checkpointId = safeActivityIdentifier(metadata.checkpoint_id, 200);
  if (checkpointId) safe.checkpoint_id = checkpointId;
  const steeringId = safeActivityIdentifier(metadata.steering_id, 160);
  if (steeringId) safe.steering_id = steeringId;
  if (Array.isArray(metadata.options)) {
    const options = metadata.options.slice(0, 20).map((option) => {
      if (typeof option === 'string') {
        const label = option.trim().slice(0, 200);
        return label ? { id: label, label } : null;
      }
      if (!option || typeof option !== 'object' || Array.isArray(option)) return null;
      const id = safeActivityIdentifier(option.id || option.value, 120);
      const label = typeof option.label === 'string' && option.label.trim()
        ? option.label.trim().slice(0, 200)
        : null;
      return id && label ? { id, label } : null;
    }).filter(Boolean);
    if (options.length > 0) safe.options = options;
  }
  const toolName = safeActivityIdentifier(metadata.tool_name);
  if (toolName) safe.tool_name = toolName;
  const step = safeActivityIdentifier(metadata.step);
  if (step) safe.step = step;
  const status = safeActivityIdentifier(metadata.status);
  if (status) safe.status = status;
  const trajectoryAttribution = safeActivityIdentifier(metadata.trajectory_attribution, 40);
  if (trajectoryAttribution === 'verified' || trajectoryAttribution === 'unverified') {
    safe.trajectory_attribution = trajectoryAttribution;
  }
  for (const key of ['current', 'total', 'completed', 'count']) {
    if (Number.isInteger(metadata[key]) && metadata[key] >= 0 && metadata[key] <= 1000000) {
      safe[key] = metadata[key];
    }
  }
  return safe;
}

function safeActivitySummary(eventType, status, metadata, suppliedSummary) {
  const tool = metadata.tool_name || 'ferramenta';
  if (eventType === 'turn') return status === 'running' ? 'Turn iniciado.' : 'Turn atualizado.';
  if (eventType === 'reasoning') return 'O agente atualizou o raciocínio.';
  if (eventType === 'tool') return `${tool} ${status === 'started' ? 'em execução.' : status === 'failed' ? 'falhou.' : 'concluída.'}`;
  if (eventType === 'progress') return `Etapa ${metadata.step || 'pipeline'}: ${metadata.status || status || 'progress'}.`;
  if (eventType === 'checkpoint') {
    return typeof suppliedSummary === 'string' && suppliedSummary.trim()
      ? suppliedSummary.trim().slice(0, 1000)
      : 'O agente aguarda uma decisão.';
  }
  if (eventType === 'error') return 'A execução encontrou um erro.';
  if (eventType === 'artifact') return 'Um resultado estruturado está disponível.';
  if (eventType === 'steering') {
    if (status === 'applied') return 'Orientação aplicada.';
    if (status === 'successor') return 'Orientação reservada para o próximo turno.';
    return 'Orientação recebida.';
  }
  return 'Resposta atualizada.';
}

/** Hydrate safe lifecycle envelopes returned alongside activity rows. */
export function hydrateWorkspaceTurns(items) {
  return (Array.isArray(items) ? items : [])
    .filter((item) => item && safeActivityIdentifier(item.id, 200))
    .map((item) => {
      const turn = {
        id: safeActivityIdentifier(item.id, 200),
        workspace_id: safeActivityIdentifier(item.workspace_id, 200),
        conversation_id: safeActivityIdentifier(item.conversation_id, 200),
        outcome_status: SAFE_TURN_STATUSES.has(item.outcome_status)
          ? item.outcome_status
          : 'failed',
        started_at: item.started_at || null,
        completed_at: item.completed_at || null,
      };
      const trajectoryId = safeActivityIdentifier(
        item.trajectory_id || (item.trajectory_kind === 'child' ? item.subagent_id : null),
      );
      const parentTurnId = safeActivityIdentifier(item.parent_turn_id, 200);
      const trajectoryKind = safeActivityIdentifier(item.trajectory_kind, 40);
      const trajectoryLabel = typeof item.trajectory_label === 'string'
        ? item.trajectory_label.trim().slice(0, 120) || undefined
        : undefined;
      if (trajectoryId) turn.trajectory_id = trajectoryId;
      if (parentTurnId) turn.parent_turn_id = parentTurnId;
      if (trajectoryKind === 'main' || trajectoryKind === 'child') turn.trajectory_kind = trajectoryKind;
      if (trajectoryLabel) turn.trajectory_label = trajectoryLabel;
      return turn;
    });
}

/** Hydrate the backend's allow-listed per-turn activity projection. */
export function hydrateWorkspaceTurnActivity(items) {
  const activity = (Array.isArray(items) ? items : [])
    .filter((item) => item && SAFE_ACTIVITY_TYPES.has(item.event_type))
    .map((item, index) => {
      const eventType = item.event_type;
      const status = safeActivityIdentifier(item.status, 40) || 'updated';
      const metadata = safeActivityMetadata(item.metadata);
      const hydratedItem = {
        id: String(item.id || `activity-${index}`),
        workspace_id: safeActivityIdentifier(item.workspace_id, 200),
        conversation_id: safeActivityIdentifier(item.conversation_id, 200),
        turn_id: safeActivityIdentifier(item.turn_id, 200),
        sequence: Number.isInteger(item.sequence) ? item.sequence : index,
        event_type: eventType,
        status,
        step_id: safeActivityIdentifier(item.step_id, 180)
          || (eventType === 'tool' && metadata.tool_name ? `tool:${metadata.tool_name}` : `${eventType}:${index}`),
        summary: safeActivitySummary(eventType, status, metadata, item.summary),
        subagent_id: safeActivityIdentifier(item.subagent_id),
        metadata,
        created_at: item.created_at || null,
        updated_at: item.updated_at || item.created_at || null,
      };
      const trajectoryAttribution = item.trajectory_attribution
        || metadata.trajectory_attribution;
      if (trajectoryAttribution === 'verified' || trajectoryAttribution === 'unverified') {
        hydratedItem.trajectory_attribution = trajectoryAttribution;
      }
      const trajectoryId = safeActivityIdentifier(
        item.trajectory_id || (item.trajectory_kind === 'child' ? item.subagent_id : null),
      );
      const parentTurnId = safeActivityIdentifier(item.parent_turn_id, 200);
      const trajectoryKind = safeActivityIdentifier(item.trajectory_kind, 40);
      const trajectoryLabel = typeof item.trajectory_label === 'string'
        ? item.trajectory_label.trim().slice(0, 120) || undefined
        : undefined;
      if (trajectoryId) hydratedItem.trajectory_id = trajectoryId;
      if (parentTurnId) hydratedItem.parent_turn_id = parentTurnId;
      if (trajectoryKind) hydratedItem.trajectory_kind = trajectoryKind;
      if (trajectoryLabel) hydratedItem.trajectory_label = trajectoryLabel;
      return hydratedItem;
    });

  const thoughts = activity
    .filter((item) => item.event_type === 'reasoning')
    .map((item) => ({
      id: `activity-${item.id}`,
      text: item.summary,
      timestamp: item.created_at,
      subagent_id: item.trajectory_kind === 'child'
        && item.trajectory_attribution === 'verified'
        ? item.trajectory_id
        : item.subagent_id,
      ...(item.trajectory_id ? { trajectory_id: item.trajectory_id } : {}),
      ...(item.parent_turn_id ? { parent_turn_id: item.parent_turn_id } : {}),
      ...(item.trajectory_kind ? { trajectory_kind: item.trajectory_kind } : {}),
      ...(item.trajectory_label ? { trajectory_label: item.trajectory_label } : {}),
    }));

  return { activity, thoughts };
}

/** Project an incoming SSE event through the same client-side allow-list. */
export function projectLiveTurnActivity(eventType, data = {}, index = 0) {
  if (!data || typeof data !== 'object' || Array.isArray(data)) data = {};
  const typeMap = {
    thought: 'reasoning',
    raciocinio: 'reasoning',
    tool_call: 'tool',
    tool_result: 'tool',
    pipeline_step: 'progress',
    checkpoint: 'checkpoint',
    artifact: 'artifact',
    steering: 'steering',
    message: 'message',
    error: 'error',
    erro: 'error',
    concluido: 'turn',
  };
  const eventTypeValue = typeMap[eventType] || 'message';
  const status = eventType === 'tool_call'
    ? 'started'
    : eventType === 'tool_result'
      ? (data.status === 'error' || data.error ? 'failed' : 'completed')
      : eventType === 'checkpoint'
        ? 'awaiting_input'
        : eventType === 'error' || eventType === 'erro'
          ? 'failed'
          : eventType === 'concluido'
            ? 'completed'
            : (data.status || 'updated');
  const hydrated = hydrateWorkspaceTurnActivity([{
    id: data.activity_id || `live-${Date.now()}-${index}`,
    turn_id: data.turn_id,
    sequence: index,
    step_id: data.step_id,
    event_type: eventTypeValue,
    status,
    summary: data.pergunta || data.mensagem,
    metadata: {
      tool_name: data.tool_name || data.name || data.tool,
      checkpoint_id: data.checkpoint_id,
      steering_id: data.steering_id,
      options: data.opcoes || data.options,
      step: data.step,
      status: data.status,
      current: data.current,
      total: data.total,
      completed: data.completed,
      count: data.count,
    },
    subagent_id: data.subagent_id,
    ...(data.trajectory_id ? { trajectory_id: data.trajectory_id } : {}),
    ...(data.parent_turn_id ? { parent_turn_id: data.parent_turn_id } : {}),
    ...(data.trajectory_kind ? { trajectory_kind: data.trajectory_kind } : {}),
    ...(data.trajectory_label ? { trajectory_label: data.trajectory_label } : {}),
    ...(data.trajectory_attribution
      ? { trajectory_attribution: data.trajectory_attribution }
      : {}),
    created_at: data.created_at || new Date().toISOString(),
  }]);
  return hydrated.activity[0] || null;
}

/**
 * Helper to determine if a message prompt requests deep document scanning vs conversational Q&A.
 */
export function isDeepAnalysisIntent(userText) {
  if (!userText || typeof userText !== 'string') return false;
  const textLower = userText.toLowerCase();

  const scanKeywords = [
    'varredura',
    'varrer',
    'analisar documentos',
    'analisar documento',
    'analisar edital',
    'analisar editais',
    'analisar pdf',
    'analisar pdfs',
    'análise profunda',
    'analise profunda',
    'executar varredura',
    'iniciar varredura',
    'iniciar análise',
    'iniciar analise',
    'scan',
    'pesquisa completa'
  ];

  return scanKeywords.some((keyword) => textLower.includes(keyword));
}

/**
 * The default conversation is addressed by the legacy chat route.  A named
 * conversation is already persisted by the conversation-creation endpoint,
 * so its durable public id is safe to send to stream, activity, and resume
 * endpoints.
 */
export function resolveDurableConversationId(threads, threadId) {
  if (!threadId || threadId === 'default') return null;
  return (Array.isArray(threads) ? threads : []).some((thread) => thread?.id === threadId)
    ? threadId
    : null;
}

export function findLiveTurnId(threads, threadId) {
  const thread = (Array.isArray(threads) ? threads : [])
    .find((candidate) => candidate?.id === threadId);
  return thread?.turns?.find((turn) => (
    ['running', 'awaiting_input', 'waiting_for_input'].includes(turn?.outcome_status)
  ))?.id || null;
}

/**
 * Incrementally parse SSE frames from a fetch ReadableStream.
 * EventSourceResponse uses CRLF, and arbitrary stream chunks can split an
 * event between its `event:`, `data:`, and terminating blank lines.
 */
export function createSSEEventParser(onEvent) {
  let buffer = '';
  let eventType = 'message';
  let eventData = '';

  const processLine = (rawLine) => {
    const line = rawLine.endsWith('\r') ? rawLine.slice(0, -1) : rawLine;

    if (line.startsWith('event:')) {
      eventType = line.slice(6).trim() || 'message';
    } else if (line.startsWith('data:')) {
      const data = line.slice(5).trim();
      eventData = eventData ? `${eventData}\n${data}` : data;
    } else if (line === '' && eventData) {
      onEvent({ eventType, eventData });
      eventType = 'message';
      eventData = '';
    }
  };

  return {
    push(chunk) {
      buffer += chunk;
      const lines = buffer.split('\n');
      buffer = lines.pop() || '';
      lines.forEach(processLine);
    },
  };
}

/**
 * Adapt a fetch response carrying SSE data to the EventSource-like interface
 * consumed by the shared stream event handlers below. This lets POST-based
 * checkpoint resume use its already-leased response without opening a second
 * GET stream for the same AGY turn.
 */
export function createFetchSSEEventSource(responsePromise) {
  const source = new EventTarget();
  let reader = null;
  let closed = false;

  source.close = () => {
    closed = true;
    if (reader) void Promise.resolve(reader.cancel()).catch(() => {});
  };

  source.start = async () => {
    try {
      const response = await responsePromise;
      if (!response.ok || !response.body?.getReader) {
        throw new Error(`SSE response error HTTP ${response.status}`);
      }

      reader = response.body.getReader();
      const decoder = new TextDecoder();
      const parser = createSSEEventParser(({ eventType, eventData }) => {
        source.dispatchEvent(new MessageEvent(eventType, { data: eventData }));
      });

      while (!closed) {
        const { value, done } = await reader.read();
        if (done) break;
        parser.push(decoder.decode(value, { stream: true }));
      }

      // EventSource signals a terminal connection through onerror. Mirror
      // that behavior for a fetch-backed stream that ends without concluido.
      if (!closed) source.dispatchEvent(new Event('error'));
    } catch (error) {
      if (!closed) source.dispatchEvent(new ErrorEvent('error', { error, message: error.message }));
    }
  };

  return source;
}

/**
 * Normalize the visible text field emitted by the backend and legacy SSE
 * payloads. AGY events use `text`; older OpenAI-shaped events use `content`.
 */
export function extractChatEventText(data) {
  if (!data || typeof data !== 'object') return '';
  if (typeof data.text === 'string') return data.text;
  return typeof data.content === 'string' ? data.content : '';
}

/** Normalize reasoning/thought text across backend and legacy payloads. */
export function extractChatEventReasoning(data) {
  return extractChatEventText(data);
}

export function resolveCompletedChatText(accumulatedText, completedContent) {
  return accumulatedText || (typeof completedContent === 'string' ? completedContent : '');
}

/**
 * Helper to emit client tool call DOM events for local UI interactions.
 */
function emitClientToolCall(toolName, args, workspaceId) {
  if (typeof window === 'undefined') return;

  const detail = { toolName, args, workspaceId, timestamp: Date.now() };

  window.dispatchEvent(new CustomEvent('maestro:client_tool_call', { detail }));

  if (toolName === 'destacar_candidato') {
    window.dispatchEvent(new CustomEvent('maestro:destacar_candidato', { detail: args }));
  } else if (toolName === 'salvar_analise') {
    window.dispatchEvent(new CustomEvent('maestro:candidato_analisado', { detail: args }));
  } else if (toolName === 'filtrar_lista') {
    window.dispatchEvent(new CustomEvent('maestro:filtrar_lista', { detail: args }));
  } else if (toolName === 'rolar_para_card') {
    window.dispatchEvent(new CustomEvent('maestro:rolar_para_card', { detail: args }));
  } else {
    window.dispatchEvent(new CustomEvent(`maestro:${toolName}`, { detail: args }));
  }
}

/**
 * useMaestroRuntimeAdapter
 * A custom React hook that adapts the Maestro backend SSE stream and state to the @assistant-ui/react runtime.
 * Resolves Issue #52 (SSE Token Streaming) and Issue #80 (Multi-Thread Workspace Architecture).
 *
 * @param {Object} props
 * @param {string} props.workspaceId - The current active workspace ID
 * @param {string} [props.apiBase] - The base URL for the API
 * @returns {Object} { messages, thoughts, isRunning, ... }
 */
export function useMaestroRuntimeAdapter({ workspaceId, apiBase = API_BASE }) {
  const activeThreadId = useWorkspaceStore(state => state.activeThreadId);
  const activeThread = useWorkspaceStore(state => state.threads.find(t => t.id === activeThreadId));
  const updateThreadState = useWorkspaceStore(state => state.updateThreadState);
  
  const messages = (activeThread?.messages?.length > 0) ? activeThread.messages : [WELCOME_MESSAGE];
  const activity = activeThread?.activity || [];
  const thoughts = activeThread?.thoughts || [];
  const turns = activeThread?.turns || [];
  const activeTurn = turns.length > 0 ? turns[turns.length - 1] : null;
  const activeCheckpoint = activeThread?.checkpointData || null;
  const sdkConversationId = activeThread?.sdkConversationId || null;

  const [isRunning, setIsRunning] = useState(false);
  const [activeStreamTurnId, setActiveStreamTurnId] = useState(null);
  const [sendError, setSendError] = useState(null);
  const [successorRecoveryTick, setSuccessorRecoveryTick] = useState(0);
  const eventSourceRef = useRef(null);
  const regularAbortControllerRef = useRef(null);
  const regularStreamsRef = useRef(new Map());
  const activeStreamThreadIdRef = useRef(null);
  const activeStreamTurnIdRef = useRef(null);
  const resumedSuccessorsRef = useRef(new Set());
  const recoveringSuccessorsRef = useRef(new Set());
  const successorRetryTimersRef = useRef(new Map());
  const successorRecoveryFailuresRef = useRef(new Map());

  useEffect(() => {
    setSendError(null);
  }, [workspaceId]);

  const setActiveStreamTurn = useCallback((turnId) => {
    const nextTurnId = turnId || null;
    activeStreamTurnIdRef.current = nextTurnId;
    setActiveStreamTurnId(nextTurnId);
  }, []);

  const updateThreadMessages = useCallback((targetThreadId, updater) => {
    if (!targetThreadId) return;
    const currentMsgs = useWorkspaceStore.getState().threads.find(t => t.id === targetThreadId)?.messages || [WELCOME_MESSAGE];
    const nextMsgs = typeof updater === 'function' ? updater(currentMsgs) : updater;
    updateThreadState(targetThreadId, { messages: nextMsgs });
  }, [updateThreadState]);

  const updateThreadThoughts = useCallback((targetThreadId, updater) => {
    if (!targetThreadId) return;
    const currentThoughts = useWorkspaceStore.getState().threads.find(t => t.id === targetThreadId)?.thoughts || [];
    const nextThoughts = typeof updater === 'function' ? updater(currentThoughts) : updater;
    updateThreadState(targetThreadId, { thoughts: nextThoughts });
  }, [updateThreadState]);

  const updateThreadActivity = useCallback((targetThreadId, updater) => {
    if (!targetThreadId) return;
    const currentActivity = useWorkspaceStore.getState().threads.find(t => t.id === targetThreadId)?.activity || [];
    const nextActivity = typeof updater === 'function' ? updater(currentActivity) : updater;
    const projectedActivity = hydrateWorkspaceTurnActivity(nextActivity).activity;
    const byStep = new Map();
    projectedActivity.forEach((item) => {
      const key = `${item.turn_id || item.id}:${item.trajectory_id || 'main'}:${item.step_id}`;
      byStep.set(key, item);
    });
    const safeActivity = Array.from(byStep.values()).sort((left, right) => {
      const leftTime = left.created_at ? Date.parse(left.created_at) : 0;
      const rightTime = right.created_at ? Date.parse(right.created_at) : 0;
      if (leftTime !== rightTime && Number.isFinite(leftTime) && Number.isFinite(rightTime)) {
        return leftTime - rightTime;
      }
      return (left.sequence ?? 0) - (right.sequence ?? 0);
    });
    const nextThoughts = safeActivity
      .filter((item) => item.event_type === 'reasoning')
      .map((item) => ({
        id: `activity-${item.id}`,
        text: item.summary,
        timestamp: item.created_at,
        subagent_id: item.trajectory_kind === 'child'
          && item.trajectory_attribution === 'verified'
          ? item.trajectory_id
          : item.subagent_id,
        ...(item.trajectory_id ? { trajectory_id: item.trajectory_id } : {}),
        ...(item.parent_turn_id ? { parent_turn_id: item.parent_turn_id } : {}),
        ...(item.trajectory_kind ? { trajectory_kind: item.trajectory_kind } : {}),
        ...(item.trajectory_label ? { trajectory_label: item.trajectory_label } : {}),
      }));
    const currentTurns = useWorkspaceStore.getState().threads.find(t => t.id === targetThreadId)?.turns || [];
    const turnsById = new Map(hydrateWorkspaceTurns(currentTurns).map((turn) => [turn.id, turn]));
    safeActivity.forEach((item) => {
      if (!item.turn_id) return;
      const current = turnsById.get(item.turn_id) || {
        id: item.turn_id,
        workspace_id: item.workspace_id,
        conversation_id: item.conversation_id,
        started_at: item.created_at || new Date().toISOString(),
        completed_at: null,
        outcome_status: 'running',
      };
      const step = item.metadata?.step;
      let outcomeStatus = current.outcome_status;
      if (item.status === 'awaiting_input') outcomeStatus = 'awaiting_input';
      if (item.event_type === 'error' || item.status === 'failed') outcomeStatus = 'failed';
      if (item.status === 'cancelled' || item.status === 'stopped') outcomeStatus = 'stopped';
      if (step === 'agent_run' && item.status === 'completed') outcomeStatus = 'completed';
      turnsById.set(item.turn_id, {
        ...current,
        workspace_id: item.workspace_id || current.workspace_id,
        conversation_id: item.conversation_id || current.conversation_id,
        ...(item.trajectory_id ? { trajectory_id: item.trajectory_id } : {}),
        ...(item.parent_turn_id ? { parent_turn_id: item.parent_turn_id } : {}),
        ...(item.trajectory_kind ? { trajectory_kind: item.trajectory_kind } : {}),
        ...(item.trajectory_label ? { trajectory_label: item.trajectory_label } : {}),
        completed_at: ['completed', 'failed', 'stopped', 'cancelled'].includes(outcomeStatus)
          ? (current.completed_at || item.created_at || new Date().toISOString())
          : null,
        outcome_status: outcomeStatus,
      });
    });
    const latestTurn = Array.from(turnsById.values()).at(-1);
    const analysisStatus = ['awaiting_input', 'waiting_for_input'].includes(latestTurn?.outcome_status)
      ? 'checkpoint'
      : latestTurn?.outcome_status === 'completed'
        ? 'concluido'
        : latestTurn?.outcome_status === 'failed'
          ? 'erro'
          : latestTurn?.outcome_status === 'cancelled' || latestTurn?.outcome_status === 'stopped'
            ? 'parado'
            : undefined;
    updateThreadState(targetThreadId, {
      activity: safeActivity,
      thoughts: nextThoughts,
      turns: Array.from(turnsById.values()),
      ...(analysisStatus ? { analysisStatus } : {}),
    });
  }, [updateThreadState]);

  const appendLiveActivity = useCallback((targetThreadId, eventType, data, index = 0) => {
    const item = projectLiveTurnActivity(eventType, data, index);
    if (!item) return;
    updateThreadActivity(targetThreadId, (prev) => [...prev, item]);
  }, [updateThreadActivity]);

  const setMessages = useCallback((updater) => {
    updateThreadMessages(useWorkspaceStore.getState().activeThreadId, updater);
  }, [updateThreadMessages]);

  const setThoughts = useCallback((updater) => {
    updateThreadThoughts(useWorkspaceStore.getState().activeThreadId, updater);
  }, [updateThreadThoughts]);

  const setSdkConversationId = useCallback((id) => {
    const tid = useWorkspaceStore.getState().activeThreadId;
    if (tid) updateThreadState(tid, { sdkConversationId: id });
  }, [updateThreadState]);

  const setActiveCheckpoint = useCallback((data) => {
    const tid = useWorkspaceStore.getState().activeThreadId;
    if (tid) updateThreadState(tid, {
      checkpointData: data,
      ...(data ? { analysisStatus: 'checkpoint' } : { analysisStatus: 'analisando' }),
    });
  }, [updateThreadState]);

  const stopStream = useCallback((options = {}) => {
    const preserveTurnContext = options?.preserveTurnContext === true;
    if (eventSourceRef.current) {
      eventSourceRef.current.close();
      eventSourceRef.current = null;
    }
    if (regularAbortControllerRef.current) {
      const activeRegularContext = regularStreamsRef.current.get(workspaceId);
      if (activeRegularContext?.controller === regularAbortControllerRef.current) {
        regularStreamsRef.current.delete(workspaceId);
      }
      regularAbortControllerRef.current.abort();
      regularAbortControllerRef.current = null;
    }
    setIsRunning(false);

    // Ensure running assistant messages are marked complete in the streaming thread
    const targetTid = activeStreamThreadIdRef.current || useWorkspaceStore.getState().activeThreadId;
    if (targetTid) {
      updateThreadMessages(targetTid, (prev) =>
        prev.map((msg) =>
          msg.status?.type === 'in_progress' ? { ...msg, status: { type: 'complete' } } : msg
        )
      );
    }
    if (!preserveTurnContext) {
      activeStreamThreadIdRef.current = null;
      setActiveStreamTurn(null);
    }
  }, [workspaceId, setActiveStreamTurn, updateThreadMessages]);

  const cancelTurn = useCallback(async () => {
    if (!workspaceId) return false;
    const targetThreadId = activeStreamThreadIdRef.current || useWorkspaceStore.getState().activeThreadId;
    const thread = useWorkspaceStore.getState().threads.find(t => t.id === targetThreadId);
    let turnId = activeStreamTurnIdRef.current || thread?.turns?.find((turn) => ['running', 'awaiting_input', 'waiting_for_input'].includes(turn.outcome_status))?.id;
    // The first SSE frame may not have arrived yet. Resolve the durable live
    // turn before falling back to a local stream close, so an immediate click
    // still records the server-side stopped outcome.
    if (!turnId) {
      try {
        const conversationQuery = targetThreadId && targetThreadId !== 'default'
          ? `?conversation_id=${encodeURIComponent(targetThreadId)}`
          : '';
        const activityResponse = await fetch(
          `${apiBase}/workspace/${workspaceId}/activity${conversationQuery}`
        );
        if (activityResponse.ok) {
          const activityData = await activityResponse.json();
          turnId = hydrateWorkspaceTurns(activityData?.turns)
            .find((turn) => ['running', 'awaiting_input', 'waiting_for_input'].includes(turn.outcome_status))?.id;
        }
      } catch (error) {
        console.warn('Aviso ao localizar turno ativo do workspace:', error);
      }
    }
    if (!turnId) {
      stopStream();
      return false;
    }

    // Freeze the browser-visible snapshot before waiting on the server-side
    // cancellation. Otherwise chunks received during the POST latency keep
    // extending an answer the user has already interrupted. Keep the turn
    // refs until the stream finally block persists this exact snapshot.
    stopStream({ preserveTurnContext: true });

    let cancelResponse = null;
    try {
      const response = await fetch(`${apiBase}/workspace/${workspaceId}/turns/${turnId}/cancel`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
      });
      cancelResponse = response;
      if (!response.ok && response.status !== 409) {
        throw new Error(`Turn cancellation failed HTTP ${response.status}`);
      }
    } catch (error) {
      console.warn('Aviso ao cancelar turno do workspace:', error);
      return false;
    }

    if (cancelResponse?.status === 409) {
      try {
        const conversationQuery = targetThreadId && targetThreadId !== 'default'
          ? `?conversation_id=${encodeURIComponent(targetThreadId)}`
          : '';
        const activityResponse = await fetch(
          `${apiBase}/workspace/${workspaceId}/activity${conversationQuery}`
        );
        if (!activityResponse.ok) {
          console.warn(`Aviso ao reconciliar cancelamento do workspace: HTTP ${activityResponse.status}`);
          return false;
        }
        const activityData = await activityResponse.json();
        const hydrated = hydrateWorkspaceTurnActivity(activityData?.activity);
        const hydratedTurns = hydrateWorkspaceTurns(activityData?.turns);
        const reconciledTurn = hydratedTurns.find((turn) => turn.id === turnId);
        if (!reconciledTurn) return false;

        const reconciledStatus = reconciledTurn.outcome_status;
        const analysisStatus = ['stopped', 'cancelled'].includes(reconciledStatus)
          ? 'parado'
          : reconciledStatus === 'completed'
            ? 'concluido'
            : reconciledStatus === 'failed'
              ? 'erro'
              : ['awaiting_input', 'waiting_for_input'].includes(reconciledStatus)
                ? 'checkpoint'
                : 'analisando';
        updateThreadState(targetThreadId, {
          ...hydrated,
          turns: hydratedTurns,
          analysisStatus,
          ...(['stopped', 'cancelled', 'completed', 'failed'].includes(reconciledStatus)
            ? { checkpointData: null }
            : {}),
        });

        if (!['stopped', 'cancelled'].includes(reconciledStatus)) {
          return false;
        }
        activeStreamThreadIdRef.current = null;
        setActiveStreamTurn(null);
        return true;
      } catch (error) {
        console.warn('Aviso ao reconciliar cancelamento do workspace:', error);
        return false;
      }
    }

    appendLiveActivity(targetThreadId, 'pipeline_step', {
      turn_id: turnId,
      step_id: 'turn',
      status: 'stopped',
      step: 'turn',
      created_at: new Date().toISOString(),
    });
    if (targetThreadId) {
      updateThreadState(targetThreadId, { analysisStatus: 'parado', checkpointData: null });
    }
    return true;
  }, [workspaceId, apiBase, appendLiveActivity, setActiveStreamTurn, stopStream, updateThreadState]);

  // A regular chat stream belongs to its workspace. Navigating to another
  // workspace detaches the local UI ownership but does not cancel the remote
  // turn; returning reattaches to the same in-flight snapshot.
  useEffect(() => {
    const context = regularStreamsRef.current.get(workspaceId);
    if (context) {
      regularAbortControllerRef.current = context.controller;
      activeStreamThreadIdRef.current = context.threadId;
      setActiveStreamTurn(context.turnId || null);
      setIsRunning(true);
      if (context.messages?.length && context.threadId) {
        updateThreadMessages(context.threadId, context.messages);
      }
    } else {
      regularAbortControllerRef.current = null;
      activeStreamThreadIdRef.current = null;
      setActiveStreamTurn(null);
      setIsRunning(false);
    }

    return () => {
      const activeContext = regularStreamsRef.current.get(workspaceId);
      if (activeContext?.controller === regularAbortControllerRef.current) {
        regularAbortControllerRef.current = null;
        activeStreamThreadIdRef.current = null;
        setActiveStreamTurn(null);
      }
    };
  }, [workspaceId, setActiveStreamTurn, updateThreadMessages]);

  useEffect(() => () => {
    for (const context of regularStreamsRef.current.values()) {
      context.controller?.abort();
    }
    regularStreamsRef.current.clear();
    for (const timer of successorRetryTimersRef.current.values()) {
      clearTimeout(timer);
    }
    successorRetryTimersRef.current.clear();
  }, []);

  const saveChatHistory = useCallback(
    async (
      msgsToSave,
      targetThreadId = useWorkspaceStore.getState().activeThreadId,
      sdkConversationIdOverride = null,
    ) => {
      const currentTid = targetThreadId;
      if (!workspaceId || !msgsToSave || msgsToSave.length === 0) return;
      if (!currentTid) return;

      const formattedMessages = msgsToSave
        .filter((message) => !isSyntheticWelcomeMessage(message))
        .map(serializeWorkspaceChatMessage);

      try {
        const storeState = useWorkspaceStore.getState();
        const currentThread = storeState.conversationsLoadedForWorkspace === workspaceId
          ? storeState.threads.find(t => t.id === currentTid)
          : null;
        const chatUrl = currentTid === 'default'
          ? `${apiBase}/workspace/${workspaceId}/chat`
          : `${apiBase}/workspace/${workspaceId}/conversations/${currentTid}/chat`;
        await fetch(chatUrl, {
          method: 'PUT',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            messages: formattedMessages,
            sdk_conversation_id: sdkConversationIdOverride || currentThread?.sdkConversationId || sdkConversationId,
            conversation_id: currentTid,
          })
        });
      } catch (err) {
        console.warn('Aviso ao salvar histórico de chat:', err);
      }
    },
    [workspaceId, apiBase, sdkConversationId]
  );

  // Load the selected conversation's server-backed history after switching.
  useEffect(() => {
    if (!workspaceId) return;
    if (!activeThreadId) return;

    const selectedThread = useWorkspaceStore.getState().threads.find(t => t.id === activeThreadId);
    if (!selectedThread) return;
    if (selectedThread.messages && selectedThread.messages.length > 0 && selectedThread.messages[0] !== WELCOME_MESSAGE) {
      // History already loaded into state, preserve it
      return;
    }

    let isMounted = true;
    const historyUrl = activeThreadId === 'default'
      ? `${apiBase}/workspace/${workspaceId}/chat`
      : `${apiBase}/workspace/${workspaceId}/conversations/${activeThreadId}/chat`;
    fetch(historyUrl)
      .then((res) => {
        if (!res.ok) throw new Error(`HTTP error! status: ${res.status}`);
        return res.json();
      })
      .then((data) => {
        if (!isMounted) return;
        if (data.sdk_conversation_id) {
          updateThreadState(activeThreadId, { sdkConversationId: data.sdk_conversation_id });
        }
        if (data.messages && Array.isArray(data.messages) && data.messages.length > 0) {
          const hydrated = hydrateWorkspaceChatHistory(data.messages);
          updateThreadState(activeThreadId, hydrated);
        }
      })
      .catch((err) => {
        console.warn('Aviso ao carregar histórico de chat do workspace:', err);
      });

    return () => {
      isMounted = false;
    };
  }, [workspaceId, apiBase, activeThreadId, updateThreadState]);

  // Activity is a separate durable projection from AGY conversation history.
  // Hydrate it independently so it can be replayed in the UI without ever
  // being sent back to the agent as model context.
  useEffect(() => {
    if (!workspaceId || !activeThreadId) return;

    let isMounted = true;
    let response;
    try {
        const activityQuery = activeThreadId === 'default'
          ? ''
          : `?conversation_id=${encodeURIComponent(activeThreadId)}`;
        response = fetch(
          `${apiBase}/workspace/${workspaceId}/activity${activityQuery}`
        );
    } catch (err) {
      console.warn('Aviso ao carregar atividade do workspace:', err);
      return () => { isMounted = false; };
    }
    Promise.resolve(response)
      .then((res) => {
        if (!res?.ok) return null;
        return res.json();
      })
      .then((data) => {
        if (!isMounted || !data || !Array.isArray(data.activity)) return;
        const hydrated = hydrateWorkspaceTurnActivity(data.activity);
        const hydratedTurns = hydrateWorkspaceTurns(data.turns);
        const waitingTurnIds = new Set(hydratedTurns
          .filter((turn) => ['awaiting_input', 'waiting_for_input'].includes(turn.outcome_status))
          .map((turn) => turn.id));
        const latestCheckpoint = [...hydrated.activity].reverse().find(
          (item) => item.event_type === 'checkpoint' && item.status === 'awaiting_input'
            && waitingTurnIds.has(item.turn_id)
        );
        const checkpointData = latestCheckpoint?.metadata?.checkpoint_id
          ? {
              checkpoint_id: latestCheckpoint.metadata.checkpoint_id,
              turn_id: latestCheckpoint.turn_id,
              pergunta: latestCheckpoint.summary,
              opcoes: latestCheckpoint.metadata.options || [],
            }
          : null;
        const latestTurn = hydratedTurns.at(-1);
        const hydratedAnalysisStatus = latestTurn?.outcome_status === 'completed'
          ? 'concluido'
          : latestTurn?.outcome_status === 'stopped' || latestTurn?.outcome_status === 'cancelled'
            ? 'parado'
            : latestTurn?.outcome_status === 'failed'
              ? 'erro'
              : latestTurn?.outcome_status === 'running'
                ? 'analisando'
                : null;
        updateThreadState(activeThreadId, {
          ...hydrated,
          turns: hydratedTurns,
          ...(checkpointData
            ? { checkpointData, analysisStatus: 'checkpoint' }
            : {
                checkpointData: null,
                ...(hydratedAnalysisStatus ? { analysisStatus: hydratedAnalysisStatus } : {}),
              }),
        });
      })
      .catch((err) => {
        console.warn('Aviso ao carregar atividade do workspace:', err);
      });

    return () => {
      isMounted = false;
    };
  }, [workspaceId, apiBase, activeThreadId, updateThreadState]);

  const connectStream = useCallback(
    (streamUrlOverride = null, targetThreadIdOverride = null, responsePromise = null) => {
      if (!workspaceId) return;

      const streamThreadId = targetThreadIdOverride || useWorkspaceStore.getState().activeThreadId;
      stopStream();
      setIsRunning(true);
      activeStreamThreadIdRef.current = streamThreadId;
      setActiveStreamTurn(null);
      if (streamThreadId) {
        updateThreadState(streamThreadId, { checkpointData: null, analysisStatus: 'analisando' });
      }

      const streamUrl = streamUrlOverride || `${apiBase}/workspace/${workspaceId}/deep_analysis/stream`;
      const assistantMsgId = `assistant-${Date.now()}`;

      updateThreadMessages(streamThreadId, (prev) => [
        ...prev,
        {
          id: assistantMsgId,
          role: 'assistant',
          status: { type: 'in_progress' },
          content: [
            {
              type: 'text',
              text: 'Iniciando análise com o Agente Maestro...'
            }
          ],
          metadata: {
            unstable_state: null,
            unstable_annotations: [],
            unstable_data: [],
            custom: {},
            steps: []
          }
        }
      ]);

      const es = responsePromise
        ? createFetchSSEEventSource(responsePromise)
        : new EventSource(streamUrl);
      eventSourceRef.current = es;

      let accumulatedText = 'Iniciando análise com o Agente Maestro...\n\n';
      let currentThoughts = [];
      let activityIndex = 0;

      const recordLiveActivity = (eventType, data) => {
        if (data?.turn_id) setActiveStreamTurn(data.turn_id);
        appendLiveActivity(streamThreadId, eventType, data, activityIndex);
        activityIndex += 1;
      };

      const updateAssistantMessage = (newText, _newThoughts = currentThoughts, isComplete = false) => {
        updateThreadMessages(streamThreadId, (prev) => {
          return prev.map((msg) => {
            if (msg.id !== assistantMsgId) return msg;

            const parts = [{
              type: 'text',
              text: newText
            }];

            return {
              ...msg,
              status: { type: isComplete ? 'complete' : 'in_progress' },
              content: parts,
              metadata: {
                unstable_state: null,
                unstable_annotations: [],
                unstable_data: [],
                custom: {},
                steps: [],
                ...(msg.metadata || {})
              }
            };
          });
        });
      };

      const handleThought = (event) => {
        try {
          const data = JSON.parse(event.data);
          const activityItem = projectLiveTurnActivity(event.type, data, activityIndex);
          recordLiveActivity(event.type, data);
          const thoughtStep = activityItem?.summary || 'O agente atualizou o raciocínio.';
          currentThoughts = [...currentThoughts, thoughtStep];

          updateAssistantMessage(accumulatedText, currentThoughts);
        } catch (err) {
          console.error('Erro ao processar evento SSE thought:', err);
        }
      };
      es.addEventListener('thought', handleThought);
      es.addEventListener('raciocinio', handleThought);

      es.addEventListener('tool_call', (event) => {
        try {
          const data = JSON.parse(event.data);
          recordLiveActivity('tool_call', data);
          const toolName = data.tool_name || data.name || data.tool || 'ferramenta';
          emitClientToolCall(toolName, {}, workspaceId);
          accumulatedText += `\n\n🛠️ **Executando ferramenta**: \`${toolName}\`\n`;
          updateAssistantMessage(accumulatedText, currentThoughts);
        } catch (err) {
          console.error('Erro ao processar evento SSE tool_call:', err);
        }
      });

      es.addEventListener('tool_result', (event) => {
        try {
          const data = JSON.parse(event.data);
            recordLiveActivity('tool_result', data);
            if (data.candidate_id) {
              emitClientToolCall('salvar_analise', { candidate_id: data.candidate_id }, workspaceId);
            }
        } catch (err) {
          console.error('Erro ao processar evento SSE tool_result:', err);
        }
      });

      const handleCheckpoint = (event) => {
        try {
          const data = JSON.parse(event.data);
          recordLiveActivity('checkpoint', data);
          if (streamThreadId) {
            updateThreadState(streamThreadId, { checkpointData: data, analysisStatus: 'checkpoint' });
          }

          if (typeof window !== 'undefined') {
            window.dispatchEvent(new CustomEvent('maestro:checkpoint', { detail: data }));
          }

          accumulatedText += `\n\n⏸️ **Checkpoint HITL Solicitado**\n${data.pergunta || data.mensagem || 'Aguardando orientação do usuário...'}`;
          updateAssistantMessage(accumulatedText, currentThoughts, true);
          setIsRunning(false);
        } catch (err) {
          console.error('Erro ao processar evento SSE checkpoint:', err);
        }
      };
      es.addEventListener('checkpoint', handleCheckpoint);

      es.addEventListener('message', (event) => {
        try {
          const data = JSON.parse(event.data);
          recordLiveActivity('message', data);
          const msgText = typeof data === 'string'
            ? data
            : (typeof data.content === 'string'
              ? data.content
              : (typeof data.text === 'string' ? data.text : (data.mensagem || '')));
          accumulatedText += `\n\n${msgText}`;
          updateAssistantMessage(accumulatedText, currentThoughts);
        } catch (err) {
          console.error('Erro ao processar evento SSE message:', err);
        }
      });

      es.addEventListener('artifact', (event) => {
        try {
          const data = JSON.parse(event.data);
          recordLiveActivity('artifact', data);
          if (typeof window !== 'undefined') {
            window.dispatchEvent(new CustomEvent('maestro:artifact', { detail: data }));
          }
          accumulatedText += `\n\n📊 **Relatório Gerado**:\n\`\`\`json\n${JSON.stringify(data, null, 2)}\n\`\`\`\n`;
          updateAssistantMessage(accumulatedText, currentThoughts);
        } catch (err) {
          console.error('Erro ao processar evento SSE artifact:', err);
        }
      });

      es.addEventListener('pipeline_step', (event) => {
        try {
          const data = JSON.parse(event.data);
          recordLiveActivity('pipeline_step', data);
          if (typeof window !== 'undefined') {
            window.dispatchEvent(new CustomEvent('maestro:pipeline_step', { detail: data }));
          }
          if (data.status === 'cancelled' || data.status === 'stopped') {
            updateThreadState(streamThreadId, { analysisStatus: 'parado', checkpointData: null });
          }
          // Show pipeline progress in the message
          const stepLabel = data.step === 'preparing_context' ? '📋 Preparando contexto...' :
                            data.step === 'llm_inference' ? '🤖 Gerando resposta...' :
                            data.step === 'quick_discard' ? '⚡ Filtro rápido de candidatos...' :
                            data.step === 'searching_pncp' ? '🔍 Buscando no PNCP...' :
                            data.step === 'evaluating' ? '📊 Avaliando candidatos...' :
                            `⚙️ ${data.step}...`;
          const stepStatus = data.status === 'complete' ? '✅' : '⏳';
          accumulatedText += `\n\n${stepStatus} ${stepLabel}`;
          updateAssistantMessage(accumulatedText, currentThoughts);
        } catch (err) {
          console.error('Erro ao processar evento SSE pipeline_step:', err);
        }
      });

      es.addEventListener('candidato_analisado', (event) => {
        try {
          const data = JSON.parse(event.data);
          emitClientToolCall('salvar_analise', data, workspaceId);
        } catch (err) {
          console.error('Erro ao processar candidato_analisado:', err);
        }
      });

      es.addEventListener('concluido', (event) => {
        try {
          const data = JSON.parse(event.data);
          recordLiveActivity('concluido', data);
          updateThreadState(streamThreadId, { analysisStatus: 'concluido', checkpointData: null });
          accumulatedText += `\n\n✅ **Análise Concluída!**\n${data.mensagem || ''}`;
          updateAssistantMessage(accumulatedText, currentThoughts, true);
        } catch (err) {
          console.error('Erro ao processar evento SSE concluido:', err);
        } finally {
          stopStream();
        }
      });

      es.addEventListener('erro', (event) => {
        try {
          const data = JSON.parse(event.data);
          recordLiveActivity('erro', data);
          updateThreadState(streamThreadId, { analysisStatus: 'erro', checkpointData: null });
          accumulatedText += `\n\n❌ **Erro na Análise**:\n${data.mensagem || 'Falha desconhecida.'}`;
          updateAssistantMessage(accumulatedText, currentThoughts, true);
        } catch (err) {
          console.error('Erro ao processar evento SSE erro:', err);
        } finally {
          stopStream();
        }
      });

      const handleStreamError = (err) => {
        console.warn('Conexão SSE de análise encerrada ou com erro:', err);
        stopStream();
      };
      es.addEventListener('error', handleStreamError);

      if (responsePromise) es.start();
    },
    [workspaceId, apiBase, stopStream, setActiveStreamTurn, updateThreadMessages, appendLiveActivity, updateThreadState]
  );

  const resumeCheckpoint = useCallback(
    async (checkpointId, userChoice, checkpointContext = {}) => {
      try {
        const state = useWorkspaceStore.getState();
        const targetWorkspaceId = checkpointContext.workspaceId
          || workspaceId
          || state.currentWorkspace?.id;
        if (!targetWorkspaceId) {
          throw new Error('O workspace da interação não está mais ativo.');
        }

        setIsRunning(true);
        const threadId = state.activeThreadId;
        const thread = state.threads.find((item) => item.id === threadId);
        const checkpointTurnId = thread?.checkpointData?.checkpoint_id === checkpointId
          ? thread.checkpointData.turn_id
          : null;
        const turnId = checkpointContext.turnId
          || findLiveTurnId(state.threads, threadId)
          || checkpointTurnId
          || activeStreamTurnIdRef.current;
        if (!turnId) {
          throw new Error(
            'A interação não está mais ativa. Inicie uma nova análise para continuar.'
          );
        }

        const res = await fetch(`${apiBase}/workspace/${targetWorkspaceId}/turns/${turnId}/input`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(buildCheckpointInputPayload(checkpointId, userChoice))
        });

        if (!res.ok) {
          throw new Error(`Erro ao retomar agent: HTTP ${res.status}`);
        }

        const payload = await res.json().catch(() => null);
        if (payload?.status === 'accepted') {
          // The live AGY response is still on the original stream. The
          // backend only acknowledges the answer; opening another stream
          // would duplicate the turn and lose its lifecycle ownership.
          setActiveCheckpoint(null);
          const thread = useWorkspaceStore.getState().threads.find((item) => item.id === threadId);
          updateThreadState(threadId, {
            checkpointData: null,
            analysisStatus: 'analisando',
            turns: (thread?.turns || []).map((turn) => turn.id === turnId
              ? { ...turn, outcome_status: 'running' }
              : turn),
            activity: (thread?.activity || []).map((item) => (
              item.turn_id === turnId && item.metadata?.checkpoint_id === checkpointId
                ? { ...item, status: 'completed' }
                : item
            )),
          });
          // Clear the legacy root projection too. AgentChatWindow supports
          // both stores during migration and must not fall back to a stale
          // checkpoint after the conversation-owned state is cleared.
          useWorkspaceStore.setState({
            checkpointData: null,
            analysisStatus: 'analisando',
          });
          setIsRunning(true);
          return payload;
        }

        throw new Error(
          'A retomada exige a sessão ativa original do agente; inicie uma nova análise.'
        );
      } catch (err) {
        console.error('Erro ao retomar checkpoint:', err);
        const threadId = useWorkspaceStore.getState().activeThreadId;
        updateThreadState(threadId, {
          analysisStatus: 'erro',
          checkpointData: null,
          analysisMessage: err.message || 'Não foi possível retomar a análise.',
        });
        setIsRunning(false);
        return null;
      }
    },
    [workspaceId, apiBase, updateThreadState]
  );

  const onNewMessage = useCallback(
    async (userContent, options = {}) => {
      const text = extractUserText(userContent);
      const resumeSuccessor = options?.resumeSuccessor === true;
      const streamWorkspaceId = workspaceId;
      const initialStoreState = useWorkspaceStore.getState();
      const showReasoning = initialStoreState.showThinking === true;
      const streamThreadId = initialStoreState.activeThreadId;
      if (!text || !workspaceId) return;

      setSendError(null);

      const initialThread = initialStoreState.threads.find((thread) => thread.id === streamThreadId);
      const streamSdkConversationId = initialThread?.sdkConversationId || sdkConversationId;
      const durableConversationId = resolveDurableConversationId(
        initialStoreState.threads,
        streamThreadId,
      );
      const storeMatchesWorkspace = (
        (!initialStoreState.currentWorkspace?.id
          || initialStoreState.currentWorkspace.id === streamWorkspaceId)
        && (!initialStoreState.conversationsLoadedForWorkspace
          || initialStoreState.conversationsLoadedForWorkspace === streamWorkspaceId)
      );
      const streamOwnedTurnId = activeStreamThreadIdRef.current === streamThreadId
        ? activeStreamTurnIdRef.current
        : null;
      const liveTurnId = !resumeSuccessor && storeMatchesWorkspace
        ? (findLiveTurnId(initialStoreState.threads, streamThreadId) || streamOwnedTurnId)
        : null;
      const isStreamWorkspaceVisible = () => {
        const state = useWorkspaceStore.getState();
        if (state.currentWorkspace?.id && state.currentWorkspace.id !== streamWorkspaceId) return false;
        if (
          state.conversationsLoadedForWorkspace
          && state.conversationsLoadedForWorkspace !== streamWorkspaceId
        ) return false;
        return true;
      };

      const clientMessageId = options?.clientMessageId || createClientMessageId();
      const resumedTurnId = resumeSuccessor ? options?.turnId || null : null;
      const userMsg = {
        id: clientMessageId,
        role: 'user',
        status: { type: 'complete' },
        content: [{ type: 'text', text }],
        ...((liveTurnId || resumedTurnId) ? { turn_id: liveTurnId || resumedTurnId } : {}),
        metadata: {
          custom: {
            client_message_id: clientMessageId,
            ...(liveTurnId ? { turn_id: liveTurnId, delivery_state: 'pending' } : {}),
            ...(resumedTurnId ? { turn_id: resumedTurnId, delivery_state: 'successor' } : {}),
          },
        },
      };

      let promotedSuccessor = resumeSuccessor;
      if (liveTurnId) {
        updateThreadMessages(streamThreadId, (prev) => [...prev, userMsg]);
        try {
          const steeringResponse = await fetch(
            `${apiBase}/workspace/${streamWorkspaceId}/turns/${liveTurnId}/steering`,
            {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({
                message: text,
                client_message_id: clientMessageId,
                idempotency_key: clientMessageId,
              }),
            },
          );
          if (!steeringResponse.ok) {
            throw new Error(`Steering error HTTP ${steeringResponse.status}`);
          }
          const steering = await steeringResponse.json();
          const deliveryState = steering.delivery_mode === 'successor' || steering.status === 'promoted'
            ? 'successor'
            : steering.status === 'applied'
              ? 'applied'
              : 'pending';
          updateThreadMessages(streamThreadId, (prev) => prev.map((message) => (
            message.id === clientMessageId
              ? {
                  ...message,
                  metadata: {
                    ...(message.metadata || {}),
                    custom: {
                      ...(message.metadata?.custom || {}),
                      delivery_state: deliveryState,
                    },
                  },
                }
              : message
          )));
          if (steering.id && isStreamWorkspaceVisible()) {
            appendLiveActivity(streamThreadId, 'steering', {
              turn_id: liveTurnId,
              steering_id: steering.id,
              status: deliveryState === 'successor'
                ? 'successor'
                : deliveryState === 'applied' ? 'applied' : 'received',
            }, (initialThread?.activity || []).length);
          }
          if (deliveryState !== 'successor') return steering;
          promotedSuccessor = true;
        } catch (err) {
          console.error('Erro ao enviar orientação ao turno ativo:', err);
          if (isStreamWorkspaceVisible()) {
            setSendError(err.message || 'Não foi possível enviar a orientação ao turno ativo.');
          }
          return null;
        }
      }

      // Deep-analysis requests remain ordinary Maestro conversation turns.
      // The main AGY agent owns child trajectory launch; sending them through
      // the legacy top-level deep endpoint discards the focused prompt and
      // associates activity with the wrong durable conversation.
      if (promotedSuccessor) {
        for (let attempt = 0; attempt < 20 && regularStreamsRef.current.has(streamWorkspaceId); attempt += 1) {
          await new Promise((resolve) => setTimeout(resolve, 50));
        }
      }
      const abortController = new AbortController();
      const ownsStreamLifecycle = !regularStreamsRef.current.has(streamWorkspaceId);
      if (isStreamWorkspaceVisible()) setIsRunning(true);
      let streamTurnId = null;
      let streamContext = null;
      if (ownsStreamLifecycle) {
        activeStreamThreadIdRef.current = streamThreadId;
        setActiveStreamTurn(null);
        regularAbortControllerRef.current = abortController;
      }

      const assistantMsgId = `assistant-${Date.now()}`;
      const initialBaseMessages = initialThread?.messages?.length
        ? initialThread.messages
        : [WELCOME_MESSAGE];
      const hasPersistedResumeMessage = resumeSuccessor && initialBaseMessages.some(
        (message) => message.id === clientMessageId
          || message.metadata?.custom?.client_message_id === clientMessageId
      );
      const baseMessages = initialBaseMessages;
      const streamUserMessages = hasPersistedResumeMessage
        ? []
        : !liveTurnId ? [userMsg] : [
            {
              ...userMsg,
              metadata: {
                ...(userMsg.metadata || {}),
                custom: {
                  ...(userMsg.metadata?.custom || {}),
                  delivery_state: 'successor',
                },
              },
            },
          ];
      let streamMessages = [
        ...baseMessages,
        ...streamUserMessages,
        {
          id: assistantMsgId,
          role: 'assistant',
          status: { type: 'in_progress' },
          content: [{ type: 'text', text: '' }],
          metadata: {
            unstable_state: null,
            unstable_annotations: [],
            unstable_data: [],
            custom: {},
            steps: []
          }
        }
      ];

      if (ownsStreamLifecycle) {
        streamContext = {
          controller: abortController,
          threadId: streamThreadId,
          turnId: null,
          messages: streamMessages,
          sdkConversationId: streamSdkConversationId,
        };
        regularStreamsRef.current.set(streamWorkspaceId, streamContext);
      }

      const updateStreamMessages = (updater) => {
        streamMessages = typeof updater === 'function' ? updater(streamMessages) : updater;
        if (streamContext) streamContext.messages = streamMessages;
        if (isStreamWorkspaceVisible()) {
          updateThreadMessages(streamThreadId, streamMessages);
        }
      };
      const updateStreamThreadState = (updates) => {
        if (isStreamWorkspaceVisible()) updateThreadState(streamThreadId, updates);
      };

      updateStreamMessages(streamMessages);

      let accumulatedText = '';
      let accumulatedReasoning = '';
      let activityIndex = 0;
      let rejectedConcurrentTurn = false;
      let skipPersistedSnapshot = false;
      let streamSucceeded = false;
      const recordLiveActivity = (eventType, data) => {
        if (data?.turn_id) {
          streamTurnId = data.turn_id;
          if (streamContext) streamContext.turnId = data.turn_id;
          if (ownsStreamLifecycle && isStreamWorkspaceVisible()) {
            setActiveStreamTurn(data.turn_id);
          }
          updateStreamMessages((prev) =>
            prev.map((msg) => msg.id === assistantMsgId
              ? {
                  ...msg,
                  turn_id: data.turn_id,
                  metadata: {
                    ...(msg.metadata || {}),
                    custom: { ...(msg.metadata?.custom || {}), turn_id: data.turn_id },
                  },
                }
              : msg)
          );
        }
        if (isStreamWorkspaceVisible()) {
          appendLiveActivity(streamThreadId, eventType, data, activityIndex);
        }
        activityIndex += 1;
      };

      const updateRegularAssistantMessage = (isComplete = false) => {
        const content = [
          ...(showReasoning && accumulatedReasoning
            ? [{ type: 'reasoning', reasoning: accumulatedReasoning }]
            : []),
          { type: 'text', text: accumulatedText },
        ];
        updateStreamMessages((prev) =>
          prev.map((msg) =>
            msg.id === assistantMsgId
              ? { ...msg, content, status: { type: isComplete ? 'complete' : 'in_progress' } }
              : msg
          )
        );
      };

      // Use streaming endpoint with ReadableStream
      try {
        let response;
        let successorAttempts = 0;
        for (;;) {
          response = await fetch(`${apiBase}/workspace/${streamWorkspaceId}/chat/stream`, {
            method: 'POST',
            headers: {
              'Content-Type': 'application/json',
              'Accept': 'text/event-stream',
            },
            body: JSON.stringify({
              message: text,
              show_reasoning: showReasoning,
              client_message_id: clientMessageId,
              ...(durableConversationId ? { conversation_id: durableConversationId } : {}),
            }),
            signal: abortController.signal,
          });
          if (!(promotedSuccessor && response.status === 409 && successorAttempts < 8)) break;
          successorAttempts += 1;
          await new Promise((resolve) => setTimeout(resolve, 75));
        }

        if (!response.ok && response.status === 409) {
            rejectedConcurrentTurn = true;
            updateStreamMessages((prev) =>
              prev.filter((msg) => (
                msg.id !== assistantMsgId
                && (promotedSuccessor || msg.id !== userMsg.id)
              ))
            );
            if (isStreamWorkspaceVisible()) {
              setSendError('Já existe uma interação em andamento nesta conversa. Aguarde a conclusão e tente novamente.');
            }
            return false;
          }

          if (!response.ok) {
            throw new Error(`Chat stream error HTTP ${response.status}`);
          }

          const reader = response.body.getReader();
          const decoder = new TextDecoder();
          const sseParser = createSSEEventParser(({ eventType, eventData }) => {
            try {
              const data = JSON.parse(eventData);
              recordLiveActivity(eventType, data);

              if (eventType === 'message' && data.complete) {
                // Final complete message
                const finalText = resolveCompletedChatText(accumulatedText, extractChatEventText(data));
                accumulatedText = finalText;
                updateRegularAssistantMessage(true);
              } else if (eventType === 'message') {
                const text = extractChatEventText(data);
                if (data.delta === false) {
                  // Replaces instead of appending if it's an explicit snapshot
                  accumulatedText = text;
                } else if (data.delta || typeof data.text === 'string') {
                  // Delta or legacy implicitly concatenated message
                  accumulatedText += text;
                }
                updateRegularAssistantMessage();
              } else if (eventType === 'thought') {
                const reasoning = extractChatEventReasoning(data);
                if (showReasoning && reasoning.trim()) {
                  if (data.delta === false) {
                    accumulatedReasoning = reasoning;
                  } else {
                    accumulatedReasoning += reasoning;
                  }
                  updateRegularAssistantMessage();
                }
              } else if (eventType === 'checkpoint') {
                updateStreamThreadState({ checkpointData: data, analysisStatus: 'checkpoint' });
                if (ownsStreamLifecycle && isStreamWorkspaceVisible()) setIsRunning(false);
                updateRegularAssistantMessage(true);
              } else if (eventType === 'pipeline_step') {
                // Update annotation with pipeline step info
                updateStreamMessages((prev) =>
                  prev.map((msg) => {
                    if (msg.id !== assistantMsgId) return msg;
                    return {
                      ...msg,
                      metadata: {
                        ...(msg.metadata || {}),
                        unstable_annotations: [
                          ...((msg.metadata || {}).unstable_annotations || []),
                          { type: 'pipeline_step', step: data.step, status: data.status }
                        ]
                      }
                    };
                  })
                );
                if (data.status === 'cancelled' || data.status === 'stopped') {
                  updateStreamThreadState({ analysisStatus: 'parado', checkpointData: null });
                } else if (data.step === 'agent_run' && data.status === 'completed') {
                  updateStreamThreadState({ analysisStatus: 'concluido', checkpointData: null });
                }
              } else if (eventType === 'error') {
                updateStreamThreadState({ analysisStatus: 'erro', checkpointData: null });
                accumulatedText += `\n\nErro: ${data.mensagem || 'Falha na execução.'}`;
                updateRegularAssistantMessage(true);
              }
            } catch (parseErr) {
              console.debug('SSE parse skip:', parseErr);
            }
          });

          while (true) {
            const { done, value } = await reader.read();
            if (done) break;

            sseParser.push(decoder.decode(value, { stream: true }));
          }
          streamSucceeded = true;
      } catch (err) {
        console.error('Erro no chat stream:', err);
        if (resumeSuccessor && err?.name !== 'AbortError') {
          skipPersistedSnapshot = true;
          updateStreamMessages((prev) => prev.filter((msg) => msg.id !== assistantMsgId));
          if (isStreamWorkspaceVisible()) {
            setSendError(err.message || 'Não foi possível retomar a orientação pendente.');
          }
        } else if (err?.name !== 'AbortError') {
          accumulatedText = `Erro: ${err.message}`;
          updateStreamMessages((prev) =>
            prev.map((msg) =>
              msg.id === assistantMsgId
                ? { ...msg, content: [{ type: 'text', text: accumulatedText }], status: { type: 'complete' } }
                : msg
            )
          );
        }
      } finally {
        const completedTurnId = streamTurnId;
        const registeredContext = regularStreamsRef.current.get(streamWorkspaceId);
        if (ownsStreamLifecycle && registeredContext?.controller === abortController) {
          regularStreamsRef.current.delete(streamWorkspaceId);
        }
        if (ownsStreamLifecycle && regularAbortControllerRef.current === abortController) {
          regularAbortControllerRef.current = null;
        }
        if (
          ownsStreamLifecycle
          && isStreamWorkspaceVisible()
          && activeStreamThreadIdRef.current === streamThreadId
        ) {
          activeStreamThreadIdRef.current = null;
          setActiveStreamTurn(null);
        }
        // Persist from the stream-owned snapshot so another workspace cannot
        // replace the messages while this request is still finishing.
        if (!rejectedConcurrentTurn && !skipPersistedSnapshot) {
          const finalMessages = completeWorkspaceChatSnapshot(
            streamMessages,
            userMsg,
            assistantMsgId,
            accumulatedText,
            showReasoning ? accumulatedReasoning : '',
            completedTurnId,
          );
          streamMessages = finalMessages;
          if (streamContext) streamContext.messages = finalMessages;
          if (isStreamWorkspaceVisible()) {
            updateThreadMessages(streamThreadId, finalMessages);
          }
          await saveChatHistory(finalMessages, streamThreadId, streamSdkConversationId);
        }
        if (ownsStreamLifecycle && isStreamWorkspaceVisible()) setIsRunning(false);
      }
      return streamSucceeded;
    },
    [workspaceId, apiBase, appendLiveActivity, saveChatHistory, sdkConversationId, setActiveStreamTurn, updateThreadMessages, updateThreadState]
  );

  useEffect(() => {
    if (!workspaceId || !activeThreadId || regularStreamsRef.current.has(workspaceId)) return;
    const thread = useWorkspaceStore.getState().threads.find((item) => item.id === activeThreadId);
    if (!thread) return;
    const resumableSuccessorTurnIds = new Set(
      (thread.turns || [])
        .filter((turn) => ['queued', 'running'].includes(turn?.outcome_status))
        .map((turn) => turn.id)
    );
    if (resumableSuccessorTurnIds.size === 0) return;
    const successorMessage = (thread.messages || []).find((message) => {
      if (message?.role !== 'user') return false;
      const custom = message.metadata?.custom || {};
      const turnId = message.turn_id || custom.turn_id;
      const resumeKey = `${workspaceId}:${activeThreadId}:${custom.client_message_id}`;
      return custom.delivery_state === 'successor'
        && custom.client_message_id
        && resumableSuccessorTurnIds.has(turnId)
        && !resumedSuccessorsRef.current.has(resumeKey);
    });
    if (!successorMessage) return;

    const custom = successorMessage.metadata?.custom || {};
    const clientMessageId = custom.client_message_id;
    const turnId = successorMessage.turn_id || custom.turn_id;
    const resumeKey = `${workspaceId}:${activeThreadId}:${clientMessageId}`;
    if (
      recoveringSuccessorsRef.current.has(resumeKey)
      || successorRetryTimersRef.current.has(resumeKey)
    ) return;
    void (async () => {
      recoveringSuccessorsRef.current.add(resumeKey);
      let resumed = false;
      try {
        for (let attempt = 0; attempt < 3; attempt += 1) {
          try {
            resumed = await onNewMessage(successorMessage.content, {
              resumeSuccessor: true,
              clientMessageId,
              turnId,
            });
          } catch (error) {
            console.error('Erro ao recuperar orientação sucessora:', error);
            resumed = false;
          }
          if (resumed === true) {
            resumedSuccessorsRef.current.add(resumeKey);
            successorRecoveryFailuresRef.current.delete(resumeKey);
            break;
          }
          if (attempt < 2) {
            await new Promise((resolve) => setTimeout(resolve, 150));
          }
        }
      } finally {
        recoveringSuccessorsRef.current.delete(resumeKey);
        if (!resumed && !successorRetryTimersRef.current.has(resumeKey)) {
          const failureCount = (successorRecoveryFailuresRef.current.get(resumeKey) || 0) + 1;
          successorRecoveryFailuresRef.current.set(resumeKey, failureCount);
          const retryDelay = Math.min(1000 * (2 ** (failureCount - 1)), 10_000);
          const timer = setTimeout(() => {
            successorRetryTimersRef.current.delete(resumeKey);
            setSuccessorRecoveryTick((current) => current + 1);
          }, retryDelay);
          successorRetryTimersRef.current.set(resumeKey, timer);
        }
      }
    })();
  }, [
    workspaceId,
    activeThreadId,
    activeThread?.messages,
    activeThread?.turns,
    onNewMessage,
    successorRecoveryTick,
  ]);

  const runtime = useExternalStoreRuntime({
    messages,
    isRunning,
    onNew: onNewMessage
  });

  return {
    runtime,
    messages,
    activity,
    thoughts,
    turns,
    activeCheckpoint,
    sdkConversationId,
    activeTurn,
    activeStreamTurnId,
    setMessages,
    setThoughts,
    setSdkConversationId,
    setActiveCheckpoint,
    isRunning,
    sendError,
    onNewMessage,
    connectStream,
    resumeCheckpoint,
    cancelTurn,
    stopStream
  };
}
