import { useState, useEffect, useRef, useCallback, useMemo } from 'react';
import { createMessageQueue, useAui, useAuiState, useExternalStoreRuntime, useRemoteThreadListRuntime } from '@assistant-ui/react';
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

function extractCandidateIds(userContent) {
  if (!userContent || typeof userContent !== 'object' || Array.isArray(userContent)) return [];
  const rawIds = userContent.candidateIds ?? userContent.candidate_ids;
  if (!Array.isArray(rawIds)) return [];
  const ids = [];
  const seen = new Set();
  for (const rawId of rawIds) {
    const candidateId = Number(rawId);
    if (!Number.isInteger(candidateId) || candidateId < 1 || seen.has(candidateId)) continue;
    seen.add(candidateId);
    ids.push(candidateId);
  }
  return ids;
}

// Keep the durable Maestro format at the transport boundary; expose the
// library's message format to its rendering and action primitives.
export function toAssistantUIMessage(message) {
  const content = typeof message.content === 'string'
    ? [{ type: 'text', text: message.content }]
    : (message.content || []).map((part) => {
        if (part.type !== 'reasoning') return part;
        const { reasoning, ...rest } = part;
        return { ...rest, type: 'reasoning', text: part.text || reasoning || '' };
      });
  const custom = {
    ...message.metadata?.custom,
    ...((message.turn_id || message.metadata?.turn_id) ? { turn_id: message.turn_id || message.metadata.turn_id } : {}),
  };
  return {
    id: message.id, role: message.role, content,
    metadata: { custom },
    ...(message.role === 'assistant' ? { status: message.status } : {}),
  };
}

function messageTurnId(message) {
  return message?.turn_id || message?.metadata?.custom?.turn_id || message?.metadata?.turn_id || null;
}

function isVerifiedChildActivity(item) {
  return item?.trajectory_kind === 'child'
    && item?.trajectory_attribution === 'verified'
    && Boolean(item?.trajectory_id);
}

function activityForMessage(messages, message, activity) {
  if (message?.role !== 'assistant' || !Array.isArray(activity)) return [];
  const turnId = messageTurnId(message);
  if (turnId) {
    if (messages.filter((entry) => entry.role === 'assistant' && messageTurnId(entry) === turnId).at(-1)?.id !== message.id) return [];
    return activity.filter((item) => item?.turn_id === turnId
      || (item?.parent_turn_id === turnId && isVerifiedChildActivity(item)));
  }
  // Legacy messages without a durable turn id cannot own another run's events.
  return [];
}

function activityParentId(item) {
  return isVerifiedChildActivity(item) ? `maestro-trajectory:${item.trajectory_id}` : undefined;
}

function activityReasoningPart(item, text) {
  return {
    type: 'reasoning',
    id: `activity:${item.id}`,
    text,
    ...(activityParentId(item) ? { parentId: activityParentId(item) } : {}),
    ...(item.event_type === 'error' || item.status === 'failed'
      ? { status: { type: 'incomplete', reason: 'error' } }
      : {}),
  };
}

function activityToolPart(item) {
  const running = item.status === 'started' || item.status === 'running';
  const failed = item.status === 'failed';
  return {
    type: 'tool-call',
    toolCallId: `activity:${item.id}`,
    toolName: item.metadata?.tool_name || 'ferramenta',
    // The public activity projection intentionally carries no provider arguments.
    args: {},
    argsText: '{}',
    providerExecuted: true,
    ...(activityParentId(item) ? { parentId: activityParentId(item) } : {}),
    ...(running
      ? { isPreliminary: true }
      : { result: item.summary || (failed ? 'Falha na execução.' : 'Concluída.') }),
    ...(failed ? { isError: true } : {}),
  };
}

function shouldProjectActivityItem(item, showReasoning) {
  if (!item) return false;
  if (item.event_type === 'turn') return false;
  if (item.event_type === 'message' && !isVerifiedChildActivity(item)) return false;
  if (item.event_type === 'progress'
      && item.metadata?.step === 'agent_run'
      && item.status === 'completed') return false;
  if (item.event_type === 'reasoning' && !showReasoning) return false;
  return true;
}

export function projectAssistantRuntimeMessages(messages, activity = [], turns = [], showReasoning = true) {
  const sourceMessages = Array.isArray(messages) ? messages : [];
  const assignedActivityIds = new Set();
  const turnById = new Map((Array.isArray(turns) ? turns : []).map((turn) => [turn.id, turn]));

  const projectMessage = (message, assigned = []) => {
    if (message.role !== 'assistant') return message;
    assigned.forEach((item) => assignedActivityIds.add(item.id));
    const sourceParts = typeof message.content === 'string'
      ? [{ type: 'text', text: message.content }]
      : (Array.isArray(message.content) ? message.content : []);
    const providerReasoning = showReasoning
      ? sourceParts.filter((part) => part.type === 'reasoning')
      : [];
    const remainingReasoning = [...providerReasoning];
    const projected = [];

    assigned.forEach((item) => {
      if (!shouldProjectActivityItem(item, showReasoning)) return;
      if (item.event_type === 'tool') {
        projected.push(activityToolPart(item));
        return;
      }
      if (item.event_type === 'reasoning') {
        const exactIndex = remainingReasoning.findIndex((part) => (
          String(part.id || '') === String(item.id)
          || String(part.id || '') === String(item.step_id || '')
        ));
        // Identified live segments belong only to their matching envelope.
        // An unkeyed legacy saved passage can still accompany root activity.
        const providerIndex = exactIndex >= 0 ? exactIndex
          : item.trajectory_kind === 'child' ? -1
            : remainingReasoning.findIndex((part) => !part.id);
        const providerPart = providerIndex >= 0
          ? remainingReasoning.splice(providerIndex, 1)[0]
          : undefined;
        const text = providerPart?.reasoning || providerPart?.text || item.summary;
        if (text?.trim()) projected.push(activityReasoningPart(item, text));
        return;
      }
      projected.push(activityReasoningPart(item, item.summary || 'Atividade atualizada.'));
    });

    remainingReasoning.forEach((part, index) => {
      const text = part.reasoning || part.text || '';
      if (!text.trim()) return;
      projected.push({
        type: 'reasoning',
        id: part.id || `${message.id}:reasoning:${index}`,
        text,
      });
    });
    projected.push(...sourceParts.filter((part) => part.type !== 'reasoning'));

    const turnId = messageTurnId(message);
    const turn = turnById.get(turnId);
    return {
      ...message,
      content: projected,
      metadata: {
        ...(message.metadata || {}),
        custom: {
          ...(message.metadata?.custom || {}),
          ...(turnId ? { turn_id: turnId } : {}),
          ...(turn?.outcome_status ? { run_outcome: turn.outcome_status } : {}),
          ...(turn?.started_at ? { run_started_at: turn.started_at } : {}),
          ...(turn?.completed_at ? { run_completed_at: turn.completed_at } : {}),
        },
      },
    };
  };

  const projectedMessages = sourceMessages.map((message) => (
    projectMessage(message, activityForMessage(sourceMessages, message, activity))
  ));

  const unassigned = activity.filter((item) => !assignedActivityIds.has(item.id));
  const groups = new Map();
  unassigned.forEach((item) => {
    const key = item.parent_turn_id || item.turn_id || 'unassigned';
    groups.set(key, [...(groups.get(key) || []), item]);
  });
  const orderedTurnIds = [...turnById.values()]
    .filter((turn) => Number.isFinite(Date.parse(turn.started_at || '')))
    .sort((left, right) => {
      const difference = Date.parse(left.started_at) - Date.parse(right.started_at);
      return difference || String(left.id).localeCompare(String(right.id));
    })
    .map((turn) => turn.id);
  const turnOrder = new Map(orderedTurnIds.map((turnId, index) => [turnId, index]));

  groups.forEach((items, turnId) => {
    if (!items.some((item) => shouldProjectActivityItem(item, showReasoning))) return;
    const orphanMessage = projectMessage({
      id: `activity-only:${turnId}`,
      role: 'assistant',
      status: { type: 'complete' },
      content: [],
      ...(turnId !== 'unassigned' ? { turn_id: turnId } : {}),
      metadata: { custom: turnId !== 'unassigned' ? { turn_id: turnId } : {} },
    }, items);

    const lastRelatedMessage = projectedMessages.reduce((lastIndex, message, index) => (
      messageTurnId(message) === turnId ? index : lastIndex
    ), -1);
    if (lastRelatedMessage >= 0) {
      projectedMessages.splice(lastRelatedMessage + 1, 0, orphanMessage);
      return;
    }

    const orphanOrder = turnOrder.get(turnId);
    if (orphanOrder === undefined) {
      projectedMessages.push(orphanMessage);
      return;
    }

    const nextRelatedTurn = projectedMessages.findIndex((message) => {
      const messageOrder = turnOrder.get(messageTurnId(message));
      return messageOrder !== undefined && messageOrder > orphanOrder;
    });
    projectedMessages.splice(
      nextRelatedTurn >= 0 ? nextRelatedTurn : projectedMessages.length,
      0,
      orphanMessage,
    );
  });
  return projectedMessages;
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
 * Build the local chat snapshot after observing a streamed turn.
 *
 * React/Zustand updates are asynchronous, so the store can still expose the
 * placeholder assistant message (or omit the just-added user message) when
 * the ReadableStream resolves.  Complete the snapshot from the stream's
 * accumulated text. Assistant output remains owned by the backend; only a
 * received lifecycle outcome can mark the local answer complete.
 * Reasoning accepts identified live parts or the legacy saved string. Live
 * segment identities survive completion without creating another text cache.
 */
export function completeWorkspaceChatSnapshot(messages, userMessage, assistantMessageId, text, reasoning = '', turnId = null, isComplete = true) {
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
  if (Array.isArray(reasoning)) assistantContent.push(...reasoning);
  else if (reasoning) assistantContent.push({ type: 'reasoning', reasoning });
  assistantContent.push({ type: 'text', text: text || '' });

  const completedAssistant = {
    id: assistantMessageId,
    role: 'assistant',
    status: { type: isComplete ? 'complete' : 'in_progress' },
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
  return { messages };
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
      if (typeof item.execution_ready_at === 'string') {
        turn.execution_ready_at = item.execution_ready_at;
      }
      if (typeof item.ready_for_next_run === 'boolean') {
        turn.ready_for_next_run = item.ready_for_next_run;
      }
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

  return { activity };
}

/** Project an incoming SSE event through the same client-side allow-list. */
export function projectLiveTurnActivity(eventType, data = {}, index = 0) {
  if (eventType === 'execution_readiness') return null;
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
    step_id: data.step_id || (eventTypeValue === 'reasoning' ? `reasoning:${index}` : undefined),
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

function resolveQueueConversationId(threads, threadId) {
  const durableThreadId = resolveDurableConversationId(threads, threadId);
  if (durableThreadId) return durableThreadId;
  const thread = (Array.isArray(threads) ? threads : []).find((candidate) => candidate?.id === threadId);
  return [...(thread?.turns || [])]
    .reverse()
    .find((turn) => isRootTrajectory(turn) && turn?.conversation_id)?.conversation_id || null;
}

function isRootTrajectory(item) {
  return item?.trajectory_kind !== 'child' && !item?.parent_turn_id;
}

function mergeWorkspaceTurns(existingTurns, incomingTurns) {
  const byId = new Map(hydrateWorkspaceTurns(existingTurns).map((turn) => [turn.id, turn]));
  const statusRank = {
    running: 1,
    awaiting_input: 2,
    waiting_for_input: 2,
    completed: 3,
    failed: 3,
    stopped: 3,
    cancelled: 3,
  };

  hydrateWorkspaceTurns(incomingTurns).forEach((incoming) => {
    const existing = byId.get(incoming.id);
    if (!existing) {
      byId.set(incoming.id, incoming);
      return;
    }

    const merged = { ...existing, ...incoming };
    for (const field of [
      'workspace_id', 'conversation_id', 'started_at', 'completed_at',
      'trajectory_id', 'parent_turn_id', 'trajectory_kind', 'trajectory_label',
    ]) {
      if (incoming[field] == null && existing[field] != null) merged[field] = existing[field];
    }
    if ((statusRank[existing.outcome_status] || 0) > (statusRank[incoming.outcome_status] || 0)) {
      merged.outcome_status = existing.outcome_status;
      merged.completed_at = existing.completed_at || incoming.completed_at;
    }
    byId.set(incoming.id, merged);
  });

  return Array.from(byId.values()).sort((left, right) => {
    const leftTime = left.started_at ? Date.parse(left.started_at) : 0;
    const rightTime = right.started_at ? Date.parse(right.started_at) : 0;
    if (leftTime !== rightTime) return leftTime - rightTime;
    return String(left.id).localeCompare(String(right.id));
  });
}

export function findLiveTurnId(threads, threadId) {
  const thread = (Array.isArray(threads) ? threads : [])
    .find((candidate) => candidate?.id === threadId);
  return thread?.turns?.find((turn) => (
    isRootTrajectory(turn) && ['running', 'awaiting_input', 'waiting_for_input'].includes(turn?.outcome_status)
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

export function createRemoteThreadListAdapter({ apiBase, workspaceId }) {
  const conversationsUrl = `${apiBase}/workspace/${workspaceId}/conversations`;
  const isCurrentWorkspace = () => (
    workspaceId != null
    && String(useWorkspaceStore.getState().currentWorkspace?.id) === String(workspaceId)
  );
  const toRemoteThread = (conversation) => ({
    status: 'regular',
    remoteId: conversation.id,
    title: conversation.title || 'Nova Conversa',
    ...(conversation.updated_at || conversation.created_at
      ? { lastMessageAt: new Date(conversation.updated_at || conversation.created_at) }
      : {}),
  });
  const request = async (url, options, fallbackMessage) => {
    let response;
    try {
      response = await fetch(url, options);
    } catch (error) {
      const message = error?.message || fallbackMessage;
      if (isCurrentWorkspace()) useWorkspaceStore.setState({ error: message });
      throw error;
    }
    if (!response.ok) {
      const detail = await response.json().catch(() => ({}));
      const error = new Error(detail.detail || `${fallbackMessage} (HTTP ${response.status}).`);
      error.status = response.status;
      if (isCurrentWorkspace()) useWorkspaceStore.setState({ error: error.message });
      throw error;
    }
    return response.json();
  };
  return {
    storeKey: `maestro-workspace:${apiBase}:${workspaceId || 'unbound'}`,
    list: async () => {
      if (!workspaceId) return { threads: [] };
      const conversations = await request(
        conversationsUrl,
        undefined,
        'Não foi possível carregar as conversas',
      );
      const catalog = Array.isArray(conversations) ? conversations : [];
      if (!isCurrentWorkspace()) return { threads: catalog.map(toRemoteThread) };
      const state = useWorkspaceStore.getState();
      if (state.conversationsLoadedForWorkspace !== workspaceId) {
        const selectedConversation = catalog.find((conversation) => conversation.id === state.activeThreadId)
          || catalog[0]
          || null;
        if (selectedConversation) {
          state.switchThread(selectedConversation.id, selectedConversation);
        } else {
          state.switchThread(null);
        }
        useWorkspaceStore.setState({ conversationsLoadedForWorkspace: workspaceId });
      }
      return { threads: catalog.map(toRemoteThread) };
    },
    fetch: async (threadId) => {
      const conversation = await request(
        `${conversationsUrl}/${encodeURIComponent(threadId)}`,
        undefined,
        'Não foi possível carregar a conversa',
      );
      if (isCurrentWorkspace()) useWorkspaceStore.getState().ensureConversationRuntime(conversation);
      return toRemoteThread(conversation);
    },
    initialize: async () => {
      const conversation = await request(
        conversationsUrl,
        {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ title: 'Nova Conversa' }),
        },
        'Não foi possível criar a conversa',
      );
      if (isCurrentWorkspace()) useWorkspaceStore.getState().ensureConversationRuntime(conversation);
      return { remoteId: conversation.id };
    },
    rename: async (threadId, title) => {
      await request(
        `${conversationsUrl}/${encodeURIComponent(threadId)}`,
        {
          method: 'PATCH',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ title }),
        },
        'Não foi possível renomear a conversa',
      );
    },
    delete: async (threadId) => {
      const data = await request(
        `${conversationsUrl}/${encodeURIComponent(threadId)}`,
        { method: 'DELETE' },
        'Não foi possível excluir a conversa',
      );
      if (!isCurrentWorkspace()) return;
      const store = useWorkspaceStore.getState();
      store.removeConversationRuntime(threadId);
      const replacement = data?.replacement_conversation;
      if (replacement && !useWorkspaceStore.getState().activeThreadId) {
        useWorkspaceStore.getState().switchThread(replacement.id, replacement);
      }
    },
    archive: async () => {
      throw new Error('Arquivamento de conversas não é suportado pelo WorkspaceStore.');
    },
    generateTitle: async () => new ReadableStream({
      start(controller) {
        controller.close();
      },
    }),
  };
}

/**
 * useMaestroRuntimeAdapter
 * A custom React hook that adapts the Maestro backend SSE stream and state to the @assistant-ui/react runtime.
 * Resolves Issue #52 (SSE Token Streaming) and Issue #80 (Multi-Thread Workspace Architecture).
 *
 * @param {Object} props
 * @param {string} props.workspaceId - The current active workspace ID
 * @param {string} [props.apiBase] - The base URL for the API
 * @returns {Object} { messages, activity, isRunning, ... }
 */
export function useMaestroRuntimeAdapter({ workspaceId, apiBase = API_BASE }) {
  const activeThreadId = useWorkspaceStore(state => state.activeThreadId);
  const activeThread = useWorkspaceStore(state => state.threads.find(t => t.id === activeThreadId));
  const updateThreadState = useWorkspaceStore(state => state.updateThreadState);
  const currentWorkspaceId = useWorkspaceStore(state => state.currentWorkspace?.id);
  const conversationsLoadedForWorkspace = useWorkspaceStore(state => state.conversationsLoadedForWorkspace);
  
  const messages = (activeThread?.messages?.length > 0) ? activeThread.messages : [WELCOME_MESSAGE];
  const activity = activeThread?.activity || [];
  const turns = activeThread?.turns || [];
  const activeTurn = turns.filter(isRootTrajectory).at(-1) || null;
  const activeCheckpoint = activeThread?.checkpointData || null;
  const sdkConversationId = activeThread?.sdkConversationId || null;

  const [isRunning, setIsRunning] = useState(false);
  const [activeStreamTurnId, setActiveStreamTurnId] = useState(null);
  const [sendError, setSendError] = useState(null);
  const regularAbortControllerRef = useRef(null);
  const regularStreamsRef = useRef(new Map());
  const activeStreamThreadIdRef = useRef(null);
  const activeStreamTurnIdRef = useRef(null);
  const activityHistoryLoadsRef = useRef(new Map());
  const messageQueuesRef = useRef(new Map());
  const queueBusyTurnRef = useRef(new Map());
  const queueHydratedItemsRef = useRef(new Map());
  const queueHydrationRef = useRef(new Map());
  const queueAdmissionChainsRef = useRef(new Map());
  const queueReadinessSettledRef = useRef(new Set());
  const dispatchRootMessageRef = useRef(null);

  useEffect(() => {
    setSendError(null);
  }, [workspaceId]);

  const setActiveStreamTurn = useCallback((turnId) => {
    const nextTurnId = turnId || null;
    activeStreamTurnIdRef.current = nextTurnId;
    setActiveStreamTurnId(nextTurnId);
  }, []);

  const settleQueueReadiness = useCallback((targetThreadId, turn) => {
    if (!targetThreadId || !turn?.id || turn.ready_for_next_run !== true) return false;
    const queue = messageQueuesRef.current.get(targetThreadId);
    if (!queue) return false;
    const readinessKey = `${targetThreadId}:${turn.id}`;
    if (queueReadinessSettledRef.current.has(readinessKey)) return false;
    queueReadinessSettledRef.current.add(readinessKey);
    queueBusyTurnRef.current.delete(targetThreadId);
    queue.notifyIdle();
    return true;
  }, []);

  const reconcileQueueReadiness = useCallback(async (targetThreadId = null) => {
    const threadId = targetThreadId || useWorkspaceStore.getState().activeThreadId;
    const thread = useWorkspaceStore.getState().threads.find((candidate) => candidate.id === threadId);
    const latestRoot = [...(thread?.turns || [])].reverse().find(isRootTrajectory);
    return settleQueueReadiness(threadId, latestRoot);
  }, [settleQueueReadiness]);

  const updateThreadMessages = useCallback((targetThreadId, updater) => {
    if (!targetThreadId) return;
    const currentMsgs = useWorkspaceStore.getState().threads.find(t => t.id === targetThreadId)?.messages || [WELCOME_MESSAGE];
    const nextMsgs = typeof updater === 'function' ? updater(currentMsgs) : updater;
    const stream = regularStreamsRef.current.get(workspaceId);
    if (stream?.threadId === targetThreadId) stream.messages = nextMsgs;
    updateThreadState(targetThreadId, { messages: nextMsgs });
  }, [workspaceId, updateThreadState]);

  const updateThreadActivity = useCallback((targetThreadId, updater, options = {}) => {
    if (!targetThreadId) return;
    const currentActivity = useWorkspaceStore.getState().threads.find(t => t.id === targetThreadId)?.activity || [];
    const nextActivity = typeof updater === 'function' ? updater(currentActivity) : updater;
    const projectedActivity = hydrateWorkspaceTurnActivity(nextActivity).activity;
    const byActivity = new Map();
    projectedActivity.forEach((item) => {
      const key = `${item.turn_id || item.id}:${item.trajectory_id || 'main'}:${item.id}`;
      const current = byActivity.get(key);
      // Live SSE and reloaded history share the application activity ID.
      // Tool completion updates that activity; separate calls keep separate IDs.
      byActivity.set(key,
        current && item.event_type === 'tool'
          ? { ...item, created_at: current.created_at, sequence: current.sequence }
          : item);
    });
    const safeActivity = Array.from(byActivity.values()).sort((left, right) => {
      const leftTime = left.created_at ? Date.parse(left.created_at) : 0;
      const rightTime = right.created_at ? Date.parse(right.created_at) : 0;
      if (leftTime !== rightTime && Number.isFinite(leftTime) && Number.isFinite(rightTime)) {
        return leftTime - rightTime;
      }
      return (left.sequence ?? 0) - (right.sequence ?? 0);
    });
    if (options.deriveStatus === false) {
      updateThreadState(targetThreadId, { activity: safeActivity });
      return;
    }

    const currentTurns = useWorkspaceStore.getState().threads.find(t => t.id === targetThreadId)?.turns || [];
    const turnsById = new Map(hydrateWorkspaceTurns(currentTurns).map((turn) => [turn.id, turn]));
    safeActivity.forEach((item) => {
      if (!item.turn_id || !isRootTrajectory(item)) return;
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
    const latestTurn = Array.from(turnsById.values()).filter(isRootTrajectory).at(-1);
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
      turns: Array.from(turnsById.values()),
      ...(analysisStatus ? { analysisStatus } : {}),
    });
  }, [updateThreadState]);

  const fetchActivityHistoryPage = useCallback((targetThreadId, cursor = null) => {
    if (!workspaceId || !targetThreadId) return Promise.resolve(false);

    const query = [];
    if (targetThreadId !== 'default') query.push(`conversation_id=${encodeURIComponent(targetThreadId)}`);
    if (cursor) query.push(`cursor=${encodeURIComponent(cursor)}`);
    const url = `${apiBase}/workspace/${workspaceId}/activity${query.length ? `?${query.join('&')}` : ''}`;
    const state = useWorkspaceStore.getState();
    if (!state.threads.some((thread) => thread.id === targetThreadId)) return Promise.resolve(false);
    if (state.currentWorkspace?.id && state.currentWorkspace.id !== workspaceId) return Promise.resolve(false);
    if (state.conversationsLoadedForWorkspace && state.conversationsLoadedForWorkspace !== workspaceId) {
      return Promise.resolve(false);
    }

    // A workspace switch can recreate 'default' while this request is pending.
    const stillOwnsHistory = () => {
      const current = useWorkspaceStore.getState();
      return current.currentWorkspace?.id === state.currentWorkspace?.id
        && current.conversationsLoadedForWorkspace === state.conversationsLoadedForWorkspace
        && current.threads.some((thread) => thread.id === targetThreadId);
    };

    updateThreadState(targetThreadId, {
      activityHistoryWorkspaceId: workspaceId,
      activityHistoryStatus: 'loading',
      activityHistoryError: null,
    });

    return (async () => {
      try {
        const response = await fetch(url);
        if (!stillOwnsHistory()) return false;
        if (!response?.ok) {
          const error = new Error(`Activity history request failed: HTTP ${response?.status || 'unknown'}`);
          error.status = response?.status;
          throw error;
        }
        const page = await response.json();
        if (!stillOwnsHistory()) return false;
        if (!page || !Array.isArray(page.activity) || !Array.isArray(page.turns)) {
          throw new Error('Activity history response has an invalid shape.');
        }

        const hasMore = typeof page.has_more === 'boolean' ? page.has_more : null;
        const nextCursor = typeof page.next_cursor === 'string' && page.next_cursor
          ? page.next_cursor
          : null;
        if (hasMore === true && (!nextCursor || nextCursor === cursor)) {
          const error = new Error('Activity history cursor did not advance.');
          error.cursorInvalid = true;
          throw error;
        }

        updateThreadActivity(targetThreadId, (previous) => [...previous, ...page.activity], {
          deriveStatus: false,
        });
        const currentThread = useWorkspaceStore.getState().threads
          .find((thread) => thread.id === targetThreadId);
        const mergedTurns = mergeWorkspaceTurns(currentThread?.turns, page.turns);
        const mergedActivity = currentThread?.activity || [];
        const waitingTurnIds = new Set(mergedTurns
          .filter((turn) => isRootTrajectory(turn)
            && ['awaiting_input', 'waiting_for_input'].includes(turn.outcome_status))
          .map((turn) => turn.id));
        const latestCheckpoint = [...mergedActivity].reverse().find((item) => (
          isRootTrajectory(item)
          && item.event_type === 'checkpoint'
          && item.status === 'awaiting_input'
          && waitingTurnIds.has(item.turn_id)
        ));
        const checkpointData = latestCheckpoint?.metadata?.checkpoint_id
          ? {
              checkpoint_id: latestCheckpoint.metadata.checkpoint_id,
              turn_id: latestCheckpoint.turn_id,
              pergunta: latestCheckpoint.summary,
              opcoes: latestCheckpoint.metadata.options || [],
            }
          : null;
        const canRestoreCheckpoint = Boolean(checkpointData) && hasMore === false;
        const latestTurn = mergedTurns.filter(isRootTrajectory).at(-1);
        const hydratedAnalysisStatus = latestTurn?.outcome_status === 'completed'
          ? 'concluido'
          : latestTurn?.outcome_status === 'stopped' || latestTurn?.outcome_status === 'cancelled'
            ? 'parado'
            : latestTurn?.outcome_status === 'failed'
              ? 'erro'
              : latestTurn?.outcome_status === 'running'
                ? 'analisando'
                : null;

        updateThreadState(targetThreadId, {
          turns: mergedTurns,
          activityHistoryWorkspaceId: workspaceId,
          activityHistoryCursor: hasMore ? nextCursor : null,
          activityHistoryHasMore: hasMore,
          activityHistoryStatus: hasMore === null ? 'unsupported' : 'ready',
          activityHistoryError: hasMore === null
            ? 'O servidor não informou se há continuação; o histórico pode estar incompleto.'
            : null,
          activityHistoryRestartRequired: false,
          ...(canRestoreCheckpoint
            ? { checkpointData, analysisStatus: 'checkpoint' }
            : hasMore === false
              ? {
                  checkpointData: null,
                  ...(hydratedAnalysisStatus ? { analysisStatus: hydratedAnalysisStatus } : {}),
                }
              : {}),
        });
        return true;
      } catch (error) {
        if (!stillOwnsHistory()) return false;
        const restartRequired = Boolean(cursor && (error?.status === 400 || error?.cursorInvalid));
        updateThreadState(targetThreadId, {
          activityHistoryWorkspaceId: workspaceId,
          activityHistoryStatus: 'error',
          activityHistoryError: restartRequired
            ? 'O cursor de continuação foi rejeitado. Reinicie a continuação para tentar novamente.'
            : 'Não foi possível carregar a continuação do histórico. A atividade já exibida foi preservada.',
          ...(restartRequired
            ? {
                activityHistoryCursor: null,
                activityHistoryHasMore: true,
                activityHistoryRestartRequired: true,
              }
            : {}),
        });
        console.warn('Aviso ao carregar histórico de atividade do workspace:', error);
        return false;
      }
    })();
  }, [apiBase, updateThreadActivity, updateThreadState, workspaceId]);

  const loadActivityHistory = useCallback((targetThreadId, initialCursor = null) => {
    if (!workspaceId || !targetThreadId) return Promise.resolve(false);
    const requestKey = `${workspaceId}:${targetThreadId}`;
    const pending = activityHistoryLoadsRef.current.get(requestKey);
    if (pending) return pending;

    let load;
    load = fetchActivityHistoryPage(targetThreadId, initialCursor).finally(() => {
      if (activityHistoryLoadsRef.current.get(requestKey) === load) {
        activityHistoryLoadsRef.current.delete(requestKey);
      }
    });
    activityHistoryLoadsRef.current.set(requestKey, load);
    return load;
  }, [fetchActivityHistoryPage, workspaceId]);

  const loadMoreActivity = useCallback(() => {
    const state = useWorkspaceStore.getState();
    const targetThreadId = state.activeThreadId;
    const thread = state.threads.find((item) => item.id === targetThreadId);
    if (!thread || (thread.activityHistoryHasMore !== true && thread.activityHistoryStatus !== 'error')) {
      return Promise.resolve(false);
    }
    const cursor = thread.activityHistoryRestartRequired
      ? null
      : thread.activityHistoryCursor || null;
    return loadActivityHistory(targetThreadId, cursor);
  }, [loadActivityHistory]);

  const appendLiveActivity = useCallback((targetThreadId, eventType, data, index = 0) => {
    const item = projectLiveTurnActivity(eventType, data, index);
    if (!item) return;
    updateThreadActivity(targetThreadId, (prev) => [...prev, item]);
  }, [updateThreadActivity]);

  const setMessages = useCallback((updater) => {
    updateThreadMessages(useWorkspaceStore.getState().activeThreadId, updater);
  }, [updateThreadMessages]);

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
    if (regularAbortControllerRef.current) {
      const activeRegularContext = regularStreamsRef.current.get(workspaceId);
      if (activeRegularContext?.controller === regularAbortControllerRef.current) {
        regularStreamsRef.current.delete(workspaceId);
      }
      regularAbortControllerRef.current.abort();
      regularAbortControllerRef.current = null;
    }
    setIsRunning(false);

    // Cancellation waits for backend confirmation before completing messages.
    const targetTid = activeStreamThreadIdRef.current || useWorkspaceStore.getState().activeThreadId;
    if (targetTid && !preserveTurnContext) {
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
    let turnId = activeStreamTurnIdRef.current || findLiveTurnId(useWorkspaceStore.getState().threads, targetThreadId);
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
            .find((turn) => isRootTrajectory(turn) && ['running', 'awaiting_input', 'waiting_for_input'].includes(turn.outcome_status))?.id;
        }
      } catch (error) {
        console.warn('Aviso ao localizar turno ativo do workspace:', error);
      }
    }
    if (!turnId) {
      stopStream({ preserveTurnContext: true });
      if (targetThreadId) {
        updateThreadState(targetThreadId, {
          analysisStatus: 'analisando',
          analysisMessage: 'Aguardando confirmação do encerramento no servidor.',
          chatNeedsReconciliation: true,
        });
      }
      return false;
    }

    // Freeze the browser-visible snapshot before waiting on the server-side
    // cancellation. Otherwise chunks received during the POST latency keep
    // extending an answer the user has already interrupted. Keep the turn
    // refs until cancellation can be reconciled with the backend outcome.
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

    let activityData = null;
    try {
      const conversationQuery = targetThreadId && targetThreadId !== 'default'
        ? `?conversation_id=${encodeURIComponent(targetThreadId)}`
        : '';
      const activityResponse = await fetch(
        `${apiBase}/workspace/${workspaceId}/activity${conversationQuery}`
      );
      if (activityResponse.ok) activityData = await activityResponse.json();
    } catch (error) {
      console.warn('Aviso ao verificar prontidão após cancelamento:', error);
    }

    const hydrated = hydrateWorkspaceTurnActivity(activityData?.activity);
    const hydratedTurns = hydrateWorkspaceTurns(activityData?.turns);
    const reconciledTurn = hydratedTurns.find((turn) => turn.id === turnId && isRootTrajectory(turn));
    const reconciledStatus = reconciledTurn?.outcome_status;
    const terminalStatuses = ['stopped', 'cancelled', 'completed', 'failed'];
    const ready = reconciledTurn?.ready_for_next_run === true
      && terminalStatuses.includes(reconciledStatus);

    if (!ready) {
      if (targetThreadId) {
        updateThreadState(targetThreadId, {
          ...hydrated,
          turns: hydratedTurns,
          analysisStatus: 'analisando',
          analysisMessage: cancelResponse?.status === 409
            ? 'O servidor ainda não confirmou o encerramento deste turno.'
            : 'Cancelamento solicitado. Aguardando confirmação do servidor.',
          chatNeedsReconciliation: true,
        });
        const queueConversationId = resolveQueueConversationId(
          useWorkspaceStore.getState().threads,
          targetThreadId,
        );
        if (queueConversationId) {
          queueHydrationRef.current.delete(`${workspaceId}:${queueConversationId}`);
        }
      }
      return false;
    }

    const analysisStatus = ['stopped', 'cancelled'].includes(reconciledStatus)
      ? 'parado'
      : reconciledStatus === 'completed'
        ? 'concluido'
        : 'erro';
    if (targetThreadId) {
      updateThreadMessages(targetThreadId, (prev) => prev.map((message) => (
        message.role === 'assistant' && (message.turn_id || message.metadata?.custom?.turn_id) === turnId
          && message.status?.type === 'in_progress'
          ? { ...message, status: { type: 'complete' } }
          : message
      )));
      updateThreadState(targetThreadId, {
        ...hydrated,
        turns: hydratedTurns,
        analysisStatus,
        checkpointData: null,
        chatNeedsReconciliation: true,
      });
      settleQueueReadiness(targetThreadId, reconciledTurn);
    }
    activeStreamThreadIdRef.current = null;
    setActiveStreamTurn(null);
    return ['stopped', 'cancelled'].includes(reconciledStatus);
  }, [workspaceId, apiBase, setActiveStreamTurn, settleQueueReadiness, stopStream, updateThreadMessages, updateThreadState]);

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
        .map(serializeWorkspaceChatMessage)
        .filter((message) => !(message.role === 'assistant' && message.turn_id));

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
    if (regularStreamsRef.current.get(workspaceId)?.threadId === activeThreadId) return;
    if (selectedThread.messages?.length > 0 && selectedThread.messages[0] !== WELCOME_MESSAGE && !selectedThread.chatNeedsReconciliation) {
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
        // A send may have started while this navigation read was in flight.
        if (regularStreamsRef.current.get(workspaceId)?.threadId === activeThreadId) return;
        if (data.sdk_conversation_id) {
          updateThreadState(activeThreadId, { sdkConversationId: data.sdk_conversation_id });
        }
        if (data.messages && Array.isArray(data.messages) && data.messages.length > 0) {
          const hydrated = hydrateWorkspaceChatHistory(data.messages);
          const currentThread = useWorkspaceStore.getState().threads.find((thread) => thread.id === activeThreadId);
          const answers = new Map(hydrated.messages
            .filter((message) => message.role === 'assistant' && message.turn_id)
            .map((message) => [message.turn_id, message]));
          const latestServerUserTurn = [...hydrated.messages].reverse().find(
            (message) => message.role === 'user' && message.turn_id && isRootTrajectory(
              currentThread?.turns?.find((turn) => turn.id === message.turn_id)
            )
          );
          // History and activity arrive independently. Missing output keeps
          // navigation recovery pending even if activity has not arrived yet.
          const latestServerTurnStillNeedsAnswer = Boolean(
            latestServerUserTurn && !answers.has(latestServerUserTurn.turn_id)
          );
          if (currentThread?.chatNeedsReconciliation && currentThread.messages?.length) {
            // Reconcile only server-owned answers. Keep local user/steering
            // messages and partial output whose durable answer is not ready.
            const representedTurns = new Set();
            let reconciled = false;
            const messages = currentThread.messages.map((message) => {
              const turnId = message.turn_id || message.metadata?.custom?.turn_id;
              if (message.role !== 'assistant' || !turnId) return message;
              representedTurns.add(turnId);
              const answer = answers.get(turnId);
              if (!answer) return message;
              reconciled = true;
              return { ...answer, id: message.id };
            });
            for (const [turnId, answer] of answers) {
              if (!representedTurns.has(turnId)) {
                messages.push(answer);
                reconciled = true;
              }
            }
            updateThreadState(activeThreadId, {
              messages,
              chatNeedsReconciliation: latestServerTurnStillNeedsAnswer
                || !reconciled
                || messages.some((message) => message.role === 'assistant' && message.status?.type === 'in_progress'),
            });
          } else {
            updateThreadState(activeThreadId, { ...hydrated, chatNeedsReconciliation: latestServerTurnStillNeedsAnswer });
          }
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
  // Follow every advertised cursor before treating the projection as complete.
  useEffect(() => {
    if (!workspaceId || !activeThreadId) return;
    const selectedThread = useWorkspaceStore.getState().threads
      .find((thread) => thread.id === activeThreadId);
    if (!selectedThread) return;

    const sameWorkspace = selectedThread.activityHistoryWorkspaceId === workspaceId;
    const status = sameWorkspace ? selectedThread.activityHistoryStatus : null;
    const requestKey = `${workspaceId}:${activeThreadId}`;
    if (sameWorkspace && status === 'ready' && selectedThread.activityHistoryHasMore === true) return;
    if (sameWorkspace && status === 'loading'
      && activityHistoryLoadsRef.current.has(requestKey)) return;

    const cursor = sameWorkspace ? selectedThread.activityHistoryCursor || null : null;
    void loadActivityHistory(activeThreadId, cursor);
  }, [workspaceId, activeThreadId, currentWorkspaceId, conversationsLoadedForWorkspace, loadActivityHistory]);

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

  const dispatchRootMessage = useCallback(
    async (userContent, targetThreadId = null) => {
      const text = extractUserText(userContent);
      const candidateIds = extractCandidateIds(userContent);
      const streamWorkspaceId = workspaceId;
      const initialStoreState = useWorkspaceStore.getState();
      const showReasoning = typeof userContent?.show_reasoning === 'boolean'
        ? userContent.show_reasoning
        : initialStoreState.showThinking === true;
      const candidateId = userContent?.candidate_id ?? userContent?.candidateId ?? null;
      const autonomousCandidateId = userContent?.autonomous_candidate_id ?? userContent?.autonomousCandidateId ?? null;
      const investigationId = userContent?.investigation_id ?? userContent?.investigationId ?? null;
      const streamThreadId = targetThreadId || initialStoreState.activeThreadId;
      if (!text || !workspaceId) return;

      setSendError(null);

      const initialThread = initialStoreState.threads.find((thread) => thread.id === streamThreadId);
      const streamSdkConversationId = initialThread?.sdkConversationId || sdkConversationId;
      const durableConversationId = resolveQueueConversationId(
        initialStoreState.threads,
        streamThreadId,
      );
      const isStreamWorkspaceVisible = () => {
        const state = useWorkspaceStore.getState();
        if (state.currentWorkspace?.id && state.currentWorkspace.id !== streamWorkspaceId) return false;
        if (
          state.conversationsLoadedForWorkspace
          && state.conversationsLoadedForWorkspace !== streamWorkspaceId
        ) return false;
        return true;
      };

      const clientMessageId = userContent?.client_message_id
        || userContent?.metadata?.custom?.client_message_id
        || createClientMessageId();
      const userMsg = {
        id: clientMessageId,
        role: 'user',
        status: { type: 'complete' },
        content: [{ type: 'text', text }],
        metadata: {
          custom: {
            client_message_id: clientMessageId,
          },
        },
      };

      // Deep-analysis requests remain ordinary Maestro conversation turns.
      // The main AGY agent owns child trajectory launch; sending them through
      // the legacy top-level deep endpoint discards the focused prompt and
      // associates activity with the wrong durable conversation.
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
      const baseMessages = initialThread?.messages?.length
        ? initialThread.messages
        : [WELCOME_MESSAGE];
      let streamMessages = [
        ...baseMessages,
        userMsg,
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
        // Steering can append messages between SSE frames. Read the shared
        // stream snapshot so a later delta cannot overwrite those messages.
        const currentMessages = streamContext?.messages || streamMessages;
        streamMessages = typeof updater === 'function' ? updater(currentMessages) : updater;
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
      const reasoningParts = [];
      let currentReasoningPart = null;
      let activityIndex = 0;
      let rejectedConcurrentTurn = false;
      let receivedTerminalOutcome = false;
      let pendingCheckpointId = null;
      const isAwaitingInput = () => Boolean(pendingCheckpointId && (
        useWorkspaceStore.getState().threads.find((thread) => thread.id === streamThreadId)
          ?.checkpointData?.checkpoint_id === pendingCheckpointId
      ));
      const recordLiveActivity = (eventType, data) => {
        if (data?.turn_id && isRootTrajectory(data)) {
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
          ...reasoningParts.map((part) => ({ ...part })),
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
        const response = await fetch(`${apiBase}/workspace/${streamWorkspaceId}/chat/stream`, {
            method: 'POST',
            headers: {
              'Content-Type': 'application/json',
              'Accept': 'text/event-stream',
            },
            body: JSON.stringify({
              message: text,
              show_reasoning: showReasoning,
              client_message_id: clientMessageId,
              ...(candidateId != null ? { candidate_id: candidateId } : {}),
              ...(candidateIds.length > 0 ? { candidate_ids: candidateIds } : {}),
              ...(autonomousCandidateId != null ? { autonomous_candidate_id: autonomousCandidateId } : {}),
              ...(investigationId ? { investigation_id: investigationId } : {}),
              ...(durableConversationId ? { conversation_id: durableConversationId } : {}),
            }),
            signal: abortController.signal,
          });

        if (!response.ok && response.status === 409) {
            rejectedConcurrentTurn = true;
            updateStreamMessages((prev) =>
              prev.filter((msg) => msg.id !== userMsg.id && msg.id !== assistantMsgId)
            );
            if (isStreamWorkspaceVisible()) {
              setSendError('Já existe uma interação em andamento nesta conversa. Aguarde a conclusão e tente novamente.');
            }
            return;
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
              // Child lifecycle and output remain visible in activity, but
              // cannot supply the root answer or its terminal evidence.
              if (!isRootTrajectory(data)) return;

              if (eventType === 'execution_readiness') {
                const state = useWorkspaceStore.getState();
                const thread = state.threads.find((candidate) => candidate.id === streamThreadId);
                const hydratedTurns = hydrateWorkspaceTurns(thread?.turns || []);
                const nextTurns = hydratedTurns.map((turn) => turn.id === data.turn_id
                  ? {
                      ...turn,
                      outcome_status: data.outcome_status || turn.outcome_status,
                      ready_for_next_run: data.ready_for_next_run === true,
                      consumer_finalized: data.consumer_finalized === true,
                      consumer_cleanup_succeeded: data.consumer_cleanup_succeeded === true,
                      lease_lost: data.lease_lost === true,
                      readiness_reason: data.reason || null,
                    }
                  : turn);
                updateStreamThreadState({ turns: nextTurns });
                const readyTurn = nextTurns.find((turn) => turn.id === data.turn_id);
                if (readyTurn?.ready_for_next_run === true) {
                  settleQueueReadiness(streamThreadId, readyTurn);
                }
              } else if (eventType === 'message' && data.complete) {
                // Final complete message
                const finalText = resolveCompletedChatText(accumulatedText, extractChatEventText(data));
                accumulatedText = finalText;
                updateRegularAssistantMessage();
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
                  const id = data.activity_id != null ? String(data.activity_id) : data.step_id;
                  let part = id ? reasoningParts.find((entry) => entry.id === id) : currentReasoningPart;
                  if (!part) {
                    part = { type: 'reasoning', ...(id ? { id } : {}), reasoning: '' };
                    reasoningParts.push(part);
                  }
                  if (data.delta === false) {
                    part.reasoning = reasoning;
                  } else {
                    part.reasoning += reasoning;
                  }
                  currentReasoningPart = part;
                  updateRegularAssistantMessage();
                }
              } else if (eventType === 'tool_call' || eventType === 'tool_result') {
                currentReasoningPart = null;
              } else if (eventType === 'checkpoint') {
                pendingCheckpointId = data.checkpoint_id;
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
                  receivedTerminalOutcome = true;
                  updateStreamThreadState({ analysisStatus: 'parado', checkpointData: null });
                } else if (data.step === 'agent_run' && data.status === 'completed') {
                  receivedTerminalOutcome = true;
                  updateStreamThreadState({ analysisStatus: 'concluido', checkpointData: null });
                }
              } else if (eventType === 'error') {
                receivedTerminalOutcome = true;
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
          if (!receivedTerminalOutcome && !isAwaitingInput() && isStreamWorkspaceVisible() && !abortController.signal.aborted) {
            setSendError('A conexão com a execução foi encerrada antes da confirmação do resultado.');
          }
      } catch (err) {
        console.error('Erro no chat stream:', err);
        if (err?.name !== 'AbortError' && isStreamWorkspaceVisible()) {
          setSendError(err.message || 'A conexão com a execução foi interrompida.');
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
        // Only backend lifecycle events complete an answer. A closed SSE
        // connection says nothing about the durable turn's outcome.
        if (!rejectedConcurrentTurn) {
          const confirmedStop = useWorkspaceStore.getState().threads
            .find((thread) => thread.id === streamThreadId)?.turns?.some((turn) => (
              turn.id === completedTurnId && isRootTrajectory(turn)
              && ['stopped', 'cancelled'].includes(turn.outcome_status)
            ));
          const finalMessages = completeWorkspaceChatSnapshot(
            streamContext?.messages || streamMessages,
            userMsg,
            assistantMsgId,
            accumulatedText,
            reasoningParts,
            completedTurnId,
            receivedTerminalOutcome || isAwaitingInput() || confirmedStop,
          ).filter((message) => message.id !== assistantMsgId || completedTurnId || accumulatedText || reasoningParts.length);
          streamMessages = finalMessages;
          if (streamContext) streamContext.messages = finalMessages;
          if (isStreamWorkspaceVisible()) {
            updateThreadMessages(streamThreadId, finalMessages);
            updateThreadState(streamThreadId, { chatNeedsReconciliation: !receivedTerminalOutcome });
          }
          // The backend owns this answer, even if the connection closed before
          // its first turn ID arrived. Keep browser-owned legacy history usable.
          await saveChatHistory(finalMessages.filter((message) => message.id !== assistantMsgId), streamThreadId, streamSdkConversationId);
        }
        if (ownsStreamLifecycle && isStreamWorkspaceVisible()) setIsRunning(false);
      }
    },
    [workspaceId, apiBase, appendLiveActivity, saveChatHistory, sdkConversationId, setActiveStreamTurn, settleQueueReadiness, updateThreadMessages, updateThreadState]
  );

  dispatchRootMessageRef.current = dispatchRootMessage;

  const getMessageQueue = useCallback((targetThreadId) => {
    if (!targetThreadId) return null;
    const existing = messageQueuesRef.current.get(targetThreadId);
    if (existing) return existing;

    let controller = null;
    controller = createMessageQueue({
      run: (message) => {
        controller.notifyBusy();
        return dispatchRootMessageRef.current?.(message, targetThreadId);
      },
    });
    messageQueuesRef.current.set(targetThreadId, controller);
    return controller;
  }, []);

  const ensureQueueBlockedForTurn = useCallback((targetThreadId, turn) => {
    const queue = getMessageQueue(targetThreadId);
    if (!queue || !turn?.id) return queue;
    const activeStatus = ['running', 'awaiting_input', 'waiting_for_input'].includes(turn.outcome_status);
    const blocksQueue = turn.ready_for_next_run === false || activeStatus;
    if (!blocksQueue) return queue;
    if (queueBusyTurnRef.current.get(targetThreadId) !== turn.id) {
      queue.notifyBusy();
      queueBusyTurnRef.current.set(targetThreadId, turn.id);
    }
    return queue;
  }, [getMessageQueue]);

  const makeNativeQueueMessage = useCallback((envelope, clientMessageId) => ({
    role: 'user',
    content: [{ type: 'text', text: envelope.message }],
    steer: false,
    client_message_id: clientMessageId,
    candidate_id: envelope.candidate_id,
    candidateIds: envelope.candidate_ids || [],
    autonomous_candidate_id: envelope.autonomous_candidate_id,
    investigation_id: envelope.investigation_id,
    show_reasoning: envelope.show_reasoning === true,
    metadata: {
      custom: {
        client_message_id: clientMessageId,
        queue_envelope: envelope,
      },
    },
  }), []);

  const hydrateDurableQueue = useCallback((targetThreadId, conversationId) => {
    if (!workspaceId || !targetThreadId || !conversationId) return Promise.resolve(null);
    const hydrationKey = `${workspaceId}:${conversationId}`;
    const existing = queueHydrationRef.current.get(hydrationKey);
    if (existing) return existing;

    const hydration = (async () => {
      const response = await fetch(
        `${apiBase}/workspace/${workspaceId}/conversations/${encodeURIComponent(conversationId)}/queue`
      );
      if (!response.ok) throw new Error(`Queue recovery error HTTP ${response.status}`);
      const snapshot = await response.json();
      const queue = getMessageQueue(targetThreadId);
      if (!queue) return snapshot;
      const blockingTurn = snapshot?.blocking_turn || null;
      const hydratedIds = queueHydratedItemsRef.current.get(targetThreadId) || new Set();
      queueHydratedItemsRef.current.set(targetThreadId, hydratedIds);

      queue.hold();
      try {
        ensureQueueBlockedForTurn(targetThreadId, blockingTurn);
        const items = snapshot?.items || [];
        for (const item of items) {
          if (!item?.client_message_id || hydratedIds.has(item.client_message_id)) continue;
          const envelope = item.envelope || { message: item.content || '', candidate_ids: [] };
          if (!envelope.message) continue;
          queue.adapter.enqueue(makeNativeQueueMessage(envelope, item.client_message_id));
          hydratedIds.add(item.client_message_id);
        }

        if (snapshot?.paused === true) {
          if (!queueBusyTurnRef.current.has(targetThreadId)) queue.notifyBusy();
          queue.notifyCancelled();
          queue.notifyIdle();
          queueBusyTurnRef.current.delete(targetThreadId);
        } else if (blockingTurn?.ready_for_next_run === true) {
          settleQueueReadiness(targetThreadId, blockingTurn);
        }
      } finally {
        queue.release();
      }
      return snapshot;
    })().catch((error) => {
      queueHydrationRef.current.delete(hydrationKey);
      throw error;
    });

    queueHydrationRef.current.set(hydrationKey, hydration);
    return hydration;
  }, [apiBase, ensureQueueBlockedForTurn, getMessageQueue, makeNativeQueueMessage, settleQueueReadiness, workspaceId]);

  const onNewMessage = useCallback(async (userContent, targetThreadId = null) => {
    const text = extractUserText(userContent);
    if (!text || !workspaceId) return null;
    const state = useWorkspaceStore.getState();
    const streamThreadId = targetThreadId || state.activeThreadId;
    const thread = state.threads.find((candidate) => candidate.id === streamThreadId);
    const blockingTurn = [...(thread?.turns || [])].reverse().find(isRootTrajectory) || null;
    const durableConversationId = resolveQueueConversationId(state.threads, streamThreadId);

    // A conversation without a prior root has nothing to queue behind yet.
    if (!blockingTurn || !durableConversationId) {
      return dispatchRootMessage(userContent, streamThreadId);
    }

    let queueSnapshot = null;
    try {
      queueSnapshot = await hydrateDurableQueue(streamThreadId, durableConversationId);
    } catch (error) {
      console.error('Erro ao recuperar fila durável da conversa:', error);
      setSendError(error.message || 'Não foi possível recuperar a fila da conversa.');
      return null;
    }

    const queue = ensureQueueBlockedForTurn(
      streamThreadId,
      queueSnapshot?.blocking_turn || blockingTurn,
    );
    const clientMessageId = userContent?.client_message_id
      || userContent?.metadata?.custom?.client_message_id
      || createClientMessageId();
    const candidateIds = extractCandidateIds(userContent);
    const envelope = {
      message: text,
      candidate_ids: candidateIds,
      ...(userContent?.candidate_id != null || userContent?.candidateId != null
        ? { candidate_id: userContent?.candidate_id ?? userContent?.candidateId }
        : {}),
      ...(userContent?.autonomous_candidate_id != null || userContent?.autonomousCandidateId != null
        ? { autonomous_candidate_id: userContent?.autonomous_candidate_id ?? userContent?.autonomousCandidateId }
        : {}),
      ...(userContent?.investigation_id || userContent?.investigationId
        ? { investigation_id: userContent?.investigation_id || userContent?.investigationId }
        : {}),
      ...(state.showThinking === true || userContent?.show_reasoning === true
        ? { show_reasoning: userContent?.show_reasoning ?? true }
        : {}),
    };
    const requestBody = {
      ...envelope,
      client_message_id: clientMessageId,
      idempotency_key: clientMessageId,
    };
    const chainKey = `${workspaceId}:${durableConversationId}`;
    const previous = queueAdmissionChainsRef.current.get(chainKey) || Promise.resolve();
    const admission = previous.catch(() => null).then(async () => {
      const response = await fetch(
        `${apiBase}/workspace/${workspaceId}/conversations/${encodeURIComponent(durableConversationId)}/queue`,
        {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(requestBody),
        },
      );
      if (!response.ok) throw new Error(`Queue admission error HTTP ${response.status}`);
      return response.json();
    });
    queueAdmissionChainsRef.current.set(chainKey, admission);

    try {
      const admitted = await admission;
      const admittedEnvelope = admitted?.envelope || envelope;
      const admittedClientId = admitted?.client_message_id || clientMessageId;
      const hydratedIds = queueHydratedItemsRef.current.get(streamThreadId) || new Set();
      queueHydratedItemsRef.current.set(streamThreadId, hydratedIds);
      if (!hydratedIds.has(admittedClientId)) {
        queue.adapter.enqueue(makeNativeQueueMessage(admittedEnvelope, admittedClientId));
        hydratedIds.add(admittedClientId);
      }
      return admitted;
    } catch (error) {
      console.error('Erro ao admitir mensagem NORMAL na fila:', error);
      setSendError(error.message || 'Não foi possível enfileirar a mensagem.');
      return null;
    } finally {
      if (queueAdmissionChainsRef.current.get(chainKey) === admission) {
        queueAdmissionChainsRef.current.delete(chainKey);
      }
    }
  }, [apiBase, dispatchRootMessage, ensureQueueBlockedForTurn, hydrateDurableQueue, makeNativeQueueMessage, workspaceId]);

  const activeQueueConversationId = resolveQueueConversationId(
    useWorkspaceStore.getState().threads,
    activeThreadId,
  );
  const activeQueueTurn = [...turns].reverse().find(isRootTrajectory) || null;
  const activeQueueReadinessKey = activeQueueTurn
    ? `${activeQueueTurn.id}:${activeQueueTurn.outcome_status}:${activeQueueTurn.ready_for_next_run === true ? 'ready' : 'blocked'}`
    : '';

  useEffect(() => {
    if (!activeThreadId || !activeQueueConversationId || !activeQueueTurn) return;
    void hydrateDurableQueue(activeThreadId, activeQueueConversationId).catch((error) => {
      console.warn('Aviso ao recuperar fila NORMAL durável:', error);
    });
  }, [activeQueueConversationId, activeQueueTurn?.id, activeThreadId, hydrateDurableQueue]);

  useEffect(() => {
    if (!activeThreadId || !activeQueueTurn?.id || activeQueueTurn.ready_for_next_run !== true) return;
    void reconcileQueueReadiness(activeThreadId);
  }, [activeQueueReadinessKey, activeThreadId, reconcileQueueReadiness]);

  function useCurrentMaestroThreadRuntime() {
    const aui = useAui();
    const showReasoning = useWorkspaceStore(state => state.showThinking === true);
    const remoteThreadId = useAuiState((state) => state.threadListItem.remoteId);
    const hostedThread = useWorkspaceStore((state) => (
      remoteThreadId ? state.threads.find((thread) => thread.id === remoteThreadId) : undefined
    ));
    const hostedProjectedMessages = useMemo(
      () => projectAssistantRuntimeMessages(
        hostedThread ? (hostedThread.messages?.length ? hostedThread.messages : [WELCOME_MESSAGE]) : [],
        hostedThread?.activity || [],
        hostedThread?.turns || [],
        showReasoning,
      ),
      [hostedThread, showReasoning],
    );
    const runningThreadId = activeStreamThreadIdRef.current || activeThreadId;
    const hostedQueue = remoteThreadId ? getMessageQueue(remoteThreadId) : null;
    const [, setQueueRevision] = useState(0);
    useEffect(() => hostedQueue?.subscribe(() => setQueueRevision((value) => value + 1)), [hostedQueue]);
    const hostedQueueAdapter = hostedQueue && remoteThreadId ? {
      items: hostedQueue.adapter.items,
      steerItems: hostedQueue.adapter.steerItems,
      enqueue: (message) => { void onNewMessage({ ...message, steer: false }, remoteThreadId); },
      steer: (message) => { void onNewMessage({ ...message, steer: false }, remoteThreadId); },
      move: (...args) => hostedQueue.adapter.move(...args),
      edit: (...args) => hostedQueue.adapter.edit(...args),
      remove: (...args) => hostedQueue.adapter.remove(...args),
      __internal_setDispatchTransform: (...args) => hostedQueue.adapter.__internal_setDispatchTransform?.(...args),
      __internal_notifyCancelled: (...args) => hostedQueue.adapter.__internal_notifyCancelled?.(...args),
    } : undefined;
    const handleHostedNew = async (message) => {
      // RemoteThreadResource starts initialization for drafts before onNew,
      // while regular threads resolve their existing identity here without
      // creating anything. Await the runtime-owned seam so the Maestro
      // transport always receives the durable Workspace conversation id.
      const sendWorkspaceId = workspaceId;
      const { remoteId: targetThreadId } = await aui.threadListItem.initialize();
      if (
        sendWorkspaceId == null
        || String(useWorkspaceStore.getState().currentWorkspace?.id) !== String(sendWorkspaceId)
      ) return;
      return onNewMessage(message, targetThreadId);
    };

    return useExternalStoreRuntime({
      messages: hostedProjectedMessages,
      convertMessage: toAssistantUIMessage,
      isRunning: isRunning && remoteThreadId === runningThreadId,
      onNew: handleHostedNew,
      onCancel: cancelTurn,
      queue: hostedQueueAdapter,
    });
  }

  const prepareNewThread = useCallback(() => {
    useWorkspaceStore.getState().switchThread(null);
  }, []);

  const threadListAdapter = useMemo(
    () => createRemoteThreadListAdapter({ apiBase, workspaceId }),
    [apiBase, workspaceId],
  );

  const handleThreadIdChange = useCallback((threadId) => {
    const state = useWorkspaceStore.getState();
    if (workspaceId == null || String(state.currentWorkspace?.id) !== String(workspaceId)) return;
    if (state.activeThreadId !== (threadId || null)) {
      state.switchThread(threadId);
    }
  }, [workspaceId]);

  const runtime = useRemoteThreadListRuntime({
    adapter: threadListAdapter,
    runtimeHook: useCurrentMaestroThreadRuntime,
    threadId: activeThreadId || undefined,
    onThreadIdChange: handleThreadIdChange,
  });

  const sendToCurrentThread = async (content) => {
    const sendWorkspaceId = workspaceId;
    const target = useWorkspaceStore.getState().activeThreadId;
    const threadId = target || (await runtime.threads.mainItem.initialize()).remoteId;
    if (
      sendWorkspaceId == null
      || String(useWorkspaceStore.getState().currentWorkspace?.id) !== String(sendWorkspaceId)
    ) return;
    return onNewMessage(content, threadId);
  };

  return {
    runtime,
    messages,
    activity,
    turns,
    activityHistoryHasMore: activeThread?.activityHistoryHasMore ?? null,
    activityHistoryStatus: activeThread?.activityHistoryStatus || 'idle',
    activityHistoryLoading: activeThread?.activityHistoryStatus === 'loading',
    activityHistoryError: activeThread?.activityHistoryError || null,
    loadMoreActivity,
    activeCheckpoint,
    sdkConversationId,
    activeTurn,
    activeStreamTurnId,
    prepareNewThread,
    setMessages,
    setSdkConversationId,
    setActiveCheckpoint,
    isRunning,
    sendError,
    onNewMessage: sendToCurrentThread,
    reconcileQueueReadiness,
    resumeCheckpoint,
    cancelTurn,
    stopStream
  };
}
