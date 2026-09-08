import React, { useState, useEffect } from 'react';
import { useWorkspaceStore } from '../store/workspaceStore';
import { CriteriaPanel } from '../components/CriteriaPanel';
import { BatchControls } from '../components/BatchControls';
import { AgentChatWindow } from '../components/AgentChatWindow';
import { CandidateQueue } from '../components/CandidateQueue';
import { PreviewPanel } from '../components/PreviewPanel';
import { ReportModal } from '../components/ReportModal';
import { ArrowLeft, RefreshCw, EyeOff, Eye, Sparkles, FileText } from 'lucide-react';




export function WorkspacePage() {
  const currentWorkspace = useWorkspaceStore((state) => state.currentWorkspace);
  const candidates = useWorkspaceStore((state) => state.candidates);
  const loadWorkspace = useWorkspaceStore((state) => state.loadWorkspace);
  const silentReloadCandidates = useWorkspaceStore((state) => state.silentReloadCandidates);
  const setActiveTab = useWorkspaceStore((state) => state.setActiveTab);
  const setReportModalOpen = useWorkspaceStore((state) => state.setReportModalOpen);

  // Deep Analysis Store State & Actions
  const analysisStatus = useWorkspaceStore((state) => state.analysisStatus);
  const analysisProgress = useWorkspaceStore((state) => state.analysisProgress);
  const analysisMessage = useWorkspaceStore((state) => state.analysisMessage);
  const checkpointData = useWorkspaceStore((state) => state.checkpointData);
  const startDeepAnalysis = useWorkspaceStore((state) => state.startDeepAnalysis);
  const respondCheckpoint = useWorkspaceStore((state) => state.respondCheckpoint);
  const cancelDeepAnalysis = useWorkspaceStore((state) => state.cancelDeepAnalysis);

  const [isPanelsCollapsed, setIsPanelsCollapsed] = useState(true);
  const [layoutMode, setLayoutMode] = useState('idea4');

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
    <div data-testid="workspace-shell" style={{ display: 'flex', flexDirection: 'column', height: '100%', padding: '6px 12px 8px 12px', boxSizing: 'border-box' }}>
      {/* Top Streamlined Bar */}
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', height: '34px', minHeight: '34px', marginBottom: '6px', paddingBottom: '4px', borderBottom: '1px solid var(--color-border)' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: '8px', minWidth: 0 }}>
          <button onClick={() => setActiveTab('home')} className="codex-pill-btn codex-pill-btn-secondary" style={{ padding: '3px 8px', fontSize: '11px' }}>
            <ArrowLeft size={12} /> Voltar
          </button>

          <div style={{ minWidth: 0 }}>
            <h2 style={{ fontSize: '13px', fontWeight: '700', fontFamily: 'var(--font-display)', color: 'var(--color-text)', whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>
              {currentWorkspace.descricao_necessidade}
            </h2>
          </div>

          <span className="codex-badge codex-badge-neutral" style={{ flexShrink: 0 }}>
            {currentWorkspace.total_candidates} editais
          </span>
        </div>

        <div style={{ display: 'flex', alignItems: 'center', gap: '6px', flexShrink: 0 }}>
          {/* Visual Layout Selector */}
          <div style={{ display: 'flex', alignItems: 'center', gap: '2px', backgroundColor: 'rgba(255, 255, 255, 0.05)', padding: '2px 4px', borderRadius: '6px', border: '1px solid var(--color-border)' }}>
            <span style={{ fontSize: '10px', fontWeight: '600', color: 'var(--color-text-muted)', paddingRight: '2px' }}>Layout:</span>
            <button
              onClick={() => setLayoutMode('idea4')}
              className={`codex-pill-btn ${layoutMode === 'idea4' ? '' : 'codex-pill-btn-secondary'}`}
              style={{
                padding: '2px 7px',
                fontSize: '10px',
                borderRadius: '4px',
                backgroundColor: layoutMode === 'idea4' ? 'var(--color-primary)' : 'transparent',
                color: layoutMode === 'idea4' ? '#ffffff' : 'var(--color-text-muted)',
                border: layoutMode === 'idea4' ? '1px solid var(--color-primary)' : '1px solid transparent'
              }}
              title="Ideia 4: Integrated AI Agent Floating Command Bar"
            >
              Floating Bar
            </button>
            <button
              onClick={() => setLayoutMode('idea1')}
              className={`codex-pill-btn ${layoutMode === 'idea1' ? '' : 'codex-pill-btn-secondary'}`}
              style={{
                padding: '2px 7px',
                fontSize: '10px',
                borderRadius: '4px',
                backgroundColor: layoutMode === 'idea1' ? 'var(--color-primary)' : 'transparent',
                color: layoutMode === 'idea1' ? '#ffffff' : 'var(--color-text-muted)',
                border: layoutMode === 'idea1' ? '1px solid var(--color-primary)' : '1px solid transparent'
              }}
              title="Ideia 1: Slide-over Overlay Drawer Chat"
            >
              Overlay Drawer
            </button>
          </div>

          <button
            onClick={() => startDeepAnalysis(null)}
            disabled={analysisStatus === 'analisando' || analysisStatus === 'iniciando'}
            className="codex-pill-btn"
            style={{ padding: '3px 10px', fontSize: '11px', backgroundColor: 'var(--color-primary)', color: '#ffffff', border: 'none' }}
            title="🔬 Executar Análise Profunda em lote nos editais da fila"
          >
            <Sparkles size={12} /> 🔬 Análise Profunda
          </button>

          <button
            onClick={() => setReportModalOpen(true)}
            className="codex-pill-btn"
            style={{ padding: '3px 10px', fontSize: '11px', backgroundColor: '#059669', color: '#ffffff', border: 'none' }}
            title="📊 Gerar Relatório Consolidado de Pesquisa de Mercado (Art. 23) em Excel, PDF e JSON para todo o workspace"
          >
            <FileText size={12} /> 📊 Relatório Art. 23
          </button>

          <button
            onClick={() => setIsPanelsCollapsed(!isPanelsCollapsed)}
            className="codex-pill-btn codex-pill-btn-secondary"
            style={{ padding: '3px 8px', fontSize: '11px' }}
            title="Alternar exibição do painel lateral de critérios e filtros de busca"
          >
            {isPanelsCollapsed ? <Eye size={12} /> : <EyeOff size={12} />} {isPanelsCollapsed ? 'Filtros' : 'Ocultar Filtros'}
          </button>

          <button
            onClick={() => loadWorkspace(currentWorkspace.id)}
            className="codex-pill-btn codex-pill-btn-secondary"
            style={{ padding: '3px 8px', fontSize: '11px' }}
            title="Recarregar fila de candidatos do workspace"
          >
            <RefreshCw size={12} /> Atualizar
          </button>
        </div>
      </div>

      {/* Main Content Layout (Criteria Sidebar + Workspace Queue) */}
      <div style={{ display: 'flex', gap: '10px', flex: 1, minHeight: 0, overflow: 'hidden' }}>

        {/* Left: Criteria Panel (Collapsible) */}
        {!isPanelsCollapsed && <CriteriaPanel />}

        {/* Right: Batch Controls + Candidate Queue (Full vertical space) */}
        <div style={{ flex: 1, display: 'flex', flexDirection: 'column', minHeight: 0, overflow: 'hidden' }}>
          <BatchControls />
          <CandidateQueue />
        </div>

      </div>

      {/* Floating or Overlay Drawer Agent Chat Window */}
      <AgentChatWindow displayMode={layoutMode === 'idea4' ? 'floating' : 'drawer'} />

      {/* Slide-over Preview Panel */}
      <PreviewPanel />

      {/* Modal de Fechamento de Pesquisa de Mercado (Art. 23) */}
      <ReportModal />
    </div>
  );
}


