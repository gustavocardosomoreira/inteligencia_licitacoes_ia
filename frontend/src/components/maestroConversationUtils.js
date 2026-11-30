export function activityForAssistantMessage(messages, message, activity) {
  if (message?.role !== 'assistant' || !Array.isArray(activity)) return [];
  const turnId = message.metadata?.custom?.turn_id || message.metadata?.turn_id || message.turn_id;
  if (turnId) return activity.filter((item) => item?.turn_id === turnId
    || (item?.parent_turn_id === turnId
      && item.trajectory_kind === 'child' && item.trajectory_attribution === 'verified'));
  const assistants = messages.filter((entry) => entry.role === 'assistant');
  return assistants.length === 1 && assistants[0].id === message.id ? activity : [];
}
