import React, { useEffect } from 'react';
import { useWorkspaceStore } from './store/workspaceStore';
import { HomePage } from './pages/HomePage';
import { WorkspacePage } from './pages/WorkspacePage';
import { LayoutGrid, FolderGit2, Settings, Sparkles } from 'lucide-react';

export default function App() {
  const activeTab = useWorkspaceStore((state) => state.activeTab);
  const setActiveTab = useWorkspaceStore((state) => state.setActiveTab);
  const currentWorkspace = useWorkspaceStore((state) => state.currentWorkspace);

  return (
    <div className="app-container">
      {/* Header */}
      <header className="codex-header">
        <div className="codex-brand" style={{ cursor: 'pointer' }} onClick={() => setActiveTab('home')}>
          <Sparkles size={20} color="var(--color-primary)" />
          <span>LICITAÇÕES IA</span>
          <span style={{ fontSize: '10px', padding: '2px 6px', backgroundColor: 'var(--color-primary)', color: '#fff', borderRadius: 'var(--radius-pill)', fontFamily: 'var(--font-mono)' }}>
            WORKSPACES v2
          </span>
        </div>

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
        </nav>
      </header>

      {/* Main View Container */}
      <main style={{ flex: 1, backgroundColor: 'var(--color-surface-subtle)' }}>
        {activeTab === 'home' && <HomePage />}
        {activeTab === 'workspace' && <WorkspacePage />}
      </main>
    </div>
  );
}
