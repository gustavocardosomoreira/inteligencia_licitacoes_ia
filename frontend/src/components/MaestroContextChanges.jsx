import React, { useEffect, useState } from 'react';
import { Brain, Table2 } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { API_BASE } from '../config/api';
import { analysisCriteriaUrl, isAnalysisCriteria } from '../hooks/useWorkspaceAnalysisCriteria';
import './MaestroContextChanges.css';

const pageSize = 8;
const dateFormat = new Intl.DateTimeFormat('pt-BR', { dateStyle: 'short', timeStyle: 'short' });

export function MaestroContextChanges({ workspaceId, activeRevision, threadId, isRunning, criteria, onOpen }) {
  const [visibleCount, setVisibleCount] = useState(pageSize);
  const [knownCriteria, setKnownCriteria] = useState(() => new Map());
  const [revisions, setRevisions] = useState([]);
  const [historyError, setHistoryError] = useState(false);
  const [retry, setRetry] = useState(0);
  const version = criteria?.version || 0;
  const firstVersion = Math.max(1, version - visibleCount + 1);

  useEffect(() => {
    if (!version || !criteria) return;
    setKnownCriteria(known => {
      if (known.has(version)) return known;
      return new Map(known).set(version, criteria);
    });
  }, [version, criteria]);

  useEffect(() => {
    if (version <= 1) return;
    const controller = new AbortController();
    const start = Math.max(1, firstVersion - 1);
    const end = Math.max(start, version - 1);
    async function loadHistory() {
      setHistoryError(false);
      try {
        const records = await Promise.all(Array.from({ length: end - start + 1 }, async (_, index) => {
          const requestedVersion = start + index;
          const response = await fetch(`${analysisCriteriaUrl(workspaceId)}/${requestedVersion}`, { signal: controller.signal });
          if (!response.ok) throw new Error();
          const record = await response.json();
          if (!isAnalysisCriteria(record) || record.version !== requestedVersion) throw new Error();
          return record;
        }));
        if (!controller.signal.aborted) {
          setKnownCriteria(known => new Map([...known, ...records.map(record => [record.version, record])]));
        }
      } catch {
        if (!controller.signal.aborted) setHistoryError(true);
      }
    }
    void loadHistory();
    return () => controller.abort();
  }, [workspaceId, version, firstVersion, retry]);

  useEffect(() => {
    if (isRunning) return;
    const controller = new AbortController();
    async function readRevisions() {
      try {
        const response = await fetch(`${API_BASE}/workspace/${encodeURIComponent(workspaceId)}/referential-revisions`, {
          cache: 'no-store', signal: controller.signal,
        });
        if (!response.ok) return;
        const records = await response.json();
        if (!controller.signal.aborted && Array.isArray(records)) {
          setRevisions(records.filter(revision => typeof revision?.revision_id === 'string' && Number.isInteger(revision.sequence)));
        }
      } catch {
        // A failed refresh cannot establish a new confirmed revision.
      }
    }
    void readRevisions();
    window.addEventListener('focus', readRevisions);
    return () => { controller.abort(); window.removeEventListener('focus', readRevisions); };
  }, [workspaceId, activeRevision, threadId, isRunning]);

  const criteriaByVersion = new Map(knownCriteria);
  if (version) criteriaByVersion.set(version, criteria);
  const criteriaChanges = version ? [...criteriaByVersion.values()].filter(record => {
    if (record.version < firstVersion || record.version > version) return false;
    const previous = record.version === 1 ? '' : criteriaByVersion.get(record.version - 1)?.text;
    return previous !== undefined && record.text !== previous;
  }).map(record => ({
    id: `criteria-${record.version}`, date: record.updated_at, title: record.text ? 'Critérios atualizados' : 'Critérios limpos',
    section: 'criteria', icon: Brain,
  })) : [];
  const latestRevision = revisions.reduce((latest, revision) => !latest || revision.sequence > latest.sequence ? revision : latest, null);
  const referentialChanges = revisions.filter(revision => revision.sequence > 1).map(revision => ({
    id: `referential-${revision.revision_id}`, date: revision.confirmed_at, title: 'Referencial atualizado',
    section: 'items', revision: latestRevision.revision_id, icon: Table2,
  }));
  const changes = [...criteriaChanges, ...referentialChanges]
    .filter(change => change.date && Number.isFinite(Date.parse(change.date)))
    .sort((first, second) => Date.parse(first.date) - Date.parse(second.date));
  const canRetryHistory = historyError && version > 1;
  if (!changes.length && firstVersion === 1 && !canRetryHistory) return null;

  return (
    <section className="maestro-context-changes" aria-label="Alterações no contexto da pesquisa">
      {canRetryHistory && <Button type="button" variant="ghost" size="xs" onClick={() => setRetry(value => value + 1)}>Recarregar alterações de critérios</Button>}
      {firstVersion > 1 && <Button type="button" variant="ghost" size="xs" onClick={() => setVisibleCount(value => value + pageSize)}>Ver alterações anteriores</Button>}
      {changes.map(({ id, date, title, section, revision, icon: Icon }) => (
        <div className={`maestro-context-change maestro-context-change--${section}`} key={id}>
          <Button type="button" variant="outline" size="xs" onClick={event => onOpen(event, section, revision)}>
            <Icon aria-hidden="true" /> {title}
          </Button>
          <time dateTime={date}>{dateFormat.format(Date.parse(date))}</time>
        </div>
      ))}
    </section>
  );
}
