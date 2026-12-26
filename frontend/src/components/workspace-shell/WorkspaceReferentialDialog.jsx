import React, { useEffect, useId, useRef, useState } from 'react';
import { Dialog, DialogContent, DialogTitle, IconButton, Popover, useMediaQuery } from '@mui/material';
import { History, Pencil, Sparkles, X } from 'lucide-react';
import { API_BASE } from '../../config/api';
import { useReferentialEditStore } from '../../store/referentialEditStore';
import { WorkspaceReferentialEdit } from './WorkspaceReferentialEdit';
import { WorkspaceResearchPanel } from './WorkspaceResearchPanel';
import './WorkspaceReferentialDialog.css';

export function WorkspaceReferentialDialog({
  workspace, browserQuery, onClose, onAskMaestro, askDisabled, analysisCriteriaText, analysisCriteria, targetSection, readOnly = false, requestedRevision, onConfirmed,
}) {
  const session = useReferentialEditStore(state => state.sessions[workspace.id]);
  const begin = useReferentialEditStore(state => state.begin);
  const [selectedRevision, setSelectedRevision] = useState(() => requestedRevision === workspace.active_referential_revision ? null : requestedRevision || null);
  const [historyAnchor, setHistoryAnchor] = useState(null);
  const historyOpen = Boolean(historyAnchor);
  const [titleTarget, setTitleTarget] = useState(null);
  const headingId = useId();
  const [history, setHistory] = useState({ status: 'idle' });
  const [historyAttempt, setHistoryAttempt] = useState(0);
  const [confirmedVisibilityReset, setConfirmedVisibilityReset] = useState(0);
  const refreshAfterConfirmation = id => {
    // The store calls this only after a successful confirmation receipt,
    // including a no-op, or when retrying its read refresh.
    setConfirmedVisibilityReset(value => value + 1);
    return onConfirmed ? onConfirmed(id) : true;
  };
  const previousMaestroOrigin = useRef(session?.maestroOrigin);
  useEffect(() => {
    const origin = session?.maestroOrigin;
    if (origin && origin !== previousMaestroOrigin.current) {
      setSelectedRevision(null);
      setHistoryAnchor(null);
    }
    previousMaestroOrigin.current = origin;
  }, [session?.maestroOrigin]);
  const historical = Boolean(selectedRevision && selectedRevision !== workspace.active_referential_revision);
  const consultationOnly = readOnly || historical;
  const editing = !consultationOnly && Boolean(session);
  useEffect(() => {
    if (!historyOpen) return;
    const controller = new AbortController();
    setHistory({ status: 'loading' });
    async function load() {
      try {
        const response = await fetch(`${API_BASE}/workspace/${encodeURIComponent(workspace.id)}/referential-revisions`, { signal: controller.signal, cache: 'no-store' });
        if (!response.ok) throw new Error();
        const records = await response.json();
        if (!Array.isArray(records) || records.some(record => typeof record?.revision_id !== 'string' || !Number.isInteger(record.sequence))
          || new Set(records.map(record => record.revision_id)).size !== records.length) throw new Error();
        if (!controller.signal.aborted) setHistory({ status: 'ready', records: [...records].sort((a, b) => b.sequence - a.sequence) });
      } catch {
        if (!controller.signal.aborted) setHistory({ status: 'error' });
      }
    }
    void load();
    return () => controller.abort();
  }, [historyOpen, historyAttempt, workspace.id, workspace.active_referential_revision]);
  const selectRevision = revision => {
    setSelectedRevision(revision === workspace.active_referential_revision ? null : revision);
    setHistoryAnchor(null);
  };
  const selectedRecord = history.records?.find(record => record.revision_id === selectedRevision);
  const formatDate = value => {
    if (!value) return '';
    const date = new Date(value);
    return Number.isNaN(date.getTime()) ? '' : new Intl.DateTimeFormat('pt-BR', { dateStyle: 'short', timeStyle: 'short' }).format(date);
  };
  const mobile = useMediaQuery('(max-width: 767px)');
  return (
    <Dialog
      open
      aria-labelledby={headingId}
      onClose={onClose}
      disableRestoreFocus
      fullScreen={mobile}
      fullWidth
      maxWidth="md"
      slotProps={{ paper: { className: 'workspace-referential-dialog' }, backdrop: { sx: { backgroundColor: 'rgba(15, 23, 42, 0.35)' } } }}
    >
      <DialogTitle component="div" className="workspace-referential-title">
        <div className="workspace-referential-heading">
          <div id={headingId} ref={setTitleTarget} className="workspace-referential-heading-slot" />
          {historical && <button type="button" className="workspace-reference-history-return" aria-label="Voltar à revisão vigente" onClick={() => selectRevision(null)}>
            Versão anterior{selectedRecord ? ` · Revisão ${selectedRecord.sequence}` : ''} · Voltar à atual
          </button>}
        </div>
        <div className="workspace-referential-header-actions">
          {!consultationOnly && !editing && <IconButton className="workspace-reference-icon" size="small" aria-label="Editar referencial" title="Editar referencial" onClick={() => begin(workspace.id)}><Pencil size={16} aria-hidden="true" /></IconButton>}
          {!editing && !readOnly && <IconButton className="workspace-reference-icon" size="small" aria-label="Consultar revisões" title="Consultar revisões" aria-expanded={historyOpen} aria-haspopup="dialog" onClick={event => setHistoryAnchor(event.currentTarget)}><History size={17} aria-hidden="true" /></IconButton>}
          <IconButton className="workspace-reference-icon" autoFocus aria-label="Fechar referencial" title="Fechar referencial" onClick={onClose} size="small"><X size={18} aria-hidden="true" /></IconButton>
        </div>
      </DialogTitle>
      <Popover transitionDuration={0} open={historyOpen} anchorEl={historyAnchor} onClose={() => setHistoryAnchor(null)}
        anchorOrigin={{ vertical: 'bottom', horizontal: 'right' }} transformOrigin={{ vertical: 'top', horizontal: 'right' }}
        slotProps={{ paper: { className: 'workspace-reference-history-menu', role: 'dialog', 'aria-label': 'Histórico de revisões' } }}>
        <section aria-label="Revisões confirmadas">
          <h3>Histórico de revisões</h3>
          {history.status === 'loading' && <p role="status">Consultando revisões…</p>}
          {history.status === 'error' && <><p role="alert">Não foi possível consultar as revisões.</p><button type="button" className="workspace-reference-button" onClick={() => setHistoryAttempt(value => value + 1)}>Tentar consultar revisões novamente</button></>}
          {history.status === 'ready' && history.records.map(record => {
            const current = record.revision_id === workspace.active_referential_revision;
            const selected = current ? !historical : selectedRevision === record.revision_id;
            return <button type="button" key={record.revision_id} className="workspace-reference-history-option" aria-pressed={selected}
              aria-label={current ? 'Revisão vigente' : `Revisão ${record.sequence}`} onClick={() => selectRevision(record.revision_id)}>
              <span>{current ? 'Versão atual' : `Revisão ${record.sequence}`}</span>
              <small>{[current ? `Revisão ${record.sequence}` : record.sequence === 1 ? 'Versão inicial' : '', formatDate(record.confirmed_at)].filter(Boolean).join(' · ')}</small>
            </button>;
          })}
        </section>
      </Popover>
      <DialogContent className="workspace-referential-content" data-referential-workspace={consultationOnly ? undefined : String(workspace.id)}>
        {editing && <WorkspaceReferentialEdit workspaceId={workspace.id} session={session} onConfirmed={refreshAfterConfirmation} titleTarget={titleTarget} mode={workspace.modo_operacao} fallbackTitle={workspace.descricao_necessidade || workspace.display_title || 'Referencial do Workspace'} />}
        <WorkspaceResearchPanel
          key={`${workspace.id}:${selectedRevision || workspace.active_referential_revision || ''}:${historical}`}
          workspace={workspace}
          referentialRevision={historical ? selectedRevision : null}
          browserQuery={historical ? undefined : browserQuery}
          analysisCriteriaText={consultationOnly ? undefined : analysisCriteriaText}
          analysisCriteria={consultationOnly ? undefined : analysisCriteria}
          targetSection={targetSection}
          titleAlreadyVisible
          titleTarget={titleTarget}
          confirmedVisibilityReset={confirmedVisibilityReset}
          auxiliaryOnly={editing}
          editBase={editing ? session.base : undefined}
          onEditTitle={!consultationOnly && !editing ? () => begin(workspace.id) : undefined}
        />
        {!editing && !consultationOnly && workspace.modo_operacao === 'benchmarking' && (
          <button type="button" className="workspace-rail-action" onClick={onAskMaestro} disabled={askDisabled}>
            <Sparkles size={13} aria-hidden="true" /> Perguntar ao Maestro
          </button>
        )}
      </DialogContent>
    </Dialog>
  );
}
