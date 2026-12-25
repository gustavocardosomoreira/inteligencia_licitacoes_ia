import React from 'react';
import { Dialog, DialogContent, DialogTitle, IconButton, useMediaQuery } from '@mui/material';
import { Sparkles, X } from 'lucide-react';
import { WorkspaceResearchPanel } from './WorkspaceResearchPanel';
import './WorkspaceReferentialDialog.css';

export function WorkspaceReferentialDialog({
  workspace, browserQuery, onClose, onAskMaestro, askDisabled, analysisCriteriaText, analysisCriteria, targetSection,
}) {
  const mobile = useMediaQuery('(max-width: 767px)');
  return (
    <Dialog
      open
      onClose={onClose}
      disableRestoreFocus
      fullScreen={mobile}
      fullWidth
      maxWidth="md"
      slotProps={{ paper: { className: 'workspace-referential-dialog' }, backdrop: { sx: { backgroundColor: 'rgba(15, 23, 42, 0.35)' } } }}
    >
      <DialogTitle className="workspace-referential-title">
        <span>{workspace.nome || workspace.descricao_necessidade || 'Referencial do Workspace'}</span>
        <IconButton autoFocus aria-label="Fechar referencial" onClick={onClose} size="small">
          <X size={18} aria-hidden="true" />
        </IconButton>
      </DialogTitle>
      <DialogContent dividers className="workspace-referential-content">
        <WorkspaceResearchPanel
          key={`${workspace.id}:${workspace.active_referential_revision || ''}`}
          workspace={workspace}
          browserQuery={browserQuery}
          analysisCriteriaText={analysisCriteriaText}
          analysisCriteria={analysisCriteria}
          targetSection={targetSection}
          titleAlreadyVisible
        />
        {workspace.modo_operacao === 'benchmarking' && (
          <button type="button" className="workspace-rail-action" onClick={onAskMaestro} disabled={askDisabled}>
            <Sparkles size={13} aria-hidden="true" /> Perguntar ao Maestro
          </button>
        )}
      </DialogContent>
    </Dialog>
  );
}
