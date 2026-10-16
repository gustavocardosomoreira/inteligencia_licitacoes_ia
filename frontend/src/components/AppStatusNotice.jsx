import { useEffect, useRef, useState } from 'react';
import { CircleCheck, CircleAlert, Info, TriangleAlert, X } from 'lucide-react';
import './AppStatusNotice.css';

export const APP_STATUS_NOTICE_EVENT = 'app:status-notice';
const EXIT_DURATION = 180;
const tones = { info: Info, success: CircleCheck, warning: TriangleAlert, error: CircleAlert };

/**
 * Mount once in the app shell, outside page transitions. Publish actual outcomes:
 * window.dispatchEvent(new CustomEvent('app:status-notice', {
 *   detail: { tone: 'error', message: actualFailureMessage, duration: 6000 },
 * }));
 * Contract: message is a nonblank plain string; tone is info (default), success,
 * warning or error. Only error interrupts (alert/assertive); others are polite.
 * duration is milliseconds, default 6000, clamped to 2000–30000. Invalid messages
 * are ignored, unknown tones/durations use defaults. Latest valid event replaces
 * the single visible notice and restarts its lifetime, including identical text.
 * Hover/focus pauses expiry; leaving starts a fresh duration for reading.
 * No history, replay, progress, actions or fallback message is manufactured here.
 * Publishers retain persistent reasons/retry in their originating surface (Atas
 * for parent hydration failures); dismissal/expiry never changes domain state.
 */
export function AppStatusNotice() {
  const [notice, setNotice] = useState(null);
  const [hovered, setHovered] = useState(false);
  const [focused, setFocused] = useState(false);
  const [reducedMotion, setReducedMotion] = useState(false);
  const sequence = useRef(0);

  useEffect(() => {
    const preference = window.matchMedia?.('(prefers-reduced-motion: reduce)');
    const update = () => setReducedMotion(Boolean(preference?.matches));
    update();
    preference?.addEventListener('change', update);
    return () => preference?.removeEventListener('change', update);
  }, []);

  useEffect(() => {
    const receive = ({ detail }) => {
      if (typeof detail?.message !== 'string' || !detail.message.trim()) return;
      const duration = typeof detail.duration === 'number' && Number.isFinite(detail.duration)
        ? Math.min(30000, Math.max(2000, detail.duration)) : 6000;
      setHovered(false);
      setFocused(false);
      setNotice({
        id: ++sequence.current,
        message: detail.message.trim(),
        tone: Object.hasOwn(tones, detail.tone) ? detail.tone : 'info',
        duration,
        exiting: false,
      });
    };
    window.addEventListener(APP_STATUS_NOTICE_EVENT, receive);
    return () => window.removeEventListener(APP_STATUS_NOTICE_EVENT, receive);
  }, []);

  useEffect(() => {
    if (!notice || ((hovered || focused) && !notice.exiting)) return;
    const timer = window.setTimeout(() => {
      setNotice(current => {
        if (current?.id !== notice.id) return current;
        return current.exiting || reducedMotion ? null : { ...current, exiting: true };
      });
    }, notice.exiting ? (reducedMotion ? 0 : EXIT_DURATION) : notice.duration);
    return () => window.clearTimeout(timer);
  }, [notice, hovered, focused, reducedMotion]);

  if (!notice) return null;
  const Icon = tones[notice.tone];
  const dismiss = () => setNotice(current => (
    !current || reducedMotion ? null : { ...current, exiting: true }
  ));

  return (
    <div
      key={notice.id}
      className="app-status-notice"
      data-tone={notice.tone}
      data-phase={notice.exiting ? 'exiting' : 'visible'}
      data-reduced-motion={reducedMotion}
      onMouseEnter={() => setHovered(true)}
      onMouseLeave={() => setHovered(false)}
      onFocus={() => setFocused(true)}
      onBlur={event => {
        if (!event.currentTarget.contains(event.relatedTarget)) setFocused(false);
      }}
      onKeyDown={event => {
        if (event.key === 'Escape') {
          event.stopPropagation();
          dismiss();
        }
      }}
    >
      <Icon className="app-status-notice__icon" size={18} aria-hidden="true" />
      <p
        role={notice.tone === 'error' ? 'alert' : 'status'}
        aria-live={notice.tone === 'error' ? 'assertive' : 'polite'}
        aria-atomic="true"
      >{notice.message}</p>
      <button type="button" className="app-status-notice__dismiss" aria-label="Dispensar aviso" onClick={dismiss}>
        <X size={16} aria-hidden="true" />
      </button>
    </div>
  );
}

export default AppStatusNotice;
