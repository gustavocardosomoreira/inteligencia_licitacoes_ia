import React, { useEffect } from 'react';
import { useWorkspaceStore } from './store/workspaceStore';
import { HomePage } from './pages/HomePage';
import { WorkspacePage } from './pages/WorkspacePage';
import { ConfigPage } from './pages/ConfigPage';
import { LLMStatusBar } from './components/LLMStatusBar';
import { ChatUIPrototype } from './components/prototype/ChatUIPrototype';
import { LayoutGrid, FolderGit2, Settings, Sparkles, Smartphone } from 'lucide-react';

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
      <header className="codex-header">
        <div className="codex-brand" style={{ cursor: 'pointer' }} onClick={() => setActiveTab('home')}>
          <Sparkles size={16} color="var(--color-primary)" />
          <span style={{ fontWeight: '700', fontSize: '14px', fontFamily: 'var(--font-display)', letterSpacing: '-0.3px' }}>LICITAÇÕES IA</span>
          <span style={{ fontSize: '9px', padding: '1px 5px', backgroundColor: 'var(--color-primary-subtle)', color: 'var(--color-primary)', border: '1px solid #bfdbfe', borderRadius: '4px', fontFamily: 'var(--font-mono)', fontWeight: '600' }}>
            PNCP
          </span>
        </div>

        <LLMStatusBar />

        <nav style={{ display: 'flex', gap: '6px' }}>
          <button
            onClick={() => setActiveTab('home')}
            className={`codex-pill-btn ${activeTab === 'home' ? '' : 'codex-pill-btn-secondary'}`}
            style={{ padding: '4px 10px', fontSize: '12px' }}
          >
            <LayoutGrid size={13} /> Inicio
          </button>

          {currentWorkspace && (
            <button
              onClick={() => setActiveTab('workspace')}
              className={`codex-pill-btn ${activeTab === 'workspace' ? '' : 'codex-pill-btn-secondary'}`}
              style={{ padding: '4px 10px', fontSize: '12px' }}
            >
              <FolderGit2 size={13} /> Workspace Ativo
            </button>
          )}

          <button
            onClick={() => setActiveTab('prototype')}
            className={`codex-pill-btn ${activeTab === 'prototype' ? '' : 'codex-pill-btn-secondary'}`}
            style={{ padding: '4px 10px', fontSize: '12px', backgroundColor: activeTab === 'prototype' ? '#0284c7' : 'rgba(2, 132, 199, 0.1)', color: activeTab === 'prototype' ? '#ffffff' : '#0284c7', borderColor: '#38bdf8' }}
            title="Explorar Protótipo Interativo Desktop & Mobile"
          >
            <Smartphone size={13} /> 🔬 Protótipo UI
          </button>

          <button
            onClick={() => setActiveTab('config')}
            className={`codex-pill-btn ${activeTab === 'config' ? '' : 'codex-pill-btn-secondary'}`}
            style={{ padding: '4px 10px', fontSize: '12px' }}
          >
            <Settings size={13} /> Configurações
          </button>
        </nav>
      </header>

      {/* Main View Container */}
      <main style={{ flex: 1, height: 'calc(100vh - 40px)', overflow: 'hidden', backgroundColor: 'var(--color-surface-subtle)' }}>
        <ErrorBoundary key={activeTab}>
          {activeTab === 'home' && <HomePage />}
          {activeTab === 'workspace' && <WorkspacePage />}
          {activeTab === 'prototype' && <ChatUIPrototype />}
          {activeTab === 'config' && <ConfigPage />}
        </ErrorBoundary>
      </main>
    </div>
  );
}

