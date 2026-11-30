import React from 'react';
import { HelpCircle, Sparkles } from 'lucide-react';

import { MaestroConversation } from './MaestroConversation';
import {
  InvestigationIndexPanel,
  ResearchArtifactPanel,
} from './InvestigationPanels';

export function MaestroConversationSurface({
  workspaceId,
  artifactInvestigationId,
  onCloseArtifact,
  onOpenArtifact,
  isInvestigationIndexOpen,
  onCloseInvestigations,
  activeThreadId,
  isRunning,
  analysisStatus,
  onOpenCheckpoint,
}) {
  if (artifactInvestigationId) {
    return (
      <ResearchArtifactPanel
        workspaceId={workspaceId}
        investigationId={artifactInvestigationId}
        onClose={onCloseArtifact}
      />
    );
  }

  if (isInvestigationIndexOpen) {
    return (
      <InvestigationIndexPanel
        workspaceId={workspaceId}
        onClose={onCloseInvestigations}
        onOpenArtifact={onOpenArtifact}
      />
    );
  }

  return (
    <MaestroConversation key={activeThreadId}>
      {analysisStatus === 'checkpoint' && (
        <div style={{ padding: '10px 12px', backgroundColor: 'rgba(234, 179, 8, 0.12)', border: '1px solid rgba(234, 179, 8, 0.35)', borderRadius: '8px', display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
          <div style={{ fontSize: '11px', color: '#fef08a', display: 'flex', alignItems: 'center', gap: '6px' }}>
            <HelpCircle size={14} color="#fde047" />
            <span>Decisão Pendente (HITL)</span>
          </div>
          <button
            disabled={!onOpenCheckpoint}
            onClick={onOpenCheckpoint}
            className="codex-pill-btn interactive-btn"
            style={{ padding: '8px 14px', minHeight: '36px', fontSize: '11px', backgroundColor: '#eab308', color: '#000', fontWeight: '700', border: 'none' }}
          >
            Responder Pergunta →
          </button>
        </div>
      )}

      {isRunning && (
        <div style={{ display: 'flex', alignItems: 'center', gap: '6px', color: '#94a3b8', fontSize: '12px', padding: '4px 0' }}>
          <Sparkles size={13} color="#38bdf8" />
          <span>Agente Maestro digitando</span>
          <span aria-hidden="true" style={{ display: 'inline-block', width: '2px', height: '14px', backgroundColor: '#38bdf8', animation: 'pulse-caret 1s infinite' }} />
        </div>
      )}
    </MaestroConversation>
  );
}
