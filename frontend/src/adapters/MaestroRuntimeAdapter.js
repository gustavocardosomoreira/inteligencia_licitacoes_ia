import { useState, useEffect, useRef, useCallback } from 'react';
import { useExternalStoreRuntime } from '@assistant-ui/react';
import { useWorkspaceStore } from '../store/workspaceStore';
import { API_BASE } from '../config/api';

const WELCOME_MESSAGE = {
  id: 'welcome',
  role: 'assistant',
  status: { type: 'complete' },
  content: [
    {
      type: 'text',
      text: 'Olá! Sou o **Agente Maestro**. Posso executar tarefas de pesquisa de mercado, varredura de editais PNCP e análise profunda de orçamentos (Art. 23). Como posso ajudar?'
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
  const turnId = message.metadata?.custom?.turn_id || message.metadata?.turn_id;
  return {
    role: message.role,
    content: extractUserText(message.content),
    reasoning: message.role === 'assistant' ? extractReasoningText(message.content) : null,
    ...(turnId ? { turn_id: turnId } : {}),
  };
}

/**
 * Build the durable chat snapshot after a streamed turn.
 *
 * React/Zustand updates are asynchronous, so the store can still expose the
 * placeholder assistant message (or omit the just-added user message) when
 * the ReadableStream resolves.  Complete the snapshot from the stream's
 * authoritative accumulated text before sending it to the backend.
 */
export function completeWorkspaceChatSnapshot(messages, userMessage, assistantMessageId, text, reasoning = '') {
  const snapshot = Array.isArray(messages) ? [...messages] : [];
  const assistantIndex = snapshot.findIndex((message) => message.id === assistantMessageId);
  if (userMessage && !snapshot.some((message) => message.id === userMessage.id)) {
    // Preserve the conversational order even when React has committed only
    // the assistant placeholder by the time the stream ends.
    snapshot.splice(assistantIndex >= 0 ? assistantIndex : snapshot.length, 0, userMessage);
  }

  const assistantContent = [];
  if (reasoning) assistantContent.push({ type: 'reasoning', reasoning });
  assistantContent.push({ type: 'text', text: text || '' });
  const existingAssistant = snapshot.find((message) => message.id === assistantMessageId);

  const completedAssistant = {
    id: assistantMessageId,
    role: 'assistant',
    status: { type: 'complete' },
    content: assistantContent,
    metadata: {
      unstable_state: null,
      unstable_annotations: [],
      unstable_data: [],
      custom: { ...(existingAssistant?.metadata?.custom || {}) },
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

  return {
    id: String(item.id || `msg-${index}-${Date.now()}`),
    role: item.role,
    status: { type: 'complete' },
    content,
    metadata: item.role === 'user'
      ? { custom: { ...(item.turn_id ? { turn_id: item.turn_id } : {}) } }
      : {
          unstable_state: null,
          unstable_annotations: [],
          unstable_data: [],
          custom: { ...(item.turn_id ? { turn_id: item.turn_id } : {}) },
          steps: [],
        },
  };
}

export function hydrateWorkspaceChatHistory(items) {
  const messages = items.map(hydrateWorkspaceChatMessage);
  const thoughts = items.flatMap((item, index) => {
    const reasoning = typeof item.reasoning === 'string' ? item.reasoning.trim() : '';
    if (item.role !== 'assistant' || !reasoning) return [];

    return [{
      id: `persisted-reasoning-${item.id || index}`,
      text: reasoning,
    }];
  });

  return { messages, thoughts };
}

export function resolveDurableConversationId(threads, requestedThreadId) {
  const durableThreads = Array.isArray(threads)
    ? threads.filter((thread) => thread?.id && thread.id !== 'default')
    : [];

  if (
    requestedThreadId &&
    requestedThreadId !== 'default' &&
    durableThreads.some((thread) => thread.id === requestedThreadId)
  ) {
    return requestedThreadId;
  }

  return durableThreads[0]?.id || null;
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
]);

function safeActivityIdentifier(value, maxLength = 120) {
  if (typeof value !== 'string' || value.length === 0 || value.length > maxLength) return undefined;
  return /^[a-zA-Z0-9_.:-]+$/.test(value) ? value : undefined;
}

function safeActivityMetadata(metadata) {
  if (!metadata || typeof metadata !== 'object' || Array.isArray(metadata)) return {};
  const safe = {};
  const toolName = safeActivityIdentifier(metadata.tool_name);
  if (toolName) safe.tool_name = toolName;
  const step = safeActivityIdentifier(metadata.step);
  if (step) safe.step = step;
  const status = safeActivityIdentifier(metadata.status);
  if (status) safe.status = status;
  for (const key of ['current', 'total', 'completed', 'count']) {
    if (Number.isInteger(metadata[key]) && metadata[key] >= 0 && metadata[key] <= 1000000) {
      safe[key] = metadata[key];
    }
  }
  return safe;
}

function safeCheckpointOptions(options) {
  if (!Array.isArray(options)) return [];
  return options.slice(0, 20).flatMap((option) => {
    if (typeof option === 'string') {
      const value = option.trim().slice(0, 200);
      return value ? [value] : [];
    }
    if (!option || typeof option !== 'object' || Array.isArray(option)) return [];
    const safe = {};
    for (const key of ['id', 'value', 'label']) {
      const identifier = safeActivityIdentifier(option[key]);
      if (identifier) safe[key] = identifier;
      else if (key === 'label' && typeof option[key] === 'string' && option[key].trim()) {
        safe[key] = option[key].trim().slice(0, 200);
      }
    }
    return Object.keys(safe).length ? [safe] : [];
  });
}

/**
 * Extract a resumable checkpoint only when the server persisted a valid ID.
 * Legacy rows with nullable checkpoint columns deliberately remain visible as
 * waiting turns, but cannot cause the UI to invent an ID and attempt resume.
 */
export function hydrateWaitingCheckpoint(turns) {
  if (!Array.isArray(turns)) return null;
  const turn = turns.find((item) => item?.outcome_status === 'waiting_for_input');
  if (!turn) return null;
  const checkpointId = safeActivityIdentifier(turn.checkpoint_id);
  if (!checkpointId) return null;
  const pergunta = typeof turn.checkpoint_question === 'string' && turn.checkpoint_question.trim()
    ? turn.checkpoint_question.trim().slice(0, 1000)
    : 'O agente aguarda uma decisão.';
  return {
    checkpoint_id: checkpointId,
    pergunta,
    mensagem: pergunta,
    opcoes: safeCheckpointOptions(turn.checkpoint_options),
    turn_id: safeActivityIdentifier(turn.id, 200),
  };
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
  return 'Resposta atualizada.';
}

/** Hydrate the backend's allow-listed per-turn activity projection. */
export function hydrateWorkspaceTurnActivity(items) {
  const activity = (Array.isArray(items) ? items : [])
    .filter((item) => item && SAFE_ACTIVITY_TYPES.has(item.event_type))
    .map((item, index) => {
      const eventType = item.event_type;
      const status = safeActivityIdentifier(item.status, 40) || 'updated';
      const metadata = safeActivityMetadata(item.metadata);
      return {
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
    });

  const thoughts = activity
    .filter((item) => item.event_type === 'reasoning')
    .map((item) => ({
      id: `activity-${item.id}`,
      text: item.summary,
      timestamp: item.created_at,
      subagent_id: item.subagent_id,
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
        ? 'waiting_for_input'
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
      step: data.step,
      status: data.status,
      current: data.current,
      total: data.total,
      completed: data.completed,
      count: data.count,
    },
    subagent_id: data.subagent_id,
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
  const activeCheckpoint = activeThread?.checkpointData || null;
  const sdkConversationId = activeThread?.sdkConversationId || null;

  const [isRunning, setIsRunning] = useState(false);
  const eventSourceRef = useRef(null);
  const activeStreamThreadIdRef = useRef(null);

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
      const key = `${item.turn_id || item.id}:${item.step_id}`;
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
        subagent_id: item.subagent_id,
      }));
    updateThreadState(targetThreadId, { activity: safeActivity, thoughts: nextThoughts });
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
    if (tid) updateThreadState(tid, { checkpointData: data });
  }, [updateThreadState]);

  const stopStream = useCallback(() => {
    if (eventSourceRef.current) {
      eventSourceRef.current.close();
      eventSourceRef.current = null;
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
    activeStreamThreadIdRef.current = null;
  }, [updateThreadMessages]);

  // Clean up only when workspaceId changes or component unmounts (NOT on activeThreadId switch)
  useEffect(() => {
    return () => {
      stopStream();
    };
  }, [workspaceId, stopStream]);

  const saveChatHistory = useCallback(
    async (msgsToSave, targetThreadId = useWorkspaceStore.getState().activeThreadId) => {
      const currentTid = targetThreadId;
      if (!workspaceId || !msgsToSave || msgsToSave.length === 0) return;
      if (!currentTid) return;

      const formattedMessages = msgsToSave.map(serializeWorkspaceChatMessage);

      try {
        const threads = useWorkspaceStore.getState().threads;
        const durableConversationId = resolveDurableConversationId(threads, currentTid);
        const currentThread = useWorkspaceStore.getState().threads.find(
          (thread) => thread.id === (durableConversationId || currentTid)
        );
        const chatUrl = durableConversationId
          ? `${apiBase}/workspace/${workspaceId}/conversations/${durableConversationId}/chat`
          : `${apiBase}/workspace/${workspaceId}/chat`;
        await fetch(chatUrl, {
          method: 'PUT',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            messages: formattedMessages,
            sdk_conversation_id: currentThread?.sdkConversationId || sdkConversationId,
            ...(durableConversationId ? { conversation_id: durableConversationId } : {}),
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

    const threads = useWorkspaceStore.getState().threads;
    const selectedThread = threads.find(t => t.id === activeThreadId);
    if (!selectedThread) return;
    if (selectedThread.messages && selectedThread.messages.length > 0 && selectedThread.messages[0] !== WELCOME_MESSAGE) {
      // History already loaded into state, preserve it
      return;
    }

    let isMounted = true;
    const durableConversationId = resolveDurableConversationId(threads, activeThreadId);
    const historyUrl = durableConversationId
      ? `${apiBase}/workspace/${workspaceId}/conversations/${durableConversationId}/chat`
      : `${apiBase}/workspace/${workspaceId}/chat`;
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
        response = fetch(
          `${apiBase}/workspace/${workspaceId}/activity?conversation_id=${encodeURIComponent(activeThreadId)}`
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
        const checkpointData = hydrateWaitingCheckpoint(data.turns);
        updateThreadState(activeThreadId, {
          ...hydrated,
          checkpointData,
          analysisStatus: checkpointData ? 'checkpoint' : 'idle',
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
      if (streamThreadId) {
        updateThreadState(streamThreadId, { checkpointData: null });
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
        appendLiveActivity(streamThreadId, eventType, data, activityIndex);
        const turnId = safeActivityIdentifier(data?.turn_id, 200);
        if (turnId) {
          updateThreadMessages(streamThreadId, (prev) => prev.map((msg) => (
            msg.id === assistantMsgId
              ? { ...msg, metadata: { ...msg.metadata, custom: { ...(msg.metadata?.custom || {}), turn_id: turnId } } }
              : msg
          )));
        }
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
            updateThreadState(streamThreadId, { checkpointData: data });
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
          const msgText = typeof data === 'string' ? data : (data.content || data.mensagem || JSON.stringify(data));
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
    [workspaceId, apiBase, stopStream, updateThreadMessages, appendLiveActivity, updateThreadState]
  );

  const resumeCheckpoint = useCallback(
    async (checkpointId, userChoice) => {
      if (!workspaceId) return;

      try {
        setIsRunning(true);
        setActiveCheckpoint(null);

        const res = await fetch(`${apiBase}/workspace/${workspaceId}/deep_analysis/resume`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            checkpoint_id: checkpointId,
            resposta: typeof userChoice === 'string' ? userChoice : JSON.stringify(userChoice)
          })
        });

        if (!res.ok) {
          throw new Error(`Erro ao retomar agent: HTTP ${res.status}`);
        }

        connectStream(
          null,
          useWorkspaceStore.getState().activeThreadId,
          Promise.resolve(res)
        );
      } catch (err) {
        console.error('Erro ao retomar checkpoint:', err);
        setIsRunning(false);
      }
    },
    [workspaceId, apiBase, connectStream, setActiveCheckpoint]
  );

  const onNewMessage = useCallback(
    async (userContent) => {
      const text = extractUserText(userContent);
      const streamThreadId = useWorkspaceStore.getState().activeThreadId;
      if (!text || !workspaceId) return;

      const userMsg = {
        id: `user-${Date.now()}`,
        role: 'user',
        status: { type: 'complete' },
        content: [{ type: 'text', text }],
        metadata: { custom: {} }
      };

      updateThreadMessages(streamThreadId, (prev) => [...prev, userMsg]);

      if (isDeepAnalysisIntent(text)) {
        try {
          await fetch(`${apiBase}/workspace/${workspaceId}/deep_analysis/iniciar`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ prompt_adicional: text })
          });
        } catch (err) {
          console.warn('Aviso: endpoint /iniciar:', err);
        }

        connectStream(null, streamThreadId);
      } else {
        setIsRunning(true);
        activeStreamThreadIdRef.current = streamThreadId;
        const assistantMsgId = `assistant-${Date.now()}`;

        // Add placeholder assistant message
        updateThreadMessages(streamThreadId, (prev) => [
          ...prev,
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
        ]);

        let accumulatedText = '';
        let activityIndex = 0;
        const recordLiveActivity = (eventType, data) => {
          appendLiveActivity(streamThreadId, eventType, data, activityIndex);
          const turnId = safeActivityIdentifier(data?.turn_id, 200);
          if (turnId) {
            updateThreadMessages(streamThreadId, (prev) => prev.map((msg) => (
              msg.id === assistantMsgId
                ? { ...msg, metadata: { ...msg.metadata, custom: { ...(msg.metadata?.custom || {}), turn_id: turnId } } }
                : msg
            )));
          }
          activityIndex += 1;
        };

        const updateRegularAssistantMessage = (isComplete = false) => {
          const content = [];
          content.push({ type: 'text', text: accumulatedText });
          updateThreadMessages(streamThreadId, (prev) =>
            prev.map((msg) =>
              msg.id === assistantMsgId
                ? { ...msg, content, status: { type: isComplete ? 'complete' : 'in_progress' } }
                : msg
            )
          );
        };

        // Use streaming endpoint with ReadableStream
        try {
          const response = await fetch(`${apiBase}/workspace/${workspaceId}/chat/stream`, {
            method: 'POST',
            headers: {
              'Content-Type': 'application/json',
              'Accept': 'text/event-stream',
            },
            body: JSON.stringify({
              message: text,
              ...(() => {
                const durableConversationId = resolveDurableConversationId(
                  useWorkspaceStore.getState().threads,
                  streamThreadId,
                );
                return durableConversationId
                  ? { conversation_id: durableConversationId }
                  : {};
              })(),
            }),
          });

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
              } else if (eventType === 'message' && (data.delta || typeof data.text === 'string')) {
                accumulatedText += extractChatEventText(data);
                updateRegularAssistantMessage();
              } else if (eventType === 'thought' && extractChatEventReasoning(data).trim()) {
                updateRegularAssistantMessage();
              } else if (eventType === 'pipeline_step') {
                // Update annotation with pipeline step info
                updateThreadMessages(streamThreadId, (prev) =>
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
              } else if (eventType === 'error') {
                accumulatedText += `\n\nErro: ${data.mensagem || 'Falha na execução.'}`;
                updateThreadMessages(streamThreadId, (prev) =>
                  prev.map((msg) =>
                    msg.id === assistantMsgId
                      ? { ...msg, content: [{ type: 'text', text: accumulatedText }], status: { type: 'complete' } }
                      : msg
                  )
                );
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
        } catch (err) {
          console.error('Erro no chat stream:', err);
          updateThreadMessages(streamThreadId, (prev) =>
            prev.map((msg) =>
              msg.id === assistantMsgId
                ? { ...msg, content: [{ type: 'text', text: `Erro: ${err.message}` }], status: { type: 'complete' } }
                : msg
            )
          );
        } finally {
          setIsRunning(false);
          // The stream may finish before React commits the latest store update.
          // Complete the persisted snapshot from the authoritative stream text.
          const currentMessages = useWorkspaceStore.getState().threads.find(t => t.id === streamThreadId)?.messages || [];
          const finalMessages = completeWorkspaceChatSnapshot(
            currentMessages,
            userMsg,
            assistantMsgId,
            accumulatedText,
            '',
          );
          saveChatHistory(finalMessages, streamThreadId);
        }
      }
    },
    [workspaceId, apiBase, connectStream, appendLiveActivity, saveChatHistory, updateThreadMessages]
  );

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
    activeCheckpoint,
    sdkConversationId,
    setMessages,
    setThoughts,
    setSdkConversationId,
    setActiveCheckpoint,
    isRunning,
    onNewMessage,
    connectStream,
    resumeCheckpoint,
    stopStream
  };
}
