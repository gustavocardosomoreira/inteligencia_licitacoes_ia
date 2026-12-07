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
    : (message.content || []);
  const custom = {
    ...message.metadata?.custom,
    ...(message.turn_id ? { turn_id: message.turn_id } : {}),
  };
  return {
    id: message.id, role: message.role, content,
    metadata: { custom },
    ...(message.role === 'assistant' ? { status: message.status } : {}),
  };
}

function messageTurnId(message) {
  return message?.turn_id || message?.metadata?.custom?.turn_id || null;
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
          part.id != null && String(part.id) === String(item.id)
        ));
        const providerPart = exactIndex >= 0 ? remainingReasoning.splice(exactIndex, 1)[0] : undefined;
        const text = providerPart?.text || item.summary;
        if (text?.trim()) projected.push(activityReasoningPart(item, text));
        return;
      }
      projected.push(activityReasoningPart(item, item.summary || 'Atividade atualizada.'));
    });

    remainingReasoning.forEach((part) => {
      if (part.id && part.text?.trim()) projected.push(part);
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
    const key = item.parent_turn_id || item.turn_id;
    if (!key) return;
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
      turn_id: turnId,
      metadata: { custom: { turn_id: turnId } },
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
