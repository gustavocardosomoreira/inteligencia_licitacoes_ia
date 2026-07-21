import React from 'react';
import { useWorkspaceStore } from '../store/workspaceStore';
import { CriteriaPanel } from '../components/CriteriaPanel';
import { BatchControls } from '../components/BatchControls';
import { AgentTaskInput } from '../components/AgentTaskInput';
import { CandidateQueue } from '../components/CandidateQueue';
import { PreviewPanel } from '../components/PreviewPanel';
import { ArrowLeft, RefreshCw } from 'lucide-react';

export function WorkspacePage() {
  const currentWorkspace = useWorkspaceStore((state) => state.currentWorkspace);
  const loadWorkspace = useWorkspaceStore((state) => state.loadWorkspace);
  const setActiveTab = useWorkspaceStore((state) => state.setActiveTab);

  if (!currentWorkspace) {
    return (
      <div style={{ padding: '60px', textAlign: 'center', color: 'var(--color-text-muted)' }}>
        Nenhum workspace selecionado. <button onClick={() => setActiveTab('home')} className="codex-pill-btn" style={{ marginLeft: '12px' }}>Ir para Home</button>
      </div>
    );
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', height: 'calc(100vh - 64px)', padding: '24px 32px' }}>
      {/* Top Banner */}
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '20px' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
          <button onClick={() => setActiveTab('home')} className="codex-pill-btn codex-pill-btn-secondary" style={{ padding: '6px 12px', fontSize: '12px' }}>
            <ArrowLeft size={14} /> Voltar
          </button>
          <div>
            <h2 style={{ fontSize: '20px', fontWeight: '700', color: 'var(--color-text)' }}>
              {currentWorkspace.descricao_necessidade}
            </h2>
            <span style={{ fontSize: '12px', color: 'var(--color-text-muted)', fontFamily: 'var(--font-mono)' }}>
              ID: {currentWorkspace.id} | Total de Editais: {currentWorkspace.total_candidates}
            </span>
          </div>
        </div>

        <button
          onClick={() => loadWorkspace(currentWorkspace.id)}
          className="codex-pill-btn codex-pill-btn-secondary"
          style={{ padding: '6px 12px', fontSize: '12px' }}
        >
          <RefreshCw size={13} /> Atualizar Fila
        </button>
      </div>

      {/* Main Content Layout (Criteria Sidebar + Workspace Queue) */}
      <div style={{ display: 'flex', gap: '24px', flex: 1, minHeight: 0 }}>
        {/* Left: Criteria Panel */}
        <CriteriaPanel />

        {/* Right: Agent Task Input + Batch Controls + Queue */}
        <div style={{ flex: 1, display: 'flex', flexDirection: 'column', minHeight: 0 }}>
          <AgentTaskInput />
          <BatchControls />
          <CandidateQueue />
        </div>
      </div>

      {/* Slide-over Preview Panel */}
      <PreviewPanel />
    </div>
  );
}
