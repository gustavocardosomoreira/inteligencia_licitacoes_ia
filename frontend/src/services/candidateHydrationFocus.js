import { API_BASE } from '../config/api';

let updateSequence = 0;
let pendingUpdate = Promise.resolve();

export function syncCandidateHydrationFocus(workspaceId, candidateId, active) {
  const sequence = ++updateSequence;
  // Serialize writes and skip superseded selections. A delayed close must not
  // replace a newer open, while foreground detail reads remain independent.
  pendingUpdate = pendingUpdate.then(async () => {
    if (sequence !== updateSequence) return;
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 5000);
    try {
      await fetch(`${API_BASE}/workspace/${encodeURIComponent(workspaceId)}/candidate/${candidateId}/hydration-focus`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ active }),
        signal: controller.signal,
      });
    } catch {
      // Selection is a best-effort hint; opening/retrying still reads foreground.
    } finally {
      clearTimeout(timeout);
    }
  });
  return pendingUpdate;
}
