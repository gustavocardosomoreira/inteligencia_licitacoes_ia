import { useCallback, useEffect, useRef, useState } from 'react';
import { API_BASE } from '../config/api';

export function analysisCriteriaUrl(workspaceId) {
  return `${API_BASE}/workspace/${encodeURIComponent(workspaceId)}/analysis-criteria`;
}

export function isAnalysisCriteria(value) {
  return Number.isInteger(value?.version) && typeof value.text === 'string';
}

export function useWorkspaceAnalysisCriteria(workspaceId, { refreshKey, poll = false } = {}) {
  const [current, setCurrent] = useState(null);
  const [draft, setDraft] = useState(null);
  const [loadError, setLoadError] = useState('');
  const [saveError, setSaveError] = useState('');
  const [saving, setSaving] = useState(false);
  const writeInProgress = useRef(false);
  const [attempt, setAttempt] = useState(0);
  const reload = useCallback(() => setAttempt(value => value + 1), []);
  const url = workspaceId ? analysisCriteriaUrl(workspaceId) : null;

  const accept = useCallback(record => {
    setCurrent(previous => previous && previous.version > record.version ? previous : record);
  }, []);

  useEffect(() => {
    if (!url) return;
    const controller = new AbortController();
    let reading = false;
    async function read() {
      if (reading || writeInProgress.current) return;
      reading = true;
      try {
        const response = await fetch(url, { cache: 'no-store', signal: controller.signal });
        if (!response.ok) throw new Error();
        const record = await response.json();
        if (!isAnalysisCriteria(record)) throw new Error();
        if (!controller.signal.aborted) {
          accept(record);
          setLoadError('');
        }
      } catch {
        if (!controller.signal.aborted) setLoadError('Não foi possível carregar os critérios de análise.');
      } finally {
        reading = false;
      }
    }
    function refreshVisible() {
      if (!document.hidden) void read();
    }
    void read();
    if (poll) {
      document.addEventListener('visibilitychange', refreshVisible);
      window.addEventListener('focus', refreshVisible);
    }
    const timer = poll ? window.setInterval(refreshVisible, 15000) : null;
    return () => {
      controller.abort();
      if (timer !== null) window.clearInterval(timer);
      document.removeEventListener('visibilitychange', refreshVisible);
      window.removeEventListener('focus', refreshVisible);
    };
  }, [url, attempt, refreshKey, poll, accept]);

  const conflict = draft !== null && current !== null && draft.version !== current.version;
  async function save(event) {
    event.preventDefault();
    if (!url || writeInProgress.current || conflict || !draft) return;
    writeInProgress.current = true;
    setSaving(true);
    setSaveError('');
    try {
      const response = await fetch(url, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ text: draft.text.trim(), expected_version: draft.version }),
      });
      if (response.status === 409) {
        const { detail } = await response.json();
        if (!isAnalysisCriteria(detail?.current)) throw new Error();
        accept(detail.current);
        if (detail.current.version === draft.version) {
          setSaveError('O referencial mudou durante o salvamento. Confira a base antes de tentar novamente.');
        }
        return;
      }
      if (!response.ok) throw new Error();
      const record = await response.json();
      if (!isAnalysisCriteria(record)) throw new Error();
      accept(record);
      setDraft(null);
    } catch {
      setSaveError('Não foi possível confirmar o salvamento. Tente novamente.');
    } finally {
      writeInProgress.current = false;
      setSaving(false);
    }
  }

  return {
    current, draft, conflict, loadError, saveError, saving, reload, save,
    edit: () => setDraft({ version: current.version, text: current.text }),
    updateDraft: text => setDraft(previous => ({ ...previous, text })),
    useCurrentVersion: () => setDraft(previous => ({ ...previous, version: current.version })),
    cancel: () => { setDraft(null); setSaveError(''); },
  };
}
