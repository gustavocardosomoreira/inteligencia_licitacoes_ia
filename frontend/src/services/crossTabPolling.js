const OWNER_ID = `${Date.now().toString(36)}-${Math.random().toString(36).slice(2)}`;
const CHANNEL_PREFIX = 'licinexus:poll:';
const LEASE_PREFIX = 'licinexus:poll-lease:';
const observedRuns = new Map();
const channels = new Map();

function nowMs() {
  return Date.now();
}

function channelFor(resourceKey) {
  if (typeof BroadcastChannel === 'undefined') return null;
  if (channels.has(resourceKey)) return channels.get(resourceKey);
  try {
    const channel = new BroadcastChannel(`${CHANNEL_PREFIX}${resourceKey}`);
    channel.addEventListener('message', (event) => {
      const at = Number(event?.data?.at || 0);
      if (at > 0) observedRuns.set(resourceKey, at);
    });
    channels.set(resourceKey, channel);
    return channel;
  } catch {
    return null;
  }
}

function recentlyObserved(resourceKey, minIntervalMs) {
  if (!minIntervalMs) return false;
  const lastRun = Number(observedRuns.get(resourceKey) || 0);
  return lastRun > 0 && (nowMs() - lastRun) < minIntervalMs;
}

function announceRun(resourceKey) {
  const at = nowMs();
  observedRuns.set(resourceKey, at);
  try {
    channelFor(resourceKey)?.postMessage({ owner: OWNER_ID, at });
  } catch {
    // Cross-tab signaling is an optimization. The lock/lease still protects work.
  }
}

function readLease(key) {
  try {
    const raw = window.localStorage?.getItem(key);
    if (!raw) return null;
    const parsed = JSON.parse(raw);
    return parsed && typeof parsed === 'object' ? parsed : null;
  } catch {
    return null;
  }
}

function acquireLocalLease(resourceKey, leaseMs) {
  if (typeof window === 'undefined' || !window.localStorage) return true;
  const key = `${LEASE_PREFIX}${resourceKey}`;
  const now = nowMs();
  const existing = readLease(key);
  if (existing && existing.owner !== OWNER_ID && Number(existing.expiresAt || 0) > now) {
    return false;
  }
  const lease = { owner: OWNER_ID, expiresAt: now + leaseMs };
  try {
    window.localStorage.setItem(key, JSON.stringify(lease));
    return readLease(key)?.owner === OWNER_ID;
  } catch {
    // Storage can be disabled. In that case duplicate lightweight reads are safer
    // than making the UI depend on browser storage availability.
    return true;
  }
}

function releaseLocalLease(resourceKey) {
  if (typeof window === 'undefined' || !window.localStorage) return;
  const key = `${LEASE_PREFIX}${resourceKey}`;
  try {
    if (readLease(key)?.owner === OWNER_ID) window.localStorage.removeItem(key);
  } catch {
    // Best effort only.
  }
}

export async function runAsResourcePollingLeader(resourceKey, task, {
  leaseMs = 5000,
  minIntervalMs = 0,
} = {}) {
  if (!resourceKey || typeof task !== 'function') return false;
  channelFor(resourceKey);
  if (recentlyObserved(resourceKey, minIntervalMs)) return false;

  const locks = typeof navigator !== 'undefined' ? navigator.locks : null;
  if (locks?.request) {
    let executed = false;
    await locks.request(
      `${CHANNEL_PREFIX}${resourceKey}`,
      { mode: 'exclusive', ifAvailable: true },
      async (lock) => {
        if (!lock || recentlyObserved(resourceKey, minIntervalMs)) return;
        executed = true;
        announceRun(resourceKey);
        await task();
      },
    );
    return executed;
  }

  if (!acquireLocalLease(resourceKey, leaseMs)) return false;
  try {
    if (recentlyObserved(resourceKey, minIntervalMs)) return false;
    announceRun(resourceKey);
    await task();
    return true;
  } finally {
    releaseLocalLease(resourceKey);
  }
}

export function resetCrossTabPollingForTests() {
  observedRuns.clear();
  for (const channel of channels.values()) channel.close?.();
  channels.clear();
}
