import React, { lazy, Suspense } from 'react';
import { useWorkspaceStore } from './store/workspaceStore';
import { HomePage } from './pages/HomePage';
import { WorkspacePage } from './pages/WorkspacePage';
import { ConfigPage } from './pages/ConfigPage';
import { LLMStatusBar } from './components/LLMStatusBar';
import { AppStatusNotice } from './components/AppStatusNotice';
import { LayoutGrid, FolderGit2, Settings, Sparkles } from 'lucide-react';
import './appTransitions.css';
import './styles/workspace-frame.css';

const MaestroVisualPrototype = lazy(() => import('./components/MaestroVisualPrototype'));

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
  const isWorkspace = activeTab === 'workspace';
  const workspaceTitle = currentWorkspace?.nome || currentWorkspace?.descricao_necessidade || 'Workspace';

  if (new URLSearchParams(window.location.search).get('maestro-demo') === '1') {
    return <Suspense fallback={<div role="status">Carregando protótipo…</div>}><MaestroVisualPrototype /></Suspense>;
  }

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
            : <WorkspacePage key={currentWorkspace?.id} />)}
          {activeTab === 'config' && <ConfigPage />}
        </ErrorBoundary>
      </main>
    </div>
  );
}

