import { useCallback, useMemo } from 'react';

const API_BASE = import.meta.env.VITE_API_URL || '/api';

function checkpointFromActivity(activity) {
  const pending = Array.isArray(activity)
    ? [...activity].reverse().find((item) => (
        item?.event_type === 'checkpoint'
        && item?.status === 'awaiting_input'
        && item?.metadata?.checkpoint_id
      ))
    : null;

  if (!pending) return null;
  return {
    checkpoint_id: pending.metadata.checkpoint_id,
    turn_id: pending.turn_id,
    pergunta: pending.summary,
    opcoes: pending.metadata.options || [],
  };
}

export function useMaestroCheckpointController({
  workspaceId,
  activeThreadId,
  projectedCheckpointData,
  activity,
  resumeCheckpoint,
  respondCheckpoint,
  onResolved,
}) {
  const checkpointData = useMemo(() => {
    if (projectedCheckpointData?.checkpoint_id) return projectedCheckpointData;
    return checkpointFromActivity(activity) || projectedCheckpointData;
  }, [activity, projectedCheckpointData]);

  const resolvePendingCheckpoint = useCallback(async (renderedCheckpoint) => {
    if (renderedCheckpoint?.checkpoint_id && renderedCheckpoint?.turn_id) return renderedCheckpoint;
    if (!workspaceId || !activeThreadId || activeThreadId === 'default') return renderedCheckpoint;

    try {
      const response = await fetch(
        `${API_BASE}/workspace/${workspaceId}/activity?conversation_id=${encodeURIComponent(activeThreadId)}`,
      );
      if (!response.ok) return renderedCheckpoint;
      const projection = await response.json();
      const waitingTurnIds = new Set(
        (projection?.turns || [])
          .filter((turn) => ['awaiting_input', 'waiting_for_input'].includes(turn?.outcome_status))
          .map((turn) => turn.id),
      );
      const pending = [...(projection?.activity || [])].reverse().find((item) => (
        item?.event_type === 'checkpoint'
        && item?.status === 'awaiting_input'
        && item?.metadata?.checkpoint_id
        && waitingTurnIds.has(item.turn_id)
      ));
      if (!pending) return renderedCheckpoint;
      return {
        checkpoint_id: pending.metadata.checkpoint_id,
        turn_id: pending.turn_id,
        pergunta: pending.summary,
        opcoes: pending.metadata.options || [],
      };
    } catch {
      return renderedCheckpoint;
    }
  }, [activeThreadId, workspaceId]);

  const handleHitlAction = useCallback(async (
    decisao,
    apenasPotencial = null,
    customText = null,
    renderedCheckpoint = checkpointData,
  ) => {
    const freeText = customText && typeof customText === 'string' && customText.trim()
      ? customText.trim()
      : null;
    const resolvedCheckpoint = await resolvePendingCheckpoint(renderedCheckpoint);

    if (resolvedCheckpoint?.checkpoint_id && typeof resumeCheckpoint === 'function') {
      const result = await resumeCheckpoint(
        resolvedCheckpoint.checkpoint_id,
        freeText
          ? { freeformResponse: freeText }
          : { selectedOptionIds: [decisao] },
        {
          turnId: resolvedCheckpoint.turn_id,
          workspaceId,
        },
      );
      if (result?.status === 'accepted') onResolved?.();
      return;
    }

    await respondCheckpoint({
      acao: decisao,
      apenas_potencial: apenasPotencial,
      mensagem_livre: freeText,
    });
    onResolved?.();
  }, [checkpointData, onResolved, resolvePendingCheckpoint, respondCheckpoint, resumeCheckpoint, workspaceId]);

  return { checkpointData, handleHitlAction };
}
