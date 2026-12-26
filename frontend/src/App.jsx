import React, { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { useWorkspaceStore } from './store/workspaceStore';
import { useReferentialEditStore } from './store/referentialEditStore';
import { HomePage } from './pages/HomePage';
import { WorkspacePage } from './pages/WorkspacePage';
import { ConfigPage } from './pages/ConfigPage';
import { LLMStatusBar } from './components/LLMStatusBar';
import { AppStatusNotice } from './components/AppStatusNotice';
import { LayoutGrid, FolderGit2, Settings, Sparkles, FileText } from 'lucide-react';
import './appTransitions.css';
import './styles/workspace-frame.css';

class ErrorBoundary extends React.Component {
  constructor(props) {
    super(props);
    this.state = { hasError: false, error: null };
  }

  static getDerivedStateFromError(error) {
    return { hasError: true, error };
  }

  componentDidCatch(error, errorInfo) {
    console.error("ErrorBoundary caught an error:", error, errorInfo);
  }

  render() {
    if (this.state.hasError) {
      return (
        <div style={{ padding: '40px', textAlign: 'center', color: 'var(--color-text)' }}>
          <h2 style={{ fontSize: '18px', fontWeight: '700', marginBottom: '12px', color: '#ef4444' }}>
            Ops! Algo deu errado ao carregar esta tela.
          </h2>
          <p style={{ fontSize: '14px', color: 'var(--color-text-secondary)', marginBottom: '20px' }}>
            {this.state.error?.message || 'Erro inesperado de renderização.'}
          </p>
          <button
            onClick={() => this.setState({ hasError: false, error: null })}
            className="codex-pill-btn"
            style={{ padding: '8px 16px', fontSize: '13px' }}
          >
            Tentar Novamente
          </button>
        </div>
      );
    }
    return this.props.children;
  }
}

export default function App() {
  const activeTab = useWorkspaceStore((state) => state.activeTab);
  const setActiveTab = useWorkspaceStore((state) => state.setActiveTab);
  const currentWorkspace = useWorkspaceStore((state) => state.currentWorkspace);
  const isLoadingWorkspace = useWorkspaceStore((state) => state.isLoadingWorkspace);
  const workspaceAppearance = useWorkspaceStore((state) => state.workspaceBrowserAppearance);
  const hasUnconfirmedReferentialEdit = useReferentialEditStore(state => Object.values(state.sessions).some(session =>
    ['editing', 'conflict', 'saving'].includes(session.status)
    && (session.status === 'saving' || session.description !== session.base.descricao_necessidade || Boolean(session.items) || session.selectedSources !== undefined),
  ));
  useEffect(() => {
    if (!hasUnconfirmedReferentialEdit) return;
    const warnBeforeLeaving = event => {
      event.preventDefault();
      event.returnValue = '';
    };
    window.addEventListener('beforeunload', warnBeforeLeaving);
    return () => window.removeEventListener('beforeunload', warnBeforeLeaving);
  }, [hasUnconfirmedReferentialEdit]);
  const isWorkspace = activeTab === 'workspace';
  const workspaceTitle = currentWorkspace?.display_title || currentWorkspace?.nome || currentWorkspace?.descricao_necessidade || 'Workspace';
  const [referentialWorkspaceId, setReferentialWorkspaceId] = useState(null);
  const [referentialTarget, setReferentialTarget] = useState(null);
  const referentialOpen = isWorkspace && !isLoadingWorkspace && referentialWorkspaceId !== null && referentialWorkspaceId === currentWorkspace?.id;
  useEffect(() => {
    setReferentialWorkspaceId(null);
  }, [activeTab, currentWorkspace?.id, isLoadingWorkspace]);
  const referentialTriggerRef = useRef(null);
  const restoreReferentialFocus = useRef(false);
  const openReferential = (event, section = null, revision = null) => {
    referentialTriggerRef.current = event?.currentTarget || document.activeElement;
    restoreReferentialFocus.current = false;
    setReferentialTarget(section ? { section, revision } : null);
    setReferentialWorkspaceId(currentWorkspace?.id ?? null);
  };
  useEffect(() => {
    const presentProposal = event => {
      const { workspaceId, origin } = event.detail || {};
      if (!isWorkspace || isLoadingWorkspace || currentWorkspace?.id == null
          || String(workspaceId) !== String(currentWorkspace.id)
          || useReferentialEditStore.getState().sessions[workspaceId]?.maestroOrigin !== origin) return;
      event.preventDefault();
      referentialTriggerRef.current = document.activeElement;
      restoreReferentialFocus.current = false;
      setReferentialTarget(null);
      setReferentialWorkspaceId(currentWorkspace.id);
    };
    window.addEventListener('app:open-referential-proposal', presentProposal);
    return () => window.removeEventListener('app:open-referential-proposal', presentProposal);
  }, [currentWorkspace?.id, isWorkspace, isLoadingWorkspace]);
  const closeReferential = () => {
    restoreReferentialFocus.current = true;
    setReferentialWorkspaceId(null);
  };
  useLayoutEffect(() => {
    if (referentialOpen || !restoreReferentialFocus.current) return;
    restoreReferentialFocus.current = false;
    const trigger = referentialTriggerRef.current;
    if (trigger?.isConnected && isWorkspace && !isLoadingWorkspace) trigger.focus({ preventScroll: true });
    referentialTriggerRef.current = null;
  }, [referentialOpen, isWorkspace, isLoadingWorkspace]);

  return (
    <div data-page={activeTab} className={`app-container ${isWorkspace ? `workspace-app view-${workspaceAppearance === 'normal' ? 'normal' : 'clean'}` : ''}`}>
      <a className="skip-to-content" href="#main-content">Ir para o conteúdo principal</a>

      {/* Header */}
      <header className="codex-header">
        <button
          type="button"
          className="codex-brand codex-brand-button"
          onClick={() => setActiveTab('home')}
          aria-label="Ir para o início"
        >
          <Sparkles size={16} aria-hidden="true" />
          <span className="codex-brand-name">LICITA.IA</span>
        </button>

        <LLMStatusBar />

        {isWorkspace && currentWorkspace && (
          <div className="header-workspace-context">
            <h1 className="header-workspace-title" title={workspaceTitle}>{workspaceTitle}</h1>
            <button
              type="button"
              className="header-referential-button"
              aria-label="Consultar referencial"
              title="Consultar referencial"
              aria-haspopup="dialog"
              disabled={isLoadingWorkspace}
              onClick={openReferential}
            >
              <FileText size={16} aria-hidden="true" />
            </button>
          </div>
        )}

        <nav className="codex-nav" aria-label="Navegação principal">
          <button
            onClick={() => setActiveTab('home')}
            className={`codex-pill-btn ${activeTab === 'home' ? 'codex-pill-btn-selected' : 'codex-pill-btn-secondary'}`}
            aria-label="Início"
            aria-current={activeTab === 'home' ? 'page' : undefined}
          >
            <LayoutGrid size={13} /> <span className="codex-nav-label">Início</span>
          </button>

          {currentWorkspace && (
            <button
              onClick={() => setActiveTab('workspace')}
              className={`codex-pill-btn ${activeTab === 'workspace' ? 'codex-pill-btn-selected' : 'codex-pill-btn-secondary'}`}
              aria-label="Workspace Ativo"
              aria-current={activeTab === 'workspace' ? 'page' : undefined}
            >
              <FolderGit2 size={13} /> <span className="codex-nav-label">Workspace Ativo</span>
            </button>
          )}

          <button
            onClick={() => setActiveTab('config')}
            className={`codex-pill-btn ${activeTab === 'config' ? 'codex-pill-btn-selected' : 'codex-pill-btn-secondary'}`}
            aria-label="Configurações"
            aria-current={activeTab === 'config' ? 'page' : undefined}
          >
            <Settings size={13} /> <span className="codex-nav-label">Configurações</span>
          </button>
        </nav>
      </header>

      <AppStatusNotice />

      {/* Main View Container */}
      <main id="main-content" className="app-main" tabIndex={-1}>
        <ErrorBoundary key={activeTab}>
          {activeTab === 'home' && <HomePage />}
          {activeTab === 'workspace' && (isLoadingWorkspace
            ? <div className="workspace-loading" role="status">Carregando Workspace…</div>
            : <WorkspacePage key={currentWorkspace?.id} referentialOpen={referentialOpen} referentialTarget={referentialTarget}
              onOpenReferential={openReferential} onCloseReferential={closeReferential} />)}
          {activeTab === 'config' && <ConfigPage />}
        </ErrorBoundary>
      </main>
    </div>
  );
}

