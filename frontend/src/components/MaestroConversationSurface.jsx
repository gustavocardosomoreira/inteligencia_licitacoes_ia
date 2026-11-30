import React from 'react';
import { AlertCircle, HelpCircle, Sparkles } from 'lucide-react';

import { MaestroConversation } from './MaestroConversation';
import {
  InvestigationIndexPanel,
  ResearchArtifactPanel,
  TrajectoryInspectorPanel,
} from './InvestigationPanels';

export function MaestroConversationSurface({
  workspaceId,
  artifactInvestigationId,
  onCloseArtifact,
  inspectedSubagent,
  onCloseTrajectory,
  onInspectSubagent,
  onOpenArtifact,
  isInvestigationIndexOpen,
  onCloseInvestigations,
  activeThreadId,
  messages,
  activity,
  turns,
  activityHistoryHasMore,
  activityHistoryStatus,
  activityHistoryLoading,
  activityHistoryError,
  onLoadMoreActivity,
  showThinking,
  isRunning,
  activeStreamTurnId,
  analysisStatus,
  analysisMessage,
  sendError,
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

  if (inspectedSubagent) {
    return (
      <TrajectoryInspectorPanel
        workspaceId={workspaceId}
        subagent={inspectedSubagent}
        onClose={onCloseTrajectory}
        onOpenArtifact={onOpenArtifact}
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
    <MaestroConversation
      key={activeThreadId}
      messages={messages}
      activity={activity}
      turns={turns || []}
      activityHistoryHasMore={activityHistoryHasMore}
      activityHistoryStatus={activityHistoryStatus}
      activityHistoryLoading={activityHistoryLoading}
      activityHistoryError={activityHistoryError}
      onLoadMoreActivity={onLoadMoreActivity}
      showThinking={showThinking}
      isRunning={isRunning}
      activeStreamTurnId={activeStreamTurnId}
      onInspectSubagent={onInspectSubagent}
    >
      {analysisStatus === 'erro' && analysisMessage && (
        <div
          role="alert"
          style={{
            padding: '8px 10px',
            borderRadius: '8px',
            border: '1px solid rgba(239, 68, 68, 0.35)',
            backgroundColor: 'rgba(239, 68, 68, 0.08)',
            color: '#fecaca',
            fontSize: '11px',
            lineHeight: '1.4',
            display: 'flex',
            alignItems: 'flex-start',
            gap: '6px',
          }}
        >
          <AlertCircle size={13} style={{ marginTop: '1px', flexShrink: 0 }} />
          <span>{analysisMessage}</span>
        </div>
      )}

      {analysisStatus === 'checkpoint' && (
        <div style={{ padding: '10px 12px', backgroundColor: 'rgba(234, 179, 8, 0.12)', border: '1px solid rgba(234, 179, 8, 0.35)', borderRadius: '8px', display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
          <div style={{ fontSize: '11px', color: '#fef08a', display: 'flex', alignItems: 'center', gap: '6px' }}>
            <HelpCircle size={14} color="#fde047" />
            <span>Decisão Pendente (HITL)</span>
          </div>
          <button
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

      {sendError && (
        <div
          role="alert"
          data-testid="chat-send-error"
          style={{
            padding: '8px 10px',
            borderRadius: '8px',
            border: '1px solid rgba(239, 68, 68, 0.35)',
            backgroundColor: 'rgba(239, 68, 68, 0.08)',
            color: '#fecaca',
            fontSize: '11px',
            lineHeight: '1.4',
            display: 'flex',
            alignItems: 'flex-start',
            gap: '6px',
          }}
        >
          <AlertCircle size={13} style={{ marginTop: '1px', flexShrink: 0 }} />
          <span>{sendError}</span>
        </div>
      )}
    </MaestroConversation>
  );
}
