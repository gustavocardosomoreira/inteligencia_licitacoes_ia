import React, { useState, useEffect } from 'react';
import { useWorkspaceStore } from '../store/workspaceStore';
import { CriteriaPanel } from '../components/CriteriaPanel';
import { BatchControls } from '../components/BatchControls';
import { AgentTaskInput } from '../components/AgentTaskInput';
import { CandidateQueue } from '../components/CandidateQueue';
import { PreviewPanel } from '../components/PreviewPanel';
import { AnalysisProgressPanel } from '../components/AnalysisProgressPanel';
import { ArrowLeft, RefreshCw, EyeOff, Eye, Sparkles } from 'lucide-react';

export function WorkspacePage() {
  const currentWorkspace = useWorkspaceStore((state) => state.currentWorkspace);
  const candidates = useWorkspaceStore((state) => state.candidates);
  const loadWorkspace = useWorkspaceStore((state) => state.loadWorkspace);
  const silentReloadCandidates = useWorkspaceStore((state) => state.silentReloadCandidates);
  const setActiveTab = useWorkspaceStore((state) => state.setActiveTab);

  // Deep Analysis Store State & Actions
  const analysisStatus = useWorkspaceStore((state) => state.analysisStatus);
  const analysisProgress = useWorkspaceStore((state) => state.analysisProgress);
  const analysisMessage = useWorkspaceStore((state) => state.analysisMessage);
  const checkpointData = useWorkspaceStore((state) => state.checkpointData);
  const startDeepAnalysis = useWorkspaceStore((state) => state.startDeepAnalysis);
  const respondCheckpoint = useWorkspaceStore((state) => state.respondCheckpoint);
  const cancelDeepAnalysis = useWorkspaceStore((state) => state.cancelDeepAnalysis);

  const [isPanelsCollapsed, setIsPanelsCollapsed] = useState(false);

  // Silent 10s auto-sync for background metadata & estimated values updates
  useEffect(() => {
    if (!currentWorkspace) return;

    const interval = setInterval(() => {
      const hasMissingValues = candidates.some(c => c.valor_estimado === null || c.valor_estimado === undefined);
      if (hasMissingValues) {
        silentReloadCandidates(currentWorkspace.id);
      }
    }, 10000);

    return () => clearInterval(interval);
  }, [currentWorkspace, candidates, silentReloadCandidates]);

  if (!currentWorkspace) {
    return (
      <div style={{ padding: '60px', textAlign: 'center', color: 'var(--color-text-muted)' }}>
        Nenhum workspace selecionado. <button onClick={() => setActiveTab('home')} className="codex-pill-btn" style={{ marginLeft: '12px' }}>Ir para Home</button>
      </div>
    );
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', height: 'calc(100vh - 48px)', padding: '12px 20px' }}>
      {/* Top Streamlined Bar */}
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '12px', paddingBottom: '8px', borderBottom: '1px solid var(--color-border)' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: '10px', minWidth: 0 }}>
          <button onClick={() => setActiveTab('home')} className="codex-pill-btn codex-pill-btn-secondary" style={{ padding: '4px 10px', fontSize: '12px' }}>
            <ArrowLeft size={13} /> Voltar
          </button>

          <div style={{ minWidth: 0 }}>
            <h2 style={{ fontSize: '15px', fontWeight: '700', color: 'var(--color-text)', whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>
              {currentWorkspace.descricao_necessidade}
            </h2>
          </div>

          <span style={{ fontSize: '11px', color: 'var(--color-text-muted)', fontFamily: 'var(--font-mono)', flexShrink: 0 }}>
            [{currentWorkspace.total_candidates} editais]
          </span>
        </div>

        <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexShrink: 0 }}>
          <button
            onClick={() => startDeepAnalysis(null)}
            disabled={analysisStatus === 'analisando' || analysisStatus === 'iniciando'}
            className="codex-pill-btn"
            style={{ padding: '4px 12px', fontSize: '12px', backgroundColor: 'var(--color-primary)', color: '#fff' }}
            title="Inicia varredura rápida e análise profunda dos PDFs das contratações aprovadas"
          >
            <Sparkles size={13} /> 🔬 Análise Profunda (Lote)
          </button>

          <button
            onClick={() => setIsPanelsCollapsed(!isPanelsCollapsed)}
            className="codex-pill-btn codex-pill-btn-secondary"
            style={{ padding: '4px 10px', fontSize: '12px' }}
          >
            {isPanelsCollapsed ? <Eye size={13} /> : <EyeOff size={13} />} {isPanelsCollapsed ? 'Exibir Filtros' : 'Esconder Filtros'}
          </button>

          <button
            onClick={() => loadWorkspace(currentWorkspace.id)}
            className="codex-pill-btn codex-pill-btn-secondary"
            style={{ padding: '4px 10px', fontSize: '12px' }}
          >
            <RefreshCw size={13} /> Atualizar Fila
          </button>
        </div>
      </div>

      {/* Floating Analysis Progress & HITL Checkpoint Panel */}
      <AnalysisProgressPanel
        status={analysisStatus}
        progresso={analysisProgress}
        mensagemStatus={analysisMessage}
        checkpointData={checkpointData}
        onResponderCheckpoint={respondCheckpoint}
        onCancelar={cancelDeepAnalysis}
      />

      {/* Main Content Layout (Criteria Sidebar + Workspace Queue) */}
      <div style={{ display: 'flex', gap: '16px', flex: 1, minHeight: 0 }}>
        {/* Left: Criteria Panel (Collapsible) */}
        {!isPanelsCollapsed && <CriteriaPanel />}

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


