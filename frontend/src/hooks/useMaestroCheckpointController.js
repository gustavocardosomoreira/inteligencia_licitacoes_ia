import { useCallback, useMemo } from 'react';

export function useMaestroCheckpointController({
  workspaceId, activeThreadId, projectedCheckpointData, activity, turns,
  activityHistoryHasMore, resumeCheckpoint, onResolved,
}) {
  const checkpointData = useMemo(() => {
    if (!workspaceId || !activeThreadId) return null;
    const root = [...(turns || [])].reverse().find((turn) => turn.trajectory_kind !== 'child');
    const waiting = ['awaiting_input'].includes(root?.outcome_status);
    let checkpoint = projectedCheckpointData;
    if (!checkpoint?.checkpoint_id || !checkpoint?.turn_id) {
      if (!waiting || activityHistoryHasMore !== false) return null;
      const pending = [...(activity || [])].reverse().find((item) => (
        item.turn_id === root.id && item.event_type === 'checkpoint'
        && item.status === 'awaiting_input' && item.metadata?.checkpoint_id
      ));
      if (!pending) return null;
      checkpoint = { checkpoint_id: pending.metadata.checkpoint_id, turn_id: pending.turn_id,
        pergunta: pending.summary, opcoes: pending.metadata.options || [] };
    }
    return { ...checkpoint, workspaceId, conversationId: activeThreadId };
  }, [workspaceId, activeThreadId, projectedCheckpointData, activity, turns, activityHistoryHasMore]);

  const handleHitlAction = useCallback(async (choice, customText, checkpoint) => {
    if (!checkpoint?.checkpoint_id || !checkpoint?.turn_id) return;
    const freeText = customText?.trim();
    const result = await resumeCheckpoint(checkpoint.checkpoint_id,
      freeText ? { freeformResponse: freeText } : { selectedOptionIds: [choice] },
      { turnId: checkpoint.turn_id, workspaceId: checkpoint.workspaceId, conversationId: checkpoint.conversationId });
    if (result?.status === 'accepted') onResolved?.();
  }, [resumeCheckpoint, onResolved]);

  return { checkpointData, handleHitlAction };
}
