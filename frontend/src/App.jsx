import React, { useEffect } from 'react';
import { useWorkspaceStore } from './store/workspaceStore';
import { HomePage } from './pages/HomePage';
import { WorkspacePage } from './pages/WorkspacePage';
import { ConfigPage } from './pages/ConfigPage';
import { LLMStatusBar } from './components/LLMStatusBar';
import { LayoutGrid, FolderGit2, Settings, Sparkles } from 'lucide-react';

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

  return (
    <div className="app-container">

      {/* Header */}
      <header className="codex-header" style={{ height: '44px', minHeight: '44px', padding: '0 20px', display: 'flex', alignItems: 'center', justifyContent: 'space-between', borderBottom: '1px solid var(--color-border)' }}>
        <div className="codex-brand" style={{ cursor: 'pointer', display: 'flex', alignItems: 'center', gap: '8px' }} onClick={() => setActiveTab('home')}>
          <Sparkles size={18} color="var(--color-primary)" />
          <span style={{ fontWeight: '700', fontSize: '15px' }}>LICITAÇÕES IA</span>
          <span style={{ fontSize: '9px', padding: '1px 5px', backgroundColor: 'var(--color-primary)', color: '#fff', borderRadius: 'var(--radius-pill)', fontFamily: 'var(--font-mono)' }}>
            v2
          </span>
        </div>

        <LLMStatusBar />


        <nav style={{ display: 'flex', gap: '8px' }}>
          <button
            onClick={() => setActiveTab('home')}
            className={`codex-pill-btn ${activeTab === 'home' ? '' : 'codex-pill-btn-secondary'}`}
            style={{ padding: '6px 14px', fontSize: '13px' }}
          >
            <LayoutGrid size={14} /> Inicio
          </button>

          {currentWorkspace && (
            <button
              onClick={() => setActiveTab('workspace')}
              className={`codex-pill-btn ${activeTab === 'workspace' ? '' : 'codex-pill-btn-secondary'}`}
              style={{ padding: '6px 14px', fontSize: '13px' }}
            >
              <FolderGit2 size={14} /> Workspace Ativo
            </button>
          )}

          <button
            onClick={() => setActiveTab('config')}
            className={`codex-pill-btn ${activeTab === 'config' ? '' : 'codex-pill-btn-secondary'}`}
            style={{ padding: '6px 14px', fontSize: '13px' }}
          >
            <Settings size={14} /> Configurações
          </button>
        </nav>
      </header>

      {/* Main View Container */}
      <main style={{ flex: 1, backgroundColor: 'var(--color-surface-subtle)' }}>
        <ErrorBoundary key={activeTab}>
          {activeTab === 'home' && <HomePage />}
          {activeTab === 'workspace' && <WorkspacePage />}
          {activeTab === 'config' && <ConfigPage />}
        </ErrorBoundary>
      </main>
    </div>
  );
}

