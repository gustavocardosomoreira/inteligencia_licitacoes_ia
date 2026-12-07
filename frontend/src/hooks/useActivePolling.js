import { useEffect, useRef, useState } from 'react';
import { runAsResourcePollingLeader } from '../services/crossTabPolling';

export const DEFAULT_IDLE_POLLING_MS = 120000;

export function useTabActivity(idleMs = DEFAULT_IDLE_POLLING_MS) {
  const [active, setActive] = useState(() => (
    typeof document === 'undefined' ? true : !document.hidden
  ));
  const idleTimerRef = useRef(null);

  useEffect(() => {
    const clearIdleTimer = () => {
      if (idleTimerRef.current !== null) window.clearTimeout(idleTimerRef.current);
      idleTimerRef.current = null;
    };
    const armIdleTimer = () => {
      clearIdleTimer();
      if (document.hidden) {
        setActive(false);
        return;
      }
      setActive(true);
      idleTimerRef.current = window.setTimeout(() => setActive(false), idleMs);
    };
    const handleVisibility = () => {
      if (document.hidden) {
        clearIdleTimer();
        setActive(false);
      } else {
        armIdleTimer();
      }
    };

    const activityEvents = ['pointerdown', 'keydown', 'wheel', 'touchstart'];
    activityEvents.forEach((eventName) => {
      window.addEventListener(eventName, armIdleTimer, { passive: true });
    });
    window.addEventListener('focus', armIdleTimer);
    document.addEventListener('visibilitychange', handleVisibility);
    armIdleTimer();

    return () => {
      clearIdleTimer();
      activityEvents.forEach((eventName) => {
        window.removeEventListener(eventName, armIdleTimer);
      });
      window.removeEventListener('focus', armIdleTimer);
      document.removeEventListener('visibilitychange', handleVisibility);
    };
  }, [idleMs]);

  return active;
}

export function useActivePolling({
  resourceKey,
  enabled,
  intervalMs,
  poll,
  active,
  immediate = true,
}) {
  const pollRef = useRef(poll);
  pollRef.current = poll;

  useEffect(() => {
    if (!enabled || !active || !resourceKey) return undefined;
    let disposed = false;
    const tick = async () => {
      if (disposed || document.hidden) return;
      await runAsResourcePollingLeader(resourceKey, () => pollRef.current(), {
        leaseMs: Math.max(5000, Math.min(intervalMs, 30000)),
        minIntervalMs: Math.max(0, Math.floor(intervalMs * 0.8)),
      });
    };
    if (immediate) void tick();
    const interval = window.setInterval(() => void tick(), intervalMs);
    return () => {
      disposed = true;
      window.clearInterval(interval);
    };
  }, [active, enabled, immediate, intervalMs, resourceKey]);

  return active;
}
